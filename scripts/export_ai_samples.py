"""Export clean Phase 0 samples from structured session JSON for GPT / Grok collaboration."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def main() -> None:
    src_path = Path("data/poc/r8_teireikai2_full.json")
    data = json.loads(src_path.read_text(encoding="utf-8"))
    gqs: list[dict[str, Any]] = data["general_questions"]

    # 1. Standalone general questions JSON (lighter than full session JSON)
    gq_out = Path("data/poc/general_questions_r8_2.json")
    gq_out.write_text(
        json.dumps(
            {
                "source_system": data["source_system"],
                "session_name": data["session_name"],
                "general_questions": gqs,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    # 2. Flat index JSON (no evaluative counts/rankings)
    index_items = []
    for q in gqs:
        first_text = q["turns"][0]["text"] if q["turns"] else ""
        preview = " ".join(first_text.split())[:160]
        index_items.append(
            {
                "id": q["id"],
                "date": q["date"],
                "meeting_title": q["meeting_title"],
                "questioner": q["questioner"],
                "responders": q["responders"],
                "source_url": q["source_url"],
                "first_question_preview": preview,
            }
        )

    idx_out = Path("data/poc/general_questions_index.json")
    idx_out.write_text(
        json.dumps(index_items, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # 3. Markdown sample of 10 general questions (spread across the 4 days) for GPT / Grok
    # Pick 3 from day1, 3 from day2, 2 from day3, 2 from day4 -> 10 total
    by_day: dict[str, list[dict[str, Any]]] = {}
    for q in gqs:
        by_day.setdefault(q["file_name"], []).append(q)

    sample_10: list[dict[str, Any]] = []
    quotas = [3, 3, 2, 2]
    for day_key, quota in zip(by_day.keys(), quotas):
        sample_10.extend(by_day[day_key][:quota])

    md_lines = [
        f"# {data['session_name']} 一般質問サンプル（10件・GPT/Grok 分担検証用）",
        "",
        "## 編集ポリシー（厳守）",
        "- 優劣をつけるランキング・採点・評価的表現（「活発」「消極的」「優秀」「問題」等）は一切入れない。",
        "- 事実にもとづき「質問の要点 → 市の答弁の要点」を住民目線でフラットに整理する。",
        "- 必ず公式会議録（一次ソースURL）への導線を併記し、AI要約は参考である旨を明記する。",
        "",
        "---",
        "",
    ]

    for i, q in enumerate(sample_10, start=1):
        md_lines.extend(
            [
                f"## サンプル {i}: {q['questioner']} 議員（{q['date']} / {q['id']}）",
                f"- **会議**: {q['meeting_title']}",
                f"- **答弁者**: {', '.join(q['responders'])}",
                f"- **一次ソース（公式会議録）**: {q['source_url']}",
                "",
            ]
        )
        # Include the initial question and initial executive answers (first round) + note if follow-ups exist
        first_round_turns = []
        seen_first_question = False
        for t in q["turns"]:
            if t["speaker_role"] == "councilor":
                if not seen_first_question:
                    seen_first_question = True
                    first_round_turns.append(t)
                else:
                    # Stop at first follow-up to keep prompt sample concise; full text is in JSON
                    break
            elif seen_first_question:
                first_round_turns.append(t)

        for t in first_round_turns:
            speaker_label = (
                f"{t['speaker_name']} 議員"
                if t["speaker_role"] == "councilor"
                else f"{t['speaker_title']}（{t['speaker_name']}）"
            )
            md_lines.append(f"### {speaker_label}")
            md_lines.append(t["text"])
            md_lines.append("")

        remaining = len(q["turns"]) - len(first_round_turns)
        if remaining > 0:
            md_lines.append(
                f"*(※ この後に再質問・再答弁が続きます。全文は `general_questions_r8_2.json` の `{q['id']}` および一次ソースを参照)*"
            )
            md_lines.append("")
        md_lines.append("---")
        md_lines.append("")

    md_out = Path("data/poc/gpt_grok_sample_10.md")
    md_out.write_text("\n".join(md_lines), encoding="utf-8")

    print(f"Wrote {gq_out} ({len(gqs)} questions)")
    print(f"Wrote {idx_out}")
    print(f"Wrote {md_out} ({len(sample_10)} sample questions, {len(md_out.read_text(encoding='utf-8')):,} chars)")


if __name__ == "__main__":
    main()
