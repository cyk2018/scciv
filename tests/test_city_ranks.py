import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CITIES = ROOT / "web" / "data" / "cities.json"


class CityRankTests(unittest.TestCase):
    """Ranks shown in the city view are 1 = highest (growth: 1 = fastest)."""

    @classmethod
    def setUpClass(cls):
        cls.cities = json.loads(CITIES.read_text(encoding="utf-8"))
        cls.by_id = {c["id"]: c for c in cls.cities}

    def test_gdp_per_capita_rank_matches_the_sorted_order(self):
        ranked = sorted(
            (c for c in self.cities if c.get("population") and c.get("gdp")),
            key=lambda c: (-(c["gdp"] / c["population"]), c["id"]),
        )
        for i, city in enumerate(ranked, start=1):
            self.assertEqual(city["ranks"]["gdp_per_capita"], i, city["name"])

    def test_growth_rank_matches_the_sorted_order(self):
        ranked = sorted(
            (c for c in self.cities if c.get("growth") is not None),
            key=lambda c: (-c["growth"], c["id"]),
        )
        self.assertTrue(ranked)
        for i, city in enumerate(ranked, start=1):
            self.assertEqual(city["ranks"]["growth"], i, city["name"])

    def test_population_and_gdp_ranks_are_populated(self):
        for city in self.cities:
            self.assertIsNotNone(city["ranks"]["population"], city["name"])
            if city.get("gdp") is not None:
                self.assertIsNotNone(city["ranks"]["gdp"], city["name"])

    def test_wuhou_leads_gdp_per_capita_and_shuangliu_leads_growth(self):
        self.assertEqual(self.by_id["510107"]["ranks"]["gdp_per_capita"], 1)
        self.assertEqual(self.by_id["510116"]["ranks"]["growth"], 1)


if __name__ == "__main__":
    unittest.main()
