import os
from datetime import datetime
from typing import Optional, Dict, Tuple

import requests

from .text_extract import extract_text_from_pdf, extract_text_from_html


def download_file(url: str, dest_path: str, timeout: int = 30) -> str:
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    resp = requests.get(url, timeout=timeout)
    resp.raise_for_status()
    with open(dest_path, "wb") as f:
        f.write(resp.content)
    return dest_path


def download_file_cached(
    url: str,
    dest_path: str,
    cache: Dict,
    timeout: int = 30,
) -> Tuple[str, Dict]:
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)

    headers = {}
    entry = cache.get(url, {})
    if entry.get("etag"):
        headers["If-None-Match"] = entry["etag"]
    if entry.get("last_modified"):
        headers["If-Modified-Since"] = entry["last_modified"]

    resp = requests.get(url, headers=headers, timeout=timeout)
    if resp.status_code == 304 and entry.get("path") and os.path.exists(entry["path"]):
        return entry["path"], cache

    resp.raise_for_status()
    with open(dest_path, "wb") as f:
        f.write(resp.content)

    cache[url] = {
        "path": dest_path,
        "etag": resp.headers.get("ETag"),
        "last_modified": resp.headers.get("Last-Modified"),
        "fetched_at": datetime.utcnow().isoformat() + "Z",
    }
    return dest_path, cache


def extract_text_from_file(file_path: str) -> Optional[str]:
    lower = file_path.lower()
    with open(file_path, "rb") as f:
        content = f.read()

    if lower.endswith(".pdf"):
        return extract_text_from_pdf(content)
    if lower.endswith(".htm") or lower.endswith(".html"):
        return extract_text_from_html(content)
    return None
