"""Check arithmetic, missing data, grounding and section placement offline."""
import json
from pathlib import Path
import unittest
import tempfile
from unittest.mock import patch
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
NS = {}
for cell in json.loads((ROOT / '04a_medishield_utilisation.ipynb').read_text(encoding='utf-8'))['cells']:
    if cell['cell_type'] == 'code':
        exec(''.join(cell['source']), NS)


class UtilisationTests(unittest.TestCase):
    def fixture(self):
        frame = pd.DataFrame([{'series': name, 'year': year, 'count': count}
                              for name in NS['UTILISATION_SERIES']
                              for year, count in [(2023, 100), (2024, 110), (2025, 121)]])
        med = {'changes': {period: {metric + '_pct': 10 for metric in
                            ['claim_count', 'claim_frequency', 'claim_severity', 'claim_inflation']}
                           for period in ['2024_vs_2023', '2025_vs_2024']}}
        return frame, med

    def test_changes_and_cagr(self):
        result = NS['analyse_utilisation'](*self.fixture())['analysis']
        self.assertAlmostEqual(result[0]['change_pct'], 10)
        self.assertAlmostEqual(result[2]['change_pct'], 21)
        self.assertAlmostEqual(result[2]['cagr_pct'], 10)

    def test_missing_year_rejected(self):
        frame, med = self.fixture()
        with self.assertRaises(ValueError):
            NS['analyse_utilisation'](frame.iloc[1:], med)

    def test_zero_denominator(self):
        frame, med = self.fixture()
        frame.loc[frame.year == 2023, 'count'] = 0
        result = NS['analyse_utilisation'](frame, med)['analysis']
        self.assertIsNone(result[0]['change_pct'])
        self.assertIsNone(result[2]['cagr_pct'])

    def test_numeric_grounding(self):
        evidence = NS['analyse_utilisation'](*self.fixture())['evidence']
        ids = [f'{prefix}_{a}_{b}' for prefix in ['U1', 'U2', 'M_claim_count']
               for a, b in [(2023, 2024), (2024, 2025)]]
        response = {'paragraphs': ['Activity increased.', 'Context only.'], 'evidence_ids': ids}
        self.assertIn('Activity increased.', NS['render_utilisation_response'](response, evidence))
        response['paragraphs'][1] = 'Claims rose 99%.'
        with self.assertRaises(ValueError):
            NS['render_utilisation_response'](response, evidence)

    def test_insertion_idempotent(self):
        original = '## Healthcare environment\nKeep.\n\n## MediShield Life claim experience\nClaims.\n\n## Overall\nKeep.'
        once = NS['insert_utilisation'](original, 'First')
        twice = NS['insert_utilisation'](once, 'Second')
        self.assertEqual(twice.count('### Day surgery'), 1)
        self.assertNotIn('<!--', twice)
        self.assertNotIn('First', twice)
        self.assertLess(twice.index('Second'), twice.index('## Overall'))
        self.assertIn('Claims.', twice)

    def test_generated_prose_uses_directions_and_gets_one_review(self):
        frame, med = self.fixture()
        day_surgery = frame.series == NS["UTILISATION_SERIES"][0]
        frame.loc[day_surgery, "count"] = [0, 110, 100]
        med["changes"]["2025_vs_2024"]["claim_count_pct"] = 20
        calls = []

        def llm(prompt, payload, audit, config):
            calls.append((prompt, payload))
            return {"approved": True, "issues": []}

        with tempfile.TemporaryDirectory() as output, patch.dict(NS, {
            "extract_utilisation": lambda *args, **kwargs: (frame, {"mode": "test", "definitions": ["Source note"]})
        }):
            result = NS["run_utilisation_stage"]("## MediShield Life claim experience", med,
                root=ROOT, output=output, llm=llm, config={"model": "test"})
        self.assertEqual(result["status"], "REVIEWED")
        self.assertEqual(NS["utilisation_qa"](result), [])
        self.assertEqual(len(calls), 1)
        prompt, payload = calls[0]
        self.assertEqual(prompt, NS["UTILISATION_REVIEW_PROMPT"])
        self.assertIn("Current source definitions:", payload["limitations"][-1])
        self.assertEqual(payload["draft"], result["response"])
        self.assertIn("earlier period, day surgeries increased", result["addition"])
        self.assertIn("later period, day surgeries decreased", result["addition"])
        self.assertIn("percentage change for day surgeries was unavailable", result["addition"])
        self.assertIn("Claims grew faster than specialist outpatient attendances", result["addition"])


if __name__ == '__main__':
    unittest.main()
