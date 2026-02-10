import json
import os
import re
from datetime import datetime
from typing import Dict, List, Optional

import requests

from .config import SEC_USER_AGENT

SEC_HEADERS = {"User-Agent": SEC_USER_AGENT}

COMPANY_TICKERS_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
ARCHIVES_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{filename}"


class SecClient:
    def __init__(self, cache_dir: str):
        self.cache_dir = cache_dir
        os.makedirs(cache_dir, exist_ok=True)

    def _get_json(self, url: str) -> Dict:
        resp = requests.get(url, headers=SEC_HEADERS, timeout=30)
        resp.raise_for_status()
        return resp.json()

    def load_company_tickers(self) -> Dict:
        cache_path = os.path.join(self.cache_dir, "company_tickers_exchange.json")
        if os.path.exists(cache_path):
            with open(cache_path, "r", encoding="utf-8") as f:
                return json.load(f)
        data = self._get_json(COMPANY_TICKERS_URL)
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        return data

    @staticmethod
    def _normalize_name(value: str) -> str:
        value = value.lower()
        value = re.sub(r"[^a-z0-9 ]", " ", value)
        value = re.sub(r"\b(incorporated|inc|corp|corporation|llc|ltd|plc|co|company)\b", " ", value)
        value = re.sub(r"\s+", " ", value)
        return value.strip()

    def find_cik(self, company_name: str, ticker: Optional[str] = None) -> Optional[str]:
        data = self.load_company_tickers()
        companies = data.get("data", [])
        ticker = ticker.upper().strip() if ticker else None
        name_norm = self._normalize_name(company_name)

        if ticker:
            for item in companies:
                if item[2].upper() == ticker:
                    return str(item[0]).zfill(10)

        # exact normalized match
        for item in companies:
            candidate = self._normalize_name(item[1])
            if candidate == name_norm:
                return str(item[0]).zfill(10)

        # fuzzy match fallback
        best_score = 0.0
        best_cik = None
        for item in companies:
            candidate = self._normalize_name(item[1])
            if not candidate:
                continue
            score = self._similarity(name_norm, candidate)
            if score > best_score:
                best_score = score
                best_cik = str(item[0]).zfill(10)

        if best_score >= 0.88:
            return best_cik
        return None

    @staticmethod
    def _similarity(a: str, b: str) -> float:
        # lightweight token overlap + sequence similarity
        if not a or not b:
            return 0.0
        a_set = set(a.split())
        b_set = set(b.split())
        if not a_set or not b_set:
            return 0.0
        jaccard = len(a_set & b_set) / max(1, len(a_set | b_set))
        if jaccard >= 0.9:
            return jaccard
        # fallback to character-level similarity
        from difflib import SequenceMatcher

        return max(jaccard, SequenceMatcher(None, a, b).ratio())

    def get_submissions(self, cik: str) -> Dict:
        url = SUBMISSIONS_URL.format(cik=cik)
        return self._get_json(url)

    def list_recent_filings(
        self,
        submissions: Dict,
        forms: List[str],
        years_back: int,
        max_filings: int,
    ) -> List[Dict]:
        recent = submissions.get("filings", {}).get("recent", {})
        filings = []
        if not recent:
            return filings

        now_year = datetime.utcnow().year
        for idx, form in enumerate(recent.get("form", [])):
            filing_date = recent.get("filingDate", [""])[idx]
            if not filing_date:
                continue
            filing_year = int(filing_date.split("-")[0])
            if now_year - filing_year > years_back:
                continue
            if form not in forms:
                continue
            filings.append(
                {
                    "form": form,
                    "filingDate": filing_date,
                    "accessionNumber": recent.get("accessionNumber", [""])[idx],
                    "primaryDocument": recent.get("primaryDocument", [""])[idx],
                }
            )
            if len(filings) >= max_filings:
                break
        return filings

    def build_filing_url(self, cik: str, accession: str, filename: str) -> str:
        accession_clean = accession.replace("-", "")
        return ARCHIVES_URL.format(cik=int(cik), accession=accession_clean, filename=filename)
