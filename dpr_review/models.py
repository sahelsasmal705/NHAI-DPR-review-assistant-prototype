"""Core data models and chainage helpers."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from typing import List

SEVERITIES = ["Critical", "Major", "Minor", "Advisory"]
SEV_RANK = {s: i for i, s in enumerate(SEVERITIES)}

_CH_RE = re.compile(r"(\d{1,3})\s*\+\s*(\d{3}(?:\.\d+)?)")


def ch2m(text) -> float:
    """'116+670.00m' -> 116670.0 (metres)."""
    m = _CH_RE.search(str(text))
    if not m:
        raise ValueError(f"Not a chainage: {text!r}")
    return int(m.group(1)) * 1000 + float(m.group(2))


def m2ch(value: float) -> str:
    """116670.0 -> '116+670'."""
    v = int(round(value))
    return f"{v // 1000}+{v % 1000:03d}"


def is_chainage(text) -> bool:
    return bool(_CH_RE.fullmatch(str(text).strip().rstrip("m")))


@dataclass
class Evidence:
    """One traceable reference: where a value came from."""
    doc: str          # e.g. "Schedule A"
    page: str         # page number(s) or sheet/cell reference
    where: str        # section / table / sheet name
    value: str        # the value as extracted

    def short(self) -> str:
        return f"{self.doc} | p.{self.page} | {self.where} | {self.value}"


@dataclass
class Finding:
    check_id: str
    severity: str
    category: str
    title: str
    detail: str
    evidence: List[Evidence] = field(default_factory=list)
    requirement: str = ""       # code clause / contract requirement relied upon
    action: str = ""            # suggested compliance action
    confidence: str = "High"    # High / Medium / Low (extraction confidence)
    id: str = ""
    review_status: str = "Machine-generated: for officer review"

    def to_dict(self):
        d = asdict(self)
        return d
