"""Read the alignment design workbook (Curve_Reports_*.xlsx) and the KMZ/KML alignment."""
from __future__ import annotations

import math
import re
import zipfile
from typing import Dict, List

import openpyxl

from .models import ch2m


def _num(x):
    if x is None or x == "":
        return None
    if isinstance(x, (int, float)):
        return float(x)
    m = re.search(r"-?\d+(?:\.\d+)?", str(x))
    return float(m.group()) if m else None


def _rows(ws, max_col):
    """Read rows until the data ends. These workbooks declare ~1M rows, mostly empty."""
    out, blanks = [], 0
    for r in ws.iter_rows(values_only=True, max_col=max_col):
        if all(c is None for c in r):
            blanks += 1
            if blanks > 30 and out:
                break
            continue
        blanks = 0
        out.append(r)
    return out


def parse_curve_workbook(path: str) -> Dict:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out: Dict = {"doc": "Curve Report (xlsx)", "path": path}

    # Horizontal curves ------------------------------------------------------------
    hrows = _rows(wb["HCR "], 14)
    segs, curves = [], []
    for r in hrows:
        if isinstance(r[0], int) and r[9]:
            seg = dict(sr=r[0], start=ch2m(r[9]), end=ch2m(r[10]), radius=_num(r[7]),
                       hand=r[11], speed=_num(r[12]), e=_num(r[13]))
            segs.append(seg)
            if seg["radius"]:
                curves.append(seg)
    # entity table: the workbook's own 'Minimum Radius' per entity (HCR Data sheet)
    ents = []
    for r in _rows(wb["HCR Data "], 16):
        if r[2] in ("Curve", "Spiral-Curve-Spiral") and r[9] and r[10] and r[15]:
            ents.append(dict(no=r[0], type=r[2], start=ch2m(r[15]), radius=_num(r[9]),
                             min_radius=_num(r[10]), speed=_num(r[12]), table=r[11]))
    out["h_entities"] = ents
    out["h_segments"], out["h_curves"] = segs, curves

    # Vertical curves ---------------------------------------------------------------
    pv = []
    for r in _rows(wb["VCR"], 11):
        if isinstance(r[0], int) and r[1]:
            pv.append(dict(sr=r[0], sta=ch2m(r[1]), elev=_num(r[2]), g_in=_num(r[3]), g_out=_num(r[4]),
                           A=_num(r[5]), type=r[6], K=_num(r[7]), speed=_num(r[8]), sd=r[9],
                           L=_num(r[10])))
    out["pvi"] = pv

    # K-value table ------------------------------------------------------------------
    k = {}
    for r in _rows(wb["K Values"], 5):
        if isinstance(r[0], (int, float)):
            k[int(r[0])] = dict(SSD=_num(r[1]), ISD=_num(r[2]), OSD=_num(r[3]), HSD=_num(r[4]))
    out["k_table"] = k

    # Spreadsheet error cells (#N/A, #VALUE! ...) --------------------------------------
    errs = []
    for sn in ("e%", "REF1", "Profile Check"):
        if sn not in wb.sheetnames:
            continue
        for ri, r in enumerate(_rows(wb[sn], 20), 1):
            for ci, v in enumerate(r, 1):
                if isinstance(v, str) and v.startswith("#") and v.rstrip("!?").upper() in (
                        "#N/A", "#VALUE", "#REF", "#DIV/0", "#NAME", "#NUM", "#NULL"):
                    errs.append(dict(sheet=sn, row=ri, col=ci, value=v, rowdata=[x for x in r[:4]]))
    out["errors"] = errs
    wb.close()
    return out


# --------------------------------------------------------------------------- KMZ / KML
def haversine_m(a, b):
    """a, b = (lon, lat) in degrees."""
    R = 6371000.0
    la1, lo1, la2, lo2 = map(math.radians, (a[1], a[0], b[1], b[0]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def parse_kmz(path: str) -> Dict:
    """Chainage placemarks (names like '116+670') with lon/lat."""
    if path.lower().endswith(".kmz"):
        with zipfile.ZipFile(path) as z:
            name = next(n for n in z.namelist() if n.lower().endswith(".kml"))
            text = z.read(name).decode("utf-8", errors="ignore")
    else:
        text = open(path, encoding="utf-8", errors="ignore").read()
    pts = []
    for m in re.finditer(r"<Placemark>.*?<name>(\d{2,3}\+\d{3})</name>.*?<coordinates>(.*?)</coordinates>",
                         text, re.S):
        lon, lat = map(float, m[2].split()[0].split(",")[:2])
        pts.append(dict(ch=ch2m(m[1]), label=m[1], lon=lon, lat=lat))
    pts.sort(key=lambda p: p["ch"])
    # All line vertices (the CAD geometry). Chainage label markers are offset from the
    # centre-line, so end-point checks use the geometry, not the labels.
    verts = []
    for m in re.finditer(r"<LineString>.*?<coordinates>(.*?)</coordinates>", text, re.S):
        for tok in m[1].split():
            parts = tok.split(",")
            if len(parts) >= 2:
                verts.append((float(parts[0]), float(parts[1])))
    return {"doc": "Alignment (KMZ)", "path": path, "markers": pts, "vertices": verts}
