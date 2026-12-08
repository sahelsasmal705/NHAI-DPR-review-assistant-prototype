# NHAI DPR Review Assistant

Rule-based, evidence-linked validation of a Detailed Project Report (DPR) for a National Highway
project. Built for the NHAI Innovation Hackathon 8.0 (AI-enabled DPR review).

It reads the Technical Schedules, the DPR Main Report, the alignment design workbook and the KMZ,
cross-checks them, and writes **observations that each cite their evidence**: document, page, table,
extracted value, requirement relied upon, severity and a suggested compliance action.
Everything is marked *machine-generated: for officer review*.

## Design principles

1. **Numbers are decided by code, not by an LLM.** Counts, chainages, arithmetic and code limits are
   checked deterministically, so results are reproducible and explainable.
2. **Every observation is traceable** (`Evidence`: document, page, section, value).
3. **LLM is optional and fenced in.** `--llm` only rewrites an already-evidenced finding into prose; its
   output is rejected if it contains any number not present in the finding (`llm_layer.py`).
4. **Passes are shown too.** The *Checks Run* sheet lists how many items each rule examined.

## Architecture

```
PDF/XLSX/KMZ ──► readers/parsers ──► structured tables ──► rule engine ──► Findings ──► Excel / JSON / MD / Streamlit
 pdf_reader.py   parse_schedule_a/b.py                      checks.py        models.py    report.py   app.py
                 parse_dpr.py
                 parse_curves.py (xlsx + kmz)
```

| Rule group | What it verifies |
|---|---|
| A-01…A-07 Schedule A | lane/land/carriageway length arithmetic and continuity, junction & structure chainage order/range/duplicates, stated totals vs listed rows |
| B-01…B-05 Schedule B | Nos × span arithmetic, chainage order/range, duplicate structures, §7.7 summary vs tables, same bridge same chainage |
| X-01…X-07 Cross-document | proposed counts across Schedule B and DPR Tables 6-2 / 6-8 / 14-1, existing counts, retained-structure scope gaps, existing-culvert accounting, project length/extent, Schedule A coordinates vs KMZ geometry |
| G-01…G-09 Geometry | radius vs minimum radius for design speed, super-elevation, K-values vs sight-distance table, K = L/A, grades recomputed from PVI levels, overlapping vertical curves, ruling gradient, workbook errors |

Severity: **Critical** (affects approval), **Major**, **Minor**, **Advisory**.
Thresholds live in `dpr_review/config.py` with their sources noted; challenge them there.

## Setup (Windows / VS Code)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope Process Bypass
pip install -r requirements.txt
```

Extract the hackathon sample zips into `data/` (any sub-folders are fine):

```
data/
  Technical Schedules (PDF Files)/Schedule A (NH-753B).pdf, Schedule B ...
  Reports/NH 753B Draft DPR (Main Report)-R1.pdf
  Curve_Reports_NH-753B.xlsx
  NH-753B_Alignment_R11.kmz
```

## Run

```powershell
python run_review.py --data data --out outputs        # CLI -> outputs/DPR_Review_Observations.xlsx
streamlit run app.py                                  # web UI
python -m pytest -q tests                             # unit tests
```

Optional LLM wording: `setx ANTHROPIC_API_KEY "..."` (new terminal), then `python run_review.py --llm`.
Default model is `claude-sonnet-5-5`; override with the `DPR_LLM_MODEL` environment variable.

## Outputs

* `DPR_Review_Observations.xlsx`: Summary (live COUNTIF formulas), Observations, Checks Run, Extracted Inventory
* `observations.json`, `Review_Report.md`

## Limitations (be honest in the technical document)

* Text-layer PDFs only. Scanned pages and drawings (Plan & Profile, GADs, road furniture) need OCR /
  computer vision; not implemented in this prototype.
* Parsers are tuned to the layout of the NHAI sample schedules. A new DPR layout may need regex tweaks.
* Existing-to-design chainage mapping is not available, so some cross-checks (e.g. existing culvert
  accounting) are count-level and flagged *Medium* confidence.
* Code limits (ruling gradient, max super-elevation) are configurable defaults; confirm against the manual
  version cited in the Schedules.
* Not yet covered: BOQ / cost-estimate arithmetic, traffic and pavement reports, TCS drawings.

## Future work

BOQ & rate arithmetic, drawing extraction (CV/OCR), existing-to-design chainage mapping from the
KMZ / plan-profile, a clause library of IRC/MoRTH requirements with retrieval, officer feedback loop.

## Data handling

The NHAI sample DPR material must not be shared or published. `data/`, `outputs/` and all PDFs are
git-ignored. Keep any GitHub repository **private** and share it only with NHAI.
