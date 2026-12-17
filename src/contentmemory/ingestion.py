"""CSV and batch ingestion helpers with bad-row validation and duplicate detection."""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

VALID_CHANNELS = {"blog", "linkedin", "email"}
REQUIRED_POST_COLUMNS = {
    "post_id",
    "channel",
    "format",
    "topic",
    "persona",
    "published_at",
    "title",
    "summary",
}
REQUIRED_METRICS_COLUMNS = {"post_id"}


@dataclass(frozen=True)
class CsvRowError:
    """Validation error for a single CSV row."""

    row_number: int
    reason: str
    raw_row: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CsvParseResult:
    """Structured result of parsing a posts or metrics CSV upload."""

    valid_rows: list[dict[str, Any]]
    duplicates: list[dict[str, Any]]
    errors: list[CsvRowError]


def _parse_optional_int(value: str | None, field_name: str) -> int | None:
    if value is None or not str(value).strip():
        return None
    cleaned = str(value).strip().replace(",", "")
    try:
        parsed = int(cleaned)
    except ValueError as exc:
        raise ValueError(f"invalid integer for '{field_name}': {value!r}") from exc
    if parsed < 0:
        raise ValueError(f"'{field_name}' cannot be negative: {parsed}")
    return parsed


def _parse_optional_float(value: str | None, field_name: str) -> float | None:
    if value is None or not str(value).strip():
        return None
    cleaned = str(value).strip().rstrip("%")
    try:
        parsed = float(cleaned)
    except ValueError as exc:
        raise ValueError(f"invalid number for '{field_name}': {value!r}") from exc
    if parsed < 0:
        raise ValueError(f"'{field_name}' cannot be negative: {parsed}")
    return parsed


def _validate_iso_date(value: str) -> str:
    raw = value.strip()
    if not raw:
        raise ValueError("missing 'published_at' date")
    candidate = raw.replace("Z", "+00:00")
    try:
        datetime.fromisoformat(candidate)
    except ValueError:
        try:
            datetime.strptime(raw, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError(f"invalid ISO date for 'published_at': {value!r}") from exc
    return raw


def _content_fingerprint(channel: str, title: str, published_at: str) -> str:
    normalized = f"{channel.lower().strip()}|{title.lower().strip()}|{published_at[:10]}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def parse_posts_csv(
    csv_text: str,
    *,
    existing_post_ids: set[str] | None = None,
    existing_fingerprints: set[str] | None = None,
    default_synthetic: bool = False,
) -> CsvParseResult:
    """Parse a CSV of published posts, isolating bad rows and skipping duplicates."""
    if not csv_text or not csv_text.strip():
        return CsvParseResult(
            valid_rows=[],
            duplicates=[],
            errors=[CsvRowError(row_number=0, reason="CSV input is empty.")],
        )

    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    if not reader.fieldnames:
        return CsvParseResult(
            valid_rows=[],
            duplicates=[],
            errors=[CsvRowError(row_number=0, reason="CSV header row is missing.")],
        )

    normalized_headers = {h.strip() for h in reader.fieldnames if h}
    missing_cols = sorted(REQUIRED_POST_COLUMNS - normalized_headers)
    if missing_cols:
        return CsvParseResult(
            valid_rows=[],
            duplicates=[],
            errors=[
                CsvRowError(
                    row_number=1,
                    reason=f"Missing required CSV columns: {', '.join(missing_cols)}",
                )
            ],
        )

    seen_ids = {pid.strip() for pid in (existing_post_ids or set()) if pid and pid.strip()}
    seen_fps = set(existing_fingerprints or set())

    valid_rows: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    errors: list[CsvRowError] = []

    for idx, raw_row in enumerate(reader, start=2):
        row = {(k.strip() if k else ""): (v.strip() if isinstance(v, str) else "") for k, v in raw_row.items()}
        if not any(row.values()):
            continue

        try:
            missing_vals = [c for c in sorted(REQUIRED_POST_COLUMNS) if not row.get(c)]
            if missing_vals:
                raise ValueError(f"missing required value(s): {', '.join(missing_vals)}")

            channel = row["channel"].lower()
            if channel not in VALID_CHANNELS:
                raise ValueError(
                    f"unsupported channel {row['channel']!r}; expected one of {sorted(VALID_CHANNELS)}"
                )

            pub_date = _validate_iso_date(row["published_at"])
            impressions = _parse_optional_int(row.get("impressions"), "impressions")
            open_rate = _parse_optional_float(row.get("open_rate"), "open_rate")
            clicks = _parse_optional_int(row.get("clicks"), "clicks")
            engagement_rate = _parse_optional_float(row.get("engagement_rate"), "engagement_rate")
            conversions = _parse_optional_int(row.get("conversions"), "conversions")

            post_id = row["post_id"]
            fp = _content_fingerprint(channel, row["title"], pub_date)
            if post_id in seen_ids or fp in seen_fps:
                duplicates.append(
                    {
                        "row_number": idx,
                        "post_id": post_id,
                        "title": row["title"],
                        "reason": "duplicate post_id or identical (channel, title, date)",
                    }
                )
                continue

            seen_ids.add(post_id)
            seen_fps.add(fp)

            synthetic_raw = row.get("synthetic", "").lower()
            is_synthetic = (
                synthetic_raw in {"true", "1", "yes"}
                if synthetic_raw
                else default_synthetic
            )

            valid_rows.append(
                {
                    "post_id": post_id,
                    "channel": channel,
                    "format": row["format"].lower(),
                    "topic": row["topic"],
                    "persona": row["persona"],
                    "author": row.get("author") or "Marketing Team",
                    "published_at": pub_date,
                    "title": row["title"],
                    "subject_line": row.get("subject_line") or "",
                    "hook": row.get("hook") or "",
                    "summary": row["summary"],
                    "metrics": {
                        "impressions": impressions,
                        "open_rate": open_rate,
                        "clicks": clicks,
                        "engagement_rate": engagement_rate,
                        "conversions": conversions,
                    },
                    "performance_tier": row.get("performance_tier") or "median",
                    "notes": row.get("notes") or "",
                    "synthetic": is_synthetic,
                    "fingerprint": fp,
                }
            )
        except ValueError as exc:
            errors.append(CsvRowError(row_number=idx, reason=str(exc), raw_row=row))

    return CsvParseResult(valid_rows=valid_rows, duplicates=duplicates, errors=errors)


def parse_metrics_csv(csv_text: str) -> CsvParseResult:
    """Parse a CSV of performance updates (post_id + metrics), isolating bad rows."""
    if not csv_text or not csv_text.strip():
        return CsvParseResult(
            valid_rows=[],
            duplicates=[],
            errors=[CsvRowError(row_number=0, reason="CSV input is empty.")],
        )

    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    if not reader.fieldnames:
        return CsvParseResult(
            valid_rows=[],
            duplicates=[],
            errors=[CsvRowError(row_number=0, reason="CSV header row is missing.")],
        )

    normalized_headers = {h.strip() for h in reader.fieldnames if h}
    missing_cols = sorted(REQUIRED_METRICS_COLUMNS - normalized_headers)
    if missing_cols:
        return CsvParseResult(
            valid_rows=[],
            duplicates=[],
            errors=[
                CsvRowError(
                    row_number=1,
                    reason=f"Missing required CSV columns: {', '.join(missing_cols)}",
                )
            ],
        )

    seen_ids: set[str] = set()
    valid_rows: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    errors: list[CsvRowError] = []

    for idx, raw_row in enumerate(reader, start=2):
        row = {(k.strip() if k else ""): (v.strip() if isinstance(v, str) else "") for k, v in raw_row.items()}
        if not any(row.values()):
            continue

        try:
            post_id = row.get("post_id", "")
            if not post_id:
                raise ValueError("missing 'post_id'")

            impressions = _parse_optional_int(row.get("impressions"), "impressions")
            open_rate = _parse_optional_float(row.get("open_rate"), "open_rate")
            clicks = _parse_optional_int(row.get("clicks"), "clicks")
            engagement_rate = _parse_optional_float(row.get("engagement_rate"), "engagement_rate")
            conversions = _parse_optional_int(row.get("conversions"), "conversions")

            if all(v is None for v in (impressions, open_rate, clicks, engagement_rate, conversions)):
                raise ValueError("at least one numeric metric column must be provided")

            if post_id in seen_ids:
                duplicates.append(
                    {
                        "row_number": idx,
                        "post_id": post_id,
                        "reason": "duplicate post_id in same metrics upload",
                    }
                )
                continue
            seen_ids.add(post_id)

            valid_rows.append(
                {
                    "post_id": post_id,
                    "channel": row.get("channel", "").lower() or None,
                    "published_at": _validate_iso_date(row["published_at"]) if row.get("published_at") else None,
                    "metrics": {
                        "impressions": impressions,
                        "open_rate": open_rate,
                        "clicks": clicks,
                        "engagement_rate": engagement_rate,
                        "conversions": conversions,
                    },
                    "notes": row.get("notes") or "",
                }
            )
        except ValueError as exc:
            errors.append(CsvRowError(row_number=idx, reason=str(exc), raw_row=row))

    return CsvParseResult(valid_rows=valid_rows, duplicates=duplicates, errors=errors)
