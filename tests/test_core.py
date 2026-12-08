"""Unit tests on synthetic data (no confidential files needed)."""
from dpr_review import checks as K
from dpr_review.checks import Ctx
from dpr_review.llm_layer import _numbers, _source_text, officer_text
from dpr_review.models import ch2m, m2ch


def test_chainage_roundtrip():
    assert ch2m("116+670") == 116670
    assert ch2m("172+898.01m") == 172898.01
    assert m2ch(172900) == "172+900"


def _schedule_a(**over):
    base = dict(lane_config=[], lane_total_km=None, narmada_km=None, bharuch_km=None, land=[], carriageway=[],
                junctions=[], culverts=[], minor_bridges=[], major_bridges=[], summary={})
    base.update(over)
    return base


def test_junction_out_of_order_flagged():
    a = _schedule_a(junctions=[dict(page=4, sr=1, ch=174965.0), dict(page=4, sr=2, ch=174110.0)])
    ctx = Ctx()
    K.check_schedule_a(a, ctx)
    assert any(f.check_id == "A-04" and "out of sequence" in f.title for f in ctx.findings)


def test_summary_mismatch_flagged():
    a = _schedule_a(minor_bridges=[dict(page=7, sr=i, ch=119000.0 + i * 100, nos=1, span=5, deck_width=10) for i in range(21)],
                    summary={"Minor Bridges": dict(value=20, page=10)})
    ctx = Ctx()
    K.check_schedule_a(a, ctx)
    assert any(f.check_id == "A-07" for f in ctx.findings)


def test_land_gap_flagged():
    land = [dict(page=3, sr=1, frm=118745.0, to=121200.0, length_m=2455.0, use="Agri"),
            dict(page=3, sr=2, frm=121300.0, to=122000.0, length_m=700.0, use="Agri")]
    ctx = Ctx()
    K.check_schedule_a(_schedule_a(land=land), ctx)
    assert any("gap" in f.title.lower() for f in ctx.findings)


def test_compare_counts_detects_difference():
    ctx = Ctx()
    rec = ctx.run("T", "t", "t")
    K._compare(ctx, rec, "Box culverts", [("A", 92, K.E("A", 1, "x", 92)), ("B", 95, K.E("B", 2, "y", 95))])
    assert len(ctx.findings) == 1 and "92" in ctx.findings[0].detail


def test_compare_counts_equal_is_silent():
    ctx = Ctx()
    rec = ctx.run("T", "t", "t")
    K._compare(ctx, rec, "x", [("A", 5, K.E("A", 1, "x", 5)), ("B", 5, K.E("B", 2, "y", 5))])
    assert ctx.findings == []


def test_vertical_k_violation_and_grade_check():
    cv = dict(h_entities=[], h_curves=[], k_table={80: dict(SSD=38.4, ISD=70.4, OSD=230.1, HSD=27.9)}, errors=[],
              pvi=[dict(sr=1, sta=1000.0, elev=100.0, g_in=None, g_out=0.02, A=None, type=None, K=None, speed=None, sd=None, L=None),
                   dict(sr=2, sta=2000.0, elev=120.0, g_in=0.02, g_out=-0.01, A=0.03, type="Crest", K=50.0, speed=80.0, sd="ISD", L=150.0),
                   dict(sr=3, sta=3000.0, elev=110.0, g_in=-0.01, g_out=None, A=None, type=None, K=None, speed=None, sd=None, L=None)])
    ctx = Ctx()
    K.check_geometry(cv, ctx)
    ids = [f.check_id for f in ctx.findings]
    assert "G-04" in ids          # K=50 < 70.4 required for ISD at 80 km/h
    assert "G-06" not in ids      # grades consistent with levels


def test_llm_guardrail_numbers():
    ctx = Ctx()
    rec = ctx.run("T", "t", "t")
    K._compare(ctx, rec, "Box", [("A", 92, K.E("A", 1, "x", 92)), ("B", 95, K.E("B", 2, "y", 95))])
    f = ctx.findings[0]
    assert _numbers("Box culverts 92 vs 95") <= _numbers(_source_text(f))
    assert not (_numbers("Box culverts 123") <= _numbers(_source_text(f)))   # invented number rejected
    assert "Suggested action" in officer_text(f)
