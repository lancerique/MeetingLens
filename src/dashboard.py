"""MeetingLens Phase 6B: local meeting intelligence and processing workbench.

Run from the project root:
python -m streamlit run src/dashboard.py --server.address 127.0.0.1 --browser.gatherUsageStats false
"""
from pathlib import Path
import math

import pandas as pd
import streamlit as st

from dashboard_data import (
    CATEGORY_NAMES, CATEGORIES, DashboardDataError, aligned_to_source,
    count_categories, discover_analyses, discover_runs, estimated_cost, evidence_state,
    filter_findings, filter_segments, load_corrections, load_report, load_transcript,
    local_bytes, local_file, output_root, recorded_tokens, timecode, warnings_count,
)

from workbench_ui import workbench

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PAGES = ("Overview", "Findings", "Actions & commitments", "Transcript", "Corrections", "Exports")

st.set_page_config(page_title="MeetingLens", page_icon="🎙️", layout="wide",
                   initial_sidebar_state="expanded")


def category_label(category: str) -> str:
    return CATEGORY_NAMES.get(category, category.replace("_", " ").title())


def plain(text) -> None:
    # Render report-supplied text as text, never as HTML or Markdown.
    st.text(str(text), width="stretch", wrap=True)


def seconds_label(value) -> str:
    if not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        return "Not recorded"
    minutes, secs = divmod(int(value), 60)
    return f"{minutes}m {secs:02d}s" if minutes else f"{secs}s"


def read_optional_transcript(path, root, *, corrected=False):
    if not local_file(path, root):
        return None
    try:
        return load_transcript(path, root, corrected=corrected)
    except DashboardDataError as exc:
        st.warning(str(exc))
        return None


def evidence_details(finding, raw_index):
    evidence = finding["evidence"]
    if not evidence:
        st.warning("No source evidence is recorded for this finding.")
    for e in evidence:
        with st.container(border=True):
            plain(f"Segment {e['segment_id']}  ·  {timecode(e['start'])}–{timecode(e['end'])}  ·  {e['speaker']}")
            plain(e["quote"])
            state = evidence_state(e, raw_index)
            if state == "Exact text match":
                st.caption("Exact quote and timestamp match in the raw transcript")
            elif state == "Source unavailable":
                st.caption("Raw transcript unavailable for independent matching")
            else:
                st.warning(state)


def finding_card(f, *, raw_index, expand=False):
    with st.container(border=True):
        header = f"{f['id']}  ·  {category_label(f['category'])}  ·  {f['status'].title()}"
        plain(header)
        plain(f["statement"])
        if f["category"] in ("action", "commitment"):
            plain(f"Owner: {f['owner'] or 'Not established'}  |  Due: {f['due'] or 'Not established'}")
        with st.expander(f"Source evidence ({len(f['evidence'])})", expanded=expand):
            evidence_details(f, raw_index)


def overview(report, raw_index):
    meta, findings = report["metadata"], report["findings"]
    counts = count_categories(findings)
    tokens = recorded_tokens(meta)
    st.header("Executive overview")
    cols = st.columns(4)
    cols[0].metric("Findings", len(findings))
    cols[1].metric("Actions & commitments", counts.get("action", 0) + counts.get("commitment", 0))
    cols[2].metric("Opportunities", counts.get("opportunity", 0))
    cols[3].metric("Processing time", seconds_label(meta.get("current_execution_seconds")))
    left, right = st.columns([3, 2], gap="large")
    with left:
        st.subheader("Executive summary")
        by_id = {f["id"]: f for f in findings}
        if not report["executive_summary_ids"]:
            st.info("No executive findings were selected.")
        for fid in report["executive_summary_ids"]:
            finding_card(by_id[fid], raw_index=raw_index)
    with right:
        with st.container(border=True):
            st.subheader("Findings by category")
            nonempty = [(category_label(k), n) for k, n in counts.items() if n]
            if nonempty:
                frame = pd.DataFrame(nonempty, columns=["Category", "Findings"])
                st.bar_chart(frame, x="Category", y="Findings", horizontal=True)
            else:
                st.caption("No findings extracted.")
        with st.container(border=True):
            st.subheader("Execution details")
            provider = meta.get("provider")
            if isinstance(provider, dict):
                plain(f"Model: {provider.get('model', 'Unknown')}")
                plain(f"Provider: {provider.get('provider', 'Unknown')}")
            plain(f"Profile: {meta.get('profile', 'Unknown')}")
            plain(f"Source: {meta.get('source', 'Unknown')}")
            plain(f"Chunks: {meta.get('chunks_processed', '?')}/{meta.get('chunks_total', '?')}")
            plain(f"Reused chunks: {meta.get('chunks_reused', 0)}")
            st.metric("Validation warnings", warnings_count(meta))
            st.caption("Includes rejected findings, cleared fields and rejected suggestions; not a count of all factual errors.")
            warnings = meta.get("validation_warnings")
            if isinstance(warnings, dict) and warnings:
                with st.expander("Warning breakdown"):
                    for key, value in warnings.items():
                        plain(f"{key.replace('_', ' ').title()}: {value}")
        with st.container(border=True):
            st.subheader("Token usage")
            if tokens["input_tokens"] is None:
                st.caption("Current-execution token counts were not recorded.")
            else:
                a, b = st.columns(2)
                a.metric("Input", f"{tokens['input_tokens']:,}")
                b.metric("Output", f"{tokens['output_tokens']:,}")
                st.caption("Extraction plus ranking during the recorded execution; previous runs and retries are not included.")
                if isinstance(provider, dict) and provider.get("provider") == "claude":
                    is_sonnet = provider.get("model") == "claude-sonnet-5-5"
                    with st.expander("Estimate API cost", expanded=is_sonnet):
                        rate_in = st.number_input("USD / 1M input tokens", min_value=0.0,
                                                 value=2.0 if is_sonnet else 0.0,
                                                 step=0.1, key=f"rate_input_{provider.get('model', 'unknown')}")
                        rate_out = st.number_input("USD / 1M output tokens", min_value=0.0,
                                                  value=10.0 if is_sonnet else 0.0,
                                                  step=0.1, key=f"rate_output_{provider.get('model', 'unknown')}")
                        if rate_in or rate_out:
                            cost = estimated_cost(meta, rate_in, rate_out)
                            st.metric("Estimated recorded cost", f"${cost:,.2f}")
                        else:
                            st.caption("Enter your model's prices to calculate an estimate.")
                        st.caption("Editable illustrative rates, not live billing. Check current pricing and your actual usage.")


def browse_findings(report, raw_index, *, actions_only=False):
    items = report["findings"]
    prefix = "actions" if actions_only else "findings"
    st.header("Actions & commitments" if actions_only else "Explore findings")
    if actions_only:
        items = [f for f in items if f["category"] in ("action", "commitment")]
        st.caption("Review reported or proposed items separately from agreed commitments. Owners and due dates may not have been established.")
        cols = st.columns(3)
        cols[0].metric("Items", len(items))
        cols[1].metric("Agreed", sum(f["status"] == "agreed" for f in items))
        cols[2].metric("No owner established", sum(not f["owner"] for f in items))
    col1, col2 = st.columns([2, 1])
    query = col1.text_input("Search statement, evidence, speaker or ID", key=f"{prefix}_query")
    statuses = col2.multiselect("Status", sorted({f["status"] for f in items}),
                                key=f"{prefix}_statuses")
    categories_all = [c for c in CATEGORIES if any(f["category"] == c for f in items)]
    categories_all += sorted({f["category"] for f in items} - set(categories_all))
    col3, col4 = st.columns(2)
    categories = col3.multiselect("Category", categories_all, format_func=category_label,
                                   key=f"{prefix}_categories")
    speakers = col4.multiselect("Evidence speaker", sorted({e["speaker"] for f in items for e in f["evidence"]}),
                                 key=f"{prefix}_speakers")
    filtered = filter_findings(items, query=query, categories=categories,
                               statuses=statuses, speakers=speakers)
    st.caption(f"{len(filtered)} of {len(items)} findings")
    if not filtered:
        st.info("No findings match these filters.")
        return
    rows = []
    for f in filtered:
        row = {"ID": f["id"], "Category": category_label(f["category"]),
               "Status": f["status"].title(), "Statement": f["statement"],
               "First evidence": timecode(f["evidence"][0]["start"]) if f["evidence"] else "—",
               "Evidence": len(f["evidence"])}
        if actions_only:
            row["Owner"] = f["owner"] or "Not established"
            row["Due"] = f["due"] or "Not established"
        rows.append(row)
    frame = pd.DataFrame(rows)
    st.dataframe(frame, hide_index=True, width="stretch", height=360,
                 column_config={"Statement": st.column_config.TextColumn(width="large")})
    by_id = {f["id"]: f for f in filtered}
    selected_id = st.selectbox("Inspect finding and source evidence", list(by_id),
                               format_func=lambda fid: f"{fid} · {by_id[fid]['statement'][:100]}",
                               key=f"{prefix}_detail")
    finding_card(by_id[selected_id], raw_index=raw_index, expand=True)


def transcript_page(run, analysis, root, raw):
    st.header("Transcript")
    versions = {}
    if raw is not None:
        versions["Raw Whisper transcript"] = raw
    speaker_path = run / "diarization" / "transcript_speakers.json"
    speakers = read_optional_transcript(speaker_path, root)
    if speakers is not None:
        if raw is not None and aligned_to_source(raw, speakers):
            versions["Speaker-aligned transcript"] = speakers
        else:
            st.warning("Speaker transcript could not be matched to the raw source and is not shown.")
    if analysis is not None:
        corrected = read_optional_transcript(analysis / "corrected_transcript.json", root, corrected=True)
        if corrected is not None:
            if raw is not None and aligned_to_source(raw, corrected):
                versions["Analysis transcript (approved corrections)"] = corrected
            else:
                st.warning("Analysis transcript could not be matched to the raw source and is not shown.")
    if not versions:
        st.info("No readable transcript is available for this run.")
        return
    choices = list(versions)
    default = choices.index("Speaker-aligned transcript") if "Speaker-aligned transcript" in choices else 0
    version = st.selectbox("Transcript version", choices, index=default)
    segments = versions[version]
    c1, c2, c3 = st.columns(3)
    c1.metric("Segments", len(segments))
    duration = max((s["end"] for s in segments), default=0)
    c2.metric("Last timestamp", timecode(duration))
    c3.metric("Assigned speakers", len({s["speaker"] for s in segments if s["speaker"] != "UNKNOWN"}))
    c1, c2 = st.columns([2, 1])
    query = c1.text_input("Search transcript or segment ID", key="transcript_query")
    selected_speakers = c2.multiselect("Speaker", sorted({s["speaker"] for s in segments}),
                                       key="transcript_speakers")
    filtered = filter_segments(segments, query, selected_speakers)
    st.caption(f"{len(filtered):,} of {len(segments):,} matching segments")
    if not filtered:
        st.info("No matching transcript segments.")
        return
    page_size = 100
    pages = max(1, math.ceil(len(filtered) / page_size))
    page = st.number_input(f"Page (of {pages})", min_value=1, max_value=pages,
                           step=1, value=1, key=f"transcript_page_{pages}")
    offset = (int(page) - 1) * page_size
    table = [{"Segment": s["segment_id"], "Start": timecode(s["start"]),
              "End": timecode(s["end"]), "Speaker": s["speaker"], "Transcript": s["text"]}
             for s in filtered[offset:offset+page_size]]
    st.dataframe(pd.DataFrame(table), hide_index=True, width="stretch", height=520,
                 column_config={"Transcript": st.column_config.TextColumn(width="large")})
    st.caption("Speaker labels are upstream estimates. Verify attribution against the recording.")


def corrections_page(analysis, root, raw_index):
    st.header("Correction suggestions")
    st.caption("These are proposed changes, not approved corrections. The dashboard never changes the source transcript.")
    path = analysis / "correction_suggestions.json"
    try:
        suggestions = load_corrections(path, root)
    except DashboardDataError as exc:
        st.info(str(exc))
        return
    st.metric("Suggestions", len(suggestions))
    if not suggestions:
        st.info("No correction suggestions were recorded.")
        return
    rows = []
    for i, c in enumerate(suggestions, 1):
        segment = raw_index.get(c["segment_id"]) if raw_index is not None else None
        status = ("Source unavailable" if raw_index is None else
                  "Exact text match" if segment and c["original"] and c["original"] in segment["raw_text"]
                  else "Check source")
        rows.append({"Suggestion": i, "Segment": c["segment_id"],
                     "Original": c["original"], "Proposed": c["replacement"],
                     "Source check": status})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height=340)
    index = st.selectbox("Inspect suggestion", range(len(suggestions)),
                         format_func=lambda i: f"#{i+1} · Segment {suggestions[i]['segment_id']}")
    c = suggestions[index]
    with st.container(border=True):
        plain(f"Original: {c['original']}")
        plain(f"Proposed: {c['replacement']}")
        if raw_index is not None and c["segment_id"] in raw_index:
            segment = raw_index[c["segment_id"]]
            plain(f"Raw segment · {timecode(segment['start'])}")
            plain(segment["raw_text"])
        else:
            st.caption("Raw segment unavailable.")


def exports_page(run, analysis, root):
    st.header("Exports")
    st.caption("Download existing files as generated. No files are modified or sent to a model.")
    choices = [
        (analysis / "meeting_intelligence.md", "Executive report", "text/markdown"),
        (analysis / "meeting_intelligence.json", "Structured intelligence", "application/json"),
        (analysis / "correction_suggestions.json", "Correction suggestions", "application/json"),
        (analysis / "correction_audit.json", "Correction audit", "application/json"),
        (analysis / "corrected_transcript.json", "Analysis transcript", "application/json"),
        (run / "transcript.json", "Raw transcript", "application/json"),
        (run / "diarization" / "transcript_speakers.json", "Speaker transcript", "application/json"),
    ]
    for path, label, mime in choices:
        if not local_file(path, root):
            continue
        try:
            data = local_bytes(path, root)
        except DashboardDataError as exc:
            st.warning(str(exc))
            continue
        left, right = st.columns([3, 1])
        with left:
            st.text(label)
            plain(f"{path.name} · {len(data) / 1024:,.1f} KB")
        with right:
            st.download_button("Download", data=data, file_name=path.name, mime=mime,
                               key=f"export_{path.name}", width="stretch")
        st.divider()


def main():
    root = output_root(PROJECT_ROOT)
    with st.sidebar:
        st.title("MeetingLens")
        st.caption("Local meeting intelligence")
        mode = st.selectbox("Mode", ("Meeting library", "Processing workbench"), key="app_mode")
        if mode == "Processing workbench":
            st.caption("Local processing · Explicit external API approval")
        else:
            st.button("Refresh meeting library", width="stretch")
        runs = discover_runs(root) if mode == "Meeting library" else []
        if mode == "Processing workbench":
            pass
        elif not runs:
            st.info("No completed runs found.")
            plain(root)
            st.caption("The dashboard reads existing MeetingLens output files.")
        else:
            run = st.selectbox("Meeting run", [r.path for r in runs],
                               format_func=lambda p: " / ".join(p.relative_to(root).parts),
                               key="meeting_run")
            analyses = discover_analyses(run, root)
            by_path = {a.path: a.label for a in analyses}
            analysis = (st.selectbox("Intelligence analysis", list(by_path),
                                     format_func=lambda p: by_path[p],
                                     key=f"analysis_{run.relative_to(root)}")
                        if analyses else None)
            nav = st.radio("Workspace", PAGES if analysis else ("Transcript",),
                           key=f"navigation_{bool(analysis)}", label_visibility="collapsed")
            st.divider()
            st.caption("Read-only · No model requests")
    if mode == "Processing workbench":
        workbench(PROJECT_ROOT, root)
        return
    if not runs:
        st.title("Meeting intelligence")
        st.info("Generate a transcript with MeetingLens, then refresh the meeting library.")
        return
    st.title("Meeting intelligence")
    plain(run.parent.name + "  /  " + run.name if run != root else run.name)
    raw = read_optional_transcript(run / "transcript.json", root)
    raw_index = {s["segment_id"]: s for s in raw} if raw is not None else None
    if analysis is None:
        st.info("No completed intelligence analysis for this run. Use the existing intelligence CLI, then refresh.")
        transcript_page(run, None, root, raw)
        return
    # Exports and transcripts remain available even if an analysis is malformed.
    try:
        report = load_report(analysis / "meeting_intelligence.json", root)
    except DashboardDataError as exc:
        st.error(str(exc))
        if nav == "Transcript":
            transcript_page(run, analysis, root, raw)
        elif nav == "Exports":
            exports_page(run, analysis, root)
        return
    if report["metadata"].get("preview"):
        st.warning("Partial preview — not a whole-meeting analysis.")
    else:
        st.caption("AI-generated draft. Verify conclusions, speaker attribution and commitments against the original recording.")
    if nav == "Overview":
        overview(report, raw_index)
    elif nav == "Findings":
        browse_findings(report, raw_index)
    elif nav == "Actions & commitments":
        browse_findings(report, raw_index, actions_only=True)
    elif nav == "Transcript":
        transcript_page(run, analysis, root, raw)
    elif nav == "Corrections":
        corrections_page(analysis, root, raw_index)
    else:
        exports_page(run, analysis, root)


if __name__ == "__main__":
    main()
