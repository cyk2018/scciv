import json
import unittest
from pathlib import Path

from pipeline.build.cities_sc import MAX_GROWTH, _growth


ROOT = Path(__file__).resolve().parents[1]
CITIES = ROOT / "web" / "data" / "cities.json"
DETAIL = ROOT / "web" / "data" / "cities-detail.json"
RANK_KEYS = ("population", "gdp", "gdp_per_capita", "growth", "food", "production", "gold", "science", "culture")


class CityRankTests(unittest.TestCase):
    """Ranks in the city view are 1 = highest (growth: 1 = fastest) and a tie keeps the
    population order of the published list -- the rule the upstream pipeline uses."""

    @classmethod
    def setUpClass(cls):
        cls.cities = json.loads(CITIES.read_text(encoding="utf-8"))
        # The City View's own fields (ranks, peers, the population series, the industry GDP split)
        # live in their own file; the app merges them into the city records when a city is opened.
        detail = json.loads(DETAIL.read_text(encoding="utf-8"))
        for city in cls.cities:
            city.update(detail.get(city["id"], {}))
        cls.by_id = {c["id"]: c for c in cls.cities}

    @staticmethod
    def _value(city, key):
        if key == "gdp_per_capita":
            return city["gdp"] / city["population"] if city.get("gdp") and city.get("population") else None
        if key in ("population", "gdp", "growth"):
            return city.get(key)
        return city["yields"].get(key)

    def _expected_ranks(self, key):
        have = [city for city in self.cities if self._value(city, key) is not None]
        ordered = sorted(have, key=lambda city: -self._value(city, key))  # stable: ties keep the list order
        return {city["id"]: rank for rank, city in enumerate(ordered, 1)}

    def test_every_rank_matches_the_published_order(self):
        for key in RANK_KEYS:
            expected = self._expected_ranks(key)
            for city in self.cities:
                self.assertEqual(city["ranks"][key], expected[city["id"]], f"{city['name']}: {key}")

    def test_the_list_is_sorted_by_population(self):
        populations = [city["population"] for city in self.cities]
        self.assertEqual(populations, sorted(populations, reverse=True))

    def test_ties_are_broken_by_population(self):
        """Equal values keep the population order, so the bigger county is ranked first."""
        checked = 0
        for key in RANK_KEYS:
            groups: dict = {}
            for city in self.cities:
                value = self._value(city, key)
                if value is not None:
                    groups.setdefault(value, []).append(city)
            for value, group in groups.items():
                if len(group) < 2:
                    continue
                checked += 1
                ranks = [city["ranks"][key] for city in group]
                self.assertEqual(ranks, sorted(ranks), f"{key}={value}: ranks are not ascending")
                populations = [city["population"] for city in group]
                self.assertEqual(populations, sorted(populations, reverse=True), f"{key}={value}: tie is not in population order")
        self.assertGreater(checked, 0, "no ties in the data: the tie-break rule is untested")

    def test_population_and_gdp_ranks_are_populated(self):
        for city in self.cities:
            self.assertIsNotNone(city["ranks"]["population"], city["name"])
            if city.get("gdp") is not None:
                self.assertIsNotNone(city["ranks"]["gdp"], city["name"])

    def test_wuhou_leads_gdp_per_capita_and_shuangliu_leads_growth(self):
        self.assertEqual(self.by_id["510107"]["ranks"]["gdp_per_capita"], 1)
        self.assertEqual(self.by_id["510116"]["ranks"]["growth"], 1)

    def test_every_city_publishes_the_growth_rate_its_series_implies(self):
        for city in self.cities:
            series = city["pop_series"]
            years = sorted(int(year) for year in series)
            rate = series[str(years[-1])] / series[str(years[0])] - 1
            self.assertAlmostEqual(city["growth"], round(rate, 4), places=4, msg=city["name"])
            self.assertLessEqual(abs(city["growth"]), MAX_GROWTH, city["name"])
            self.assertEqual(city["growth_years"], [2020, 2024], city["name"])


class GrowthCapTests(unittest.TestCase):
    """A jump of more than a quarter between two published figures is an artefact, not growth."""

    def test_a_rate_above_the_cap_is_not_published(self):
        self.assertIsNone(_growth({"2020": 100, "2024": 130}))
        self.assertIsNone(_growth({"2020": 100, "2024": 70}))
        self.assertIsNone(_growth({"2020": 100, "2024": 126}))

    def test_a_normal_rate_is_published(self):
        self.assertAlmostEqual(_growth({"2020": 100, "2024": 106}), 0.06)
        self.assertAlmostEqual(_growth({"2020": 100, "2024": 125}), 0.25)

    def test_a_missing_end_publishes_nothing(self):
        self.assertIsNone(_growth({"2020": 100}))
        self.assertIsNone(_growth(None))
        self.assertIsNone(_growth({"2020": 0, "2024": 100}))


if __name__ == "__main__":
    unittest.main()
