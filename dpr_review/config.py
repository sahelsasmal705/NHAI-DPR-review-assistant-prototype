"""Thresholds and reference values. Edit here, never inside check logic.

Every value is sourced in a comment so reviewers can challenge it.
"""

# Project extent (taken from the Schedule header: 'Design Ch. 116+670 to 172+900').
# The pipeline overrides these from the document if it can read them.
DESIGN_CH_RANGE_M = (116670.0, 172900.0)
EXISTING_CH_RANGE_M = (118745.0, 175100.0)   # Schedule A, Annex-I

# Geometry (see Curve_Reports workbook, sheet 'K Values' and 'HCR Data').
# Ruling gradient for plain/rolling terrain, IRC:SP:73 / SP:84 -- verify against
# the manual version cited in Schedule-D before relying on it.
RULING_GRADIENT_PCT = 3.3
MAX_SUPERELEVATION_PCT = 7.0      # IRC:SP:73 plain/rolling terrain, verify
GRADE_TOL = 0.0005                # 0.05 % tolerance when recomputing grades from PVIs
K_REL_TOL = 0.005                 # 0.5 % tolerance for K = L / A
STATION_TOL_M = 0.05

# Cross-document tolerances
LENGTH_TOL_M = 5.0                # lengths equal within 5 m
CHAINAGE_MATCH_TOL_M = 50.0       # same structure if chainages within 50 m
COORD_TOL_M = 25.0                # KMZ end-point vs coordinates given in Schedule A

# Output
OUTPUT_DIRNAME = "outputs"
