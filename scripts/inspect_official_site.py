"""Inspect Hirosaki City official council pages (giin.html, kaiha.html, iinkai.html) using local cache."""

from __future__ import annotations

import json
from pathlib import Path
from bs4 import BeautifulSoup

from kensaku_client import KensakuClient

OFFICIAL_BASE = "https://www.city.hirosaki.aomori.jp/gikai/"


def validate_sample_json() -> None:
    themes_cfg = json.loads(Path("config/themes.json").read_text(encoding="utf-8"))
    valid_ids = {t["id"] for t in themes_cfg["themes"]}
    sample = json.loads(
        Path("data/poc/general-question-summaries.sample.json").read_text(encoding="utf-8")
    )
    assert sample["summary_notice"] == themes_cfg["card_notice"], "summary_notice mismatch"
    for q in sample["questions"]:
        for t in q["topics"]:
            assert len(t["title"]) <= 20, f"title too long ({len(t['title'])}): {t['title']}"
            for th in t["themes"]:
                assert th in valid_ids, f"invalid theme id: {th}"
    print(
        f"[OK] Sample JSON validated: {len(sample['questions'])} questions, "
        f"{sum(len(q['topics']) for q in sample['questions'])} topics"
    )


def inspect_page(client: KensakuClient, filename: str) -> BeautifulSoup:
    url = OFFICIAL_BASE + filename
    res = client.fetch(url)
    html = res.raw_bytes.decode("utf-8", errors="replace")
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else ""
    tables = soup.find_all("table")
    print(f"\n=== {filename} (from_cache={res.from_cache}, len={len(html)}, tables={len(tables)}) ===")
    print(f"Title: {title}")
    for ti, table in enumerate(tables[:3]):
        rows = table.find_all("tr")
        print(f"  Table[{ti}]: {len(rows)} rows")
        for r in rows[:5]:
            cells = [c.get_text(" ", strip=True) for c in r.find_all(["th", "td"])]
            print(f"    {cells}")
    return soup


def main() -> None:
    validate_sample_json()
    client = KensakuClient(cache_dir="cache/raw", min_interval=2.0)
    inspect_page(client, "giin.html")
    inspect_page(client, "kaiha.html")
    inspect_page(client, "iinkai.html")


if __name__ == "__main__":
    main()
