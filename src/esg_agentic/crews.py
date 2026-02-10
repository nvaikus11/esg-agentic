import os
from typing import List, Dict

from crewai import Agent, Task, Crew, Process
from crewai import LLM

from .config import RATING_GUIDE, RUBRIC_GUIDE


def _truncate(text: str, max_chars: int = 12000) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "\n[TRUNCATED]"


def build_crew(company_name: str, doc_summaries: List[Dict]) -> Crew:
    openai_key = os.getenv("OPENAI_API_KEY")
    llm = LLM(model="openai/gpt-4o-mini", temperature=0.2, api_key=openai_key)

    manager = Agent(
        role="Orchestrator",
        goal="Delegate tasks and ensure final ESG rating is consistent and well-supported.",
        backstory="Experienced ESG program manager and auditor.",
        allow_delegation=True,
        llm=llm,
    )

    researcher = Agent(
        role="ESG Researcher",
        goal="Synthesize public ESG documents and identify key evidence.",
        backstory="Specialist in sustainability reporting and SEC disclosures.",
        llm=llm,
    )

    analyst = Agent(
        role="ESG Analyst",
        goal="Provide an initial ESG rating and summary based on evidence.",
        backstory="Analyst skilled in ESG scoring and materiality mapping.",
        llm=llm,
    )

    reviewer = Agent(
        role="ESG Reviewer",
        goal="Validate the initial assessment and provide final rating with improvements.",
        backstory="Independent ESG reviewer with governance and risk expertise.",
        llm=llm,
    )

    doc_context = "\n\n".join(
        [
            "Doc ID: {doc_id}\nTitle: {title}\nURL: {url}\nExcerpt: {excerpt}".format(
                doc_id=d.get("doc_id"),
                title=d.get("title"),
                url=d.get("url"),
                excerpt=d.get("excerpt"),
            )
            for d in doc_summaries
        ]
    )
    doc_context = _truncate(doc_context)

    research_task = Task(
        description=(
            f"Review ESG-related documents for {company_name}.\n"
            "Create a concise research brief with key ESG evidence,"
            " missing data, and notable risks or controversies if mentioned.\n\n"
            "Document excerpts (cite as [Doc ID]):\n"
            f"{doc_context}\n\n"
            "Return a JSON object with keys: key_evidence (list), gaps (list), risks (list),"
            "brief (string), and citations (list of {doc_id, claim})."
        ),
        expected_output="JSON research brief with evidence, gaps, risks, and citations.",
        agent=researcher,
    )

    initial_rating_task = Task(
        description=(
            f"Using the research brief, provide an initial ESG rating for {company_name}.\n"
            "You must score E, S, G and compute a weighted score per rubric.\n"
            f"Rubric:\n{RUBRIC_GUIDE}\n"
            f"Use this rating guide as reference:\n{RATING_GUIDE}\n"
            "Return a JSON object with keys: initial_rating, weighted_score,"
            "e_score, s_score, g_score, summary, strengths (list), weaknesses (list),"
            "evidence (list of {doc_id, claim}), assumptions (list), and confidence (0-100)."
        ),
        expected_output="JSON initial assessment with E/S/G scores, weighted score, rating, evidence, and confidence.",
        agent=analyst,
    )

    final_rating_task = Task(
        description=(
            f"Validate the initial assessment for {company_name} and provide a final ESG rating.\n"
            "Re-evaluate E/S/G scores if needed, and confirm or adjust the rating.\n"
            f"Rubric:\n{RUBRIC_GUIDE}\n"
            "Return a JSON object with keys: final_rating, weighted_score, e_score, s_score, g_score,"
            "rationale, rating_meaning, improvement_actions (list), differences_from_initial,"
            "citations (list of {doc_id, claim}), and confidence (0-100)."
        ),
        expected_output="JSON final assessment with rating, rationale, citations, and confidence.",
        agent=reviewer,
    )

    crew = Crew(
        agents=[researcher, analyst, reviewer],
        tasks=[research_task, initial_rating_task, final_rating_task],
        process=Process.hierarchical,
        manager_agent=manager,
    )

    return crew
