"""Extract structured tables from Schedule A (Site of the Project)."""
from __future__ import annotations

import re
from typing import Dict, List

from .models import ch2m
from .pdf_reader import PdfDoc

CH = r"(\d{2,3}\+\d{3})"


def parse_schedule_a(doc: PdfDoc) -> Dict:
    out: Dict = {"doc": doc.name}

    # --- Annex-I lane configuration (existing chainage) ---------------------------
    lane = []
    for pn, ln, m in doc.find(rf"^{CH}\s+{CH}\s+([\d.]+)\s+(\w+)/Gujarat\s+(.+)$"):
        lane.append(dict(page=pn, frm=ch2m(m[1]), to=ch2m(m[2]), length_km=float(m[3]),
                         district=m[4], config=m[5].strip()))
    out["lane_config"] = lane
    out["lane_total_km"] = next((float(m[1]) for _, _, m in doc.find(r"Total Length \(km\)\s+([\d.]+)")), None)
    out["narmada_km"] = next((float(m[1]) for _, _, m in doc.find(r"about\s+([\d.]+)\s*km lies within Narmada")), None)
    out["bharuch_km"] = next((float(m[1]) for _, _, m in doc.find(r"([\d.]+)\s*km lies within Bharuch")), None)
    out["project_text_length_km"] = next((float(m[1]) for _, _, m in doc.find(r"over a length of\s+([\d.]+)\s*km")), None)
    # start / end coordinates "21.533542° N 73.833283° E and 21.638367° N 73.367392° E"
    txt = doc.full_text().replace("\n", " ")
    m = re.search(r"([\d.]+)°\s*N\s+([\d.]+)°\s*E\s+and\s+([\d.]+)°\s*N\s+([\d.]+)°\s*E", txt)
    out["coords"] = dict(start=(float(m[1]), float(m[2])), end=(float(m[3]), float(m[4])),
                         page=next((pn for pn, ln in doc.lines() if "Latitude and longitude" in ln), 2)) if m else None
    m = re.search(r"Design Ch\.\s*(\d+\+\d+)\s*to\s*Design Ch\.\s*(\d+\+\d+)", txt)
    out["design_range"] = (ch2m(m[1]), ch2m(m[2])) if m else None

    # --- Junction table ------------------------------------------------------------
    sec = doc.section(r"Details of connecting road", r"^2\.\s+Land")
    out["junctions"] = [dict(page=pn, sr=int(m[1]), ch=ch2m(m[2]))
                        for pn, ln in sec if (m := re.match(rf"^(\d+)\s+{CH}\b", ln))]

    # --- Land table ------------------------------------------------------------------
    sec = doc.section(r"^2\.\s+Land", r"^3\.\s+Carriageway")
    land = []
    for pn, ln in sec:
        m = re.match(rf"^(\d+)\.\s+{CH}\s+{CH}\s+(\d+)\s+(.+)$", ln)
        if m:
            land.append(dict(page=pn, sr=int(m[1]), frm=ch2m(m[2]), to=ch2m(m[3]),
                             length_m=float(m[4]), use=m[5].strip()))
    out["land"] = land

    # --- Carriageway table ---------------------------------------------------------
    sec = doc.section(r"^3\.\s+Carriageway", r"^4\.\s+Major Bridges")
    out["carriageway"] = [dict(page=pn, sr=int(m[1]), frm=ch2m(m[2]), to=ch2m(m[3]), length_m=float(m[4]))
                          for pn, ln in sec if (m := re.match(rf"^(\d)\s+{CH}\s+{CH}\s+([\d.]+)\s+", ln))]

    # --- Major bridges ---------------------------------------------------------------
    sec = doc.section(r"^4\.\s+Major Bridges", r"^5\.\s+Railway")
    mb = []
    for pn, ln in sec:
        m = re.match(rf"^(\d+)\s+([A-Za-z]+)\s+{CH}\s+(.*)$", ln)
        if m:
            deck = re.findall(r"(?<![\d.])(\d+\.\d+)\s*$", m[4])
            mb.append(dict(page=pn, sr=int(m[1]), river=m[2], ch=ch2m(m[3]),
                           deck_width=float(deck[0]) if deck else None, raw=ln))
    out["major_bridges"] = mb

    # --- Minor bridges ----------------------------------------------------------------
    sec = doc.section(r"^8\.\s+Minor Bridges", r"^9\.\s+Culverts")
    mnb = []
    for i, (pn, ln) in enumerate(sec):
        m = re.match(rf"^(\d+)\s+{CH}\s*(.*)$", ln)
        if not m:
            continue
        rest = m[3]
        sp = re.search(r"(\d+)\s*[xX]\s*([\d.]+)\s*([\d.]+)?", rest)
        if not sp:
            continue
        deck = float(sp[3]) if sp[3] else None
        if deck is None:      # deck width on following LHS/RHS lines
            ws = []
            for _, nxt in sec[i + 1:i + 4]:
                mm = re.match(r"^(LHS|RHS)\s+([\d.]+)", nxt)
                if mm:
                    ws.append(float(mm[2]))
            deck = max(ws) if ws else None
        mnb.append(dict(page=pn, sr=int(m[1]), ch=ch2m(m[2]), nos=int(sp[1]), span=float(sp[2]),
                        deck_width=deck))
    out["minor_bridges"] = mnb

    # --- Culverts ---------------------------------------------------------------------
    sec = doc.section(r"^9\.\s+Culverts", r"^10\.\s+Total number")
    cul = []
    for pn, ln in sec:
        m = re.match(rf"^(\d+)\s+{CH}\s+(Pipe|Box)\s+Culvert\s+(\d+)\s+([\d.]+)\s*(.*)$", ln)
        if m:
            cul.append(dict(page=pn, sr=int(m[1]), ch=ch2m(m[2]), type=m[3], nos=int(m[4]),
                            span=float(m[5]), remark=m[6].strip()))
    out["culverts"] = cul

    # --- Stated summary (clause 10) ---------------------------------------------------
    summ = {}
    sec = doc.section(r"^10\.\s+Total number", r"^11\.\s+Bus bays")
    for i, (pn, ln) in enumerate(sec):
        m = re.match(r"^\(([a-i])\)\s+No\. of (.+?)(?:\s+(\d+|-))?$", ln)
        if not m:
            continue
        val = m[3]
        if val is None and i + 1 < len(sec) and re.fullmatch(r"\d+|-", sec[i + 1][1]):
            val = sec[i + 1][1]          # value wrapped onto the next line
        if val is not None:
            summ[m[2].strip()] = dict(value=0 if val == "-" else int(val), page=pn)
    out["summary"] = summ
    return out
