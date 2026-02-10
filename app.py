import os
from datetime import datetime

import streamlit as st
from dotenv import load_dotenv

from src.esg_agentic.pipeline import run_pipeline


load_dotenv()

st.set_page_config(page_title="ESG Agentic Research", layout="wide")

st.title("ESG Agentic Research (crewAI)")

with st.sidebar:
    st.header("Inputs")
    company_name = st.text_input("Company name", placeholder="e.g., Microsoft")
    ticker = st.text_input("Ticker (optional)", placeholder="e.g., MSFT")
    max_sec_filings = st.slider("Max SEC filings", min_value=1, max_value=20, value=8)
    max_web_docs = st.slider("Max web docs", min_value=1, max_value=20, value=8)
    years_back = st.slider("Years back", min_value=1, max_value=10, value=5)
    run_btn = st.button("Run Research")

st.markdown(
    """
Enter a company name (and optionally a ticker) to retrieve ESG-related public documents, then have
multiple agents assess and produce a final ESG rating (AAA–CCC) with rationale and improvement steps.
"""
)

if run_btn:
    if not company_name.strip():
        st.error("Please enter a company name.")
        st.stop()

    run_id = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    output_dir = os.path.join("data", f"{company_name.strip().replace(' ', '_')}_{run_id}")

    with st.status("Running ESG research and rating pipeline...", expanded=True) as status:
        result = run_pipeline(
            company_name=company_name.strip(),
            ticker=ticker.strip() or None,
            output_dir=output_dir,
            max_sec_filings=max_sec_filings,
            max_web_docs=max_web_docs,
            years_back=years_back,
            status_callback=lambda msg: status.write(msg),
        )
        status.update(label="Done", state="complete")

    st.subheader("Final Rating")
    st.write(result.get("final_rating", "N/A"))

    st.subheader("Confidence")
    st.write(result.get("confidence", ""))

    st.subheader("Why This Rating")
    st.write(result.get("final_rationale", ""))

    st.subheader("What The Rating Means")
    st.write(result.get("rating_meaning", ""))

    st.subheader("How The Company Can Improve")
    improvements = result.get("improvement_actions", [])
    if isinstance(improvements, list):
        for item in improvements:
            st.write(f"- {item}")
    else:
        st.write(improvements)

    st.subheader("Initial Analyst Summary")
    st.write(result.get("initial_summary", ""))

    st.subheader("Artifacts")
    st.write({
        "output_dir": result.get("output_dir"),
        "doc_index": result.get("doc_index_path"),
        "research_brief": result.get("research_brief_path"),
        "initial_assessment": result.get("initial_assessment_path"),
        "final_assessment": result.get("final_assessment_path"),
        "output_report": result.get("output_report_path"),
    })
