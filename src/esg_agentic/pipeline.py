import json
import os
import re
from datetime import datetime
from typing import Dict, List, Optional, Callable, Tuple

import requests
from jsonschema import validate, ValidationError
from openai import OpenAI
from rank_bm25 import BM25Okapi

from .config import DATA_ROOT, RATING_GUIDE
from .crews import build_crew
from .downloader import download_file_cached, extract_text_from_file
from .sec_client import SecClient
from .text_extract import extract_text_from_url
from .web_search import serper_search


def _safe_name(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "_", value)[:120]


def _write_text(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def _summarize_excerpt(text: str, max_chars: int = 1200) -> str:
    if not text:
        return ""
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_chars]


def _normalize_key(title: Optional[str], url: Optional[str]) -> str:
    title = title or ""
    url = url or ""
    key = f"{title}::{url}".lower()
    key = re.sub(r"\s+", " ", key)
    return key.strip()


def _tokenize(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def _rank_documents(doc_index: List[Dict], company_name: str) -> List[Dict]:
    if not doc_index:
        return doc_index

    corpus = [
        _tokenize(f"{d.get('title', '')} {d.get('excerpt', '')}")
        for d in doc_index
    ]

    query_terms = _tokenize(
        f"{company_name} esg sustainability climate emissions energy water waste safety labor diversity "
        "governance ethics compliance board reporting supply chain human rights"
    )

    bm25 = BM25Okapi(corpus)
    scores = bm25.get_scores(query_terms)

    ranked = []
    for doc, score in zip(doc_index, scores):
        enriched = dict(doc)
        enriched["relevance_score"] = float(score)
        ranked.append(enriched)

    ranked.sort(key=lambda x: x.get("relevance_score", 0.0), reverse=True)
    return ranked


def _parse_json_maybe(text: str) -> Dict:
    if not text:
        return {}
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            return {}
    return {}


def _validate_json(data: Dict, schema: Dict) -> bool:
    try:
        validate(instance=data, schema=schema)
    except ValidationError:
        return False
    return True


def _repair_json_with_llm(raw_text: str, schema: Dict) -> Dict:
    client = OpenAI()
    response = client.responses.create(
        model="gpt-4o-mini",
        input=[
            {
                "role": "system",
                "content": "You are a JSON repair assistant. Return only valid JSON.",
            },
            {
                "role": "user",
                "content": (
                    "Repair or reconstruct valid JSON that matches this schema. "
                    "If a field is missing, infer it from the text or leave it empty. "
                    "Return only JSON.\n\n"
                    f"Schema: {json.dumps(schema)}\n\n"
                    f"Text: {raw_text}"
                ),
            },
        ],
    )
    text = response.output_text.strip()
    return _parse_json_maybe(text)


def _parse_and_validate(raw_text: str, schema: Dict, max_retries: int = 2) -> Tuple[Dict, bool]:
    data = _parse_json_maybe(raw_text)
    if _validate_json(data, schema):
        return data, True

    for _ in range(max_retries):
        data = _repair_json_with_llm(raw_text, schema)
        if _validate_json(data, schema):
            return data, True

    return data if isinstance(data, dict) else {}, False


def _confidence_score(doc_index: List[Dict]) -> int:
    if not doc_index:
        return 10
    sec_docs = sum(1 for d in doc_index if d.get("source") == "SEC")
    web_docs = sum(1 for d in doc_index if d.get("source") == "WEB")
    base = min(70, len(doc_index) * 6)
    coverage = min(20, (sec_docs * 6) + (web_docs * 2))
    return min(95, base + coverage)


def run_pipeline(
    company_name: str,
    ticker: Optional[str],
    output_dir: str,
    max_sec_filings: int,
    max_web_docs: int,
    years_back: int,
    status_callback: Optional[Callable[[str], None]] = None,
) -> Dict:
    def log(msg: str) -> None:
        if status_callback:
            status_callback(msg)

    os.makedirs(output_dir, exist_ok=True)

    doc_index: List[Dict] = []
    seen_docs = set()
    sec_cache = os.path.join(output_dir, "sec_cache")
    sec_client = SecClient(cache_dir=sec_cache)

    url_cache_path = os.path.join(output_dir, "url_cache.json")
    if os.path.exists(url_cache_path):
        with open(url_cache_path, "r", encoding="utf-8") as f:
            url_cache = json.load(f)
    else:
        url_cache = {}

    log("Looking up SEC CIK...")
    cik = sec_client.find_cik(company_name=company_name, ticker=ticker)
    if cik:
        log(f"Found CIK: {cik}")
        submissions = sec_client.get_submissions(cik)
        filings = sec_client.list_recent_filings(
            submissions,
            forms=["10-K", "10-Q", "8-K", "20-F", "6-K"],
            years_back=years_back,
            max_filings=max_sec_filings,
        )
        log(f"Found {len(filings)} SEC filings")
        for filing in filings:
            try:
                accession = filing["accessionNumber"]
                primary = filing["primaryDocument"]
                url = sec_client.build_filing_url(cik, accession, primary)
                title = f"{filing['form']} {filing['filingDate']}"
                key = _normalize_key(title, url)
                if key in seen_docs:
                    continue
                seen_docs.add(key)
                file_name = _safe_name(f"SEC_{filing['form']}_{accession}_{primary}")
                raw_path = os.path.join(output_dir, "raw", f"{file_name}")
                raw_path, url_cache = download_file_cached(url, raw_path, url_cache)
                text = extract_text_from_file(raw_path) or ""
                text_path = os.path.join(output_dir, "text", f"{file_name}.txt")
                _write_text(text_path, text)
                doc_index.append(
                    {
                        "source": "SEC",
                        "title": title,
                        "url": url,
                        "raw_path": raw_path,
                        "text_path": text_path,
                        "excerpt": _summarize_excerpt(text),
                    }
                )
            except requests.HTTPError:
                continue
    else:
        log("No CIK found; skipping SEC filings.")

    log("Searching the web for ESG documents...")
    queries = [
        f"{company_name} sustainability report filetype:pdf",
        f"{company_name} ESG report filetype:pdf",
        f"{company_name} CSR report filetype:pdf",
        f"{company_name} climate report filetype:pdf",
        f"{company_name} TCFD report filetype:pdf",
    ]

    web_results = []
    for q in queries:
        if len(web_results) >= max_web_docs:
            break
        try:
            web_results.extend(serper_search(q, num=5))
        except Exception:
            continue

    for item in web_results:
        if len(doc_index) >= max_web_docs + max_sec_filings:
            break
        url = item.get("link")
        title = item.get("title")
        if not url:
            continue
        key = _normalize_key(title, url)
        if key in seen_docs:
            continue
        seen_docs.add(key)

        try:
            file_name = _safe_name(title or os.path.basename(url))
            raw_path = os.path.join(output_dir, "raw", file_name)
            raw_path, url_cache = download_file_cached(url, raw_path, url_cache)
            text = extract_text_from_file(raw_path)
            if text is None:
                text = extract_text_from_url(url) or ""
            text_path = os.path.join(output_dir, "text", f"{file_name}.txt")
            _write_text(text_path, text)
            doc_index.append(
                {
                    "source": "WEB",
                    "title": title,
                    "url": url,
                    "raw_path": raw_path,
                    "text_path": text_path,
                    "excerpt": _summarize_excerpt(text),
                }
            )
        except Exception:
            continue

    with open(url_cache_path, "w", encoding="utf-8") as f:
        json.dump(url_cache, f, indent=2)

    doc_index = _rank_documents(doc_index, company_name)
    for idx, doc in enumerate(doc_index, start=1):
        doc["doc_id"] = f"D{idx:02d}"

    doc_index_path = os.path.join(output_dir, "doc_index.json")
    with open(doc_index_path, "w", encoding="utf-8") as f:
        json.dump(doc_index, f, indent=2)

    doc_summaries = doc_index[: min(len(doc_index), 12)]
    if not doc_summaries:
        doc_summaries = [{"doc_id": "D00", "title": "No documents", "url": "", "excerpt": ""}]

    log("Running crewAI for research and rating...")
    crew = build_crew(company_name=company_name, doc_summaries=doc_summaries)
    _ = crew.kickoff()

    research_brief = crew.tasks[0].output if crew.tasks else None
    initial_assessment = crew.tasks[1].output if len(crew.tasks) > 1 else None
    final_assessment = crew.tasks[2].output if len(crew.tasks) > 2 else None

    research_schema = {
        "type": "object",
        "required": ["key_evidence", "gaps", "risks", "brief", "citations"],
        "properties": {
            "key_evidence": {"type": "array", "items": {"type": "string"}},
            "gaps": {"type": "array", "items": {"type": "string"}},
            "risks": {"type": "array", "items": {"type": "string"}},
            "brief": {"type": "string"},
            "citations": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "doc_id": {"type": "string"},
                        "claim": {"type": "string"},
                    },
                    "required": ["doc_id", "claim"],
                },
            },
        },
    }
    initial_schema = {
        "type": "object",
        "required": [
            "initial_rating",
            "weighted_score",
            "e_score",
            "s_score",
            "g_score",
            "summary",
            "strengths",
            "weaknesses",
            "evidence",
            "assumptions",
            "confidence",
        ],
        "properties": {
            "initial_rating": {"type": "string"},
            "weighted_score": {"type": "number"},
            "e_score": {"type": "number"},
            "s_score": {"type": "number"},
            "g_score": {"type": "number"},
            "summary": {"type": "string"},
            "strengths": {"type": "array", "items": {"type": "string"}},
            "weaknesses": {"type": "array", "items": {"type": "string"}},
            "evidence": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "doc_id": {"type": "string"},
                        "claim": {"type": "string"},
                    },
                    "required": ["doc_id", "claim"],
                },
            },
            "assumptions": {"type": "array", "items": {"type": "string"}},
            "confidence": {"type": "number"},
        },
    }
    final_schema = {
        "type": "object",
        "required": [
            "final_rating",
            "weighted_score",
            "e_score",
            "s_score",
            "g_score",
            "rationale",
            "rating_meaning",
            "improvement_actions",
            "differences_from_initial",
            "citations",
            "confidence",
        ],
        "properties": {
            "final_rating": {"type": "string"},
            "weighted_score": {"type": "number"},
            "e_score": {"type": "number"},
            "s_score": {"type": "number"},
            "g_score": {"type": "number"},
            "rationale": {"type": "string"},
            "rating_meaning": {"type": "string"},
            "improvement_actions": {"type": "array", "items": {"type": "string"}},
            "differences_from_initial": {"type": "string"},
            "citations": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "doc_id": {"type": "string"},
                        "claim": {"type": "string"},
                    },
                    "required": ["doc_id", "claim"],
                },
            },
            "confidence": {"type": "number"},
        },
    }

    research_json, _ = _parse_and_validate(str(research_brief), research_schema)
    initial_json, _ = _parse_and_validate(str(initial_assessment), initial_schema)
    final_json, _ = _parse_and_validate(str(final_assessment), final_schema)

    computed_confidence = _confidence_score(doc_index)
    initial_json.setdefault("confidence", computed_confidence)
    final_json.setdefault("confidence", computed_confidence)

    research_brief_path = os.path.join(output_dir, "research_brief.json")
    initial_assessment_path = os.path.join(output_dir, "initial_assessment.json")
    final_assessment_path = os.path.join(output_dir, "final_assessment.json")

    _write_text(research_brief_path, json.dumps(research_json, indent=2))
    _write_text(initial_assessment_path, json.dumps(initial_json, indent=2))
    _write_text(final_assessment_path, json.dumps(final_json, indent=2))

    output_report = {
        "company": company_name,
        "ticker": ticker,
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "documents": doc_index,
        "research_brief": research_json,
        "initial_assessment": initial_json,
        "final_assessment": final_json,
        "rating_guide": RATING_GUIDE,
    }
    output_report_path = os.path.join(output_dir, "output_report.json")
    with open(output_report_path, "w", encoding="utf-8") as f:
        json.dump(output_report, f, indent=2)

    return {
        "output_dir": output_dir,
        "doc_index_path": doc_index_path,
        "research_brief_path": research_brief_path,
        "initial_assessment_path": initial_assessment_path,
        "final_assessment_path": final_assessment_path,
        "output_report_path": output_report_path,
        "initial_summary": initial_json.get("summary", str(initial_assessment)),
        "final_rating": final_json.get("final_rating", str(final_assessment)),
        "final_rationale": final_json.get("rationale", str(final_assessment)),
        "rating_meaning": final_json.get("rating_meaning", ""),
        "improvement_actions": final_json.get("improvement_actions", []),
        "confidence": final_json.get("confidence", computed_confidence),
        "rating_guide": RATING_GUIDE,
    }
