"""Streamlit UI:  streamlit run app.py"""
import os
import tempfile

import pandas as pd
import streamlit as st

from dpr_review.llm_layer import officer_text, polish_with_llm
from dpr_review.pipeline import run_review
from dpr_review.report import write_excel

st.set_page_config(page_title="NHAI DPR Review Assistant", layout="wide")
st.title("NHAI DPR Review Assistant")
st.caption("Evidence-linked validation of DPR schedules, reports and design data. "
           "All findings are machine-generated and **for officer review**.")

with st.sidebar:
    st.header("Input")
    folder = st.text_input("Folder with extracted sample files", "data")
    uploads = st.file_uploader("...or upload files (Schedule A/B PDF, DPR PDF, Curve xlsx, KMZ)",
                               accept_multiple_files=True, type=["pdf", "xlsx", "kmz", "kml"])
    use_llm = st.checkbox("Polish wording with LLM (needs ANTHROPIC_API_KEY)", value=False)
    run = st.button("Run review", type="primary")

if run:
    data_dir = folder
    if uploads:
        data_dir = tempfile.mkdtemp()
        for u in uploads:
            with open(os.path.join(data_dir, u.name), "wb") as fh:
                fh.write(u.getbuffer())
    try:
        with st.spinner("Parsing documents and running checks ..."):
            res = run_review(data_dir)
            fs = res["findings"]
            texts = polish_with_llm(fs) if use_llm else {f.id: officer_text(f) for f in fs}
            xlsx = write_excel(os.path.join(tempfile.mkdtemp(), "DPR_Review_Observations.xlsx"), res, texts)
        st.session_state.update(res=res, texts=texts, xlsx=xlsx)
    except FileNotFoundError as e:
        st.error(str(e))

if "res" in st.session_state:
    res, texts = st.session_state["res"], st.session_state["texts"]
    fs = res["findings"]
    cols = st.columns(4)
    for col, sev in zip(cols, ["Critical", "Major", "Minor", "Advisory"]):
        col.metric(sev, sum(1 for f in fs if f.severity == sev))

    sev_f = st.multiselect("Severity", ["Critical", "Major", "Minor", "Advisory"],
                           default=["Critical", "Major", "Minor", "Advisory"])
    cat_f = st.multiselect("Category", sorted({f.category for f in fs}), default=sorted({f.category for f in fs}))
    shown = [f for f in fs if f.severity in sev_f and f.category in cat_f]

    tab1, tab2, tab3 = st.tabs(["Observations", "Checks run (incl. passes)", "Download"])
    with tab1:
        for f in shown:
            with st.expander(f"{f.id} · {f.severity} · {f.title}"):
                st.write(texts.get(f.id, f.detail))
                st.markdown("**Evidence**")
                st.table(pd.DataFrame([dict(Document=e.doc, Page=e.page, Where=e.where, Value=e.value) for e in f.evidence]))
                st.caption(f"Requirement: {f.requirement or '-'}  |  Confidence: {f.confidence}  |  {f.review_status}")
    with tab2:
        df = pd.DataFrame(res["check_log"])
        df["result"] = df.apply(lambda r: "no data" if r.checked == 0 else ("PASS" if r.issues == 0 else "ISSUES"), axis=1)
        st.dataframe(df, width="stretch", hide_index=True)
    with tab3:
        with open(st.session_state["xlsx"], "rb") as fh:
            st.download_button("Download Excel report", fh.read(), file_name="DPR_Review_Observations.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
else:
    st.info("Put the extracted sample files in the `data/` folder (or upload them) and click **Run review**.")
