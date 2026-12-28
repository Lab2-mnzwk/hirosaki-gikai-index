"""Validate and merge general question summary JSON files into data/summaries/."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

BANNED_TITLE_WORDS = ["強化", "推進", "課題", "あるべき姿"]
EVALUATIVE_WORDS = [
    "鋭く",
    "曖昧",
    "積極的",
    "消極的",
    "優秀",
    "不十分",
    "追及",
    "厳しく批判",
    "画期的",
    "抜本的",
    "極めて強い危機感",
    "大きな前進",
    "毅然",
]


def load_canonical_questions(paths: list[Path]) -> dict[str, dict[str, Any]]:
    canonical: dict[str, dict[str, Any]] = {}
    for p in paths:
        if not p.exists():
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        for q in data.get("general_questions", []):
            if q["id"] in canonical:
                raise ValueError(f"Duplicate question in minutes: {q['id']} ({p})")
            canonical[q["id"]] = q
    return canonical


def validate_question(
    q: dict[str, Any],
    valid_theme_ids: set[str],
    canonical: dict[str, dict[str, Any]],
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    qid = q.get("id", "<missing-id>")

    for req in ("id", "meeting", "date", "councilor", "source_url", "topics"):
        if not q.get(req):
            errors.append(f"[{qid}] missing required field: {req}")

    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(q.get("date", ""))):
        errors.append(f"[{qid}] invalid date format: {q.get('date')!r}")

    if qid not in canonical:
        errors.append(f"[{qid}] unknown question ID")
    else:
        ref = canonical[qid]
        # Minutes include whitespace and the date inside the meeting title.
        meeting = re.sub(r"\s+", "", ref["meeting_title"])
        meeting = re.sub(r"\d+月\d+日）$", "）", meeting)
        expected = {
            "meeting": meeting,
            "date": ref["date"],
            "councilor": ref["questioner"],
            "source_url": ref["source_url"],
        }
        for field, value in expected.items():
            if q.get(field) != value:
                errors.append(f"[{qid}] {field} mismatch: got {q.get(field)!r}, expected {value!r}")

    topics = q.get("topics", [])
    if not isinstance(topics, list) or len(topics) == 0:
        errors.append(f"[{qid}] topics must be a non-empty list")
        return errors, warnings

    for ti, topic in enumerate(topics, start=1):
        prefix = f"[{qid} topic#{ti}]"
        for req in ("item_number", "title", "themes", "question_points", "city_answer_points"):
            if req not in topic:
                errors.append(f"{prefix} missing required field: {req}")

        title = str(topic.get("title", ""))
        if not title:
            errors.append(f"{prefix} empty title")
        elif len(title) > 20:
            errors.append(f"{prefix} title exceeds 20 chars ({len(title)}): {title!r}")

        for bw in BANNED_TITLE_WORDS:
            if bw in title:
                warnings.append(f"{prefix} title contains discouraged word {bw!r}: {title!r}")

        themes = topic.get("themes", [])
        if not themes:
            errors.append(f"{prefix} themes must be non-empty")
        for tid in themes:
            if tid not in valid_theme_ids:
                errors.append(f"{prefix} unknown theme id: {tid!r}")

        q_points = topic.get("question_points", [])
        a_points = topic.get("city_answer_points", [])
        if not q_points:
            errors.append(f"{prefix} question_points must be non-empty")

        all_text = " ".join([title, *map(str, q_points), *map(str, a_points)])
        for ew in EVALUATIVE_WORDS:
            if ew in all_text:
                warnings.append(f"{prefix} contains potentially evaluative word {ew!r}")

    return errors, warnings


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge and validate summary JSON batches.")
    parser.add_argument(
        "--inbox",
        default="data/summaries_inbox",
        help="Additional directory containing batch summary JSON files (searched recursively).",
    )
    parser.add_argument(
        "--out",
        default="data/summaries/all_summaries.json",
        help="Merged output JSON path.",
    )
    args = parser.parse_args()

    themes_cfg = json.loads(Path("config/themes.json").read_text(encoding="utf-8"))
    valid_theme_ids = {t["id"] for t in themes_cfg["themes"]}
    canonical = load_canonical_questions(sorted(Path("data/sessions").glob("*_gq.json")))
    if not canonical:
        raise SystemExit("No canonical questions found in data/sessions/")

    poc_inbox_dir = Path("data/poc/summaries_inbox")
    poc_inbox_dir.mkdir(parents=True, exist_ok=True)
    inbox_dir = Path(args.inbox)
    inbox_dir.mkdir(parents=True, exist_ok=True)

    source_files = [
        Path("data/poc/general-question-summaries.sample.json"),
        *sorted(poc_inbox_dir.glob("*.json")),
        *sorted(inbox_dir.rglob("*.json")),
    ]

    merged_by_id: dict[str, dict[str, Any]] = {}
    source_index_url = "https://www.kensakusystem.jp/hirosaki/cgi-bin3/See.exe?Code=jdos47sfsd973gseoq"

    for path in source_files:
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("source_index_url"):
            source_index_url = data["source_index_url"]
        questions = data.get("questions", []) if isinstance(data, dict) else data
        print(f"Loaded {len(questions)} questions from {path}")
        for q in questions:
            qid = q.get("id")
            if not qid or qid in merged_by_id:
                raise SystemExit(f"Missing or duplicate question ID {qid!r} in {path}")
            merged_by_id[qid] = q

    missing = sorted(canonical.keys() - merged_by_id.keys())
    if missing:
        raise SystemExit(f"Missing summaries for {len(missing)} question(s): {', '.join(missing)}")

    # Stable sort within each date by id ascending
    merged_list = list(merged_by_id.values())
    merged_list.sort(key=lambda q: q.get("id", ""))
    merged_list.sort(key=lambda q: q.get("date", ""), reverse=True)

    all_errors: list[str] = []
    all_warnings: list[str] = []
    for q in merged_list:
        errs, warns = validate_question(q, valid_theme_ids, canonical)
        all_errors.extend(errs)
        all_warnings.extend(warns)

    for w in all_warnings:
        print(f"  [WARN] {w}")
    for e in all_errors:
        print(f"  [ERROR] {e}")

    if all_errors:
        raise SystemExit(f"Validation failed with {len(all_errors)} error(s).")

    out_payload = {
        "summary_notice": themes_cfg["card_notice"],
        "source_index_url": source_index_url,
        "questions": merged_list,
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(out_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    topic_count = sum(len(q["topics"]) for q in merged_list)
    print(
        f"\n[OK] Merged & validated {len(merged_list)} questions ({topic_count} topics) -> {out_path}"
    )
    if all_warnings:
        print(f"     ({len(all_warnings)} warning(s) above — please review before publishing)")


if __name__ == "__main__":
    main()
