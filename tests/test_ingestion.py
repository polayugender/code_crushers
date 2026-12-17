"""Unit tests for CSV ingestion: valid rows, bad CSV rows, and duplicate detection."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from contentmemory.ingestion import parse_metrics_csv, parse_posts_csv


class TestCsvIngestion(unittest.TestCase):
    def test_empty_csv_returns_error(self) -> None:
        res = parse_posts_csv("   ")
        self.assertEqual(len(res.valid_rows), 0)
        self.assertEqual(len(res.errors), 1)

    def test_missing_required_headers(self) -> None:
        res = parse_posts_csv("post_id,channel\nfd-1,linkedin\n")
        self.assertEqual(len(res.valid_rows), 0)
        self.assertIn("Missing required CSV columns", res.errors[0].reason)

    def test_posts_csv_isolates_bad_rows_and_duplicates(self) -> None:
        csv_text = (
            "post_id,channel,format,topic,persona,published_at,title,summary,impressions,open_rate,clicks,engagement_rate,conversions\n"
            "p-1,email,how-to,ticket response time,Priya,2026-12-01,28-min reply,Short email summary,2200,41.2,175,7.95,7\n"
            "p-1,email,how-to,ticket response time,Priya,2026-12-01,28-min reply,Duplicate ID,2200,41.2,175,7.95,7\n"
            "p-2,linkedin,how-to,ticket response time,Priya,2026-12-01,Unique ID same content,Duplicate fingerprint,3000,,120,4.0,5\n"
            "p-bad-ch,instagram,how-to,customer retention,Arjun,2026-12-02,Bad channel,Summary,1000,,20,2.0,1\n"
            "p-bad-num,linkedin,how-to,customer retention,Arjun,not-a-date,Bad date & int,Summary,abc,,20,-2.0,1\n"
        )
        # Note: p-2 has a different title so it's valid; add a true fingerprint duplicate p-3:
        csv_text += (
            "p-3,email,how-to,ticket response time,Priya,2026-12-01,28-min reply,Duplicate fingerprint,2200,41.2,175,7.95,7\n"
        )
        res = parse_posts_csv(csv_text)
        self.assertEqual(len(res.valid_rows), 2)
        self.assertEqual(res.valid_rows[0]["metrics"]["open_rate"], 41.2)
        self.assertEqual(len(res.duplicates), 2)
        self.assertEqual(len(res.errors), 2)

    def test_existing_post_ids_prevent_duplicate_reupload(self) -> None:
        csv_text = (
            "post_id,channel,format,topic,persona,published_at,title,summary,impressions,clicks,engagement_rate,conversions\n"
            "fd-001,linkedin,how-to,customer retention,Arjun,2026-12-05,Already seeded,Summary,3200,140,4.5,6\n"
        )
        res = parse_posts_csv(csv_text, existing_post_ids={"fd-001"})
        self.assertEqual(len(res.valid_rows), 0)
        self.assertEqual(len(res.duplicates), 1)

    def test_metrics_csv_validation(self) -> None:
        csv_text = (
            "post_id,impressions,open_rate,clicks,engagement_rate,conversions,notes\n"
            "fd-081,5000,,260,5.2,9,Good\n"
            "fd-081,5000,,260,5.2,9,Duplicate\n"
            "fd-bad,,,,, ,No metrics\n"
        )
        res = parse_metrics_csv(csv_text)
        self.assertEqual(len(res.valid_rows), 1)
        self.assertEqual(len(res.duplicates), 1)
        self.assertEqual(len(res.errors), 1)


if __name__ == "__main__":
    unittest.main()
