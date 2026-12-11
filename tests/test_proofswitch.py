from html import unescape
import re
import unittest

from proofswitch.engine import Lab
from proofswitch.evaluation import evaluate
from proofswitch.web import render


class ProofSwitchTests(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()

    def test_retrieval_ranks_text_and_scopes_to_the_case(self):
        hits = self.lab.retrieve("lantern", top_k=1)
        self.assertEqual(hits[0].source.id, "L4")
        self.assertIsNone(hits[0].source.criterion)
        self.assertEqual(self.lab.retrieve("lantern", "hydrangeas"), ())
        self.assertTrue(all(hit.source.case in {"lantern", "*"} for hit in self.lab.retrieve("lantern")))

    def test_replays_hold_rank_fixed_and_do_not_mutate_the_corpus(self):
        original = self.lab.audit("juniper")
        replaced = self.lab.audit("juniper", flipped=("J5",))
        self.assertEqual(original.hits, replaced.hits)
        self.assertEqual(original.baseline, replaced.baseline)
        self.assertEqual(replaced.current.verdict, "ineligible")
        self.assertEqual(replaced.proofs, (("J5",),))
        self.assertEqual(self.lab.audit("juniper"), original)

    def test_smallest_break_can_require_two_removals(self):
        original = self.lab.audit("maple")
        self.assertEqual(original.breaks, (("M1", "M2"),))
        self.assertEqual(self.lab.audit("maple", removed=("M1",)).current.verdict, "ineligible")
        self.assertEqual(self.lab.audit("maple", removed=("M1", "M2")).current.verdict, "unresolved")

    def test_restoration_measures_interaction_between_active_edits(self):
        replay = self.lab.audit("maple", removed=("M2", "M1"))
        self.assertEqual(replay.current.verdict, "unresolved")
        self.assertEqual([(row.source, row.intervention, row.verdict) for row in replay.restorations],
                         [("M1", "removed", "ineligible"), ("M2", "removed", "ineligible")])
        self.assertEqual(self.lab.audit("maple").restorations, ())

    def test_restoration_preserves_other_edits_and_can_leave_verdict_unchanged(self):
        report = self.lab.audit("juniper", removed=("J3",), flipped=("J5",))
        self.assertEqual(report.current.verdict, "ineligible")
        self.assertEqual([(row.source, row.intervention, row.verdict) for row in report.restorations],
                         [("J3", "removed", "ineligible"), ("J5", "replaced", "eligible")])

    def test_disputed_source_cannot_manufacture_a_proof_by_omission(self):
        report = self.lab.audit("driftwood")
        self.assertEqual(report.current.verdict, "ineligible")
        self.assertEqual(report.current.criteria[1].status, "disputed")
        self.assertEqual(report.proofs, (("D1",),))

    def test_unknown_and_conflicting_interventions_fail_explicitly(self):
        with self.assertRaisesRegex(ValueError, "outside the retrieved context"):
            self.lab.audit("harbor", removed=("J5",))
        with self.assertRaisesRegex(ValueError, "cannot be removed and flipped"):
            self.lab.audit("harbor", removed=("H1",), flipped=("H1",))
        with self.assertRaisesRegex(ValueError, "no counterfactual"):
            self.lab.audit("harbor", flipped=("H3",))

    def test_http_view_escapes_query_and_keeps_interventions_in_their_links(self):
        query = 'host approval public borrowing hours named steward "<tag>"'
        html = render(self.lab, "juniper", query, 8, ("J3",), ("J5",))
        self.assertIn("&lt;tag&gt;", html)
        self.assertNotIn("<tag>", html)
        flip_links = [unescape(link) for link in re.findall(r'href="([^"]+#replay)"', html)]
        self.assertTrue(any("remove=J3" in link and "flip=J5" in link and "flip=J4" in link for link in flip_links))
        self.assertIn("the role is vacant", html)
        self.assertIn("Restore one edit", html)
        self.assertTrue(any("remove=J3" in link and "flip=" not in link for link in flip_links))

    def test_annotated_regression_suite(self):
        counts = evaluate(self.lab)["metrics"]
        self.assertEqual(counts["audit"]["verdict"], {"correct": 19, "total": 19})
        self.assertEqual(counts["audit"]["proof_family"], {"correct": 19, "total": 19})
        self.assertEqual(counts["audit"]["smallest_break_family"], {"correct": 19, "total": 19})
        self.assertEqual(counts["audit"]["verdict_change"], {"correct": 11, "total": 11})
        self.assertLess(counts["baseline"]["proof_family"]["correct"], 19)


if __name__ == "__main__":
    unittest.main()
