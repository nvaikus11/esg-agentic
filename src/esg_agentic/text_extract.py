import io
from typing import Optional

import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader
import trafilatura


def extract_text_from_pdf(content: bytes) -> str:
    reader = PdfReader(io.BytesIO(content))
    pages = [page.extract_text() or "" for page in reader.pages]
    return "\n".join(pages).strip()


def extract_text_from_html(content: bytes) -> str:
    downloaded = trafilatura.extract(content)
    if downloaded:
        return downloaded.strip()

    soup = BeautifulSoup(content, "html.parser")
    text = soup.get_text(separator="\n")
    return "\n".join([line.strip() for line in text.splitlines() if line.strip()])


def extract_text_from_url(url: str, timeout: int = 30) -> Optional[str]:
    resp = requests.get(url, timeout=timeout)
    resp.raise_for_status()
    content_type = resp.headers.get("Content-Type", "").lower()
    if "pdf" in content_type or url.lower().endswith(".pdf"):
        return extract_text_from_pdf(resp.content)
    return extract_text_from_html(resp.content)
