"""Extract structure tables from Schedule B (Development of the Project)."""
from __future__ import annotations

import re
from typing import Dict, List

from .models import ch2m
from .pdf_reader import PdfDoc

CH = r"(\d{2,3}\+\d{3})"


def _neighbour_chainage(sec, i):
    """Chainage printed on a wrapped line just above/below row i (e.g. 'Existing Ch / 150+250')."""
    for j in (i + 1, i - 1, i + 2, i - 2):
        if 0 <= j < len(sec):
            m = re.match(rf"^{CH}(?:\s*\(\w+\))?$", sec[j][1])
            if m:
                return ch2m(m[1])
    return None


def _span_rows(sec, with_type=False):
    """Rows like '3 124+070 1 x 20.0 Stream 2 x 11.0 ...' -> dicts."""
    rows = []
    for i, (pn, ln) in enumerate(sec):
        m = re.match(rf"^(\d+)\s+(?:{CH}\s+)?(\d+)\s*[xX]\s*([\d.]+)\s+(.*)$", ln)
        if not m:
            continue
        ch = ch2m(m[2]) if m[2] else _neighbour_chainage(sec, i)
        # chainage printed on a wrapped 'Existing Ch' line is an EXISTING chainage
        rows.append(dict(page=pn, sr=int(m[1]), ch=ch, nos=int(m[3]), span=float(m[4]),
                         rest=m[5], raw=ln, existing=not m[2]))
    return rows


def parse_schedule_b(doc: PdfDoc) -> Dict:
    out: Dict = {"doc": doc.name}
    txt = doc.full_text().replace("\n", " ")
    m = re.search(r"Design Ch\.\s*(\d+\+\d+)\s*to\s*Design Ch\.\s*(\d+\+\d+)", txt)
    out["design_range"] = (ch2m(m[1]), ch2m(m[2])) if m else None

    # --- additional pipe culverts (7.2.2) ---------------------------------------------
    pipes = []
    for pn, ln in doc.section(r"^7\.2\.2\s+New/", r"^7\.2\.3"):
        m = re.match(rf"^(\d+)\s+{CH}\s+Pipe Culvert\s+-\s+(\d+)\s*x\s*([\d.]+)", ln)
        if m:
            pipes.append(dict(page=pn, sr=int(m[1]), ch=ch2m(m[2]), nos=int(m[3]), dia=float(m[4])))
    out["pipe_new"] = pipes

    # --- new box culverts (7.2.5) and reconstruction (7.2.8) ---------------------------
    def box_rows(sec):
        rows = []
        for pn, ln in sec:
            m = re.match(rf"^(\d+)\s+{CH}\s+-\s+(\d+)\s*x\s*([\d.]+)\s+([\d.]+)", ln)
            if m:
                rows.append(dict(page=pn, sr=int(m[1]), ch=ch2m(m[2]), nos=int(m[3]),
                                 span=float(m[4]), clearance=float(m[5])))
        return rows
    out["box_new"] = box_rows(doc.section(r"^7\.2\.5\s+New culverts", r"^7\.2\.6"))
    out["box_recon"] = box_rows(doc.section(r"^7\.2\.8\s+Reconstruction", r"^7\.2\.9"))

    # widening of retained culverts (7.2.3 / 7.2.6): 'Nil' means none
    def nil(start, end):
        sec = doc.section(start, end)
        return any(ln.strip() == "Nil" for _, ln in sec), (sec[0][0] if sec else None)
    out["pipe_widen_nil"] = nil(r"^7\.2\.3\s+Widening", r"^7\.2\.4")
    out["box_widen_nil"] = nil(r"^7\.2\.6\s+Widening", r"^7\.2\.7")

    # --- bridges ---------------------------------------------------------------------
    out["minor_recon"] = _span_rows(doc.section(r"Existing bridges proposed for reconstruction as new", r"canal syphon proposed"))
    # the table sits before heading (ii) on the same / previous page: widen the search window
    if not out["minor_recon"]:
        out["minor_recon"] = _span_rows(doc.section(r"7\.3\.1\s+Existing bridges", r"7\.3\.2"))
    out["major_new"] = []
    for pn, ln in doc.section(r"A\.\s+Major Bridges \(Main Carriageway\)", r"B\.\s+Minor Bridges"):
        m = re.match(rf"^(\d+)\s+{CH}\s+(\d+)\s*x\s*([\d.]+)\s+([\d.]+)\s+(Viaduct|Stream)", ln)
        if m:
            out["major_new"].append(dict(page=pn, sr=int(m[1]), ch=ch2m(m[2]), nos=int(m[3]),
                                         span=float(m[4]), total=float(m[5]), type=m[6]))
    out["minor_new"] = _span_rows(doc.section(r"B\.\s+Minor Bridges \(Main Carriageway\)", r"^Note:"))
    out["syphon"] = [dict(page=pn, sr=int(m[1]), ch=ch2m(m[2]))
                     for pn, ln in doc.section(r"Canal Syphon$", r"7\.3\.2")
                     if (m := re.match(rf"^(\d+)\s+{CH}\s", ln))]

    # --- footpath table ---------------------------------------------------------------
    fp = []
    for pn, ln, m in doc.find(rf"^(\d+)\s+Major Bridge\s+{CH}\s"):
        fp.append(dict(page=pn, sr=int(m[1]), ch=ch2m(m[2])))
    out["footpath_major"] = fp

    # --- retained / rehabilitated existing bridges (7.3.4) ----------------------------
    sec = doc.section(r"^7\.3\.4\s+The existing bridges", r"^7\.3\.5")
    out["rehab_nil"] = any(ln.strip() == "Nil" for _, ln in sec)
    out["rehab_page"] = sec[0][0] if sec else None

    # --- FOB ------------------------------------------------------------------------
    out["fob"] = [dict(page=pn, sr=int(m[1]), ch=ch2m(m[2]))
                  for pn, ln in doc.section(r"^7\.6\s+FOB", r"^7\.7")
                  if (m := re.match(rf"^(\d+)\s+{CH}\s", ln))]

    # --- stated summary (7.7) ---------------------------------------------------------
    names = {"Flyover": "Flyover", "Major Bridge": "Major Bridge", "Minor Bridge": "Minor Bridge",
             "Canal Syphon": "Canal Syphon", "VUP": "VUP", "LVUP": "LVUP", "PUP": "PUP",
             "FOB": "FOB", "Box Culverts": "Box Culverts", "Pipe Culverts": "Pipe Culverts"}
    summ = {}
    for pn, ln in doc.section(r"^7\.7\s+A summary", r"^8\s+Traffic Control"):
        m = re.match(r"^(?:\d+\.?\s+)?([A-Za-z ]+?)\s+(\d+|-)\s+-$", ln)
        if m and m[1] in names:
            summ[names[m[1]]] = dict(value=0 if m[2] == "-" else int(m[2]), page=pn)
    out["summary"] = summ
    return out
