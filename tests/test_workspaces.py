"""Unit tests for per-user isolated workspaces (no shared or pre-filled FlowDesk leakage)."""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from contentmemory import workspaces
from contentmemory.agent import _format_medians_context
from contentmemory.predictions import compute_channel_medians, load_ledger


class TestWorkspaceIsolation(unittest.TestCase):
    def setUp(self) -> None:
        self._orig_root = workspaces.WORKSPACES_ROOT
        self._tmp_dir = Path(tempfile.mkdtemp(prefix="cm_ws_test_"))
        workspaces.WORKSPACES_ROOT = self._tmp_dir

    def tearDown(self) -> None:
        workspaces.WORKSPACES_ROOT = self._orig_root
        shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def test_new_user_workspace_starts_completely_empty(self) -> None:
        paths = workspaces.ensure_workspace_initialized("Alice SaaS!")
        self.assertEqual(paths.slug, "alice-saas")
        self.assertEqual(paths.bank_id, "cm-alice-saas")
        profile = workspaces.load_workspace_profile(paths)
        self.assertEqual(profile.company_name, "")
        self.assertFalse(profile.is_demo)
        self.assertEqual(workspaces.load_workspace_posts(paths), [])
        self.assertEqual(load_ledger(paths.ledger_path), [])
        self.assertIn("No published posts logged", _format_medians_context(paths.posts_path))

    def test_two_users_remain_strictly_isolated(self) -> None:
        alice = workspaces.ensure_workspace_initialized("alice-co")
        bob = workspaces.ensure_workspace_initialized("bob-co")
        self.assertNotEqual(alice.bank_id, bob.bank_id)
        self.assertNotEqual(alice.posts_path, bob.posts_path)

        workspaces.append_workspace_posts(
            alice,
            [
                {
                    "post_id": "a-1",
                    "channel": "linkedin",
                    "metrics": {"engagement_rate": 6.4, "conversions": 4},
                }
            ],
        )

        alice_posts = workspaces.load_workspace_posts(alice)
        bob_posts = workspaces.load_workspace_posts(bob)
        self.assertEqual(len(alice_posts), 1)
        self.assertEqual(len(bob_posts), 0)

        self.assertEqual(compute_channel_medians(alice_posts)["linkedin"]["engagement_rate"], 6.4)
        self.assertEqual(compute_channel_medians(bob_posts), {})
        self.assertIn("engagement_rate=6.4", _format_medians_context(alice.posts_path))
        self.assertIn("No published posts logged", _format_medians_context(bob.posts_path))


if __name__ == "__main__":
    unittest.main()
