import unittest
from database.queries import STARR_DROP_TABLE, WEAPON_DROP_EFFECTS, DEFENSE_DROP_EFFECTS


class StarrDropProbabilityTests(unittest.TestCase):
    def test_reward_probabilities_sum_to_one_hundred(self):
        self.assertAlmostEqual(sum(weight for _, weight, _ in STARR_DROP_TABLE), 100.0)

    def test_reward_category_totals_match_specification(self):
        totals = {}
        for kind, weight, _ in STARR_DROP_TABLE:
            totals[kind] = totals.get(kind, 0) + weight
        self.assertEqual(totals["coins"], 33)
        self.assertEqual(totals["gems"], 17)
        self.assertEqual(totals["equipment"], 35)
        self.assertEqual(totals["fighter"], 9)
        self.assertEqual(totals["skin"], 6)

    def test_effect_pools_match_specification(self):
        self.assertEqual(len(WEAPON_DROP_EFFECTS), 7)
        self.assertEqual(len(DEFENSE_DROP_EFFECTS), 5)


if __name__ == "__main__":
    unittest.main()
