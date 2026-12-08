"""Observation wording. Deterministic by default; optional LLM polish with a numeric guardrail.

The LLM never decides *whether* something is a discrepancy (the rules did that). It only
rewrites an already-evidenced finding into officer-ready prose, and its output is rejected
if it contains any number that is not present in the finding's own text.
"""
from __future__ import annotations

import json
import os
import re
from typing import List

from .models import Finding

_NUM = re.compile(r"\d+(?:[.,+]\d+)*")


def officer_text(f: Finding) -> str:
    """Deterministic, fully traceable observation text."""
    src = "; ".join(f"{e.doc} p.{e.page} ({e.where})" for e in f.evidence[:4])
    parts = [f"{f.title}.", f.detail]
    if f.requirement:
        parts.append(f"Requirement relied upon: {f.requirement}.")
    if src:
        parts.append(f"Source: {src}.")
    if f.action:
        parts.append(f"Suggested action: {f.action}")
    return " ".join(p.strip() for p in parts if p)


def _numbers(text: str) -> set:
    return set(_NUM.findall(text))


def _source_text(f: Finding) -> str:
    return " ".join([f.title, f.detail, f.requirement, f.action] +
                    [f"{e.doc} {e.page} {e.where} {e.value}" for e in f.evidence])


def polish_with_llm(findings: List[Finding], model: str | None = None) -> dict:
    """Rewrite each finding's text using the Anthropic API if ANTHROPIC_API_KEY is set.

    Returns {finding.id: text}. Falls back to officer_text() per finding on any failure
    or if the guardrail rejects the output.
    """
    out = {f.id: officer_text(f) for f in findings}
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return out
    try:
        import anthropic
    except ImportError:
        return out
    client = anthropic.Anthropic()
    model = model or os.environ.get("DPR_LLM_MODEL", "claude-sonnet-5-5")
    system = ("You draft review observations for NHAI appraisal officers. Use ONLY the facts in the JSON. "
              "Do not add numbers, clauses, or causes that are not in the JSON. Write 2-3 plain sentences: "
              "what was found, where (document/page), what requirement it conflicts with, and the suggested "
              "action. State that it is machine-generated and for officer review.")
    for f in findings:
        try:
            msg = client.messages.create(
                model=model, max_tokens=300, system=system,
                messages=[{"role": "user", "content": json.dumps(f.to_dict(), default=str)}])
            text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()
            if text and _numbers(text) <= _numbers(_source_text(f)):     # guardrail
                out[f.id] = text
        except Exception:
            continue
    return out
