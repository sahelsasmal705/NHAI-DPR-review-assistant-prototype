"""Command-line entry point.

    python run_review.py --data data --out outputs [--llm]
"""
import argparse
import os

from dpr_review.llm_layer import officer_text, polish_with_llm
from dpr_review.pipeline import run_review
from dpr_review.report import write_excel, write_json, write_markdown


def main():
    ap = argparse.ArgumentParser(description="NHAI DPR Review Assistant")
    ap.add_argument("--data", default="data", help="folder containing the extracted sample files")
    ap.add_argument("--out", default="outputs", help="where to write the reports")
    ap.add_argument("--llm", action="store_true", help="polish wording with an LLM (needs ANTHROPIC_API_KEY)")
    args = ap.parse_args()

    res = run_review(args.data, progress=print)
    fs = res["findings"]
    texts = polish_with_llm(fs) if args.llm else {f.id: officer_text(f) for f in fs}
    os.makedirs(args.out, exist_ok=True)
    x = write_excel(os.path.join(args.out, "DPR_Review_Observations.xlsx"), res, texts)
    j = write_json(os.path.join(args.out, "observations.json"), res, texts)
    m = write_markdown(os.path.join(args.out, "Review_Report.md"), res, texts)
    print("\nSeverity counts:", {s: sum(1 for f in fs if f.severity == s) for s in ("Critical", "Major", "Minor", "Advisory")})
    print("Wrote:", x, j, m, sep="\n  ")


if __name__ == "__main__":
    main()
