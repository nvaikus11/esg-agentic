# ESG Agentic Research (crewAI + Streamlit)

This project builds an agentic ESG research system that:
- Accepts a company name/ticker
- Pulls SEC filings and ESG-related public documents
- Downloads raw files + extracts text into a structured folder
- Runs a multi-agent crewAI pipeline to produce an ESG rating (AAA–CCC)

## Quick Start

1. Create a virtual environment and install dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2. Configure environment variables:

```bash
cp .env.example .env
```

Required:
- `OPENAI_API_KEY`
- `SERPER_API_KEY` (for web search)
- `SEC_USER_AGENT` (per SEC requirements)

3. Run Streamlit:

```bash
streamlit run app.py
```

## Output Structure

Each run creates a folder under `data/`:

```
data/<company>_<timestamp>/
  raw/   # downloaded PDFs/HTML
  text/  # extracted text
  doc_index.json
  research_brief.json
  initial_assessment.json
  final_assessment.json
  output_report.json
  url_cache.json
```

`output_report.json` aggregates the documents, research brief, and final rating into a structured JSON report.

## Enhancements

- **Rubric scoring**: E/S/G scores (0–100) with weighted rating mapping.
- **Document deduplication**: Based on normalized title+URL.
- **Relevance ranking**: BM25 scores used to select top documents for agent context.
- **Caching**: Uses ETag / Last-Modified where available to avoid re-downloading unchanged files.
- **JSON validation**: Outputs are validated against a schema with LLM-based repair attempts.

## Notes

- The SEC APIs require a descriptive `User-Agent` header.
- Web search uses Serper (Google Search API) to locate ESG/Sustainability reports.
- The crewAI pipeline uses a hierarchical process with an Orchestrator agent.

## Hugging Face Spaces (Streamlit)

1. Create a new Space (Streamlit).
2. Add this repo.
3. Set `OPENAI_API_KEY`, `SERPER_API_KEY`, and `SEC_USER_AGENT` in Space Secrets.
4. Ensure `requirements.txt` is present.

