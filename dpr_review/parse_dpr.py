"""Extract summary tables and key statements from the DPR Main Report."""
from __future__ import annotations

import re
from typing import Dict

from .models import ch2m
from .pdf_reader import PdfDoc

T68_LABELS = {1: "Flyover", 2: "Major Bridge", 3: "Minor Bridge", 4: "VUP", 5: "LVUP",
              6: "PUP", 7: "Box Culvert", 8: "Pipe Culvert", 9: "FOB"}
T62_MAP = {"Major Bridges": "Major Bridge", "Minor Bridges": "Minor Bridge", "VUP": "VUP",
           "LVUP": "LVUP", "PUP": "PUP", "Box Culverts": "Box Culvert",
           "Pipe Culverts": "Pipe Culvert", "Flyovers": "Flyover"}
P57_MAP = {"Major Bridges": "Major Bridge", "Minor Bridges": "Minor Bridge",
           "Box Culverts": "Box Culvert", "Pipe Culverts": "Pipe Culvert",
           "Vehicular Underpass": "VUP", "Light Vehicular Underpass": "LVUP",
           "Pedestrian/Cattle Underpass": "PUP", "Flyover": "Flyover",
           "Foot Over Bridge": "FOB"}


def _num(tok: str) -> int:
    return 0 if tok == "-" else int(tok)


def parse_dpr(doc: PdfDoc) -> Dict:
    out: Dict = {"doc": doc.name}

    # Table 6-8 : improvement to structures (retain / widen / reconstruct / new / total) --
    t68 = {}
    sec = doc.section(r"^Table 6-8 Proposed improvement", r"DRAFT DETAILED PROJECT REPORT", start_page_min=20)
    for pn, ln in sec:
        m = re.match(r"^(\d)\s+(.*)$", ln)
        if not m or int(m[1]) not in T68_LABELS:
            continue
        toks = re.findall(r"(-|\d+)(?:\s*Nos\.)?", m[2])
        if len(toks) >= 5:                      # last five tokens = the five numeric columns
            v = [_num(t) for t in toks[-5:]]
            t68[T68_LABELS[int(m[1])]] = dict(retain=v[0], widen=v[1], recon=v[2], new=v[3],
                                             total=v[4], page=pn, row=ln)
    out["table_6_8"] = t68

    # Table 6-2 : key features -------------------------------------------------------
    t62, length = {}, None
    sec = doc.section(r"^Table 6-2 Key Features", r"DRAFT DETAILED PROJECT REPORT", start_page_min=20)
    for i, (pn, ln) in enumerate(sec):
        m = re.match(r"^\d+\s+Road Length\s+([\d.]+)\s*km", ln)
        if m:
            length = dict(value=float(m[1]), page=pn)
        m = re.match(r"^\d+\s+(Major Bridges|VUP|LVUP|PUP|Box Culverts|Pipe Culverts|Flyovers)\s+(\d+)\s*Nos", ln)
        if m:
            t62[T62_MAP[m[1]]] = dict(value=int(m[2]), page=pn, row=ln)
        if re.match(r"^\d+\s+Minor Bridges", ln) and i > 0:
            mm = re.match(r"^(\d+)\s*Nos", sec[i - 1][1])
            if mm:
                t62["Minor Bridge"] = dict(value=int(mm[1]), page=pn, row=sec[i - 1][1] + " / " + ln)
    out["table_6_2"] = t62
    out["road_length_6_2"] = length
    out["design_length_text"] = None
    for pn, pg in enumerate(doc.pages, 1):
        m = re.search(r"design length of the proposed highway\s+alignment is\s+([\d.]+)\s*km", " ".join(pg))
        if m:
            out["design_length_text"] = {"value": float(m[1]), "page": pn}
            break
    # Table 6-1 design chainage range
    t61 = next(((ch2m(m[1]), ch2m(m[2]), pn) for pn, ln, m in
                doc.find(r"^(\d{3}\+\d{3})\s+(\d{3}\+\d{3})\s")), None)
    out["table_6_1_range"] = t61

    # Table 14-1 / conclusion summary (current vs proposed) --------------------------
    p57 = {}
    for pn, ln in doc.section(r"^Table 14-1 Salient features", r"^(Table 14-2|15\.)", start_page_min=50):
        m = re.match(r"^(Major Bridges|Minor Bridges|Box Culverts|Pipe Culverts|Vehicular Underpass|"
                     r"Light Vehicular Underpass|Pedestrian/Cattle Underpass|Flyover|Foot Over Bridge)"
                     r"(?:\s*\(Nos\.\))?\s+(-|\d+)\s+(-|\d+)$", ln)
        if m:
            p57[P57_MAP[m[1]]] = dict(current=_num(m[2]), proposed=_num(m[3]), page=pn, row=ln)
    out["table_14_1"] = p57
    out["salient_length"] = next(({"value": float(m[1]), "page": pn} for pn, ln, m in
                                  doc.find(r"^Design Length\s+([\d.]+)\s*km")), None)

    # Existing structures (Chapter 1 / project highlights) ------------------------------
    ex = {}
    for pn, ln, m in doc.find(r"^(?:\d\.\s*)?(Major Bridges|Minor Bridge|Box Culvert|Pipe Culvert)\s*=\s*(\d+)\s*Nos"):
        ex[T62_MAP.get(m[1], m[1].replace("Bridges", "Bridge"))] = dict(value=int(m[2]), page=pn, row=ln)
    out["existing_structures"] = ex

    # Traffic-survey note on closed major bridge -----------------------------------------
    note = None
    for pn, pg in enumerate(doc.pages, 1):
        for i, ln in enumerate(pg):
            if "major bridge at km" in ln:
                joined = " ".join(pg[i:i + 3])
                m = re.search(r"km\s+(\d{3}\+\d{3})", joined)
                note = dict(page=pn, ch=ch2m(m[1]) if m else None, text=joined[:200])
    out["closed_bridge_note"] = note
    out["all_new_statement"] = next(({"page": pn, "text": ln[:110]} for pn, ln, _ in doc.find(
        r"All the existing structures on the project highway are proposed to be developed as a\s*new")), None)
    return out
