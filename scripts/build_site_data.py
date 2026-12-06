"""Build self-contained JSON data files for the static site under site/data/."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any


def format_month_jp(iso_date: str) -> str:
    parts = iso_date.split("-")
    if len(parts) < 2:
        return iso_date
    return f"{int(parts[0])}年{int(parts[1])}月"


def main() -> None:
    site_data_dir = Path("site/data")
    site_data_dir.mkdir(parents=True, exist_ok=True)

    themes_src = Path("config/themes.json")
    councilors_src = Path("data/poc/councilors.json")
    all_merged_src = Path("data/summaries/all_summaries.json")
    r8_2_src = Path("data/summaries/r8_teireikai2.json")
    if all_merged_src.exists():
        summaries_src = all_merged_src
    elif r8_2_src.exists():
        summaries_src = r8_2_src
    else:
        summaries_src = Path("data/poc/general-question-summaries.sample.json")

    themes = json.loads(themes_src.read_text(encoding="utf-8"))
    councilors_data = json.loads(councilors_src.read_text(encoding="utf-8"))
    summaries = json.loads(summaries_src.read_text(encoding="utf-8"))

    valid_theme_ids = {t["id"] for t in themes["themes"]}
    today_iso = date.today().isoformat()

    # Validate and enrich summaries with stable per-card IDs
    dates: list[str] = []
    topic_count = 0
    for q in summaries["questions"]:
        if q.get("date"):
            dates.append(q["date"])
        for idx, topic in enumerate(q["topics"], start=1):
            if len(topic["title"]) > 20:
                raise ValueError(f"Topic title exceeds 20 chars: {topic['title']}")
            for tid in topic["themes"]:
                if tid not in valid_theme_ids:
                    raise ValueError(f"Unknown theme id: {tid}")
            topic["card_id"] = f"{q['id']}-{idx}"
            topic_count += 1

    dates_sorted = sorted(dates)
    summaries["updated_at"] = today_iso
    summaries["card_short_notice"] = themes.get(
        "card_short_notice",
        "AIによる参考要約です。正確な内容は公式会議録でご確認ください。",
    )
    if dates_sorted:
        summaries["coverage_start"] = dates_sorted[0]
        summaries["coverage_end"] = dates_sorted[-1]
        summaries["coverage_label"] = (
            f"{format_month_jp(dates_sorted[0])}〜{format_month_jp(dates_sorted[-1])}"
        )

    # Enrich councilors with current/former status and roster metadata
    current_list: list[dict[str, Any]] = councilors_data.get("councilors", [])
    current_names = {c["name"] for c in current_list}
    for c in current_list:
        c["status"] = "current"

    # Detect councilors who appeared in summaries but are not in the current roster
    former_last_date: dict[str, str] = {}
    for q in summaries["questions"]:
        cname = q.get("councilor", "")
        if cname and cname not in current_names:
            qdate = q.get("date", "")
            if cname not in former_last_date or qdate > former_last_date[cname]:
                former_last_date[cname] = qdate

    former_list = [
        {
            "id": f"former_{name}",
            "name": name,
            "display_name": name,
            "status": "former",
            "last_question_date": last_dt,
            "source_url": councilors_data.get("source_url", ""),
        }
        for name, last_dt in sorted(former_last_date.items())
    ]

    councilors_out = {
        "source_url": councilors_data.get("source_url", ""),
        "as_of": today_iso,
        "total_seats": 28,
        "current_count": len(current_list),
        "vacant_seats": max(0, 28 - len(current_list)),
        "sort_order": "五十音順（kana）",
        "councilors": current_list,
        "former_councilors": former_list,
    }

    (site_data_dir / "themes.json").write_text(
        json.dumps(themes, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (site_data_dir / "councilors.json").write_text(
        json.dumps(councilors_out, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (site_data_dir / "summaries.json").write_text(
        json.dumps(summaries, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Export per-question verbatim original text (initial question + initial answers) for lazy loading
    originals_dir = site_data_dir / "originals"
    originals_dir.mkdir(parents=True, exist_ok=True)
    summary_q_ids = {q["id"] for q in summaries["questions"]}
    exported_originals = 0
    sessions_dir = Path("data/sessions")
    if sessions_dir.exists():
        for sess_path in sorted(sessions_dir.glob("*_gq.json")):
            sess_data = json.loads(sess_path.read_text(encoding="utf-8"))
            for gq in sess_data.get("general_questions", []):
                qid = gq.get("id")
                if qid not in summary_q_ids:
                    continue
                initial_turns: list[dict[str, Any]] = []
                seen_councilor = 0
                for t in gq.get("turns", []):
                    role = t.get("speaker_role")
                    if role == "councilor":
                        seen_councilor += 1
                        if seen_councilor > 1:
                            break
                    if role in ("councilor", "executive"):
                        initial_turns.append(
                            {
                                "role": role,
                                "title": t.get("speaker_title", ""),
                                "name": t.get("speaker_name", ""),
                                "source_url": t.get("source_url", ""),
                                "text": (t.get("text") or "").strip(),
                            }
                        )
                orig_payload = {
                    "id": qid,
                    "session_name": gq.get("session_name", ""),
                    "meeting_title": gq.get("meeting_title", ""),
                    "date": gq.get("date", ""),
                    "date_jp": gq.get("date_jp", ""),
                    "questioner": gq.get("questioner", ""),
                    "source_url": gq.get("source_url", ""),
                    "turns": initial_turns,
                }
                (originals_dir / f"{qid}.json").write_text(
                    json.dumps(orig_payload, ensure_ascii=False, separators=(",", ":")),
                    encoding="utf-8",
                )
                exported_originals += 1

    print(
        f"Built site/data/: {len(themes['themes'])} themes, "
        f"{len(current_list)} current + {len(former_list)} former councilors, "
        f"{len(summaries['questions'])} questions ({topic_count} cards), "
        f"{exported_originals} original-text files"
    )


if __name__ == "__main__":
    main()
