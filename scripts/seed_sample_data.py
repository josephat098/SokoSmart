# scripts/seed_sample_data.py
"""Seed realistic Kenyan sample data: markets, commodities, 12 months of prices,
farm inputs, transport routes, and levies."""
import random
from datetime import date, timedelta
from decimal import Decimal
from app.db.base import SessionLocal
from app.db.models import (Market, Commodity, MarketPrice, FarmInput,
                           TransportRate, MarketLevy)

random.seed(42)

MARKETS = [
    ("Wakulima", "Nairobi", "Central", -1.2921, 36.8219),
    ("Jubilee", "Kisumu", "Nyanza", -0.0917, 34.7680),
    ("Eldoret Main", "Uasin Gishu", "Rift Valley", 0.5143, 35.2698),
    ("Nakuru Wakulima", "Nakuru", "Rift Valley", -0.3031, 36.0800),
    ("Kongowea", "Mombasa", "Coast", -4.0435, 39.6682),
    ("Kitale Municipal", "Trans Nzoia", "Rift Valley", 1.0157, 35.0062),
    ("Nyeri Municipal", "Nyeri", "Central", -0.4201, 36.9476),
]

# (name, category, standard_unit, base_wholesale_kes, monthly_seasonality)
COMMODITIES = [
    ("Maize",           "cereal",   "90kg bag", 3200, [1.0,1.0,0.95,0.9,0.85,0.85,0.9,0.95,1.0,1.05,1.1,1.1]),
    ("Beans",           "legume",   "90kg bag", 8500, [1.0,1.0,1.0,0.95,0.95,0.9,0.9,0.95,1.0,1.0,1.05,1.05]),
    ("Irish Potatoes",  "tuber",    "50kg bag", 2200, [1.0,1.0,1.05,1.1,1.1,1.05,0.95,0.95,0.95,1.0,1.0,1.0]),
    ("Tomatoes",        "vegetable","crate",    1800, [1.1,1.1,1.0,0.9,0.85,0.85,0.9,1.0,1.05,1.1,1.15,1.15]),
    ("Onions",          "vegetable","25kg bag", 1500, [1.0,1.0,1.0,1.0,1.05,1.05,1.05,1.0,1.0,0.95,0.95,0.95]),
    ("Cabbage",         "vegetable","head",      50, [1.0,1.0,1.0,0.9,0.9,0.9,0.95,1.0,1.0,1.05,1.05,1.0]),
    ("Rice (local)",    "cereal",   "90kg bag", 7500, [1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.05,1.05,1.05,1.0]),
]

FARM_INPUTS = [
    ("DAP Fertilizer",     "fertilizer", "50kg bag", 6200, "Nairobi"),
    ("CAN Fertilizer",     "fertilizer", "50kg bag", 4400, "Nairobi"),
    ("Urea Fertilizer",    "fertilizer", "50kg bag", 4800, "Nairobi"),
    ("NPK 17:17:17",       "fertilizer", "50kg bag", 5600, "Nakuru"),
    ("Hybrid Maize Seed H614", "seed",   "10kg bag", 2100, "Kitale"),
    ("Hybrid Maize Seed H513", "seed",   "10kg bag", 1900, "Nakuru"),
    ("Tomato Seed (Anna F1)",  "seed",   "10g tin",   850, "Nairobi"),
    ("Dairy Meal",         "feed",       "70kg bag", 2900, "Eldoret"),
    ("Layer Mash",         "feed",       "70kg bag", 2700, "Nakuru"),
]

# rough transport-per-bag costs (KES) between origin region -> market name
TRANSPORT = {
    ("Eldoret", "Wakulima"): 450, ("Eldoret", "Kongowea"): 950,
    ("Eldoret", "Jubilee"): 380, ("Eldoret", "Nakuru Wakulima"): 200,
    ("Nakuru", "Wakulima"): 250, ("Nakuru", "Kongowea"): 800,
    ("Nakuru", "Jubilee"): 300,  ("Nakuru", "Eldoret Main"): 200,
    ("Kitale", "Wakulima"): 500, ("Kitale", "Eldoret Main"): 180,
    ("Nairobi", "Wakulima"): 0,  ("Nairobi", "Nakuru Wakulima"): 250,
    ("Nairobi", "Kongowea"): 700,
    ("Kisumu", "Jubilee"): 0,    ("Kisumu", "Wakulima"): 400,
    ("Kisumu", "Eldoret Main"): 280,
    ("Mombasa", "Kongowea"): 0,  ("Mombasa", "Wakulima"): 700,
}

LEVIES = {
    "Wakulima": 100, "Jubilee": 60, "Eldoret Main": 50,
    "Nakuru Wakulima": 40, "Kongowea": 120, "Kitale Municipal": 35,
    "Nyeri Municipal": 45,
}


def main():
    db = SessionLocal()
    try:
        if db.query(Market).count() > 0:
            print("⚠️  Data already exists, skipping seed.")
            return

        # Markets
        markets = {}
        for name, county, region, lat, lon in MARKETS:
            m = Market(name=name, county=county, region=region, latitude=lat, longitude=lon)
            db.add(m); db.flush()
            markets[name] = m
            db.add(MarketLevy(market_id=m.id, levy_name="County Cess",
                              levy_kes_per_bag=LEVIES.get(name, 50)))

        # Commodities
        commodities = {}
        for name, cat, unit, _, _ in COMMODITIES:
            c = Commodity(name=name, category=cat, standard_unit=unit)
            db.add(c); db.flush()
            commodities[name] = c

        # Price history: last 365 days, weekly observations per (market, commodity, type)
        today = date.today()
        today_idx = today.month - 1
        for cname, _, _, base, seas in COMMODITIES:
            c = commodities[cname]
            for mname, m in markets.items():
                # market multiplier (small-town vs big-city spread)
                mkt_mult = {"Wakulima": 1.0, "Jubilee": 0.97, "Eldoret Main": 0.95,
                            "Nakuru Wakulima": 0.96, "Kongowea": 1.05,
                            "Kitale Municipal": 0.92, "Nyeri Municipal": 0.98}[mname]
                for week in range(52):
                    d = today - timedelta(days=week * 7)
                    seasonal = seas[d.month - 1]
                    noise = 1 + random.uniform(-0.05, 0.05)
                    wholesale = base * mkt_mult * seasonal * noise
                    retail = wholesale * 1.25
                    db.add(MarketPrice(market_id=m.id, commodity_id=c.id,
                                       price_type="wholesale",
                                       price_kes=round(wholesale, 2),
                                       date_recorded=d, source="seed"))
                    db.add(MarketPrice(market_id=m.id, commodity_id=c.id,
                                       price_type="retail",
                                       price_kes=round(retail, 2),
                                       date_recorded=d, source="seed"))

        # Farm inputs (current snapshot, per region)
        for name, cat, unit, price, region in FARM_INPUTS:
            db.add(FarmInput(input_name=name, category=cat, unit=unit,
                             avg_price_kes=price, supplier_region=region))

        # Transport rates
        for (origin, dest_name), cost in TRANSPORT.items():
            db.add(TransportRate(origin_region=origin,
                                 destination_market_id=markets[dest_name].id,
                                 estimated_cost_per_bag_kes=cost))

        db.commit()
        print(f"✅ Seeded: {len(markets)} markets, {len(commodities)} commodities, "
              f"{db.query(MarketPrice).count()} prices, {len(FARM_INPUTS)} inputs.")
    finally:
        db.close()


if __name__ == "__main__":
    main()