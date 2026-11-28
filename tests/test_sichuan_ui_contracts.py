import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def source(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class SichuanUiContractTests(unittest.TestCase):
    def test_explorer_defaults_only_use_sichuan_fields(self):
        text = source("web/js/ext/advisors/views/explorer.js")
        self.assertIn('states: ["population", "growth", "gdp_pc", "median_income", "urban_rate"]', text)
        self.assertIn('counties: ["state", "population", "density", "urban_rate", "gdp_per_capita"]', text)
        self.assertIn('states: { x: "gdp_pc", y: "growth", s: "population", c: "urban_rate" }', text)
        self.assertIn('counties: { x: "gdp_per_capita", y: "urban_rate", s: "population", c: "density" }', text)
        self.assertNotIn('"acs_5yr"', text)
        self.assertNotIn('"acs_1yr"', text)

    def test_advisor_lenses_reference_published_sichuan_sources(self):
        text = source("web/js/ext/advisors/core/lenses.js")
        self.assertIn('source: "census_2020"', text)
        self.assertIn('source: "sc_yearbook"', text)
        self.assertNotIn("pep_population", text)
        self.assertNotIn("acs_1yr", text)
        self.assertNotIn("各都市区", text)

    def test_built_in_lenses_only_use_catalog_source_ids(self):
        text = source("pipeline/build/lenses_sc.py")
        self.assertIn('"source": "gibs_landcover"', text)
        self.assertIn('"source": "terrain_tiles"', text)
        self.assertNotIn('"source": "modis_landcover"', text)
        self.assertNotIn('"source": "srtm"', text)

    def test_default_lens_shortcuts_are_available(self):
        text = source("web/js/ui/lenses.js")
        self.assertIn('const DEFAULT_RECENT = ["density", "income", "urban_rate"]', text)

    def test_user_facing_copy_does_not_claim_us_data(self):
        files = [
            "web/js/ext/advisors/index.js",
            "web/js/ext/layers/index.js",
            "web/js/ext/layers/tips.js",
            "web/js/ui/pedia.js",
        ]
        text = "\n".join(source(path) for path in files)
        for fragment in ("人口普查局 ACS", "USACE", "FAA 枢纽机场", "FAF5", "原版美国地图", "全国最大的"):
            self.assertNotIn(fragment, text)

    def test_city_panel_does_not_render_the_all_null_unemployment_row(self):
        text = source("web/js/ui/infoPanel.js")
        self.assertNotIn('statRow("unemployment"', text)

    def test_prosperity_scatter_reads_the_county_gdp_per_capita_field(self):
        text = source("web/js/ext/advisors/views/prosperity.js")
        self.assertIn("const pc = (r) => (fin(r.v.gdp_per_capita) ? r.v.gdp_per_capita : null)", text)
        self.assertNotIn("const pc = (r) => (fin(r.v.gdp_pc)", text)

    def test_economy_industry_labels_use_the_chinese_industry_dictionary(self):
        text = source("web/js/ext/advisors/views/economy.js")
        self.assertIn("nation.industries?.[k]", text)

    def test_the_grain_column_reaches_the_advisor_tables(self):
        """counties.json carries the grain output under an opaque key; the tables need a readable one."""
        text = source("web/js/ext/advisors/core/data.js")
        self.assertIn('OPAQUE_COLUMN_ALIAS = { "粮食产量": "grain" }', text)
        self.assertNotIn('String(f.key).includes("SECRET")', text)
        self.assertIn("v[alias] = v[key]", text)

    def test_the_deployed_site_carries_the_source_zip(self):
        """The help panel links scciv-source.zip, so the Pages workflow must publish the bundle."""
        help_text = source("web/js/app/help.js")
        self.assertIn('href="scciv-source.zip"', help_text)
        workflow = source(".github/workflows/pages.yml")
        self.assertIn("python -m pipeline package", workflow)
        self.assertIn("path: dist/scciv", workflow)
        self.assertNotIn("path: web", workflow)

    def test_county_to_prefecture_links_accept_full_names_and_abbreviations(self):
        world = source("web/js/world.js")
        self.assertIn("s.abbr === key || s.name === key", world)
        for path in ("web/js/ui/statePanel.js", "web/js/ui/cityPanel.js", "web/js/ext/cityView/model.js"):
            self.assertIn("stateIndexByKey" if path != "web/js/ext/cityView/model.js" else "s.name === key", source(path))

    def test_only_the_seat_of_government_is_marked_as_capital(self):
        text = source("pipeline/build/cities_sc.py")
        self.assertIn('CAPITAL_CODE = "510105"', text)
        self.assertIn('"capital": code == CAPITAL_CODE', text)
        self.assertNotIn('"capital": pref_code == "510100"', text)

    def test_resource_sites_only_name_a_county_when_the_source_is_county_precise(self):
        text = source("pipeline/build/resources_sc.py")
        self.assertIn("def _county_at(w, cell: int):", text)
        self.assertIn('"cbsa": _county_at(w, cell) if precision == "county" else None', text)
        self.assertIn("prefecture-only", text)

    def test_resource_checker_rejects_a_county_on_a_prefecture_only_site(self):
        text = source("pipeline/check_sc.py")
        self.assertIn("every mapped site sits on a Sichuan hex", text)
        self.assertIn("county-precise sites name their county; prefecture-only sites do not", text)

    def test_city_badge_names_the_strongest_speciality_industry(self):
        text = source("pipeline/build/districts_sc.py")
        self.assertIn('label = d["badge"]["labels"].get(pick["sub"], label)', text)
        self.assertNotIn('pick["sub_lq"] >= SPECIALTY_LQ:\n                label =', text)
        self.assertIn('f"{sub_name}：占本市就业的', text)

    def test_city_view_merges_unnamed_osm_campuses_into_one_row(self):
        model = source("web/js/ext/cityView/model.js")
        self.assertIn("const rawSites = [];", model)
        self.assertIn("siteIndices: rawSites.map((s) => s.index)", model)
        self.assertIn("items: [s.item], indexes: [s.index], count: 1", model)
        screen = source("web/js/ext/cityView/screen.js")
        self.assertIn("${s.count} 个点位", screen)
        self.assertIn("同名点位已合并", screen)


if __name__ == "__main__":
    unittest.main()
