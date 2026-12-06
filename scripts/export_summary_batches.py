"""Export unsummarized general questions into manageable Markdown batches for GPT / Grok."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


def normalize_meeting_label(meeting_title: str) -> str:
    """'令和 8年第2回定例会（第2号 6月16日）' -> '令和8年第2回定例会（第2号）'."""
    s = re.sub(r"\s+", "", meeting_title)
    s = re.sub(r"（(第\d+号)[^）]*）", r"（\1）", s)
    return s


def extract_first_round(turns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return initial councilor question + initial executive responses (before follow-ups)."""
    result: list[dict[str, Any]] = []
    seen_first_question = False
    for t in turns:
        if t["speaker_role"] == "councilor":
            if not seen_first_question:
                seen_first_question = True
                result.append(t)
            else:
                break
        elif seen_first_question:
            result.append(t)
    return result


def load_already_summarized_ids(paths: list[Path]) -> set[str]:
    done: set[str] = set()
    for p in paths:
        if not p.exists():
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        for q in data.get("questions", []):
            if q.get("id"):
                done.add(q["id"])
    return done


def main() -> None:
    parser = argparse.ArgumentParser(description="Export unsummarized general questions in batches.")
    parser.add_argument(
        "--input",
        default="data/poc/general_questions_r8_2.json",
        help="Input general questions JSON.",
    )
    parser.add_argument(
        "--out-dir",
        default="data/poc/batches",
        help="Output directory for batch Markdown files.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=6,
        help="Number of general questions per batch file.",
    )
    args = parser.parse_args()

    src = json.loads(Path(args.input).read_text(encoding="utf-8"))
    all_gqs: list[dict[str, Any]] = src["general_questions"]

    # Exclude already-summarized IDs from sample + inbox + merged outputs
    existing_files = [
        Path("data/poc/general-question-summaries.sample.json"),
        *sorted(Path("data/poc/summaries_inbox").glob("*.json")),
        *sorted(Path("data/summaries_inbox").rglob("*.json")),
        *sorted(Path("data/summaries").glob("*.json")),
    ]
    done_ids = load_already_summarized_ids(existing_files)
    remaining = [q for q in all_gqs if q["id"] not in done_ids]

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # Clean old batch files in out_dir
    for old in out_dir.glob("batch_*.md"):
        old.unlink()

    print(
        f"Total questions: {len(all_gqs)} | Already summarized: {len(done_ids)} | Remaining: {len(remaining)}"
    )

    if not remaining:
        print("All questions are already summarized!")
        return

    for b_idx in range(0, len(remaining), args.batch_size):
        chunk = remaining[b_idx : b_idx + args.batch_size]
        batch_num = b_idx // args.batch_size + 1
        first_id = chunk[0]["id"]
        last_id = chunk[-1]["id"]
        filename = f"batch_{batch_num:02d}_{first_id}_to_{last_id}.md"
        out_path = out_dir / filename

        lines = [
            f"# {src['session_name']} 一般質問バッチ {batch_num}（{len(chunk)}名分）",
            "",
            "対象議員：" + "、".join(f"{q['questioner']}（{q['id']}）" for q in chunk),
            "",
            "---",
            "",
        ]

        for i, q in enumerate(chunk, start=1):
            meeting_short = normalize_meeting_label(q["meeting_title"])
            lines.extend(
                [
                    f"## 質問 {i}: {q['questioner']} 議員",
                    f"- `id`: `{q['id']}`",
                    f"- `meeting`: `{meeting_short}`",
                    f"- `date`: `{q['date']}`",
                    f"- `councilor`: `{q['questioner']}`",
                    f"- `source_url`: `{q['source_url']}`",
                    "",
                ]
            )
            first_round = extract_first_round(q["turns"])
            for t in first_round:
                speaker_label = (
                    f"{t['speaker_name']} 議員（最初の質問）"
                    if t["speaker_role"] == "councilor"
                    else f"{t['speaker_title']}（{t['speaker_name']}）"
                )
                lines.append(f"### {speaker_label}")
                lines.append(t["text"])
                lines.append("")
            lines.extend(["---", ""])

        content = "\n".join(lines)
        out_path.write_text(content, encoding="utf-8")
        print(f"  Wrote {out_path} ({len(chunk)} questions, {len(content):,} chars)")


if __name__ == "__main__":
    main()
