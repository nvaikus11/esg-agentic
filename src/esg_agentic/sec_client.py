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

    def find_cik(self, company_name: str, ticker: Optional[str] = None) -> Optional[str]:
        data = self.load_company_tickers()
        companies = data.get("data", [])
        ticker = ticker.upper().strip() if ticker else None
        name_norm = re.sub(r"[^a-z0-9]", "", company_name.lower())

        if ticker:
            for item in companies:
                if item[2].upper() == ticker:
                    return str(item[0]).zfill(10)

        best_match = None
        for item in companies:
            candidate = re.sub(r"[^a-z0-9]", "", item[1].lower())
            if candidate == name_norm:
                best_match = str(item[0]).zfill(10)
                break

        return best_match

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
