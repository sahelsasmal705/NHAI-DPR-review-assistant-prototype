"""End-to-end orchestration: locate files -> parse -> check -> findings."""
from __future__ import annotations

import os
import re
from typing import Callable, Dict, Optional

from . import checks as K
from .checks import Ctx
from .parse_curves import parse_curve_workbook, parse_kmz
from .parse_dpr import parse_dpr
from .parse_schedule_a import parse_schedule_a
from .parse_schedule_b import parse_schedule_b
from .pdf_reader import load_pdf

PATTERNS = {
    "schedule_a": (r"schedule[\s_-]*a\b", (".pdf",)),
    "schedule_b": (r"schedule[\s_-]*b\b", (".pdf",)),
    "dpr": (r"(draft\s*dpr|main\s*report)", (".pdf",)),
    "curves": (r"curve[\s_-]*report", (".xlsx", ".xlsm")),
    "kmz": (r".", (".kmz", ".kml")),
}


def locate_files(data_dir: str) -> Dict[str, str]:
    """Find the input files anywhere under data_dir (zips must be extracted first)."""
    found: Dict[str, str] = {}
    for root, _, files in os.walk(data_dir):
        for fn in sorted(files):
            low = fn.lower()
            for key, (rx, exts) in PATTERNS.items():
                if key in found or not low.endswith(exts):
                    continue
                if re.search(rx, low):
                    found[key] = os.path.join(root, fn)
    return found


def run_review(data_dir: str, cache_dir: str = ".cache",
               progress: Optional[Callable[[str], None]] = None) -> Dict:
    say = progress or (lambda m: None)
    files = locate_files(data_dir)
    missing = [k for k in ("schedule_a", "schedule_b", "dpr") if k not in files]
    if missing:
        raise FileNotFoundError(
            f"Could not find: {', '.join(missing)} under '{data_dir}'. "
            "Extract the sample-data zips into that folder first (see README).")

    say("Reading Schedule A ...")
    a = parse_schedule_a(load_pdf(files["schedule_a"], "Schedule A", cache_dir))
    say("Reading Schedule B ...")
    b = parse_schedule_b(load_pdf(files["schedule_b"], "Schedule B", cache_dir))
    say("Reading DPR main report ...")
    d = parse_dpr(load_pdf(files["dpr"], "DPR Main Report", cache_dir))
    cv = kmz = None
    if "curves" in files:
        say("Reading curve workbook ...")
        cv = parse_curve_workbook(files["curves"])
    if "kmz" in files:
        say("Reading alignment KMZ ...")
        kmz = parse_kmz(files["kmz"])

    say("Running validation rules ...")
    ctx = Ctx()
    K.check_schedule_a(a, ctx)
    K.check_schedule_b(b, ctx)
    rec = K.check_cross(a, b, d, ctx, cv)
    if kmz:
        K.check_kmz(a, kmz, ctx, rec)
    if cv:
        K.check_geometry(cv, ctx)
    findings = ctx.finalize()
    say(f"Done: {len(findings)} observations")
    return dict(files=files, findings=findings, check_log=ctx.log,
                parsed=dict(schedule_a=a, schedule_b=b, dpr=d, curves=cv, kmz=kmz))
