# app/agent/tools.py
"""Deterministic Python tools. The LLM never does math — it calls these."""
import math
from decimal import Decimal
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, desc

from app.db.base import SessionLocal
from app.db.models import (Market, Commodity, MarketPrice, FarmInput,
                           TransportRate, MarketLevy)
from app.config import COUNTY_COORDS, TRANSPORT_KES_PER_KM_PER_BAG

# Swahili/Sheng → canonical commodity names
ALIASES = {
    "mahindi": "Maize", "maize": "Maize", "corn": "Maize",
    "maharagwe": "Beans", "beans": "Beans",
    "viazi": "Irish Potatoes", "potatoes": "Irish Potatoes",
    "viazi mviringo": "Irish Potatoes", "waru": "Irish Potatoes",
    "nyanya": "Tomatoes", "tomatoes": "Tomatoes",
    "vitunguu": "Onions", "onions": "Onions",
    "kabichi": "Cabbage", "cabbage": "Cabbage",
    "mchele": "Rice (local)", "rice": "Rice (local)",
}


def _resolve_commodity(db, name: str) -> Commodity | None:
    key = name.strip().lower()
    canonical = ALIASES.get(key)
    if canonical:
        c = db.query(Commodity).filter(func.lower(Commodity.name) == canonical.lower()).first()
        if c:
            return c
    # partial match fallback
    return db.query(Commodity).filter(
        func.lower(Commodity.name).like(f"%{key}%")
    ).first()


def _resolve_market(db, name: str) -> Market | None:
    key = name.strip().lower()
    m = db.query(Market).filter(
        (func.lower(Market.name) == key) | (func.lower(Market.county) == key)
    ).first()
    if m:
        return m
    return db.query(Market).filter(func.lower(Market.name).like(f"%{key}%")).first()


def _haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2 * R * math.asin(math.sqrt(a))


def _latest_price(db, commodity_id: int, market_id: int,
                  price_type: str = "wholesale") -> MarketPrice | None:
    return (db.query(MarketPrice)
              .filter_by(commodity_id=commodity_id, market_id=market_id,
                         price_type=price_type)
              .order_by(desc(MarketPrice.date_recorded))
              .first())


def _levy_per_bag(db, market_id: int) -> float:
    total = db.query(func.coalesce(func.sum(MarketLevy.levy_kes_per_bag), 0))\
              .filter(MarketLevy.market_id == market_id).scalar()
    return float(total or 0)


def _transport_cost(db, origin_region: str, market: Market) -> tuple[float, str]:
    """Return (cost_per_bag_kes, note). Prefer explicit route; else estimate."""
    route = (db.query(TransportRate)
               .filter_by(origin_region=origin_region, destination_market_id=market.id)
               .first())
    if route:
        return float(route.estimated_cost_per_bag_kes), "explicit route"

    origin_key = origin_region.strip().lower()
    coords = COUNTY_COORDS.get(origin_key)
    if coords and market.latitude and market.longitude:
        km = _haversine_km(coords[0], coords[1], market.latitude, market.longitude)
        return round(km * TRANSPORT_KES_PER_KM_PER_BAG, 2), f"estimated ({km:.0f} km)"

    return 0.0, "unknown route (cost assumed 0 — verify with transporter)"


# ---------------------------- PUBLIC TOOLS ----------------------------

def get_commodity_prices(commodity: str, market: str | None = None,
                         price_type: str = "wholesale") -> dict:
    """Latest and recent prices for a commodity across markets."""
    db = SessionLocal()
    try:
        c = _resolve_commodity(db, commodity)
        if not c:
            return {"error": f"Commodity '{commodity}' not found.",
                    "available": [x.name for x in db.query(Commodity).all()]}

        markets = db.query(Market).all()
        if market:
            m = _resolve_market(db, market)
            if not m:
                return {"error": f"Market '{market}' not found.",
                        "available": [x.name for x in markets]}
            markets = [m]

        results = []
        for m in markets:
            latest = _latest_price(db, c.id, m.id, price_type)
            if not latest:
                continue
            results.append({
                "market": m.name, "county": m.county, "region": m.region,
                "price_kes": float(latest.price_kes),
                "unit": c.standard_unit,
                "date": latest.date_recorded.isoformat(),
                "price_type": price_type,
                "source": latest.source or "unknown",
            })

        results.sort(key=lambda r: r["price_kes"], reverse=True)
        return {
            "commodity": c.name,
            "category": c.category,
            "standard_unit": c.standard_unit,
            "price_type": price_type,
            "count": len(results),
            "prices": results,
            "note": "Latest recorded observations; may lag live market quotes.",
        }
    finally:
        db.close()


def calculate_net_margin(commodity: str, quantity_bags: float,
                         origin_region: str, target_market: str,
                         custom_transport_cost_kes: float | None = None) -> dict:
    """Compute gross revenue, transport, levies, net profit — and rank ALL markets."""
    db = SessionLocal()
    try:
        c = _resolve_commodity(db, commodity)
        if not c:
            return {"error": f"Commodity '{commodity}' not found."}

        target = _resolve_market(db, target_market)
        if not target:
            return {"error": f"Market '{target_market}' not found."}

        all_markets = db.query(Market).all()
        rankings = []

        for m in all_markets:
            latest = _latest_price(db, c.id, m.id, "wholesale")
            if not latest:
                continue
            unit_price = float(latest.price_kes)

            if m.id == target.id and custom_transport_cost_kes is not None:
                transport_per_bag = float(custom_transport_cost_kes)
                transport_note = "user-provided"
            else:
                transport_per_bag, transport_note = _transport_cost(db, origin_region, m)

            levy_per_bag = _levy_per_bag(db, m.id)

            gross_per_bag = unit_price
            net_per_bag = gross_per_bag - transport_per_bag - levy_per_bag
            gross_total = gross_per_bag * quantity_bags
            transport_total = transport_per_bag * quantity_bags
            levy_total = levy_per_bag * quantity_bags
            net_total = net_per_bag * quantity_bags

            rankings.append({
                "market": m.name, "county": m.county,
                "unit_price_kes": round(unit_price, 2),
                "transport_per_bag_kes": round(transport_per_bag, 2),
                "levy_per_bag_kes": round(levy_per_bag, 2),
                "net_per_bag_kes": round(net_per_bag, 2),
                "gross_revenue_kes": round(gross_total, 2),
                "transport_total_kes": round(transport_total, 2),
                "levy_total_kes": round(levy_total, 2),
                "net_profit_kes": round(net_total, 2),
                "price_date": latest.date_recorded.isoformat(),
                "transport_note": transport_note,
            })

        if not rankings:
            return {"error": "No price data available for this commodity."}

        rankings.sort(key=lambda r: r["net_profit_kes"], reverse=True)

        selected = next((r for r in rankings if r["market"] == target.name), rankings[0])
        best = rankings[0]
        improvement = round(best["net_profit_kes"] - selected["net_profit_kes"], 2)

        return {
            "commodity": c.name,
            "standard_unit": c.standard_unit,
            "quantity_units": quantity_bags,
            "origin_region": origin_region,
            "requested_market": target.name,
            "selected_market": selected["market"],
            "selected_breakdown": selected,
            "best_market": best["market"],
            "best_breakdown": best,
            "improvement_if_switch_kes": improvement,
            "ranked_markets": rankings[:5],
            "disclaimer": ("Based on latest recorded wholesale prices and "
                           "estimated transport/levy costs. Verify live quotes "
                           "and transporter rates before committing."),
        }
    finally:
        db.close()


def analyze_price_trend(commodity: str, market: str, months: int = 6) -> dict:
    """Month-over-month change and seasonal high/low."""
    db = SessionLocal()
    try:
        c = _resolve_commodity(db, commodity)
        if not c:
            return {"error": f"Commodity '{commodity}' not found."}
        m = _resolve_market(db, market)
        if not m:
            return {"error": f"Market '{market}' not found."}

        cutoff = date.today() - timedelta(days=months * 31)
        rows = (db.query(MarketPrice)
                  .filter(MarketPrice.commodity_id == c.id,
                          MarketPrice.market_id == m.id,
                          MarketPrice.price_type == "wholesale",
                          MarketPrice.date_recorded >= cutoff)
                  .order_by(MarketPrice.date_recorded).all())

        if not rows:
            return {"error": f"No data for {c.name} at {m.name} in last {months} months."}

        monthly: dict[str, list[float]] = {}
        for r in rows:
            key = f"{r.date_recorded.year}-{r.date_recorded.month:02d}"
            monthly.setdefault(key, []).append(float(r.price_kes))
        monthly_avg = {k: sum(v)/len(v) for k, v in monthly.items()}

        keys = sorted(monthly_avg)
        changes = []
        for i in range(1, len(keys)):
            prev, cur = monthly_avg[keys[i-1]], monthly_avg[keys[i]]
            if prev:
                changes.append({
                    "month": keys[i],
                    "avg_kes": round(cur, 2),
                    "mom_change_pct": round((cur - prev) / prev * 100, 2),
                })

        series = [{"month": k, "avg_kes": round(monthly_avg[k], 2)} for k in keys]
        avg_values = list(monthly_avg.values())
        seasonal_avg = sum(avg_values) / len(avg_values) if avg_values else 0
        current = series[-1]["avg_kes"] if series else 0
        high = max(series, key=lambda x: x["avg_kes"]) if series else None
        low  = min(series, key=lambda x: x["avg_kes"]) if series else None

        return {
            "commodity": c.name, "market": m.name,
            "months_analyzed": months,
            "monthly_series": series,
            "mom_changes": changes,
            "seasonal_avg_kes": round(seasonal_avg, 2),
            "seasonal_high": high, "seasonal_low": low,
            "current_vs_seasonal_avg_pct": round((current - seasonal_avg) / seasonal_avg * 100, 2)
                if seasonal_avg else None,
            "disclaimer": "Historical averages — not a guarantee of future prices.",
        }
    finally:
        db.close()


def compare_input_prices(input_name: str, region: str | None = None) -> dict:
    """Compare fertilizer / seed / feed prices across regions."""
    db = SessionLocal()
    try:
        q = db.query(FarmInput).filter(
            func.lower(FarmInput.input_name).like(f"%{input_name.strip().lower()}%")
        )
        if region:
            q = q.filter(func.lower(FarmInput.supplier_region) == region.strip().lower())
        rows = q.all()
        if not rows:
            return {"error": f"No inputs matching '{input_name}'"
                             + (f" in {region}" if region else "") + ".",
                    "available": [x.input_name for x in db.query(FarmInput).all()]}

        # group by input name, list regions
        grouped: dict[str, list[dict]] = {}
        for r in rows:
            grouped.setdefault(r.input_name, []).append({
                "region": r.supplier_region or "Unknown",
                "avg_price_kes": float(r.avg_price_kes),
                "unit": r.unit,
                "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            })
        for v in grouped.values():
            v.sort(key=lambda x: x["avg_price_kes"])

        return {"matches": grouped,
                "note": "Average supplier prices — confirm with local agrovets."}
    finally:
        db.close()


# -------------------- JSON SCHEMAS FOR TOOL CALLING --------------------

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_commodity_prices",
            "description": "Get latest recorded wholesale/retail prices for a commodity across Kenyan markets. Optionally filter to one market.",
            "parameters": {
                "type": "object",
                "properties": {
                    "commodity": {"type": "string",
                                  "description": "e.g. 'Maize', 'Beans', 'Tomatoes' (Swahili names accepted)."},
                    "market":    {"type": "string",
                                  "description": "Optional: market name or county."},
                    "price_type": {"type": "string", "enum": ["wholesale", "retail"],
                                   "default": "wholesale"},
                },
                "required": ["commodity"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_net_margin",
            "description": "Compute gross revenue, transport, levies, and net profit for selling a quantity of a commodity from an origin region at a target market. Ranks ALL markets by net profit and highlights the best.",
            "parameters": {
                "type": "object",
                "properties": {
                    "commodity": {"type": "string"},
                    "quantity_bags": {"type": "number",
                                      "description": "Quantity in the commodity's standard unit."},
                    "origin_region": {"type": "string",
                                      "description": "County/region like 'Eldoret' or 'Nakuru'."},
                    "target_market": {"type": "string"},
                    "custom_transport_cost_kes": {"type": "number",
                                                  "description": "Optional override for transport cost per bag."},
                },
                "required": ["commodity", "quantity_bags", "origin_region", "target_market"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_price_trend",
            "description": "Analyze month-over-month price changes, seasonal high/low, and whether the current price is above or below the seasonal average.",
            "parameters": {
                "type": "object",
                "properties": {
                    "commodity": {"type": "string"},
                    "market":    {"type": "string"},
                    "months":    {"type": "integer", "default": 6},
                },
                "required": ["commodity", "market"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_input_prices",
            "description": "Compare agricultural input costs (fertilizer, seed, pesticide, feed) across regions.",
            "parameters": {
                "type": "object",
                "properties": {
                    "input_name": {"type": "string", "description": "e.g. 'DAP', 'CAN', 'Hybrid Maize Seed'."},
                    "region":     {"type": "string"},
                },
                "required": ["input_name"],
            },
        },
    },
]

TOOL_REGISTRY = {
    "get_commodity_prices":  get_commodity_prices,
    "calculate_net_margin":  calculate_net_margin,
    "analyze_price_trend":   analyze_price_trend,
    "compare_input_prices":  compare_input_prices,
}