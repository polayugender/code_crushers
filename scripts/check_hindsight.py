"""Phase 0 verification script: connect to Hindsight Cloud and run create_bank -> retain -> recall -> reflect."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from hindsight_client import Hindsight


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    env_path = repo_root / ".env"
    load_dotenv(dotenv_path=env_path)

    api_url = os.getenv("HINDSIGHT_API_URL", "").strip()
    api_key = os.getenv("HINDSIGHT_API_KEY", "").strip()

    if not api_url:
        print("ERROR: HINDSIGHT_API_URL is missing in .env", file=sys.stderr)
        return 1
    if not api_key:
        print("ERROR: HINDSIGHT_API_KEY is missing in .env", file=sys.stderr)
        return 1

    test_bank_id = "contentmemory-phase0-test"
    print(f"Connecting to Hindsight at: {api_url}")
    print(f"Using test bank_id: {test_bank_id}")

    client = Hindsight(base_url=api_url, api_key=api_key)
    try:
        # 1. Create test bank
        bank = client.create_bank(
            bank_id=test_bank_id,
            name="ContentMemory Phase 0 Test Bank",
            mission="Verify Hindsight Cloud connectivity for ContentMemory.",
            disposition_skepticism=4,
            disposition_literalism=4,
            disposition_empathy=3,
        )
        print(f"\n[1/4 create_bank] OK -> bank_id={bank.bank_id}, name={bank.name}")

        # 2. Retain one fact
        fact_text = (
            "ContentMemory test fact: On LinkedIn, tactical how-to walkthroughs for B2B SaaS "
            "marketing managers achieved 3.2x higher engagement than product release announcements."
        )
        retain_resp = client.retain(
            bank_id=test_bank_id,
            content=fact_text,
            context="phase-0-connectivity-check",
            document_id="phase0-test-fact-1",
            tags=["channel:linkedin", "format:how-to", "phase0"],
            retain_async=False,
        )
        print(
            f"\n[2/4 retain] OK -> success={retain_resp.success}, "
            f"items_count={retain_resp.items_count}, async={retain_resp.var_async}"
        )

        # 3. Recall the fact
        recall_resp = client.recall(
            bank_id=test_bank_id,
            query="Which LinkedIn content format gets higher engagement?",
        )
        print(f"\n[3/4 recall] OK -> {len(recall_resp.results)} result(s):")
        for idx, item in enumerate(recall_resp.results, start=1):
            print(f"  {idx}. [{item.type}] {item.text}")

        # 4. Run one reflect
        reflect_resp = client.reflect(
            bank_id=test_bank_id,
            query="Based on what you know so far, what format should we prioritize on LinkedIn and why?",
        )
        print("\n[4/4 reflect] OK ->")
        print(reflect_resp.text)

        return 0
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
