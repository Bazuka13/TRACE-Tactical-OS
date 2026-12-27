# tracecore/insights/__init__.py
"""Findings and the written match summary (plan §5.3).

Rules turn the exact analytics, the win-probability swings and the threat report into findings
(`findings.match_findings`); the summary is written from the most important ones by a plain template
(`summary.template_summary`), optionally rephrased by an LLM that may not add anything (`summary.summarize`).
"""
from tracecore.insights.findings import Finding, match_findings
from tracecore.insights.summary import numbers_ok, summarize, template_summary

__all__ = ['Finding', 'match_findings', 'numbers_ok', 'summarize', 'template_summary']
