"""Phase 1 validation: check agent/content-strategist/ structure, schema, and Hindsight dry-run import."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from hindsight_client import Hindsight
from hindsight_client_api.api.bank_templates_api import BankTemplatesApi
from hindsight_client_api.models.bank_template_manifest import BankTemplateManifest


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    agent_dir = repo_root / "agent" / "content-strategist"
    template_path = agent_dir / "bank-template.json"

    if not template_path.exists():
        print(f"ERROR: Missing {template_path}", file=sys.stderr)
        return 1

    md_files = sorted(agent_dir.glob("*.md"))
    if not md_files:
        print(f"ERROR: No seed markdown files found in {agent_dir}", file=sys.stderr)
        return 1

    raw = json.loads(template_path.read_text(encoding="utf-8"))
    manifest = BankTemplateManifest.from_dict(raw)
    assert manifest is not None

    print(f"[1/3 local files] Found bank-template.json + {len(md_files)} markdown file(s):")
    for md in md_files:
        size = md.stat().st_size
        if size == 0:
            print(f"ERROR: Empty markdown file: {md}", file=sys.stderr)
            return 1
        print(f"  - {md.relative_to(repo_root)} ({size} bytes)")

    print(
        f"\n[2/3 schema validation] Valid BankTemplateManifest v{manifest.version}: "
        f"{len(manifest.mental_models or [])} mental models, "
        f"{len(manifest.directives or [])} directives"
    )
    for mm in manifest.mental_models or []:
        print(f"  - mental_model: {mm.id} ({mm.name})")
    for d in manifest.directives or []:
        print(f"  - directive: {d.name} (priority={d.priority})")

    load_dotenv(dotenv_path=repo_root / ".env")
    api_url = os.getenv("HINDSIGHT_API_URL", "").strip()
    api_key = os.getenv("HINDSIGHT_API_KEY", "").strip()
    if not api_url or not api_key:
        print("ERROR: HINDSIGHT_API_URL / HINDSIGHT_API_KEY missing in .env", file=sys.stderr)
        return 1

    async def _dry_run_import() -> None:
        client = Hindsight(base_url=api_url, api_key=api_key)
        try:
            api = BankTemplatesApi(client._api_client)
            resp = await api.import_bank_template(
                bank_id="contentmemory-phase0-test",
                bank_template_manifest=manifest,
                dry_run=True,
            )
            print(
                f"\n[3/3 Hindsight dry-run import] OK -> bank_id={resp.bank_id}, "
                f"dry_run={resp.dry_run}, config_applied={resp.config_applied}, "
                f"mental_models_created={resp.mental_models_created}, "
                f"mental_models_updated={resp.mental_models_updated}, "
                f"directives_created={resp.directives_created}, "
                f"directives_updated={resp.directives_updated}"
            )
        finally:
            await client.aclose()

    asyncio.run(_dry_run_import())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
