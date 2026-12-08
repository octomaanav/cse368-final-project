import streamlit as st

from backend import extract, improve, llm
from backend.skills import display, find_skills, supported_skills


def _bullets(items: list[str]) -> None:
    st.markdown("\n".join(f"- {i}" for i in items) if items else "—")

# Render the model output into readable format
def render_review(result: dict, resume: str) -> None:
    """Show the output of llm.analyze() (the core resume review)."""
    score = result["score"]
    c1, c2 = st.columns([1, 4])
    c1.metric("Match score", f"{score}/100" if score is not None else "n/a")
    c2.caption("An approximate score from the LLM, based mostly on how many required "
               "qualifications the resume shows. It is not a probability of getting the job and "
               "can move by 10+ points when the wording or settings change.")
    c2.write(result["overall_assessment"] or "—")

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**Matching skills**")
        _bullets(result["matched_skills"])
    with c2:
        st.markdown("**Missing qualifications**")
        _bullets(result["missing_skills"])
    with c3:
        st.markdown("**Unclear or partial matches**")
        _bullets(result["unclear_skills"])

    st.markdown("**Relevant experience and projects**")
    _bullets(result["relevant_experience"])
    st.markdown("**Recommendations**")
    _bullets(result["recommendations"])

    supported = supported_skills(resume)
    st.markdown("**Suggested keywords**")
    lines = []
    for kw in result["suggested_keywords"]:
        lacking = find_skills(kw) - supported
        if lacking:
            names = ", ".join(display(s) for s in sorted(lacking))
            lines.append(f"{kw} *your resume shows no evidence of {names}; only add it if true*")
        else:
            lines.append(kw)
    _bullets(lines)


def _keyword_check(resume: str, jd: str) -> None:
    report = improve.keyword_report(resume, jd)
    recognised = (len(report["present"]) + len(report["add_explicitly"])
                  + len(report["hedged"]) + len(report["missing"]))
    st.caption(f"A quick check without the LLM: {recognised} skill(s) from the job description "
               "were found by exact matching against a fixed skill list, so nothing here is made "
               "up. To rewrite a section, choose it below and click **Suggest improvements**.")
    if recognised < 5:
        st.info("This job description doesn't name many specific skills or tools that this check "
                "recognises. Rely on **Suggest improvements** below for feedback.")
    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("Already in your resume")
        st.write(", ".join(report["present"]) or "—")
    with c2:
        st.markdown(" Safe to add (you have the evidence)")
        for k in report["add_explicitly"]:
            st.write(f"{k['keyword']} (you list {k['because']})")
        if not report["add_explicitly"]:
            st.write("—")
    with c3:
        st.markdown(" Missing: don't add unless true")
        st.write(", ".join(report["missing"]) or "—")
        if report["hedged"]:
            st.caption("Mentioned only as learning or unsure: " + ", ".join(report["hedged"]))


def _show_result(res: dict) -> None:
    g = res["grounding"]
    if g["passed"]:
        msg = "Every skill and number in the rewrite appears in your resume."
        if g["attempts"] > 1:
            fixed = ", ".join(i["item"] for i in g["first_attempt_issues"])
            msg += f" (The first draft added unsupported claims ({fixed}), which were removed automatically.)"
        st.success(msg)
    else:
        st.warning("**Check before using:** the rewrite still contains claims your resume "
                   "does not support:\n\n" + "\n".join(f"- {i['detail']}" for i in g["issues"]))
    if g.get("attribution_warnings"):
        st.warning("**Skills moved onto a different bullet:** the rewrite connects skills to "
                   "work that did not mention them before. Keep these only if true:\n\n"
                   + "\n".join(f"- {w['detail']}" for w in g["attribution_warnings"]))
    st.caption("The automatic checks catch new skills, numbers, and skills moved between bullets. "
               "They cannot catch reworded exaggerations (e.g. 'followed a tutorial' → "
               "'developed'), so read the rewrite yourself.")

    left, right = st.columns(2)
    left.markdown("**Original**")
    left.code(res["original_text"], language=None, wrap_lines=True)
    right.markdown("**Suggested rewrite**")
    right.code(res["improved_text"], language=None, wrap_lines=True)
    if "[" in res["improved_text"]:
        st.info("Text in [square brackets] is a placeholder. Replace it with real numbers or remove it.")

    if res["changes"]:
        with st.expander(f"What changed and why ({len(res['changes'])})"):
            for c in res["changes"]:
                if c["original"]:
                    st.markdown(f"~~{c['original']}~~  \n→ {c['improved']}")
                st.caption(c["reason"])

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Keywords you can truthfully use**")
        for k in res["keyword_suggestions"]:
            ev = f' (from your resume: "{k["evidence"]}")' if k["evidence"] else ""
            st.markdown(f"- **{k['keyword']}**{ev}")
        if not res["keyword_suggestions"]:
            st.write("—")
        if res["rejected_keywords"]:
            with st.expander(f"Keywords dropped as unsupported ({len(res['rejected_keywords'])})"):
                for k in res["rejected_keywords"]:
                    st.markdown(f"- {k['keyword']}: {k['reason']}")
    with c2:
        st.markdown("**Job requirements left out on purpose**")
        st.caption("Your resume shows no evidence of these, so they were not added.")
        for gap in res["gaps_not_added"] or ["—"]:
            st.markdown(f"- {gap}")

    if res["questions_for_candidate"]:
        st.markdown("**Answer these to strengthen the section truthfully**")
        for q in res["questions_for_candidate"]:
            st.markdown(f"- {q}")


def render_improvement_assistant(resume: str, jd: str, key: str = "improve") -> None:
    st.subheader("Resume Improvement Assistant")
    st.caption("Rewrites one section of your resume for this job using only facts already "
               "in your resume, then checks the rewrite for anything that was added.")
    if not resume.strip() or not jd.strip():
        st.info("Provide a resume and a job description first.")
        return

    with st.expander("Keyword check against the job description", expanded=True):
        _keyword_check(resume, jd)

    sections = improve.split_sections(resume)
    options = list(sections) + ([improve.WHOLE_RESUME] if improve.WHOLE_RESUME not in sections else [])
    default = next((i for i, n in enumerate(options) if n in ("Experience", "Projects")), 0)
    choice = st.selectbox("Section to improve", options, index=default, key=f"{key}_section")
    section_text = resume if choice == improve.WHOLE_RESUME else sections[choice]
    with st.expander("Section text"):
        st.text(section_text)
    request = st.text_input("Optional: what should the rewrite focus on?", key=f"{key}_request",
                            placeholder="e.g. emphasize backend work, make bullets shorter")

    if st.button("Suggest improvements", type="primary", key=f"{key}_go"):
        try:
            with st.spinner("Rewriting with the local LLM and checking it against your resume "
                            "(usually 20-60 seconds)..."):
                st.session_state[f"{key}_result"] = improve.improve_section(
                    resume, jd, section_text=section_text, section_name=choice, request=request)
        except llm.LLMError as e:
            st.error(str(e))

    res = st.session_state.get(f"{key}_result")
    if res and res["section"] == choice:
        _show_result(res)

#Puts file text into text box using session state
def _load_upload(kind: str) -> None:
    f = st.session_state.get(f"{kind}_file")
    if f is None:
        return
    try:
        st.session_state[f"{kind}_text"] = extract.extract_text(f.name, f.getvalue())
        st.session_state[f"{kind}_msg"] = ("success", f"Loaded text from {f.name}. Check it below.")
    except extract.ExtractError as e:
        st.session_state[f"{kind}_msg"] = ("error", f"{f.name}: {e}")

#Custom component for text box and file uploader, uses session state to paste text from file into the text box
def _input_block(col, kind: str, label: str) -> str:
    with col:
        st.subheader(label)
        st.file_uploader(f"Upload {label.lower()} (PDF, DOCX, or TXT)",
                         type=extract.SUPPORTED_TYPES, key=f"{kind}_file",
                         on_change=_load_upload, args=(kind,))
        msg = st.session_state.get(f"{kind}_msg")
        if msg:
            (st.success if msg[0] == "success" else st.error)(msg[1])
        text = st.text_area(f"{label} text", key=f"{kind}_text", height=300,
                            placeholder="Paste text here, or upload a file above.")
        st.caption(f"{len(text.split())} words")
    return text


def main() -> None:
    #Build page layout
    st.set_page_config(page_title="Resume Reviewer", layout="wide")
    st.title("Resume Reviewer")
    st.caption("Compare a resume with a job description using a local LLM, then improve "
               "individual sections without inventing experience. Everything runs locally "
               "through Ollama. The output is AI-generated feedback, not a hiring "
               "recommendation, and can be wrong.")
    a, b = st.columns(2)
    resume = _input_block(a, "resume", "Resume")
    jd = _input_block(b, "jd", "Job description")

    ready = bool(resume.strip() and jd.strip())
    if st.button("Review", type="primary", disabled=not ready,
                 help=None if ready else "Add a resume and a job description first."):
        try:
            with st.spinner("Reviewing with the local LLM (this can take 10-30 seconds)..."):
                st.session_state["review"] = {"inputs": (resume, jd),
                                              "result": llm.analyze(resume, jd)}
            st.session_state.pop("improve_result", None)
        except llm.LLMError as e:
            st.error(str(e))

    review = st.session_state.get("review")
    if review is None:
        st.info("Upload or paste a resume and a job description, then click **Review**.")
        return
    if review["inputs"] != (resume, jd):
        st.warning("The resume or job description changed since the last review. "
                   "Click **Review** to update the results.")
        return

    st.header("Review")
    render_review(review["result"], resume)
    st.divider()
    render_improvement_assistant(resume, jd)


if __name__ == "__main__":
    main()
