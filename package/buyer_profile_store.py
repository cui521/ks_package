from __future__ import annotations

import re
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
BUYER_PROFILE_DIR = ROOT / "buyer_profiles"
BUYER_PROFILE_RAW_DIR = BUYER_PROFILE_DIR / "raw"
EXPORT_DIR = ROOT / "export"

PROFILE_SUFFIX = "_daren_fenxiao.json"


def today_profile_stem() -> str:
    return f"{date.today():%Y-%m-%d}_daren_fenxiao"


def build_profile_path(stem: str | None = None) -> Path:
    return BUYER_PROFILE_DIR / f"{stem or today_profile_stem()}.json"


def build_raw_text_path(profile_path: Path) -> Path:
    return BUYER_PROFILE_RAW_DIR / f"{profile_path.stem}_raw.txt"


def list_buyer_profiles() -> list[Path]:
    if not BUYER_PROFILE_DIR.exists():
        return []
    return sorted(
        BUYER_PROFILE_DIR.glob(f"*{PROFILE_SUFFIX}"),
        key=_buyer_profile_sort_key,
    )


def resolve_latest_buyer_profile_path() -> Path:
    profiles = list_buyer_profiles()
    if profiles:
        return profiles[-1]
    return build_profile_path()


def resolve_match_result_path(buyer_profile_path: Path) -> Path | None:
    stem = buyer_profile_path.stem
    exact = EXPORT_DIR / f"{stem}_promoter_match.json"
    if exact.exists():
        return exact

    candidates = sorted(
        EXPORT_DIR.glob(f"{stem}*.json"),
        key=lambda path: (path.stat().st_mtime, path.name),
    )
    return candidates[-1] if candidates else None


def _buyer_profile_sort_key(path: Path) -> tuple[str, float, str]:
    match = re.match(r"(\d{4}-\d{2}-\d{2})", path.stem)
    date_part = match.group(1) if match else ""
    return (date_part, path.stat().st_mtime, path.name)
