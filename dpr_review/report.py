"""Excel / JSON / Markdown report writers."""
from __future__ import annotations

import datetime as dt
import json
import os
from typing import Dict, List

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .models import SEVERITIES, Finding

FILL = {"Critical": "F8B4B4", "Major": "FBD9A6", "Minor": "FFF2B3", "Advisory": "D6E4F5"}
FONT = "Arial"
THIN = Side(style="thin", color="BBBBBB")


def _sources(f: Finding) -> str:
    return "\n".join(f"{e.doc} | p.{e.page} | {e.where}" for e in f.evidence)


def _values(f: Finding) -> str:
    return "\n".join(f"{e.doc}: {e.value}" for e in f.evidence)


def write_excel(path: str, result: Dict, texts: Dict[str, str]) -> str:
    findings: List[Finding] = result["findings"]
    wb = Workbook()

    # ---- Observations -----------------------------------------------------------------
    ws = wb.active
    ws.title = "Observations"
    cols = ["ID", "Severity", "Category", "Check", "Observation", "Details", "Source (document | page | table)",
            "Extracted values", "Requirement relied upon", "Suggested compliance action", "Extraction confidence",
            "Review status", "Officer remarks"]
    widths = [10, 11, 18, 9, 48, 60, 42, 44, 40, 44, 12, 26, 28]
    ws.append(cols)
    for f in findings:
        ws.append([f.id, f.severity, f.category, f.check_id, f.title, texts.get(f.id, f.detail), _sources(f),
                   _values(f), f.requirement, f.action, f.confidence, f.review_status, ""])
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for c in ws[1]:
        c.font = Font(name=FONT, bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3864")
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for row in ws.iter_rows(min_row=2):
        for c in row:
            if isinstance(c.value, str) and c.value[:1] in ("#", "="):
                c.data_type = "s"          # keep '#N/A' etc. as text, not an Excel error/formula
            c.font = Font(name=FONT, size=10)
            c.alignment = Alignment(wrap_text=True, vertical="top")
            c.border = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
        row[1].fill = PatternFill("solid", fgColor=FILL.get(row[1].value, "FFFFFF"))
        row[1].font = Font(name=FONT, size=10, bold=True)
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{max(2, ws.max_row)}"

    # ---- Summary (formulas count the Observations sheet) -------------------------------
    s = wb.create_sheet("Summary", 0)
    s["A1"] = "NHAI DPR Review Assistant - Summary of machine-generated observations"
    s["A1"].font = Font(name=FONT, bold=True, size=14)
    s["A2"] = f"Generated {dt.datetime.now():%d-%m-%Y %H:%M}. All findings are for review by the officer; they do not replace expert judgement."
    s["A2"].font = Font(name=FONT, italic=True, size=9)
    s["A4"], s["B4"] = "Severity", "Count"
    for r, sev in enumerate(SEVERITIES, 5):
        s.cell(r, 1, sev).fill = PatternFill("solid", fgColor=FILL[sev])
        s.cell(r, 2, f'=COUNTIF(Observations!$B:$B,A{r})')
    s.cell(9, 1, "Total")
    s.cell(9, 2, "=SUM(B5:B8)")
    s["A11"], s["B11"] = "Category", "Count"
    cats = sorted({f.category for f in findings})
    for r, cat in enumerate(cats, 12):
        s.cell(r, 1, cat)
        s.cell(r, 2, f'=COUNTIF(Observations!$C:$C,A{r})')
    r0 = 12 + len(cats) + 1
    s.cell(r0, 1, "Source documents used").font = Font(name=FONT, bold=True)
    for i, (k, v) in enumerate(result["files"].items(), 1):
        s.cell(r0 + i, 1, k)
        s.cell(r0 + i, 2, os.path.basename(v))
    s.column_dimensions["A"].width = 34
    s.column_dimensions["B"].width = 60
    for row in s.iter_rows(min_row=4):
        for c in row:
            if c.font == Font() or c.font.name != FONT:
                c.font = Font(name=FONT, size=10, bold=c.row in (4, 11, 9))

    # ---- Checks run ---------------------------------------------------------------------
    cr = wb.create_sheet("Checks Run")
    cr.append(["Check ID", "What was verified", "Scope", "Items examined", "Issues found", "Result"])
    for i, c in enumerate(result["check_log"], 2):
        cr.append([c["check_id"], c["name"], c["scope"], c["checked"], c["issues"], None])
        cr.cell(i, 6, f'=IF(D{i}=0,"Not run / no data",IF(E{i}=0,"PASS","ISSUES"))')
    for i, w in enumerate([10, 70, 40, 15, 13, 18], 1):
        cr.column_dimensions[get_column_letter(i)].width = w
    for c in cr[1]:
        c.font = Font(name=FONT, bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3864")
    for row in cr.iter_rows(min_row=2):
        for c in row:
            c.font = Font(name=FONT, size=10)
            c.alignment = Alignment(wrap_text=True, vertical="top")

    # ---- Extracted inventory ----------------------------------------------------------------
    inv = wb.create_sheet("Extracted Inventory")
    inv.append(["Item", "Value", "Source"])
    a, b, d = (result["parsed"][k] for k in ("schedule_a", "schedule_b", "dpr"))
    rows = [("Existing culverts listed", len(a["culverts"]), "Schedule A s.9"),
            ("Existing minor bridges listed", len(a["minor_bridges"]), "Schedule A s.8"),
            ("Existing junctions listed", len(a["junctions"]), "Schedule A"),
            ("New box culverts", len(b["box_new"]), "Schedule B 7.2.5"),
            ("Reconstructed culverts", len(b["box_recon"]), "Schedule B 7.2.8"),
            ("Additional pipe culverts", len(b["pipe_new"]), "Schedule B 7.2.2"),
            ("Minor bridges (reconstruct + new)", len(b["minor_recon"]) + len(b["minor_new"]), "Schedule B 7.3"),
            ("Major bridges (new)", len(b["major_new"]), "Schedule B 7.3.2")]
    cv = result["parsed"].get("curves")
    if cv:
        rows += [("Horizontal curves", len(cv["h_curves"]), "Curve workbook"), ("Vertical curves", sum(1 for p in cv["pvi"] if p["type"]), "Curve workbook")]
    for r in rows:
        inv.append(list(r))
    inv.column_dimensions["A"].width = 40
    inv.column_dimensions["C"].width = 28
    for row in inv.iter_rows():
        for c in row:
            c.font = Font(name=FONT, size=10, bold=row[0].row == 1)

    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    wb.save(path)
    return path


def write_json(path: str, result: Dict, texts: Dict[str, str]) -> str:
    data = [dict(f.to_dict(), officer_text=texts.get(f.id, "")) for f in result["findings"]]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(dict(generated=dt.datetime.now().isoformat(), observations=data, checks=result["check_log"]), fh, indent=2, default=str)
    return path


def write_markdown(path: str, result: Dict, texts: Dict[str, str]) -> str:
    fs = result["findings"]
    lines = ["# DPR Review - Machine-generated Observations", "",
             "_All findings are for review by the officer._", ""]
    for sev in SEVERITIES:
        lines.append(f"- **{sev}**: {sum(1 for f in fs if f.severity == sev)}")
    lines.append("")
    for f in fs:
        lines += [f"## {f.id} [{f.severity}] {f.title}", "", texts.get(f.id, f.detail), "", "Evidence:"]
        lines += [f"- {e.short()}" for e in f.evidence]
        lines.append("")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return path
