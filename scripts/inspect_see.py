"""Step 2 inspection script: inspect See.exe session expansion and 1 sample transcript page."""

from __future__ import annotations

import re
from urllib.parse import urljoin
from bs4 import BeautifulSoup

from kensaku_client import KensakuClient


def main() -> None:
    client = KensakuClient(cache_dir="cache/raw", min_interval=2.0)

    index_res = client.fetch("index.html")
    code = client.get_code()
    see_url = f"cgi-bin3/See.exe?Code={code}"
    top_res = client.fetch(see_url, referer=index_res.url)

    # Find latest Reiwa 8 regular session (定例会)
    top_soup = BeautifulSoup(top_res.text, "html.parser")
    sessions: list[str] = []
    for a in top_soup.find_all("a"):
        onclick = a.get("onclick") or ""
        m = re.search(r"treedepth\.value='([^']+)'", onclick)
        if m:
            val = m.group(1)
            if "定例会" in val:
                sessions.append(val)

    print(f"Found regular sessions in top tree: {sessions}")
    target_session = sessions[-1]  # Latest Reiwa 8 regular session
    print(f"Target session: {target_session!r}")

    print("\n=== 3. Expand target session via POST to See.exe ===")
    post_data = {
        "Code": code,
        "treedepth": target_session,
        "page": "",
        "fileName": "",
    }
    exp_res = client.fetch(
        "cgi-bin3/See.exe",
        method="POST",
        data=post_data,
        referer=top_res.url,
    )
    print(
        f"from_cache={exp_res.from_cache}, cache={exp_res.cache_path}, len={len(exp_res.text)}"
    )

    exp_soup = BeautifulSoup(exp_res.text, "html.parser")
    doc_links: list[dict[str, str]] = []
    for a in exp_soup.find_all("a"):
        href = a.get("href") or ""
        onclick = a.get("onclick") or ""
        text = a.get_text(" ", strip=True)
        if "fileName" in onclick or "See.exe" in href or "Get" in href or "page" in onclick or "号" in text or "目次" in text:
            print(f"  href={href!r} | onclick={onclick!r} | text={text!r}")
            doc_links.append({"href": href, "onclick": onclick, "text": text})

    # Inspect frames or forms if any
    for tag in exp_soup.find_all(["frame", "iframe"]):
        print(f"  <{tag.name}> src={tag.get('src')!r} name={tag.get('name')!r}")

    # Pick one sample document (prefer one with 第2号 or 第3号 or first fileName link)
    sample_link = None
    for item in doc_links:
        if "第2号" in item["text"] or "第3号" in item["text"]:
            sample_link = item
            break
    if not sample_link:
        for item in doc_links:
            if "fileName" in item["onclick"] or ("cgi-bin3/" in item["href"] and "See.exe?Code=" not in item["href"]):
                sample_link = item
                break

    if not sample_link:
        print("\nNo sample document link detected automatically. Dumping raw HTML snippet:")
        print(exp_res.text[:2500])
        return

    print(f"\n=== 4. Fetch 1 sample document: {sample_link} ===")
    onclick = sample_link["onclick"]
    href = sample_link["href"]
    fn_match = re.search(r"fileName\.value='([^']*)'", onclick)
    pg_match = re.search(r"page\.value='([^']*)'", onclick)
    td_match = re.search(r"treedepth\.value='([^']*)'", onclick)

    if fn_match:
        doc_post = {
            "Code": code,
            "treedepth": td_match.group(1) if td_match else target_session,
            "page": pg_match.group(1) if pg_match else "",
            "fileName": fn_match.group(1),
        }
        doc_res = client.fetch(
            "cgi-bin3/See.exe",
            method="POST",
            data=doc_post,
            referer=exp_res.url,
        )
    elif href and not href.startswith("javascript:"):
        doc_url = urljoin(exp_res.url, href)
        doc_res = client.fetch(doc_url, referer=exp_res.url)
    else:
        print("Unhandled link type.")
        return

    print(
        f"from_cache={doc_res.from_cache}, cache={doc_res.cache_path}, len={len(doc_res.text)}"
    )
    print("\n--- Sample ResultFrame HTML ---")
    print(doc_res.text[:2500])

    frame_soup = BeautifulSoup(doc_res.text, "html.parser")
    for frame in frame_soup.find_all(["frame", "iframe"]):
        src = frame.get("src")
        name = frame.get("name")
        if not src:
            continue
        frame_url = urljoin(doc_res.url, src)
        print(f"\n=== 5. Fetch frame name={name!r} url={frame_url} ===")
        f_res = client.fetch(frame_url, referer=doc_res.url)
        print(f"from_cache={f_res.from_cache}, cache={f_res.cache_path}, len={len(f_res.text)}")
        print(f_res.text[:2000])


if __name__ == "__main__":
    main()
