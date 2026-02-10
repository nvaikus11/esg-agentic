import os

DATA_ROOT = os.getenv("ESG_DATA_ROOT", "data")
SEC_USER_AGENT = os.getenv(
    "SEC_USER_AGENT",
    "ESGAgenticResearch/1.0 (contact: youremail@example.com)",
)

RATING_SCALE = ["AAA", "AA", "A", "BBB", "BB", "B", "CCC"]

RATING_GUIDE = """
AAA: Best-in-class ESG governance, transparent metrics, verified targets, strong track record.
AA: Very strong ESG programs, minor gaps in disclosure or execution.
A: Solid ESG initiatives and reporting, moderate gaps or uneven performance.
BBB: Adequate ESG efforts, partial coverage, several material gaps.
BB: Limited ESG execution, inconsistent reporting, material risks unmanaged.
B: Weak ESG governance, poor disclosure, high material risk.
CCC: Minimal ESG programs, significant controversies or lack of transparency.
"""

RUBRIC_GUIDE = """
Score E, S, G separately on 0-100, with evidence.
Weights: E 40%, S 30%, G 30%.
Compute weighted score = 0.4*E + 0.3*S + 0.3*G.
Map weighted score to rating:
  90-100 => AAA
  80-89  => AA
  70-79  => A
  60-69  => BBB
  50-59  => BB
  40-49  => B
  0-39   => CCC
You must explain gaps, data limitations, and cite evidence snippets.
"""
