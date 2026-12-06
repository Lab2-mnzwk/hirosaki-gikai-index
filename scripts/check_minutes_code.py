"""Check whether the live kensakusystem.jp/hirosaki Code= parameter matches site/data/summaries.json.

Usage:
    python scripts/check_minutes_code.py
    python scripts/check_minutes_code.py --update
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from kensaku_client import KensakuClient


def extract_codes(text: str) -> set[str]:
    return set(re.findall(r"Code=([A-Za-z0-9_-]+)", text))


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify or refresh Code= in site/data/summaries.json.")
    parser.add_argument(
        "--update",
        action="store_true",
        help="Automatically replace outdated Code= values in site/data/summaries.json if changed.",
    )
    parser.add_argument(
        "--target",
        default="site/data/summaries.json",
        help="Target summaries JSON file to check.",
    )
    args = parser.parse_args()

    client = KensakuClient(cache_dir="cache/raw", min_interval=2.0)
    live_code = client.get_code(force_refresh=True)
    print(f"Live kensakusystem.jp Code=: {live_code}")

    target_path = Path(args.target)
    if not target_path.exists():
        raise SystemExit(f"Target file not found: {target_path}")

    raw_text = target_path.read_text(encoding="utf-8")
    embedded_codes = extract_codes(raw_text)
    print(f"Embedded Code= in {target_path}: {sorted(embedded_codes)}")

    if embedded_codes == {live_code}:
        print("[OK] All minutes links match the live Code= value.")
        return

    print("[WARN] Embedded Code= differs from live Code=!")
    if not args.update:
        raise SystemExit("Run with --update to refresh all Code= values in place.")

    updated_text = re.sub(r"Code=[A-Za-z0-9_-]+", f"Code={live_code}", raw_text)
    # Validate JSON integrity before writing
    json.loads(updated_text)
    target_path.write_text(updated_text, encoding="utf-8")
    print(f"[OK] Updated all Code= values in {target_path} to {live_code}.")


if __name__ == "__main__":
    main()
