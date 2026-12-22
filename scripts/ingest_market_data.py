# scripts/ingest_market_data.py
"""Import the WFP Global Food Prices (Kenya) CSV into the database.

Usage:
    python scripts/ingest_market_data.py /path/to/wfp_kenya.csv

Column expectations (WFP standard):
    adm0_name, adm1_name, mkt_name, cm_name, unit, price, pricetype, date, source
Column names are matched case-insensitively and partially, so minor
variations across WFP exports are tolerated.
"""
import sys
import pandas as pd
from datetime import datetime
from app.db.base import SessionLocal
from app.db.models import Market, Commodity, MarketPrice


def _pick(cols, *candidates):
    """Return the first matching column name from a list of candidates."""
    lower = {c.lower(): c for c in cols}
    for cand in candidates:
        for lc, orig in lower.items():
            if cand in lc:
                return orig
    return None


def main(csv_path: str):
    df = pd.read_csv(csv_path)
    cols = df.columns.tolist()
    c_country = _pick(cols, "adm0_name", "country")
    c_admin1  = _pick(cols, "adm1_name", "admin1", "county")
    c_market  = _pick(cols, "mkt_name", "market")
    c_comm    = _pick(cols, "cm_name", "commodity")
    c_unit    = _pick(cols, "unit")
    c_price   = _pick(cols, "price")
    c_ptype   = _pick(cols, "pricetype", "price_type")
    c_date    = _pick(cols, "date")
    c_source  = _pick(cols, "source")

    if not all([c_market, c_comm, c_price, c_date]):
        raise SystemExit(f"Could not map required columns from: {cols}")

    # Filter to Kenya
    if c_country:
        df = df[df[c_country].astype(str).str.lower().str.contains("kenya")]

    db = SessionLocal()
    inserted = 0
    skipped = 0
    try:
        for _, row in df.iterrows():
            try:
                mkt_name = str(row[c_market]).strip()
                county   = str(row[c_admin1]).strip() if c_admin1 else "Unknown"
                comm_name = str(row[c_comm]).strip()
                unit     = str(row[c_unit]).strip() if c_unit else "kg"
                ptype    = str(row[c_ptype]).strip().lower() if c_ptype else "wholesale"
                if ptype not in ("wholesale", "retail"):
                    ptype = "wholesale"
                price    = float(row[c_price])
                dt_raw   = row[c_date]
                dt       = (pd.to_datetime(dt_raw).date() if not isinstance(dt_raw, datetime)
                            else dt_raw.date())
                source   = str(row[c_source]) if c_source else "WFP"

                # Upsert market
                market = db.query(Market).filter_by(name=mkt_name, county=county).first()
                if not market:
                    market = Market(name=mkt_name, county=county)
                    db.add(market); db.flush()

                # Upsert commodity
                commodity = db.query(Commodity).filter_by(name=comm_name).first()
                if not commodity:
                    commodity = Commodity(name=comm_name, standard_unit=unit)
                    db.add(commodity); db.flush()

                # Insert price if not duplicate
                exists = db.query(MarketPrice).filter_by(
                    market_id=market.id, commodity_id=commodity.id,
                    price_type=ptype, date_recorded=dt
                ).first()
                if exists:
                    skipped += 1
                    continue

                db.add(MarketPrice(market_id=market.id, commodity_id=commodity.id,
                                   price_type=ptype, price_kes=price,
                                   date_recorded=dt, source=source))
                inserted += 1
            except Exception as e:
                skipped += 1
                print(f"⚠️  Row skipped: {e}")
        db.commit()
        print(f"✅ Inserted {inserted} price rows, skipped {skipped}.")
    finally:
        db.close()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python scripts/ingest_market_data.py <csv_path>")
    main(sys.argv[1])