"""Phase 0 PoC: Fetch and structure 1 regular session from Hirosaki City Council kensakusystem.jp.

Usage:
    python scripts/fetch_session_poc.py
    python scripts/fetch_session_poc.py --session "令和 8年 第2回定例会 "
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

from kensaku_client import BASE_URL, KensakuClient

ZENKAKU_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")


def normalize_digits(s: str) -> str:
    return s.translate(ZENKAKU_DIGITS)


def normalize_spaces(s: str) -> str:
    return re.sub(r"[\s\u3000]+", "", s)


def parse_japanese_date(date_str: str) -> str | None:
    """Convert '令和 8年 6月16日' -> '2026-06-16'."""
    s = normalize_digits(date_str)
    m = re.search(r"(令和|平成)\s*(元|\d+)\s*年\s*(\d+)\s*月\s*(\d+)\s*日", s)
    if not m:
        return None
    era, year_str, month_str, day_str = m.groups()
    era_year = 1 if year_str == "元" else int(year_str)
    if era == "令和":
        year = 2018 + era_year
    elif era == "平成":
        year = 1988 + era_year
    else:
        return None
    return f"{year:04d}-{int(month_str):02d}-{int(day_str):02d}"


def build_result_frame_url(code: str, file_name: str, start_pos: int = 0) -> str:
    return (
        f"{BASE_URL}cgi-bin3/ResultFrame.exe"
        f"?Code={code}&fileName={file_name}&startPos={start_pos}"
    )


def parse_speaker_header(header_raw: str) -> dict[str, Any]:
    """Parse speaker header like '18番（千葉浩規議員）', '市長（谷川政人）', '議長（尾﨑寿一議員）'."""
    h = header_raw.strip()
    if h == "議事日程":
        return {
            "speaker_raw": h,
            "speaker_role": "agenda",
            "speaker_title": "議事日程",
            "speaker_name": "",
            "seat_number": None,
        }

    # Councilor: e.g. 18番（千葉浩規議員） or ５番（志村洋子議員）
    m_councilor = re.match(r"^([０-９\d]+)番（([^）]+)）$", h)
    if m_councilor:
        seat = int(normalize_digits(m_councilor.group(1)))
        raw_name = m_councilor.group(2)
        clean_name = re.sub(r"議員$", "", normalize_spaces(raw_name))
        return {
            "speaker_raw": h,
            "speaker_role": "councilor",
            "speaker_title": "議員",
            "speaker_name": clean_name,
            "seat_number": seat,
        }

    # Role with name in parens: e.g. 議長（尾﨑寿一議員）, 市長（谷川政人）, 企画部長（佐伯尚幸）
    m_titled = re.match(r"^([^（]+)（([^）]+)）$", h)
    if m_titled:
        title = normalize_spaces(m_titled.group(1))
        raw_name = m_titled.group(2)
        clean_name = re.sub(r"議員$", "", normalize_spaces(raw_name))
        if title in ("議長", "副議長", "仮議長"):
            role = "chair"
        else:
            role = "executive"
        return {
            "speaker_raw": h,
            "speaker_role": role,
            "speaker_title": title,
            "speaker_name": clean_name,
            "seat_number": None,
        }

    return {
        "speaker_raw": h,
        "speaker_role": "other",
        "speaker_title": h,
        "speaker_name": "",
        "seat_number": None,
    }


def split_utterances(plain_text: str) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """Split GetPerson.exe plain text into metadata and utterance blocks starting with '○'."""
    lines = plain_text.splitlines()
    meta: dict[str, str] = {}
    blocks: list[list[str]] = []
    current_block: list[str] | None = None

    for line in lines:
        if current_block is None:
            if line.startswith("開催日："):
                meta["date_jp"] = line.split("：", 1)[1].strip()
                continue
            if line.startswith("会議名："):
                meta["meeting_title"] = line.split("：", 1)[1].strip()
                continue
        if line.startswith("○"):
            if current_block is not None:
                blocks.append(current_block)
            current_block = [line]
        elif current_block is not None:
            current_block.append(line)

    if current_block is not None:
        blocks.append(current_block)

    utterances: list[dict[str, Any]] = []
    for idx, block_lines in enumerate(blocks):
        first_line = block_lines[0]
        # Match ○Header followed by optional full-width spaces and body text
        m = re.match(r"^○([^\s\u3000（]+(?:（[^）]+）)?)[\u3000\s]*(.*)$", first_line)
        if m:
            header_raw = m.group(1)
            first_body = m.group(2)
        else:
            header_raw = first_line.lstrip("○").strip()
            first_body = ""

        rest_lines = block_lines[1:]
        body_parts = ([first_body] if first_body else []) + rest_lines
        body_text = "\n".join(body_parts).strip()
        # Remove pagination markers like <PAGE="94">
        body_text = re.sub(r'\s*<PAGE="[^"]*">\s*', "\n", body_text).strip()

        parsed_speaker = parse_speaker_header(header_raw)
        utterances.append(
            {
                "index": idx,
                **parsed_speaker,
                "text": body_text,
            }
        )

    return meta, utterances


def extract_general_questions(
    session_name: str, day_record: dict[str, Any]
) -> list[dict[str, Any]]:
    """Extract general question (一般質問) Q&A groups from a day's utterances."""
    utterances = day_record["utterances"]
    in_general_question = False
    expect_new_questioner = False
    questions: list[dict[str, Any]] = []
    current_q: dict[str, Any] | None = None

    def flush_current() -> None:
        nonlocal current_q
        if current_q is not None:
            # Collect unique responders in order of appearance
            responders: list[str] = []
            for turn in current_q["turns"]:
                if turn["speaker_role"] == "executive":
                    label = (
                        f"{turn['speaker_title']}（{turn['speaker_name']}）"
                        if turn["speaker_name"]
                        else turn["speaker_title"]
                    )
                    if label not in responders:
                        responders.append(label)
            current_q["responders"] = responders
            questions.append(current_q)
            current_q = None

    for utt in utterances:
        role = utt["speaker_role"]
        text = utt["text"]

        if role == "chair":
            # Detect start of general questions
            if "一般質問を行います" in text or "一般質問を続行" in text or "一般質問を続けます" in text:
                in_general_question = True
            # Detect chair formally calling the next questioner to the podium
            if in_general_question and ("登壇を求めます" in text or "登壇を許します" in text):
                flush_current()
                expect_new_questioner = True
                continue
            # Detect end of general questions for the day or session
            if (
                "一般質問は、これにて打ち切り" in text
                or "一般質問を終了" in text
                or "一般質問は、これをもって終了" in text
                or "一般質問はこれにて終了" in text
                or "これをもって散会" in text
            ):
                flush_current()
                in_general_question = False
                expect_new_questioner = False
                continue

        if not in_general_question:
            continue

        if role == "councilor":
            if current_q is None or expect_new_questioner:
                flush_current()
                q_num = len(questions) + 1
                current_q = {
                    "id": f"{day_record['file_name']}_q{q_num:02d}",
                    "session_name": session_name.strip(),
                    "meeting_title": day_record["meeting_title"],
                    "date": day_record["date"],
                    "date_jp": day_record["date_jp"],
                    "file_name": day_record["file_name"],
                    "questioner": utt["speaker_name"],
                    "seat_number": utt["seat_number"],
                    "start_pos": utt["start_pos"],
                    "source_url": utt["source_url"],
                    "day_source_url": day_record["source_url"],
                    "responders": [],
                    "turns": [],
                }
                expect_new_questioner = False
            elif utt["speaker_name"] != current_q["questioner"]:
                # Intervening remark by another councilor (e.g., 議事進行); skip from Q&A turns
                continue
            current_q["turns"].append(
                {
                    "index": utt["index"],
                    "speaker_role": role,
                    "speaker_title": utt["speaker_title"],
                    "speaker_name": utt["speaker_name"],
                    "start_pos": utt["start_pos"],
                    "source_url": utt["source_url"],
                    "text": text,
                }
            )
        elif role == "executive" and current_q is not None:
            current_q["turns"].append(
                {
                    "index": utt["index"],
                    "speaker_role": role,
                    "speaker_title": utt["speaker_title"],
                    "speaker_name": utt["speaker_name"],
                    "start_pos": utt["start_pos"],
                    "source_url": utt["source_url"],
                    "text": text,
                }
            )

    flush_current()
    return questions


def fetch_session(client: KensakuClient, target_session: str | None = None) -> dict[str, Any]:
    index_res = client.fetch("index.html")
    code = client.get_code()
    top_res = client.fetch(f"cgi-bin3/See.exe?Code={code}", referer=index_res.url)
    top_soup = BeautifulSoup(top_res.text, "html.parser")

    sessions: list[str] = []
    for a in top_soup.find_all("a"):
        onclick = a.get("onclick") or ""
        m = re.search(r"treedepth\.value='([^']+)'", onclick)
        if m and "定例会" in m.group(1):
            sessions.append(m.group(1))

    if not sessions:
        raise RuntimeError("No regular sessions found in See.exe top tree.")

    if target_session:
        if target_session not in sessions:
            # Try matching stripped
            matched = [s for s in sessions if s.strip() == target_session.strip()]
            if not matched:
                raise ValueError(
                    f"Session {target_session!r} not found. Available: {sessions}"
                )
            session_value = matched[0]
        else:
            session_value = target_session
    else:
        session_value = sessions[-1]

    print(f"Target session: {session_value!r} (available: {sessions})")

    exp_res = client.fetch(
        "cgi-bin3/See.exe",
        method="POST",
        data={
            "Code": code,
            "treedepth": session_value,
            "page": "",
            "fileName": "",
        },
        referer=top_res.url,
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

    print(f"Found {len(day_entries)} sitting days in {session_value.strip()}")

    days: list[dict[str, Any]] = []
    all_general_questions: list[dict[str, Any]] = []

    for entry in day_entries:
        file_name = entry["file_name"]
        print(f"\nFetching {file_name} {entry['label']} ...")

        # 1. ResultFrame.exe -> locate r_Speakers.exe URL
        rf_res = client.fetch(entry["href"], referer=exp_res.url)
        rf_soup = BeautifulSoup(rf_res.text, "html.parser")
        menu_frame = rf_soup.find("frame", {"name": "MENU"})
        if not menu_frame or not menu_frame.get("src"):
            raise RuntimeError(f"Could not find MENU frame in {entry['href']}")
        speakers_url = urljoin(rf_res.url, menu_frame["src"])

        # 2. r_Speakers.exe -> extract all downloadPos offsets
        sp_res = client.fetch(speakers_url, referer=rf_res.url)
        sp_soup = BeautifulSoup(sp_res.text, "html.parser")
        positions = [
            inp.get("value")
            for inp in sp_soup.find_all("input", {"name": "downloadPos"})
            if inp.get("value") is not None
        ]

        # 3. GetPerson.exe -> fetch entire day's plain text in 1 POST
        form_data = [("Code", code), ("fileName", file_name)] + [
            ("downloadPos", p) for p in positions
        ]
        txt_res = client.fetch(
            "cgi-bin3/GetPerson.exe",
            method="POST",
            data=form_data,
            referer=sp_res.url,
        )
        print(
            f"  r_Speakers(cache={sp_res.from_cache}, pos={len(positions)}), "
            f"GetPerson(cache={txt_res.from_cache}, chars={len(txt_res.text)})"
        )

        meta, utterances = split_utterances(txt_res.text)
        if len(positions) != len(utterances):
            print(
                f"  [WARN] downloadPos count ({len(positions)}) != utterance count ({len(utterances)})"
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
            f"  Parsed {len(utterances)} utterances, extracted {len(gqs)} general questions"
            + (
                f" ({', '.join(q['questioner'] for q in gqs)})"
                if gqs
                else ""
            )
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
    parser = argparse.ArgumentParser(description="Fetch 1 regular session (Phase 0 PoC).")
    parser.add_argument(
        "--session",
        default=None,
        help="Target treedepth session label (defaults to latest regular session in top tree).",
    )
    parser.add_argument(
        "--out",
        default="data/poc/r8_teireikai2_full.json",
        help="Output JSON path.",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=2.0,
        help="Minimum interval in seconds between live HTTP requests.",
    )
    args = parser.parse_args()

    client = KensakuClient(cache_dir="cache/raw", min_interval=args.interval)
    result = fetch_session(client, target_session=args.session)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\nSaved structured session JSON to: {out_path}")
    print(
        f"Summary: {result['session_name']} | {result['day_count']} days | "
        f"{result['general_question_count']} general questions"
    )


if __name__ == "__main__":
    main()
