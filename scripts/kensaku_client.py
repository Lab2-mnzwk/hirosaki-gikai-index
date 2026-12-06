"""Polite HTTP client with rate limiting and local disk cache for kensakusystem.jp/hirosaki."""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import requests

BASE_URL = "https://www.kensakusystem.jp/hirosaki/"
DEFAULT_USER_AGENT = (
    "hirosaki-council-note/0.1 (unofficial civic archive PoC; polite rate-limited fetcher)"
)


@dataclass
class FetchResult:
    url: str
    raw_bytes: bytes
    text: str
    from_cache: bool
    cache_path: Path
    status_code: int


class KensakuClient:
    """Rate-limited, locally cached client for Hirosaki City Council kensakusystem.jp."""

    def __init__(
        self,
        cache_dir: Path | str = "cache/raw",
        min_interval: float = 2.0,
        timeout: float = 20.0,
        user_agent: str = DEFAULT_USER_AGENT,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.min_interval = min_interval
        self.timeout = timeout
        self._last_request_time = 0.0
        self._code: str | None = None

        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "ja,en;q=0.5",
            }
        )

    @staticmethod
    def decode_cp932(raw: bytes) -> str:
        return raw.decode("cp932", errors="replace")

    @staticmethod
    def _normalize_url_for_cache(url: str) -> str:
        parts = urlsplit(url)
        query_pairs = parse_qsl(parts.query, keep_blank_values=True)
        normalized_pairs = [
            (k, "<CODE>" if k.lower() == "code" else v) for k, v in query_pairs
        ]
        normalized_query = urlencode(normalized_pairs)
        return urlunsplit((parts.scheme, parts.netloc, parts.path, normalized_query, ""))

    @staticmethod
    def _normalize_data_for_cache(
        data: dict[str, str] | list[tuple[str, str]] | None,
    ) -> list[tuple[str, str]] | None:
        if data is None:
            return None
        pairs = list(data.items()) if isinstance(data, dict) else list(data)
        normalized = [
            (k, "<CODE>" if k.lower() == "code" else v) for k, v in pairs
        ]
        return sorted(normalized)

    def _cache_key(
        self,
        method: str,
        url: str,
        data: dict[str, str] | list[tuple[str, str]] | None,
    ) -> str:
        payload = {
            "method": method.upper(),
            "url": self._normalize_url_for_cache(url),
            "data": self._normalize_data_for_cache(data),
        }
        serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:24]

    def _wait_if_needed(self) -> None:
        if self._last_request_time <= 0:
            return
        elapsed = time.monotonic() - self._last_request_time
        remaining = self.min_interval - elapsed
        if remaining > 0:
            time.sleep(remaining)

    def fetch(
        self,
        url_or_path: str,
        *,
        method: str = "GET",
        data: dict[str, str] | list[tuple[str, str]] | None = None,
        use_cache: bool = True,
        referer: str | None = None,
    ) -> FetchResult:
        url = urljoin(BASE_URL, url_or_path)
        key = self._cache_key(method, url, data)
        bin_path = self.cache_dir / f"{key}.bin"
        meta_path = self.cache_dir / f"{key}.meta.json"

        if use_cache and bin_path.exists():
            raw = bin_path.read_bytes()
            status_code = 200
            if meta_path.exists():
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    status_code = int(meta.get("status_code", 200))
                except (OSError, ValueError):
                    pass
            return FetchResult(
                url=url,
                raw_bytes=raw,
                text=self.decode_cp932(raw),
                from_cache=True,
                cache_path=bin_path,
                status_code=status_code,
            )

        self._wait_if_needed()
        headers: dict[str, str] = {}
        if referer:
            headers["Referer"] = referer

        if method.upper() == "POST":
            # kensakusystem.jp expects cp932-encoded form values
            encoded_body = (
                urlencode(data, encoding="cp932").encode("ascii") if data else b""
            )
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            resp = self.session.post(
                url, data=encoded_body, headers=headers, timeout=self.timeout
            )
        else:
            resp = self.session.get(url, headers=headers, timeout=self.timeout)

        self._last_request_time = time.monotonic()
        resp.raise_for_status()
        raw = resp.content

        bin_path.write_bytes(raw)
        meta: dict[str, Any] = {
            "method": method.upper(),
            "url": url,
            "normalized_url": self._normalize_url_for_cache(url),
            "data": data,
            "status_code": resp.status_code,
            "content_type": resp.headers.get("Content-Type", ""),
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "byte_length": len(raw),
        }
        meta_path.write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        return FetchResult(
            url=url,
            raw_bytes=raw,
            text=self.decode_cp932(raw),
            from_cache=False,
            cache_path=bin_path,
            status_code=resp.status_code,
        )

    def get_code(self, force_refresh: bool = False) -> str:
        if self._code and not force_refresh:
            return self._code

        res = self.fetch("index.html", use_cache=not force_refresh)
        match = re.search(r"Code=([A-Za-z0-9_-]+)", res.text)
        if not match:
            raise RuntimeError(
                f"Could not find Code= parameter in {res.url} (cache: {res.cache_path})"
            )
        self._code = match.group(1)
        return self._code
