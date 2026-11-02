import unittest

from y9c_review.catalog import build_catalog
from y9c_review.labels import gold_for, load_labels
from y9c_review.lineage import trace_for
from y9c_review.textutil import strip_identifiers


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = build_catalog()
        cls.lines = {line["id"]: line for line in cls.catalog["lines"]}

    def test_mdrm_join_for_the_lines_the_notice_names(self):
        for line_id, code in {
            "HC-C:9.a": "BHCKJ454",
            "HC-C:9.b.(1)": "BHCK1545",
            "HC-C:M.10.a": "BHCKPV05",
            "HC:12": "BHCK2170",
            "HC-R:D958": "BHCKD958",
        }.items():
            codes = [series["code"] for series in self.lines[line_id]["series"]]
            self.assertIn(code, codes)
            series = next(item for item in self.lines[line_id]["series"] if item["code"] == code)
            self.assertTrue(series["in_mdrm_extract"])

    def test_every_label_is_a_review_line(self):
        labels = load_labels()
        review_ids = {line["id"] for line in self.catalog["lines"] if line["review"]}
        for change_id, block in labels.items():
            if change_id == "label_note":
                continue
            for bucket in ("in", "boundary"):
                for line_id in block[bucket]:
                    self.assertIn(line_id, review_ids, f"{change_id} {line_id}")

    def test_item_9a_trace_keeps_the_exclusion_and_the_gap(self):
        from y9c_review.changes import load_changes

        change = load_changes()["ndfi-2026"]
        trace = trace_for(self.lines["HC-C:9.a"], self.lines, change)
        kinds = [step["kind"] for step in trace["steps"]]
        self.assertIn("gap", kinds)
        notes = " ".join(step["d"] for step in trace["steps"])
        self.assertIn("item 1", notes)
        self.assertTrue(any("BHCKJ454" in task or "9.a" in task for task in trace["tasks"]))

    def test_strip_identifiers_removes_series_codes(self):
        stripped = strip_identifiers("Report BHCKJ454 on item 9.a and BHDM1545.")
        self.assertNotIn("BHCKJ454", stripped)
        self.assertNotIn("9.a", stripped)


if __name__ == "__main__":
    unittest.main()
