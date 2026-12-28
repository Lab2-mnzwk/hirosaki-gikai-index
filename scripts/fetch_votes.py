"""Fetch and parse Hirosaki City Council voting result PDFs (議決結果) for regular and extraordinary sessions."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import pdfplumber
import requests

USER_AGENT = "hirosaki-council-note/0.1 (unofficial civic archive; polite fetcher)"

SESSIONS: list[dict[str, str]] = [
    {
        "id": "r8_teireikai4",
        "session_name": "令和8年第4回定例会",
        "label": "2026年12月定例会（令和8年第4回定例会）",
        "ym": "2026-12",
        "kekka_url": "https://www.city.hirosaki.aomori.jp/gikai/2026-4_kekka.pdf",
    },
    {
        "id": "r8_teireikai3",
        "session_name": "令和8年第3回定例会",
        "label": "2026年9月定例会（令和8年第3回定例会）",
        "ym": "2026-09",
        "kekka_url": "https://www.city.hirosaki.aomori.jp/gikai/2026-3_kekka.pdf",
        "dayori_issue": "第88号（令和8年12月）",
        "dayori_url": "https://www.city.hirosaki.aomori.jp/gikai/dayori0812.pdf",
    },
    {
        "id": "r8_teireikai2",
        "session_name": "令和8年第2回定例会",
        "label": "2026年6月定例会（令和8年第2回定例会）",
        "ym": "2026-06",
        "kekka_url": "https://www.city.hirosaki.aomori.jp/gikai/2026-2_kekka.pdf",
        "dayori_issue": "第87号（令和8年9月）",
        "dayori_url": "https://www.city.hirosaki.aomori.jp/gikai/dayori0809.pdf",
    },
    {
        "id": "r8_rinjikai1",
        "session_name": "令和8年第1回臨時会",
        "label": "2026年5月臨時会（令和8年第1回臨時会）",
        "ym": "2026-05",
        "kekka_url": "https://www.city.hirosaki.aomori.jp/gikai/R8-r1_kekka.pdf",
        "dayori_issue": "第87号（令和8年9月）",
        "dayori_url": "https://www.city.hirosaki.aomori.jp/gikai/dayori0809.pdf",
    },
    {
        "id": "r8_teireikai1",
        "session_name": "令和8年第1回定例会",
        "label": "2026年3月定例会（令和8年第1回定例会）",
        "ym": "2026-03",
        "kekka_url": "https://www.city.hirosaki.aomori.jp/gikai/2026-1_kekka.pdf",
        "dayori_issue": "第86号（令和8年6月）",
        "dayori_url": "https://www.city.hirosaki.aomori.jp/gikai/dayori0806.pdf",
    },
    {
        "id": "r7_teireikai4",
        "session_name": "令和7年第4回定例会",
        "label": "2025年12月定例会（令和7年第4回定例会）",
        "ym": "2025-12",
        "kekka_url": "https://www.city.hirosaki.aomori.jp/gikai/2025-4_kekka.pdf",
        "dayori_issue": "第85号（令和8年3月）",
        "dayori_url": "https://www.city.hirosaki.aomori.jp/gikai/dayori0802.pdf",
    },
    {
        "id": "r7_teireikai3",
        "session_name": "令和7年第3回定例会",
        "label": "2025年9月定例会（令和7年第3回定例会）",
        "ym": "2025-09",
        "kekka_url": "https://www.city.hirosaki.aomori.jp/gikai/2025-3_kekka.pdf",
        "dayori_issue": "第84号（令和7年12月）",
        "dayori_url": "https://www.city.hirosaki.aomori.jp/gikai/dayori0712.pdf",
    },
    {
        "id": "r7_teireikai2",
        "session_name": "令和7年第2回定例会",
        "label": "2025年6月定例会（令和7年第2回定例会）",
        "ym": "2025-06",
        "kekka_url": "https://www.city.hirosaki.aomori.jp/gikai/2025-2_kekka.pdf",
        "dayori_issue": "第83号（令和7年9月）",
        "dayori_url": "https://www.city.hirosaki.aomori.jp/gikai/dayori0709.pdf",
    },
    {
        "id": "r7_teireikai1",
        "session_name": "令和7年第1回定例会",
        "label": "2025年3月定例会（令和7年第1回定例会）",
        "ym": "2025-03",
        "kekka_url": "https://www.city.hirosaki.aomori.jp/gikai/2025-1_kekka.pdf",
        "dayori_issue": "第82号（令和7年6月）",
        "dayori_url": "https://www.city.hirosaki.aomori.jp/gikai/dayori0706.pdf",
    },
    {
        "id": "r6_teireikai4",
        "session_name": "令和6年第4回定例会",
        "label": "2024年12月定例会（令和6年第4回定例会）",
        "ym": "2024-12",
        "kekka_url": "https://www.city.hirosaki.aomori.jp/gikai/2024-4_kekka.pdf",
        "dayori_issue": "第81号（令和7年3月）",
        "dayori_url": "https://www.city.hirosaki.aomori.jp/gikai/dayori0703.pdf",
    },
    {
        "id": "r6_teireikai3",
        "session_name": "令和6年第3回定例会",
        "label": "2024年9月定例会（令和6年第3回定例会）",
        "ym": "2024-09",
        "kekka_url": "https://www.city.hirosaki.aomori.jp/gikai/2024-3_kekka.pdf",
        "dayori_issue": "第80号（令和6年12月）",
        "dayori_url": "https://www.city.hirosaki.aomori.jp/gikai/dayori0612.pdf",
    },
    {
        "id": "r6_teireikai2",
        "session_name": "令和6年第2回定例会",
        "label": "2024年6月定例会（令和6年第2回定例会）",
        "ym": "2024-06",
        "kekka_url": "https://www.city.hirosaki.aomori.jp/gikai/2024-2_kekka.pdf",
        "dayori_issue": "第79号（令和6年9月）",
        "dayori_url": "https://www.city.hirosaki.aomori.jp/gikai/dayori0820.pdf",
    },
    {
        "id": "r6_teireikai1",
        "session_name": "令和6年第1回定例会",
        "label": "2024年3月定例会（令和6年第1回定例会）",
        "ym": "2024-03",
        "kekka_url": "https://www.city.hirosaki.aomori.jp/gikai/2024-1_kekka.pdf",
        "dayori_issue": "第78号（令和6年6月）",
        "dayori_url": "https://www.city.hirosaki.aomori.jp/gikai/dayori0606.pdf",
    },
    {
        "id": "r5_teireikai4",
        "session_name": "令和5年第4回定例会",
        "label": "2023年12月定例会（令和5年第4回定例会）",
        "ym": "2023-12",
        "kekka_url": "https://www.city.hirosaki.aomori.jp/gikai/2023-4_kekka.pdf",
        "dayori_issue": "第77号（令和6年3月）",
        "dayori_url": "https://www.city.hirosaki.aomori.jp/gikai/dayori0603.pdf",
    },
    {
        "id": "r5_teireikai3",
        "session_name": "令和5年第3回定例会",
        "label": "2023年9月定例会（令和5年第3回定例会）",
        "ym": "2023-09",
        "kekka_url": "https://www.city.hirosaki.aomori.jp/gikai/2023-3_kekka.pdf",
        "dayori_issue": "第76号（令和5年12月）",
        "dayori_url": "https://www.city.hirosaki.aomori.jp/gikai/dayori0512.pdf",
    },
    {
        "id": "r5_teireikai2",
        "session_name": "令和5年第2回定例会",
        "label": "2023年6月定例会（令和5年第2回定例会）",
        "ym": "2023-06",
        "kekka_url": "https://www.city.hirosaki.aomori.jp/gikai/2023-2_kekka.pdf",
        "dayori_issue": "第75号（令和5年9月）",
        "dayori_url": "https://www.city.hirosaki.aomori.jp/gikai/dayori0509.pdf",
    },
    {
        "id": "r5_rinjikai1",
        "session_name": "令和5年第1回臨時会",
        "label": "2023年5月臨時会（令和5年第1回臨時会）",
        "ym": "2023-05",
        "kekka_url": "https://www.city.hirosaki.aomori.jp/gikai/2023-1r_kekka.pdf",
        "dayori_issue": "第74号（令和5年6月）",
        "dayori_url": "https://www.city.hirosaki.aomori.jp/gikai/dayori0506.pdf",
    },
]


def clean_cell(val: str | None) -> str:
    if not val:
        return ""
    text = re.sub(r"\s+", "", val.replace("\n", ""))
    return text.strip()


def clean_title(val: str | None) -> str:
    if not val:
        return ""
    lines = [ln.strip() for ln in val.splitlines() if ln.strip()]
    title = "".join(lines)
    if title.startswith("和") and len(title) > 2 and title[1] in "０１２３４５６７８９0123456789":
        title = "令" + title
    return title


def download_cached(url: str, dest: Path, http: requests.Session) -> Path:
    if dest.exists() and dest.stat().st_size > 1000:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    resp = http.get(url, timeout=25)
    resp.raise_for_status()
    dest.write_bytes(resp.content)
    time.sleep(2)
    return dest


def parse_kekka_pdf(pdf_path: Path) -> list[dict[str, str]]:
    bills: list[dict[str, str]] = []
    current_category = "市長提出議案"

    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            # Detect category headings on this page with their y-positions
            words = page.extract_words() or []
            headings: list[tuple[float, str]] = []
            # Group words by top coordinate roughly
            lines_by_y: dict[int, list[dict[str, Any]]] = {}
            for w in words:
                y_key = round(w["top"] / 4) * 4
                lines_by_y.setdefault(y_key, []).append(w)
            for y_key in sorted(lines_by_y):
                line_text = "".join(w["text"] for w in sorted(lines_by_y[y_key], key=lambda x: x["x0"]))
                if line_text in {
                    "市長提出議案",
                    "議員提出議案",
                    "委員会提出議案",
                    "議員発議",
                    "発議案",
                    "請願",
                    "陳情",
                    "報告",
                    "諮問",
                    "選挙",
                }:
                    headings.append((float(y_key), line_text))

            tables = page.find_tables()
            for tbl in tables:
                t_top = tbl.bbox[1]
                for h_y, h_text in headings:
                    if h_y < t_top:
                        current_category = h_text

                rows = tbl.extract() or []
                for row in rows:
                    if not row or len(row) < 3:
                        continue
                    c0 = clean_cell(row[0])
                    c1 = clean_title(row[1])
                    c2 = clean_cell(row[2])
                    # Skip header rows
                    if c0 in ("番号", "議案番号", "受理番号") or c1 in ("件名", "件　名"):
                        continue
                    if not c0 and not c1:
                        continue
                    bills.append(
                        {
                            "category": current_category,
                            "number": c0,
                            "title": c1,
                            "result": c2,
                        }
                    )
    return bills


def main() -> None:
    cache_votes = Path("cache/votes")
    out_dir = Path("data/votes")
    out_dir.mkdir(parents=True, exist_ok=True)

    http = requests.Session()
    http.headers["User-Agent"] = USER_AGENT

    sessions_out: list[dict[str, Any]] = []
    total_bills = 0

    for sess in SESSIONS:
        kekka_file = cache_votes / f"{sess['id']}_kekka.pdf"
        download_cached(sess["kekka_url"], kekka_file, http)
        bills = parse_kekka_pdf(kekka_file)
        total_bills += len(bills)

        if not bills or any(not all(b.values()) for b in bills):
            raise ValueError(f"Incomplete voting results in {kekka_file}")
        print(f"[{sess['id']}] {sess['session_name']}: {len(bills)} bills")
        sessions_out.append(
            {
                **sess,
                "bills": bills,
            }
        )

    out_path = out_dir / "raw_bills.json"
    out_path.write_text(
        json.dumps({"sessions": sessions_out}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\nSaved {len(sessions_out)} sessions ({total_bills} bills) -> {out_path}")


if __name__ == "__main__":
    main()
