# tests/test_advisor_tools.py
import os
import tempfile
import unittest
from decimal import Decimal
from datetime import date

# Isolated test DB
_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}"

from app.db.base import Base, engine, SessionLocal  # noqa: E402
from app.db.models import (Market, Commodity, MarketPrice, FarmInput,  # noqa: E402
                           TransportRate, MarketLevy)
from app.agent.tools import (get_commodity_prices, calculate_net_margin,  # noqa: E402
                             analyze_price_trend, compare_input_prices)


class TestAdvisorTools(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(engine)
        db = SessionLocal()
        # minimal fixture
        nakuru = Market(name="Nakuru Wakulima", county="Nakuru",
                        region="Rift Valley", latitude=-0.3031, longitude=36.0800)
        nairobi = Market(name="Wakulima", county="Nairobi",
                         region="Central", latitude=-1.2921, longitude=36.8219)
        db.add_all([nakuru, nairobi]); db.flush()

        maize = Commodity(name="Maize", category="cereal", standard_unit="90kg bag")
        db.add(maize); db.flush()

        today = date.today()
        for m, price in [(nakuru, 3400), (nairobi, 3200)]:
            db.add(MarketPrice(market_id=m.id, commodity_id=maize.id,
                               price_type="wholesale", price_kes=price,
                               date_recorded=today, source="test"))

        db.add(TransportRate(origin_region="Eldoret",
                             destination_market_id=nakuru.id,
                             estimated_cost_per_bag_kes=200))
        db.add(TransportRate(origin_region="Eldoret",
                             destination_market_id=nairobi.id,
                             estimated_cost_per_bag_kes=450))
        db.add(MarketLevy(market_id=nakuru.id, levy_name="Cess", levy_kes_per_bag=40))
        db.add(MarketLevy(market_id=nairobi.id, levy_name="Cess", levy_kes_per_bag=100))

        db.add(FarmInput(input_name="DAP Fertilizer", category="fertilizer",
                         unit="50kg bag", avg_price_kes=6200, supplier_region="Nairobi"))
        db.add(FarmInput(input_name="DAP Fertilizer", category="fertilizer",
                         unit="50kg bag", avg_price_kes=6000, supplier_region="Nakuru"))
        db.commit()
        db.close()

    # ---------------- commodity lookup + alias ----------------
    def test_get_prices_by_swahili_alias(self):
        res = get_commodity_prices("mahindi")          # Swahili for maize
        self.assertNotIn("error", res)
        self.assertEqual(res["commodity"], "Maize")
        self.assertEqual(len(res["prices"]), 2)

    # ---------------- net margin math ----------------
    def test_net_margin_math_exact(self):
        res = calculate_net_margin(
            commodity="Maize", quantity_bags=10,
            origin_region="Eldoret", target_market="Wakulima"
        )
        # Nakuru: 3400 price - 200 transport - 40 levy = 3160 net/bag
        nakuru_row = next(r for r in res["ranked_markets"]
                          if r["market"] == "Nakuru Wakulima")
        self.assertEqual(nakuru_row["net_per_bag_kes"], 3160.0)
        self.assertEqual(nakuru_row["net_profit_kes"], 31600.0)

        # Nairobi: 3200 - 450 - 100 = 2650
        nairobi_row = next(r for r in res["ranked_markets"]
                           if r["market"] == "Wakulima")
        self.assertEqual(nairobi_row["net_per_bag_kes"], 2650.0)

        # Best market should be Nakuru
        self.assertEqual(res["best_market"], "Nakuru Wakulima")
        # Improvement over Nairobi = (3160 - 2650) * 10 = 5100
        self.assertEqual(res["improvement_if_switch_kes"], 5100.0)

    def test_net_margin_custom_transport_override(self):
        res = calculate_net_margin(
            commodity="Maize", quantity_bags=1,
            origin_region="Eldoret", target_market="Nakuru Wakulima",
            custom_transport_cost_kes=0,     # free transport
        )
        nakuru = next(r for r in res["ranked_markets"]
                      if r["market"] == "Nakuru Wakulima")
        # 3400 - 0 - 40 = 3360
        self.assertEqual(nakuru["net_per_bag_kes"], 3360.0)

    # ---------------- error handling ----------------
    def test_unknown_commodity_returns_error(self):
        res = get_commodity_prices("Unicorn Meat")
        self.assertIn("error", res)
        self.assertIn("available", res)

    # ---------------- input price comparison ----------------
    def test_compare_input_prices_sorted(self):
        res = compare_input_prices("DAP")
        self.assertNotIn("error", res)
        regions = res["matches"]["DAP Fertilizer"]
        # sorted ascending: Nakuru 6000 then Nairobi 6200
        self.assertEqual(regions[0]["region"], "Nakuru")
        self.assertEqual(regions[0]["avg_price_kes"], 6000.0)

    # ---------------- trend analysis (short history) ----------------
    def test_trend_analyze_runs(self):
        res = analyze_price_trend("Maize", "Nakuru Wakulima", months=6)
        self.assertNotIn("error", res)
        self.assertIn("monthly_series", res)
        self.assertTrue(len(res["monthly_series"]) >= 1)


if __name__ == "__main__":
    unittest.main()