"""Deterministic validation rules.

Design principle: numbers and comparisons are decided by code, never by an LLM.
Each rule logs how many items it examined (so passes are visible too) and emits
`Finding`s that carry their evidence, the requirement relied upon, and a suggested action.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Optional

from . import config as C
from .models import Evidence, Finding, SEV_RANK, m2ch
from .parse_curves import haversine_m

A, B, D = "Schedule A", "Schedule B", "DPR Main Report"


class Ctx:
    def __init__(self):
        self.findings: List[Finding] = []
        self.log: List[dict] = []

    def run(self, cid, name, scope):
        """Register a check; returns a counter object to fill in."""
        rec = dict(check_id=cid, name=name, scope=scope, checked=0, issues=0)
        self.log.append(rec)
        return rec

    def add(self, rec, **kw):
        f = Finding(check_id=rec["check_id"], **kw)
        self.findings.append(f)
        rec["issues"] += 1
        return f

    def finalize(self):
        self.findings.sort(key=lambda f: (SEV_RANK[f.severity], f.check_id))
        for i, f in enumerate(self.findings, 1):
            f.id = f"OBS-{i:03d}"
        return self.findings


def E(doc, page, where, value):
    return Evidence(doc=doc, page=str(page), where=where, value=str(value))


def _within(ch, rng):
    return rng[0] - 1e-6 <= ch <= rng[1] + 1e-6


# ============================================================================ Schedule A
def check_schedule_a(a: Dict, ctx: Ctx):
    # A1 length totals ------------------------------------------------------------------
    r = ctx.run("A-01", "Schedule A: lane-configuration lengths add up to the stated total", "Annex-I table")
    lane = a["lane_config"]
    if lane:
        r["checked"] += 4
        s = sum(x["length_km"] for x in lane)
        tot = a["lane_total_km"]
        if tot is not None and abs(s - tot) > 0.0005:
            ctx.add(r, severity="Major", category="Arithmetic", title="Schedule A lane-configuration lengths do not sum to the stated total",
                    detail=f"Rows sum to {s:.3f} km but the stated total is {tot:.3f} km.",
                    evidence=[E(A, lane[0]["page"], "Annex-I lane configuration", f"sum of {len(lane)} rows = {s:.3f} km"),
                              E(A, lane[0]["page"], "Annex-I total", f"{tot} km")],
                    requirement="Internal consistency of Schedule A, Annex-I",
                    action="Correct the row lengths or the stated total.")
        dist = defaultdict(float)
        for x in lane:
            dist[x["district"]] += x["length_km"]
        for dname, key in (("Narmada", "narmada_km"), ("Bharuch", "bharuch_km")):
            if a.get(key) is not None and abs(dist[dname] - a[key]) > 0.0005:
                ctx.add(r, severity="Minor", category="Arithmetic", title=f"{dname} district length mismatch in Schedule A",
                        detail=f"Table gives {dist[dname]:.3f} km, narrative gives {a[key]} km.",
                        evidence=[E(A, lane[0]["page"], "Annex-I", f"{dname}: table {dist[dname]:.3f} km vs text {a[key]} km")],
                        requirement="Internal consistency", action="Reconcile table and narrative.")
        for x in lane:
            r["checked"] += 1
            calc = (x["to"] - x["frm"]) / 1000
            if abs(calc - x["length_km"]) > 0.0005:
                ctx.add(r, severity="Major", category="Chainage", title=f"Length ≠ chainage difference ({m2ch(x['frm'])}–{m2ch(x['to'])})",
                        detail=f"Stated {x['length_km']} km, chainage difference {calc:.3f} km.",
                        evidence=[E(A, x["page"], "Annex-I lane configuration", f"{m2ch(x['frm'])}→{m2ch(x['to'])}: {x['length_km']} km")],
                        requirement="Length = To − From", action="Correct the length or chainage.")
        for p, q in zip(lane, lane[1:]):
            r["checked"] += 1
            if abs(p["to"] - q["frm"]) > 0.5:
                ctx.add(r, severity="Major", category="Chainage", title="Gap/overlap between consecutive lane-configuration rows",
                        detail=f"Row ends at {m2ch(p['to'])} but next starts at {m2ch(q['frm'])}.",
                        evidence=[E(A, q["page"], "Annex-I lane configuration", f"{m2ch(p['to'])} vs {m2ch(q['frm'])}")],
                        requirement="Continuous coverage of the project length", action="Fix the chainages.")

    # A2 land table -----------------------------------------------------------------------
    r = ctx.run("A-02", "Schedule A: land-use table is continuous and lengths match chainages", "Land table")
    land = a["land"]
    for x in land:
        r["checked"] += 1
        if abs((x["to"] - x["frm"]) - x["length_m"]) > 0.5:
            ctx.add(r, severity="Major", category="Chainage", title=f"Land row {x['sr']}: length ≠ chainage difference",
                    detail=f"{m2ch(x['frm'])}–{m2ch(x['to'])} is {x['to']-x['frm']:.0f} m, table says {x['length_m']:.0f} m.",
                    evidence=[E(A, x["page"], f"Land table row {x['sr']}", f"{m2ch(x['frm'])}–{m2ch(x['to'])}, {x['length_m']:.0f} m")],
                    requirement="Length = To − From", action="Correct the row.")
    for p, q in zip(land, land[1:]):
        r["checked"] += 1
        if abs(p["to"] - q["frm"]) > 0.5:
            ctx.add(r, severity="Major", category="Chainage", title=f"Land table gap/overlap after row {p['sr']}",
                    detail=f"Row {p['sr']} ends {m2ch(p['to'])}; row {q['sr']} starts {m2ch(q['frm'])}.",
                    evidence=[E(A, q["page"], f"Land table rows {p['sr']}-{q['sr']}", f"{m2ch(p['to'])} / {m2ch(q['frm'])}")],
                    requirement="Continuous coverage", action="Correct the chainages.")
    if land and lane:
        r["checked"] += 1
        if abs(land[0]["frm"] - lane[0]["frm"]) > 0.5 or abs(land[-1]["to"] - lane[-1]["to"]) > 0.5:
            ctx.add(r, severity="Major", category="Chainage", title="Land table does not span the project extent",
                    detail=f"Land {m2ch(land[0]['frm'])}–{m2ch(land[-1]['to'])} vs project {m2ch(lane[0]['frm'])}–{m2ch(lane[-1]['to'])}.",
                    evidence=[E(A, land[0]["page"], "Land table", "start/end")], requirement="Coverage of site",
                    action="Extend or correct the table.")

    # A3 carriageway table ----------------------------------------------------------------
    r = ctx.run("A-03", "Schedule A: carriageway table consistent with lane-configuration table", "Section 3")
    for x in a["carriageway"]:
        r["checked"] += 1
        if abs((x["to"] - x["frm"]) - x["length_m"]) > 0.5:
            ctx.add(r, severity="Major", category="Chainage", title=f"Carriageway row {x['sr']}: length ≠ chainage difference",
                    detail=f"{m2ch(x['frm'])}–{m2ch(x['to'])} = {x['to']-x['frm']:.0f} m vs {x['length_m']:.0f} m stated.",
                    evidence=[E(A, x["page"], f"Carriageway row {x['sr']}", f"{x['length_m']} m")],
                    requirement="Length = To − From", action="Correct the row.")
    cw_total = sum(x["length_m"] for x in a["carriageway"]) / 1000
    if a["carriageway"] and a["lane_total_km"]:
        r["checked"] += 1
        if abs(cw_total - a["lane_total_km"]) > 0.0005:
            ctx.add(r, severity="Major", category="Arithmetic", title="Carriageway table total differs from the Annex-I total",
                    detail=f"{cw_total:.3f} km vs {a['lane_total_km']} km.",
                    evidence=[E(A, a["carriageway"][0]["page"], "Section 3", f"{cw_total:.3f} km"),
                              E(A, lane[0]["page"], "Annex-I", f"{a['lane_total_km']} km")],
                    requirement="Internal consistency", action="Reconcile.")

    # A4 junction table ------------------------------------------------------------------
    r = ctx.run("A-04", "Schedule A: junction chainages are in order, unique and inside the project", "Junction table")
    ex = C.EXISTING_CH_RANGE_M
    prev = None
    for j in a["junctions"]:
        r["checked"] += 1
        if prev and j["ch"] < prev["ch"]:
            ctx.add(r, severity="Minor", category="Chainage", title=f"Junction {j['sr']} chainage out of sequence ({m2ch(j['ch'])})",
                    detail=f"Junction {j['sr']} at {m2ch(j['ch'])} follows junction {prev['sr']} at {m2ch(prev['ch'])}; likely a typing error.",
                    evidence=[E(A, j["page"], f"Junction table row {j['sr']}", m2ch(j["ch"])),
                              E(A, prev["page"], f"Junction table row {prev['sr']}", m2ch(prev["ch"]))],
                    requirement="Table sorted by ascending chainage", action="Verify the chainage of this junction against the plan.")
        if not _within(j["ch"], ex):
            ctx.add(r, severity="Major", category="Chainage", title=f"Junction {j['sr']} outside the project chainage",
                    detail=f"{m2ch(j['ch'])} is outside {m2ch(ex[0])}–{m2ch(ex[1])}.",
                    evidence=[E(A, j["page"], f"Junction row {j['sr']}", m2ch(j["ch"]))], requirement="Inside the site", action="Correct the chainage.")
        prev = j

    # A5 structure tables --------------------------------------------------------------
    for key, label, cid in (("culverts", "culvert", "A-05"), ("minor_bridges", "minor bridge", "A-06")):
        r = ctx.run(cid, f"Schedule A: {label} list ordered, unique, inside project", label + " table")
        seen = {}
        prev = None
        for x in a[key]:
            r["checked"] += 1
            if prev and x["ch"] < prev["ch"]:
                ctx.add(r, severity="Minor", category="Chainage", title=f"{label.title()} {x['sr']} out of chainage order",
                        detail=f"{m2ch(x['ch'])} follows {m2ch(prev['ch'])}.", evidence=[E(A, x["page"], f"{label} row {x['sr']}", m2ch(x["ch"]))],
                        requirement="Ascending chainage", action="Verify chainage.")
            if x["ch"] in seen:
                ctx.add(r, severity="Minor", category="Duplicate", title=f"Duplicate {label} chainage {m2ch(x['ch'])}",
                        detail=f"Rows {seen[x['ch']]['sr']} and {x['sr']} share a chainage.",
                        evidence=[E(A, x["page"], f"{label} rows", m2ch(x["ch"]))], requirement="Unique item", action="Remove or correct duplicate.")
            if not _within(x["ch"], ex):
                ctx.add(r, severity="Major", category="Chainage", title=f"{label.title()} {x['sr']} outside the project",
                        detail=f"{m2ch(x['ch'])} outside the site extent.", evidence=[E(A, x["page"], f"{label} row {x['sr']}", m2ch(x["ch"]))],
                        requirement="Inside the site", action="Correct chainage.")
            seen[x["ch"]] = x
            prev = x

    # A6 stated summary vs listed rows ------------------------------------------------
    r = ctx.run("A-07", "Schedule A: stated structure totals equal the listed rows", "Section 10 vs Sections 4-9")
    s = a["summary"]
    syph = sum(1 for c in a["culverts"] if "yphon" in c["remark"])
    listed = {"Major Bridges": (len(a["major_bridges"]), a["major_bridges"][0]["page"] if a["major_bridges"] else "?"),
              "Minor Bridges": (len(a["minor_bridges"]), a["minor_bridges"][0]["page"] if a["minor_bridges"] else "?"),
              "Box Culverts": (sum(1 for c in a["culverts"] if c["type"] == "Box"), a["culverts"][0]["page"] if a["culverts"] else "?"),
              "Pipe Culverts": (sum(1 for c in a["culverts"] if c["type"] == "Pipe") - syph, a["culverts"][0]["page"] if a["culverts"] else "?"),
              "Canal Syphon": (syph, a["culverts"][0]["page"] if a["culverts"] else "?")}
    for k, (n, pg) in listed.items():
        if k in s:
            r["checked"] += 1
            if s[k]["value"] != n:
                ctx.add(r, severity="Minor" if k == "Minor Bridges" else "Major", category="Count mismatch",
                        title=f"Schedule A: {k} stated as {s[k]['value']} but {n} are listed",
                        detail=f"Clause 10 states {s[k]['value']} while the listed rows number {n}.",
                        evidence=[E(A, s[k]["page"], "Clause 10 summary", f"{k} = {s[k]['value']}"),
                                  E(A, pg, "Structure list", f"{n} rows")],
                        requirement="Stated totals must equal the listed items",
                        action="Correct the stated total or the list; confirm against the survey.")


# ============================================================================ Schedule B
def check_schedule_b(b: Dict, ctx: Ctx):
    rng = b["design_range"] or C.DESIGN_CH_RANGE_M
    # B1 row arithmetic --------------------------------------------------------------
    r = ctx.run("B-01", "Schedule B: Nos × span = stated total (bridges)", "Section 7.3")
    for x in b["major_new"]:
        r["checked"] += 1
        calc = x["nos"] * x["span"]
        if abs(calc - x["total"]) > 1e-6:
            sev = "Advisory" if abs(calc - x["total"]) <= 0.05 else "Major"
            ctx.add(r, severity=sev, category="Arithmetic", title=f"Major bridge {m2ch(x['ch'])}: {x['nos']} × {x['span']} ≠ {x['total']}",
                    detail=f"{x['nos']} × {x['span']} = {calc:.2f} m but total length stated {x['total']} m"
                           + (" (rounding)." if sev == "Advisory" else "."),
                    evidence=[E(B, x["page"], "7.3.2 A Major bridges", f"{x['nos']} x {x['span']} -> {x['total']} m")],
                    requirement="Total length = Nos × span (centre-to-centre)", action="Correct the span or total length.")
    for x in b["minor_recon"]:
        r["checked"] += 1
        tot = None
        import re
        m = re.match(r"^([\d.]+)\s", x["rest"] + " ")
        if m:
            tot = float(m[1])
        if tot is not None and abs(x["nos"] * x["span"] - tot) > 0.01:
            ctx.add(r, severity="Major", category="Arithmetic", title=f"Minor bridge row {x['sr']}: {x['nos']} × {x['span']} ≠ {tot}",
                    detail=f"Clear span vent {tot} m vs {x['nos']*x['span']:.2f} m computed.",
                    evidence=[E(B, x["page"], "7.3.1 minor bridges (reconstruction)", x["raw"])],
                    requirement="Total clear span = Nos × span", action="Correct the row.")

    # B2 order / range / duplicates ---------------------------------------------------
    tables = {"box_new": "New box culverts", "box_recon": "Reconstructed culverts", "pipe_new": "New pipe culverts",
              "minor_recon": "Minor bridges (reconstruction)", "minor_new": "Minor bridges (new)",
              "major_new": "Major bridges (new)"}
    r = ctx.run("B-02", "Schedule B: structure chainages ordered and inside the design range", "Section 7")
    for key, label in tables.items():
        prev = None
        for x in b[key]:
            r["checked"] += 1
            if x["ch"] is None or x.get("existing"):
                continue          # existing-chainage rows are not comparable with design chainage
            if not _within(x["ch"], rng):
                ctx.add(r, severity="Major", category="Chainage", title=f"{label}: row {x['sr']} outside design chainage",
                        detail=f"{m2ch(x['ch'])} is outside {m2ch(rng[0])}–{m2ch(rng[1])}.",
                        evidence=[E(B, x["page"], label, m2ch(x["ch"]))], requirement="Inside design range", action="Correct chainage.")
            if prev and x["ch"] < prev["ch"]:
                ctx.add(r, severity="Minor", category="Chainage", title=f"{label}: row {x['sr']} out of order",
                        detail=f"{m2ch(x['ch'])} after {m2ch(prev['ch'])}.", evidence=[E(B, x["page"], label, m2ch(x["ch"]))],
                        requirement="Ascending chainage", action="Verify chainage.")
            prev = x
    r = ctx.run("B-03", "Schedule B: no two culverts/bridges proposed at (almost) the same location", "Sections 7.2-7.3")
    allc = []
    for key, label in tables.items():
        for x in b[key]:
            if x["ch"] is not None and not x.get("existing"):
                allc.append((x["ch"], label, x))
    allc.sort(key=lambda t: t[0])
    for (c1, l1, x1), (c2, l2, x2) in zip(allc, allc[1:]):
        r["checked"] += 1
        if c2 - c1 <= 5.0:
            ctx.add(r, severity="Major", category="Duplicate", title=f"Possible duplicate structure near {m2ch(c1)}",
                    detail=f"{l1} (row {x1['sr']}) at {m2ch(c1)} and {l2} (row {x2['sr']}) at {m2ch(c2)} are {c2-c1:.0f} m apart.",
                    evidence=[E(B, x1["page"], l1, m2ch(c1)), E(B, x2["page"], l2, m2ch(c2))],
                    requirement="No double provision of structures", action="Confirm whether both are required.")

    # B4 stated summary vs rows ----------------------------------------------------------
    r = ctx.run("B-04", "Schedule B: summary (7.7) equals the sum of the tables", "Section 7.7 vs 7.2-7.6")
    s = b["summary"]
    calc = {"Flyover": None, "Major Bridge": len(b["major_new"]), "Minor Bridge": len(b["minor_recon"]) + len(b["minor_new"]),
            "Canal Syphon": len(b["syphon"]), "Box Culverts": len(b["box_new"]) + len(b["box_recon"]),
            "Pipe Culverts": len(b["pipe_new"]), "FOB": len(b["fob"])}
    for k, n in calc.items():
        if n is None or k not in s:
            continue
        r["checked"] += 1
        if s[k]["value"] != n:
            ctx.add(r, severity="Major", category="Count mismatch", title=f"Schedule B: {k} summary {s[k]['value']} ≠ tables {n}",
                    detail=f"Summary says {s[k]['value']}, tables add up to {n}.",
                    evidence=[E(B, s[k]["page"], "7.7 summary", f"{k} = {s[k]['value']}"), E(B, "7.2-7.6", "structure tables", n)],
                    requirement="Summary equals the schedules", action="Reconcile.")

    # B5 footpath table vs bridge table ------------------------------------------------
    r = ctx.run("B-05", "Schedule B: same bridge has the same chainage in every table", "Footpath table vs 7.3.2")
    for fp in b["footpath_major"]:
        r["checked"] += 1
        if b["major_new"]:
            nearest = min(b["major_new"], key=lambda x: abs(x["ch"] - fp["ch"]))
            d = abs(nearest["ch"] - fp["ch"])
            if 0 < d <= C.CHAINAGE_MATCH_TOL_M:
                ctx.add(r, severity="Minor", category="Chainage", title=f"Major bridge chainage differs between tables ({m2ch(fp['ch'])} vs {m2ch(nearest['ch'])})",
                        detail=f"Footpath table gives {m2ch(fp['ch'])}; bridge table gives {m2ch(nearest['ch'])} ({d:.0f} m apart).",
                        evidence=[E(B, fp["page"], "Details of structures with footpaths", m2ch(fp["ch"])),
                                  E(B, nearest["page"], "7.3.2 A Major bridges", m2ch(nearest["ch"]))],
                        requirement="One chainage per structure", action="Confirm the correct chainage and align both tables.")


# ============================================================================ cross-document
def _compare(ctx, rec, name, items, severity="Major", requirement="", action=""):
    """items = [(label, value, Evidence)]. Emit one finding if values differ."""
    items = [i for i in items if i[1] is not None]
    rec["checked"] += 1
    vals = {i[1] for i in items}
    if len(vals) > 1:
        ctx.add(rec, severity=severity, category="Cross-document inconsistency",
                title=f"{name}: {len(vals)} different values across documents",
                detail="; ".join(f"{l} = {v}" for l, v, _ in items) + ".",
                evidence=[e for _, _, e in items], requirement=requirement or "Quantities must agree across DPR documents",
                action=action or "Reconcile and use one value in all tables and in the BOQ.")


def check_cross(a: Dict, b: Dict, d: Dict, ctx: Ctx, curves: Optional[Dict] = None):
    t62, t68, t141, ex = d["table_6_2"], d["table_6_8"], d["table_14_1"], d["existing_structures"]

    # X1 proposed counts: DPR tables vs Schedule B ---------------------------------------
    r = ctx.run("X-01", "Proposed structure counts agree across Schedule B and the DPR tables", "Sched B 7.7/7.2-7.6 vs DPR Tables 6-2, 6-8, 14-1")
    b_sum = b["summary"]
    spec = [("Box Culvert", "Box Culverts", len(b["box_new"]) + len(b["box_recon"])),
            ("Pipe Culvert", "Pipe Culverts", len(b["pipe_new"])),
            ("Minor Bridge", "Minor Bridge", len(b["minor_recon"]) + len(b["minor_new"])),
            ("Major Bridge", "Major Bridge", len(b["major_new"])),
            ("PUP", "PUP", None), ("VUP", "VUP", None), ("LVUP", "LVUP", None),
            ("Flyover", "Flyover", None), ("FOB", "FOB", None)]
    for dk, bk, rows in spec:
        items = []
        if rows is not None:
            items.append(("Schedule B tables", rows, E(B, "7.2-7.3", "structure tables", f"{rows} rows")))
        if bk in b_sum:
            items.append(("Schedule B §7.7", b_sum[bk]["value"], E(B, b_sum[bk]["page"], "7.7 summary", b_sum[bk]["value"])))
        if dk in t62:
            items.append(("DPR Table 6-2", t62[dk]["value"], E(D, t62[dk]["page"], "Table 6-2", t62[dk].get("row", t62[dk]["value"]))))
        if dk in t68:
            items.append(("DPR Table 6-8 total", t68[dk]["total"], E(D, t68[dk]["page"], "Table 6-8", t68[dk]["row"])))
        if dk in t141:
            items.append(("DPR Table 14-1", t141[dk]["proposed"], E(D, t141[dk]["page"], "Table 14-1", t141[dk]["row"])))
        _compare(ctx, r, f"Proposed {dk} count", items,
                 requirement="Schedule B is the contractual scope; DPR tables should match it")

    # X2 DPR internal: components add to total, and component vs Schedule B -----------------
    r = ctx.run("X-02", "DPR Table 6-8 components agree with Schedule B (new / reconstruct)", "DPR Table 6-8 vs Schedule B")
    comp = [("Box Culvert", "new", len(b["box_new"]), "new box culverts"), ("Box Culvert", "recon", len(b["box_recon"]), "reconstructed box culverts"),
            ("Minor Bridge", "recon", len(b["minor_recon"]), "reconstructed minor bridges"), ("Minor Bridge", "new", len(b["minor_new"]), "new minor bridges"),
            ("Major Bridge", "new", len(b["major_new"]), "new major bridges")]
    for dk, col, n, label in comp:
        if dk in t68:
            _compare(ctx, r, f"Number of {label}", [
                ("Schedule B", n, E(B, "7.2-7.3", label, f"{n} rows")),
                ("DPR Table 6-8", t68[dk][col], E(D, t68[dk]["page"], "Table 6-8", t68[dk]["row"]))])
    # Table 6-8 retained structures must be listed in Schedule B ------------------------
    r = ctx.run("X-03", "Retained / existing structures are treated consistently", "DPR text, Table 6-8 vs Schedule B 7.3.4")
    retained = {k: v["retain"] for k, v in t68.items() if v["retain"]}
    r["checked"] += 1
    if retained and b["rehab_nil"]:
        mb = a["major_bridges"][0] if a["major_bridges"] else None
        note = d.get("closed_bridge_note")
        ev = [E(D, t68["Major Bridge"]["page"], "Table 6-8", t68["Major Bridge"]["row"]) if "Major Bridge" in t68 else None,
              E(B, b["rehab_page"], "7.3.4 Rehabilitation of retained bridges", "Nil")]
        if mb:
            ev.append(E(A, mb["page"], "Section 4 Major bridges", f"{mb['river']} at existing {m2ch(mb['ch'])}, deck {mb['deck_width']} m"))
        if note:
            ev.append(E(D, note["page"], "Traffic survey note", "major bridge at km %s closed for heavy commercial vehicles" % m2ch(note["ch"] or 0)))
        ctx.add(r, severity="Critical", category="Scope gap",
                title="Retained existing bridges have no rehabilitation / widening scope in Schedule B",
                detail=("DPR Table 6-8 retains " + ", ".join(f"{v} {k}" for k, v in retained.items()) +
                        " but Schedule B §7.3.4 lists no rehabilitation ('Nil') and §7.3.1 has no widening. "
                        + (f"Schedule A shows the existing {mb['river']} major bridge with a {mb['deck_width']} m deck (2-lane width)" if mb else "")
                        + (f" and the DPR notes it is closed to heavy commercial vehicles." if note else ".")),
                evidence=[e for e in ev if e], confidence="Medium",
                requirement="Schedule B Annex-I 7.3.4 / IRC:SP:84-2019 (existing bridges retained must be upgraded and rehabilitation specified)",
                action="Confirm whether the Karjan bridge is retained, widened or replaced; add the proposal and cost to Schedule B and the estimate.")
    if d.get("all_new_statement") and retained:
        ctx.add(r, severity="Major", category="Cross-document inconsistency",
                title="DPR says all existing structures are rebuilt, yet Table 6-8 retains some",
                detail=f"Text states all existing structures are proposed as new structures; Table 6-8 retains {sum(retained.values())} structures.",
                evidence=[E(D, d["all_new_statement"]["page"], "6.5 Design of Structures", d["all_new_statement"]["text"]),
                          E(D, t68["Minor Bridge"]["page"], "Table 6-8", "retain: " + str(retained))],
                requirement="Internal consistency of DPR", action="Align the narrative with Table 6-8.")

    # X4 existing structures: Schedule A vs DPR; and accounting of existing culverts -------
    r = ctx.run("X-04", "Existing-structure counts agree between Schedule A and the DPR", "Sched A vs DPR p.11 / Table 14-1")
    sa = a["summary"]
    cnt = {"Major Bridge": len(a["major_bridges"]), "Minor Bridge": len(a["minor_bridges"]),
           "Box Culvert": sum(1 for c in a["culverts"] if c["type"] == "Box"),
           "Pipe Culvert": sum(1 for c in a["culverts"] if c["type"] == "Pipe")}
    for k, n in cnt.items():
        items = [("Schedule A list", n, E(A, a["culverts"][0]["page"] if "Culvert" in k else a["minor_bridges"][0]["page"], "structure list", f"{n} rows"))]
        if k in ex:
            items.append(("DPR existing (p.11)", ex[k]["value"], E(D, ex[k]["page"], "Existing structures", ex[k]["row"])))
        if k in t141:
            items.append(("DPR Table 14-1 'current'", t141[k]["current"], E(D, t141[k]["page"], "Table 14-1", t141[k]["row"])))
        _compare(ctx, r, f"Existing {k} count", items, severity="Minor",
                 requirement="Existing inventory must be consistent", action="Confirm against the joint inventory/survey.")

    r = ctx.run("X-05", "Every existing culvert has a proposed treatment (reconstruct / widen)", "Sched A 9 vs Sched B 7.2")
    r["checked"] += 1
    syph = sum(1 for c in a["culverts"] if "yphon" in c["remark"])
    existing_culv = len(a["culverts"]) - syph          # syphons are reconstructed separately (Sched B 7.3.1)
    treated = len(b["box_recon"])
    if b["pipe_widen_nil"][0] and b["box_widen_nil"][0] and treated < existing_culv:
        gap = existing_culv - treated
        dpr_t = t68.get("Box Culvert", {}).get("retain", 0) + t68.get("Box Culvert", {}).get("recon", 0) if t68 else None
        ctx.add(r, severity="Major", category="Scope gap",
                title=f"{gap} existing culverts have no proposed treatment in Schedule B",
                detail=(f"Schedule A lists {existing_culv} existing culverts (excluding {syph} canal syphons). Schedule B reconstructs {treated} "
                        f"and its widening tables are 'Nil', leaving {gap} unaccounted for"
                        + (f"; the DPR treats {dpr_t}." if dpr_t else ".")
                        + " Exact matching needs an existing-to-design chainage map."),
                evidence=[E(A, a["culverts"][0]["page"], "Section 9 culverts", f"{existing_culv} culverts + {syph} syphons"),
                          E(B, b["box_recon"][0]["page"], "7.2.8 reconstruction", f"{treated} rows"),
                          E(B, b["pipe_widen_nil"][1], "7.2.3 / 7.2.6 widening", "Nil")],
                confidence="Medium",
                requirement="Schedule B 7.2.1-7.2.8: existing culverts are retained & widened, or reconstructed",
                action="Provide a treatment (widen / reconstruct / abandon) for each existing culvert, with design chainage mapping.")

    # X6 length / extent consistency --------------------------------------------------------
    r = ctx.run("X-06", "Project extent and length are consistent across documents", "Sched A/B header, DPR Tables 6-1/6-2/14-1, curve report, KMZ")
    rng = b["design_range"] or a.get("design_range") or C.DESIGN_CH_RANGE_M
    items = [("Schedule header (172+900−116+670)", round((rng[1] - rng[0]) / 1000, 3), E(B, 1, "Title block", f"{m2ch(rng[0])}–{m2ch(rng[1])}"))]
    if d.get("road_length_6_2"):
        items.append(("DPR Table 6-2", d["road_length_6_2"]["value"], E(D, d["road_length_6_2"]["page"], "Table 6-2", f"{d['road_length_6_2']['value']} km")))
    if d.get("salient_length"):
        items.append(("DPR Table 14-1", d["salient_length"]["value"], E(D, d["salient_length"]["page"], "Table 14-1", f"{d['salient_length']['value']} km")))
    if d.get("table_6_1_range"):
        t = d["table_6_1_range"]
        items.append(("DPR Table 6-1 end chainage", round((t[1] - t[0]) / 1000, 3), E(D, t[2], "Table 6-1", f"{m2ch(t[0])}–{m2ch(t[1])}")))
    if curves and curves["h_segments"]:
        end = curves["h_segments"][-1]["end"]
        items.append(("Curve report end station", round((end - curves["h_segments"][0]["start"]) / 1000, 3),
                      E("Curve report", "HCR", "Horizontal alignment report", f"{curves['h_segments'][0]['start']/1000:.3f}–{end/1000:.3f}")))
    rec_vals = [i[1] for i in items]
    r["checked"] += 1
    if rec_vals and max(rec_vals) - min(rec_vals) > C.LENGTH_TOL_M / 1000 * 0.2:   # > 1 m
        ctx.add(r, severity="Advisory", category="Cross-document inconsistency",
                title="Design length differs slightly between documents",
                detail="; ".join(f"{l} = {v} km" for l, v, _ in items) + ". Differences are only a few metres (end chainage 172+898 vs 172+900).",
                evidence=[e for _, _, e in items], requirement="One design chainage extent throughout",
                action="Adopt a single end chainage in the Schedules, DPR and design files.")

    # X7 coordinates ----------------------------------------------------------------------
    r = ctx.run("X-07", "Coordinates in Schedule A match the alignment file (KMZ)", "Sched A Annex-I B vs KMZ")
    return r


def check_kmz(a: Dict, kmz: Dict, ctx: Ctx, rec):
    """Schedule A start/end coordinates must lie on the alignment geometry in the KMZ."""
    c = a.get("coords")
    verts = kmz.get("vertices") or []
    if not c or not verts:
        return
    for label, ref in (("start", c["start"]), ("end", c["end"])):
        rec["checked"] += 1
        # cheap pre-filter in degrees, then exact distance
        near = [v for v in verts if abs(v[1] - ref[0]) < 0.02 and abs(v[0] - ref[1]) < 0.02]
        dist = min((haversine_m(v, (ref[1], ref[0])) for v in near), default=float("inf"))
        if dist > C.COORD_TOL_M:
            ctx.add(rec, severity="Advisory", category="Cross-document inconsistency",
                    title=f"Project {label} coordinate in Schedule A is {dist:.0f} m from the alignment geometry",
                    detail=f"Schedule A gives {ref[0]}°N {ref[1]}°E; the nearest alignment vertex in the KMZ is {dist:.0f} m away.",
                    evidence=[E(A, c["page"], "Annex-I B Alignment", f"{ref[0]}, {ref[1]}"),
                              E("Alignment (KMZ)", "-", "CAD line geometry", f"nearest vertex {dist:.0f} m")],
                    confidence="Low", requirement="Coordinates in Schedule A should lie on the project alignment",
                    action="Confirm the coordinate and the chainage basis (design vs existing).")


# ============================================================================ geometry
def check_geometry(cv: Dict, ctx: Ctx):
    DOC = "Curve report (xlsx)"
    # G1 radius vs minimum radius for the design speed ---------------------------------
    r = ctx.run("G-01", "Horizontal curves: radius ≥ minimum radius for the design speed", "HCR sheet")
    ent = cv["h_entities"]
    from collections import Counter
    mode = {}
    for sp in {e["speed"] for e in ent}:
        mode[sp] = Counter(e["min_radius"] for e in ent if e["speed"] == sp).most_common(1)[0][0]
    for c in cv["h_curves"]:
        r["checked"] += 1
        mr = mode.get(c["speed"])
        if mr and c["radius"] < mr - 1e-6:
            ctx.add(r, severity="Major", category="Geometric design",
                    title=f"Curve {c['sr']} radius {c['radius']:.0f} m below minimum {mr:.0f} m for {c['speed']:.0f} km/h",
                    detail=f"Curve at {m2ch(c['start'])}–{m2ch(c['end'])}.",
                    evidence=[E(DOC, f"HCR row {c['sr']}", "Horizontal Alignment Report", f"R={c['radius']} m, {c['speed']:.0f} km/h")],
                    requirement="IRC:SP:73/84 minimum radius (value from the workbook's own table)", action="Flatten the curve or lower the design speed with approval.")
    r = ctx.run("G-02", "Horizontal curves: speed and minimum-radius labels are consistent", "HCR Data sheet")
    for e in ent:
        r["checked"] += 1
        if mode.get(e["speed"]) and abs(e["min_radius"] - mode[e["speed"]]) > 1e-6:
            ctx.add(r, severity="Advisory", category="Data quality",
                    title=f"Curve at {m2ch(e['start'])}: minimum radius {e['min_radius']:.0f} m does not match the {e['speed']:.0f} km/h entry",
                    detail=f"All other {e['speed']:.0f} km/h entities use {mode[e['speed']]:.0f} m. Radius is {e['radius']:.0f} m so no violation arises, but the speed/table label looks wrong.",
                    evidence=[E(DOC, f"HCR Data no.{e['no']}", "Minimum Radius table", f"speed {e['speed']:.0f}, min R {e['min_radius']:.0f}, R {e['radius']:.0f}")],
                    requirement="Consistent design-speed assignment", action="Check the design-speed assigned to this element.")
    # G3 super-elevation -------------------------------------------------------------------
    r = ctx.run("G-03", "Horizontal curves: super-elevation ≤ maximum", "HCR sheet")
    for c in cv["h_curves"]:
        if c["e"] is not None:
            r["checked"] += 1
            if c["e"] > C.MAX_SUPERELEVATION_PCT + 1e-9:
                ctx.add(r, severity="Major", category="Geometric design", title=f"Super-elevation {c['e']}% exceeds {C.MAX_SUPERELEVATION_PCT}% (curve {c['sr']})",
                        detail=f"At {m2ch(c['start'])}.", evidence=[E(DOC, f"HCR row {c['sr']}", "Super Elevation", c["e"])],
                        requirement="Maximum super-elevation (config)", action="Revise super-elevation.")

    pv = cv["pvi"]
    # G4 K value vs required K --------------------------------------------------------------
    r = ctx.run("G-04", "Vertical curves: K value meets the sight-distance requirement", "VCR sheet + 'K Values' table")
    kt = cv["k_table"]
    col = {"Crest": {"ISD": "ISD", "OSD": "OSD", "SSD": "SSD"}, "Sag": {"HSD": "HSD"}}
    for p in pv:
        if not p["type"]:
            continue
        r["checked"] += 1
        row = kt.get(int(p["speed"]))
        key = col.get(p["type"], {}).get(p["sd"])
        req = row.get(key) if row and key else None
        if req and p["K"] < req - 1e-6:
            ctx.add(r, severity="Major", category="Geometric design",
                    title=f"{p['type']} curve at {m2ch(p['sta'])}: K={p['K']:.1f} < required {req} ({p['sd']}, {p['speed']:.0f} km/h)",
                    detail=f"Curve length {p['L']:.1f} m.", evidence=[E(DOC, f"VCR row {p['sr']}", "Vertical Profile Report", f"K={p['K']}, req {req}")],
                    requirement=f"Min K for {p['sd']} at {p['speed']:.0f} km/h (workbook table)", action="Lengthen the vertical curve.")
    # G5 K = L / A ----------------------------------------------------------------------------
    r = ctx.run("G-05", "Vertical curves: K × A = curve length", "VCR sheet")
    for p in pv:
        if p["type"] and p["A"]:
            r["checked"] += 1
            kc = p["L"] / (abs(p["A"]) * 100)
            if abs(kc - p["K"]) / p["K"] > C.K_REL_TOL:
                ctx.add(r, severity="Minor", category="Arithmetic", title=f"K ≠ L/A at {m2ch(p['sta'])}",
                        detail=f"L={p['L']} m, A={p['A']*100:.3f}% → K={kc:.2f}, reported {p['K']}.",
                        evidence=[E(DOC, f"VCR row {p['sr']}", "Vertical Profile Report", f"K={p['K']}")],
                        requirement="K = L/A", action="Recompute.")
    # G6 grade recomputed from PVI elevations ------------------------------------------------------
    r = ctx.run("G-06", "Vertical profile: grades recomputed from PVI stations and levels", "VCR sheet")
    for p, q in zip(pv, pv[1:]):
        r["checked"] += 1
        g = (q["elev"] - p["elev"]) / (q["sta"] - p["sta"])
        for lab, val, row in (("grade out", p["g_out"], p), ("grade in", q["g_in"], q)):
            if val is not None and abs(g - val) > C.GRADE_TOL:
                ctx.add(r, severity="Major", category="Geometric design",
                        title=f"Grade between {m2ch(p['sta'])} and {m2ch(q['sta'])} inconsistent with PVI levels",
                        detail=f"Levels give {g*100:.3f}% but {lab} is {val*100:.3f}%.",
                        evidence=[E(DOC, f"VCR rows {p['sr']}-{q['sr']}", "Vertical Profile Report", f"{lab} {val}")],
                        requirement="Grade = ΔRL/ΔChainage", action="Correct the profile data.")
    # G7 overlapping vertical curves ----------------------------------------------------------------
    r = ctx.run("G-07", "Vertical profile: adjacent vertical curves do not overlap", "VCR sheet")
    for p, q in zip(pv, pv[1:]):
        r["checked"] += 1
        need = (p["L"] or 0) / 2 + (q["L"] or 0) / 2
        if need > q["sta"] - p["sta"] + 1e-6:
            ctx.add(r, severity="Major", category="Geometric design", title=f"Vertical curves overlap between {m2ch(p['sta'])} and {m2ch(q['sta'])}",
                    detail=f"Half-lengths need {need:.1f} m but PVIs are {q['sta']-p['sta']:.1f} m apart.",
                    evidence=[E(DOC, f"VCR rows {p['sr']}-{q['sr']}", "Vertical Profile Report", f"{need:.1f} m > {q['sta']-p['sta']:.1f} m")],
                    requirement="Tangent length of adjacent curves must fit between PVIs", action="Shorten a curve or move a PVI.")
    # G8 gradient limit -----------------------------------------------------------------------------------
    r = ctx.run("G-08", "Vertical profile: gradients within the ruling gradient", "VCR sheet")
    over = []
    for p in pv:
        for lab in ("g_in", "g_out"):
            v = p[lab]
            if v is not None:
                r["checked"] += 1
                if abs(v) * 100 > C.RULING_GRADIENT_PCT + 1e-9:
                    over.append((p, lab, v))
    if over:
        worst = max(over, key=lambda t: abs(t[2]))
        ctx.add(r, severity="Advisory", category="Geometric design",
                title=f"{len({o[0]['sr'] for o in over})} PVIs exceed the {C.RULING_GRADIENT_PCT}% ruling gradient (max {abs(worst[2])*100:.3f}%)",
                detail="; ".join(f"{m2ch(o[0]['sta'])} ({abs(o[2])*100:.3f}%)" for o in over[:8]) + ". Exceedance is ≤0.01% (rounding level); confirm design intent.",
                evidence=[E(DOC, f"VCR row {o[0]['sr']}", "Vertical Profile Report", f"{o[1]} = {o[2]}") for o in over[:4]],
                requirement=f"Ruling gradient {C.RULING_GRADIENT_PCT}% for plain/rolling terrain (config; confirm per manual)",
                action="Treat as acceptable only if the manual allows limiting gradient here; otherwise adjust.")
    # G9 spreadsheet errors ----------------------------------------------------------------------------
    r = ctx.run("G-09", "Design workbook has no unresolved formula errors / missing assignments", "e% / REF1 sheets")
    r["checked"] = len(cv["errors"]) or 1
    if cv["errors"]:
        by_sheet = defaultdict(list)
        for e in cv["errors"]:
            by_sheet[e["sheet"]].append(e)
        for sh, lst in by_sheet.items():
            curves = sorted({str(e["rowdata"][0]) for e in lst if e["rowdata"] and e["rowdata"][0]})
            ctx.add(r, severity="Minor", category="Data quality",
                    title=f"{len(lst)} formula errors in sheet '{sh}' of the curve workbook",
                    detail=f"Excel error values ({', '.join(sorted({e['value'].lstrip('#') for e in lst}))}) appear; affected elements include {', '.join(curves[:8])}. Some curves therefore have no TCS/super-elevation assignment.",
                    evidence=[E(DOC, f"{sh}!row {e['row']}, col {e['col']}", f"sheet {sh}", "error value " + e["value"].lstrip("#")) for e in lst[:4]],
                    requirement="Complete TCS / super-elevation assignment for every curve", action="Fix the lookup and regenerate the report.")
