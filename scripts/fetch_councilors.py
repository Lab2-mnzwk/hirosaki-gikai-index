"""Fetch Hirosaki City Council roster from official giin.html and verify name matching with minutes."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

from kensaku_client import KensakuClient

GIIN_URL = "https://www.city.hirosaki.aomori.jp/gikai/giin.html"


def normalize_name(name: str) -> str:
    return re.sub(r"[\s\u3000]+", "", name)


def parse_as_of(html: str) -> str:
    text = BeautifulSoup(html, "html.parser").get_text(" ", strip=True)
    match = re.search(r"令和\s*(元|\d+)\s*年\s*(\d+)\s*月\s*(\d+)\s*日\s*現在", text)
    if not match:
        raise ValueError("Official roster date not found in giin.html")
    year, month, day = match.groups()
    return date(2018 + int(year.replace("元", "1")), int(month), int(day)).isoformat()


def parse_councilors(html: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    tables = soup.find_all("table")
    if len(tables) < 2:
        raise RuntimeError(f"Unexpected table count in giin.html: {len(tables)}")

    # Table[0]: Chair and Vice-Chair
    roles_by_name: dict[str, str] = {}
    for cell in tables[0].find_all(["th", "td"]):
        txt = cell.get_text(" ", strip=True)
        for role_label in ("議長", "副議長"):
            if txt.startswith(role_label):
                person = normalize_name(txt[len(role_label) :])
                if person:
                    roles_by_name[person] = role_label

    age_cfg_path = Path("config/councilor_election_ages.json")
    age_entries: dict[str, dict[str, Any]] = {}
    if age_cfg_path.exists():
        age_entries = json.loads(age_cfg_path.read_text(encoding="utf-8")).get("entries", {})

    councilors: list[dict[str, Any]] = []
    for table in tables[1:]:
        fields: dict[str, str] = {}
        for tr in table.find_all("tr"):
            cells = [c.get_text("\n", strip=True) for c in tr.find_all(["th", "td"])]
            # First row has an image cell at index 0: ['', '議席番号', '1']
            if len(cells) >= 3 and cells[1]:
                fields[cells[1].replace("\n", "")] = cells[2]
            elif len(cells) >= 2 and cells[0]:
                fields[cells[0].replace("\n", "")] = cells[1]

        if "氏名" not in fields:
            continue

        raw_name_kana = fields["氏名"]
        m = re.match(r"^(.+?)（([^）]+)）$", raw_name_kana)
        if m:
            display_name = m.group(1).strip()
            kana = m.group(2).strip()
        else:
            display_name = raw_name_kana.strip()
            kana = ""

        norm_name = normalize_name(display_name)
        seat_str = fields.get("議席番号", "")
        seat_num = int(seat_str) if seat_str.isdigit() else None
        if not norm_name:
            print(f"  [INFO] Seat {seat_num} is currently vacant on giin.html; skipping.")
            continue

        committees_raw = fields.get("所属委員会", "")
        # Join lines that don't end with 委員会/） (e.g., line break inside a single committee name)
        merged_lines: list[str] = []
        for raw_part in re.split(r"[、,\n]+", committees_raw):
            part = re.sub(r"[\s\u3000]+", "", raw_part)
            if not part:
                continue
            if merged_lines and not re.search(r"(委員会|委員会（[^）]+）|委員)$", merged_lines[-1]):
                merged_lines[-1] += part
            else:
                merged_lines.append(part)
        committees = merged_lines

        age_info = age_entries.get(norm_name)
        councilors.append(
            {
                "id": f"c_{seat_num:02d}" if seat_num is not None else norm_name,
                "name": norm_name,
                "display_name": display_name,
                "kana": kana,
                "seat_number": seat_num,
                "faction": fields.get("会派", "").strip(),
                "committees": committees,
                "council_role": roles_by_name.get(norm_name),
                "age_at_election": age_info["age"] if age_info else None,
                "age_as_of": age_info["as_of"] if age_info else None,
                "source_url": GIIN_URL,
            }
        )

    # Sort flatly by Japanese syllabary order (五十音順)
    councilors.sort(key=lambda c: (c["kana"].replace(" ", ""), c["name"]))
    return councilors


def verify_name_matching(councilors: list[dict[str, Any]]) -> None:
    gq_path = Path("data/poc/general_questions_r8_2.json")
    if not gq_path.exists():
        print("Skipping name matching check (general_questions_r8_2.json not found).")
        return

    roster_by_name = {c["name"]: c for c in councilors}
    gqs = json.loads(gq_path.read_text(encoding="utf-8"))["general_questions"]

    matched = 0
    unmatched: list[str] = []
    for q in gqs:
        q_name = normalize_name(q["questioner"])
        if q_name in roster_by_name:
            matched += 1
        else:
            unmatched.append(q_name)

    print(
        f"Name matching vs R8 Session 2 general questions: "
        f"{matched}/{len(gqs)} matched, {len(unmatched)} unmatched"
    )
    if unmatched:
        print(f"  Unmatched names: {unmatched}")


def main() -> None:
    client = KensakuClient(cache_dir="cache/raw", min_interval=2.0)
    res = client.fetch(GIIN_URL, use_cache=False)
    html = res.raw_bytes.decode("utf-8", errors="replace")
    as_of = parse_as_of(html)
    councilors = parse_councilors(html)
    if not councilors:
        raise ValueError("No councilors found in giin.html")
    print(f"Parsed {len(councilors)} councilors from {GIIN_URL} (from_cache={res.from_cache})")

    verify_name_matching(councilors)

    out_path = Path("data/poc/councilors.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(
            {
                "source_url": GIIN_URL,
                "as_of": as_of,
                "fetched_at": date.today().isoformat(),
                "sort_order": "五十音順（kana）",
                "councilors": councilors,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Saved flat councilor roster to: {out_path}")


if __name__ == "__main__":
    main()
