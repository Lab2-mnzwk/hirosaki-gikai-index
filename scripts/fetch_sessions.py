"""Fetch and structure multiple regular sessions (Phase 1: latest 1 year = 4 regular sessions).

Usage:
    python scripts/fetch_sessions.py --preset latest-year
    python scripts/fetch_sessions.py --preset r8-3
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

from fetch_session_poc import (
    build_result_frame_url,
    extract_general_questions,
    normalize_digits,
    parse_japanese_date,
    split_utterances,
)
from kensaku_client import KensakuClient

SESSION_PRESETS: dict[str, list[tuple[str, str, str]]] = {
    "latest-year": [
        ("r7_teireikai4", "令和 7年", "令和 7年 第4回定例会 "),
        ("r8_teireikai1", "令和 8年", "令和 8年 第1回定例会 "),
        ("r8_teireikai2", "令和 8年", "令和 8年 第2回定例会 "),
        ("r8_teireikai3", "令和 8年", "令和 8年 第3回定例会 "),
    ],
    "r7-first-half": [
        ("r7_teireikai1", "令和 7年", "令和 7年 第1回定例会 "),
        ("r7_teireikai2", "令和 7年", "令和 7年 第2回定例会 "),
    ],
    "r6-all": [
        ("r6_teireikai1", "令和 6年", "令和 6年 第1回定例会 "),
        ("r6_teireikai2", "令和 6年", "令和 6年 第2回定例会 "),
        ("r6_teireikai3", "令和 6年", "令和 6年 第3回定例会 "),
        ("r6_teireikai4", "令和 6年", "令和 6年 第4回定例会 "),
    ],
    "r5-term": [
        ("r5_teireikai2", "令和 5年", "令和 5年 第2回定例会 "),
        ("r5_teireikai3", "令和 5年", "令和 5年 第3回定例会 "),
        ("r5_teireikai4", "令和 5年", "令和 5年 第4回定例会 "),
    ],
    "r8-3": [
        ("r8_teireikai3", "令和 8年", "令和 8年 第3回定例会 "),
    ],
}


def slugify_session(session_value: str) -> str:
    s = normalize_digits(session_value)
    m = re.search(r"(令和|平成)\s*(\d+)\s*年\s*第(\d+)回(定例会|臨時会)", s)
    if not m:
        return re.sub(r"[^a-zA-Z0-9_-]+", "_", session_value.strip())
    era, yr, num, kind = m.groups()
    era_prefix = "r" if era == "令和" else "h"
    kind_slug = "teireikai" if kind == "定例会" else "rinjikai"
    return f"{era_prefix}{yr}_{kind_slug}{num}"


def fetch_one_session(
    client: KensakuClient,
    year_depth: str,
    session_value: str,
) -> dict[str, Any]:
    index_res = client.fetch("index.html")
    code = client.get_code()
    top_res = client.fetch(f"cgi-bin3/See.exe?Code={code}", referer=index_res.url)

    # Expand year if needed (ensures cacheable, consistent referer flow)
    year_res = client.fetch(
        "cgi-bin3/See.exe",
        method="POST",
        data={
            "Code": code,
            "treedepth": year_depth,
            "page": "",
            "fileName": "",
        },
        referer=top_res.url,
    )

    exp_res = client.fetch(
        "cgi-bin3/See.exe",
        method="POST",
        data={
            "Code": code,
            "treedepth": session_value,
            "page": "",
            "fileName": "",
        },
        referer=year_res.url,
    )
    exp_soup = BeautifulSoup(exp_res.text, "html.parser")

    day_entries: list[dict[str, str]] = []
    for a in exp_soup.find_all("a"):
        href = a.get("href") or ""
        if "ResultFrame.exe" in href and "fileName=" in href:
            full_href = urljoin(exp_res.url, href)
            qs = parse_qs(urlsplit(full_href).query)
            file_name = qs.get("fileName", [""])[0]
            if file_name:
                day_entries.append(
                    {
                        "label": a.get_text(" ", strip=True),
                        "file_name": file_name,
                        "href": full_href,
                    }
                )

    print(f"\n=== {session_value.strip()} ({len(day_entries)} sitting days) ===")
    days: list[dict[str, Any]] = []
    all_general_questions: list[dict[str, Any]] = []

    for entry in day_entries:
        file_name = entry["file_name"]
        rf_res = client.fetch(entry["href"], referer=exp_res.url)
        rf_soup = BeautifulSoup(rf_res.text, "html.parser")
        menu_frame = rf_soup.find("frame", {"name": "MENU"})
        if not menu_frame or not menu_frame.get("src"):
            raise RuntimeError(f"Could not find MENU frame in {entry['href']}")
        speakers_url = urljoin(rf_res.url, menu_frame["src"])

        sp_res = client.fetch(speakers_url, referer=rf_res.url)
        sp_soup = BeautifulSoup(sp_res.text, "html.parser")
        positions = [
            inp.get("value")
            for inp in sp_soup.find_all("input", {"name": "downloadPos"})
            if inp.get("value") is not None
        ]

        form_data = [("Code", code), ("fileName", file_name)] + [
            ("downloadPos", p) for p in positions
        ]
        txt_res = client.fetch(
            "cgi-bin3/GetPerson.exe",
            method="POST",
            data=form_data,
            referer=sp_res.url,
        )

        meta, utterances = split_utterances(txt_res.text)
        if len(positions) != len(utterances):
            print(
                f"  [WARN] {file_name}: downloadPos ({len(positions)}) != utterances ({len(utterances)})"
            )

        for idx, utt in enumerate(utterances):
            start_pos = int(positions[idx]) if idx < len(positions) else 0
            utt["start_pos"] = start_pos
            utt["source_url"] = build_result_frame_url(code, file_name, start_pos)

        date_jp = meta.get("date_jp", "")
        day_record = {
            "file_name": file_name,
            "label": entry["label"],
            "meeting_title": meta.get("meeting_title", entry["label"]),
            "date_jp": date_jp,
            "date": parse_japanese_date(date_jp),
            "source_url": build_result_frame_url(code, file_name, 0),
            "utterances": utterances,
        }
        days.append(day_record)

        gqs = extract_general_questions(session_value, day_record)
        print(
            f"  {file_name} {entry['label']}: "
            f"cache={txt_res.from_cache}, utt={len(utterances)}, gq={len(gqs)}"
            + (f" ({', '.join(q['questioner'] for q in gqs)})" if gqs else "")
        )
        all_general_questions.extend(gqs)

    return {
        "source_system": "https://www.kensakusystem.jp/hirosaki/index.html",
        "code_used": code,
        "session_name": session_value.strip(),
        "day_count": len(days),
        "general_question_count": len(all_general_questions),
        "days": days,
        "general_questions": all_general_questions,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch multiple regular sessions.")
    parser.add_argument(
        "--preset",
        choices=list(SESSION_PRESETS.keys()),
        default="latest-year",
        help="Session preset to fetch.",
    )
    parser.add_argument(
        "--out-dir",
        default="data/sessions",
        help="Directory for structured session JSON files.",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=2.0,
        help="Minimum interval in seconds between live HTTP requests.",
    )
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    client = KensakuClient(cache_dir="cache/raw", min_interval=args.interval)

    targets = SESSION_PRESETS[args.preset]
    summary_rows: list[str] = []

    for slug, year_depth, session_value in targets:
        result = fetch_one_session(client, year_depth, session_value)
        if not result["general_questions"]:
            raise SystemExit(f"{slug}: no general questions found, refusing to overwrite session data")
        full_path = out_dir / f"{slug}_full.json"
        gq_path = out_dir / f"{slug}_gq.json"

        full_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        gq_path.write_text(
            json.dumps(
                {
                    "source_system": result["source_system"],
                    "session_name": result["session_name"],
                    "general_questions": result["general_questions"],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        summary_rows.append(
            f"  - {slug}: {result['session_name']} | {result['day_count']} days | {result['general_question_count']} general questions"
        )

    print("\n=== Fetch Complete ===")
    for row in summary_rows:
        print(row)


if __name__ == "__main__":
    main()
