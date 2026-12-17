"""Unit tests for self-scoring predictions, medians, hit/miss evaluation, and scorecard."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from contentmemory.predictions import (
    compute_channel_medians,
    compute_scorecard,
    create_prediction_record,
    evaluate_prediction,
)


class TestPredictions(unittest.TestCase):
    def setUp(self) -> None:
        self.posts = [
            {"channel": "linkedin", "metrics": {"engagement_rate": 2.0, "conversions": 2}},
            {"channel": "linkedin", "metrics": {"engagement_rate": 4.0, "conversions": 6}},
            {"channel": "linkedin", "metrics": {"engagement_rate": 5.0, "conversions": 8}},
            {"channel": "email", "metrics": {"open_rate": 22.0, "conversions": 3}},
            {"channel": "email", "metrics": {"open_rate": 38.0, "conversions": 6}},
            {"channel": "email", "metrics": {"open_rate": 42.0, "conversions": 9}},
            {"channel": "blog", "metrics": {"conversions": 10}},
        ]
        self.medians = compute_channel_medians(self.posts)

    def test_compute_channel_medians(self) -> None:
        self.assertEqual(self.medians["linkedin"]["engagement_rate"], 4.0)
        self.assertEqual(self.medians["email"]["open_rate"], 38.0)
        self.assertEqual(self.medians["blog"]["conversions"], 10.0)

    def test_evaluate_hit_and_miss_honestly(self) -> None:
        p1 = create_prediction_record(
            prediction_id="p-hit",
            channel="linkedin",
            format_name="how-to",
            topic="customer retention",
            persona="Arjun",
            title_or_angle="SLA math",
            medians=self.medians,
            target_value=4.5,
        )
        evaluate_prediction(p1, actual_value=5.2, linked_post_id="fd-901")
        self.assertEqual(p1.status, "hit")
        self.assertIn("HIT:", p1.lesson or "")

        p2 = create_prediction_record(
            prediction_id="p-miss",
            channel="email",
            format_name="teardown",
            topic="support automation",
            persona="Priya",
            title_or_angle="Short subject",
            medians=self.medians,
            target_value=41.0,
        )
        evaluate_prediction(p2, actual_value=29.0, linked_post_id="fd-902")
        self.assertEqual(p2.status, "miss")
        self.assertIn("MISS:", p2.lesson or "")

        scorecard = compute_scorecard([p1, p2])
        self.assertEqual(scorecard["evaluated"], 2)
        self.assertEqual(scorecard["hits"], 1)
        self.assertEqual(scorecard["misses"], 1)
        self.assertEqual(scorecard["hit_rate_pct"], 50.0)
        self.assertEqual(len(scorecard["timeline"]), 2)


if __name__ == "__main__":
    unittest.main()
