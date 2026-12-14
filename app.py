import pandas as pd
import streamlit as st
from parser import (
    compute_scores,
    parse_all_sectionals_multi_meeting,
    parse_single_racecard,
    split_card_races,
)

st.set_page_config(page_title="HKJC Strong Finish & Card Analyzer", layout="wide")
st.title("HKJC Strong Finish & Card Analyzer")
st.caption("Surface (Turf/AWT), Course & Distance Normalized Multi-Meeting Analyzer.")

st.sidebar.header("Scoring Weights")
weights = {
    "close": st.sidebar.slider("Strong Finish (Normalized 400m/200m)", 0.0, 5.0, 3.0, 0.1),
    "gain": st.sidebar.slider("Positions Gained in Straight", 0.0, 5.0, 1.8, 0.1),
    "form": st.sidebar.slider("Recent Form & Rtg Momentum", 0.0, 5.0, 1.2, 0.1),
    "draw": st.sidebar.slider("Draw & Weight Advantage", 0.0, 3.0, 0.8, 0.1),
}

st.sidebar.header("Surface & History Filters")
max_sec_runs = st.sidebar.slider("Max Past Sectional Runs to Average", 1, 5, 3, 1)
strict_surface = st.sidebar.checkbox("Strict Surface Match (Ignore Turf splits for AWT & vice versa)", value=False)
expand_all = st.sidebar.checkbox("Expand All Races by Default", value=True)
only_alerts = st.sidebar.checkbox("Show Only Alert Runners in Summary", value=False)

tab_card, tab_sec = st.tabs(["1. Paste Race Card(s)", "2. Paste Multi-Meeting Sectionals"])

with tab_card:
    raw_card = st.text_area(
        "Paste upcoming HKJC Race Card(s)",
        height=200,
        placeholder="Paste Race 1, Race 2, ... or 'All Races' from HKJC Race Card here...",
    )

with tab_sec:
    raw_sec = st.text_area(
        "Paste 1 or multiple past HKJC Sectional Time meetings (one below the other)",
        height=200,
        placeholder="Paste Meeting 1 Sectionals, then paste Meeting 2 & Meeting 3 Sectionals right underneath...",
    )

card_races = split_card_races(raw_card)
df_sec_raw, meeting_cnt = parse_all_sectionals_multi_meeting(raw_sec)

if not card_races and df_sec_raw.empty:
    st.info("Paste upcoming Race Card(s) in Tab 1 and/or 1-5 past Sectional Meetings in Tab 2.")
else:
    status_parts = []
    if card_races:
        status_parts.append(f"Card Races: {len(card_races)} ({', '.join(f'R{n}' for n in sorted(card_races))})")
    if not df_sec_raw.empty:
        turf_cnt = int((df_sec_raw["Surface"] == "Turf").sum())
        awt_cnt = int((df_sec_raw["Surface"] == "AWT").sum())
        status_parts.append(
            f"Meetings: {meeting_cnt} | Total Runs: {len(df_sec_raw)} (Turf: {turf_cnt}, AWT: {awt_cnt})"
        )
    st.success(" | ".join(status_parts))

    summary_rows = []
    race_results = {}

    if card_races:
        for r_num, (card_title, card_chunk) in sorted(card_races.items()):
            df_c, c_course, c_dist, c_surf = parse_single_racecard(card_chunk)
            if not df_c.empty:
                meta_str = " ".join(x for x in [c_course, f"{c_dist}m" if c_dist else "", c_surf] if x)
                full_lbl = f"{card_title} [{meta_str}]" if meta_str else card_title
                ranked = compute_scores(
                    df_c,
                    df_sec_raw,
                    weights,
                    max_runs=max_sec_runs,
                    target_course=c_course,
                    target_dist=c_dist,
                    target_surface=c_surf,
                    strict_surface=strict_surface,
                )
                race_results[r_num] = (full_lbl, ranked)
    elif not df_sec_raw.empty:
        for surf_lbl in ["Turf", "AWT"]:
            sub_sec = df_sec_raw[df_sec_raw["Surface"] == surf_lbl]
            if not sub_sec.empty:
                idx_key = 1 if surf_lbl == "Turf" else 2
                race_results[idx_key] = (
                    f"Normalized Sectional Leaderboard - {surf_lbl} ({len(sub_sec)} runs)",
                    compute_scores(pd.DataFrame(), sub_sec, weights, max_runs=max_sec_runs, target_surface=surf_lbl),
                )

    for r_num, (title, ranked) in race_results.items():
        if ranked.empty:
            continue
        top = ranked.iloc[0]
        summary_rows.append({
            "Race": f"R{r_num}",
            "Tag": "🏆 #1 Top Pick",
            "No": int(top["No"]) if pd.notna(top.get("No")) else None,
            "Horse": top["Horse"],
            "Last_Run": top.get("Last_Run_Info", "-"),
            "Rel_400m": top.get("Rel_400m"),
            "Avg_400m": top.get("Avg_400m"),
            "Power_Score": top["Power_Score"],
            "Alert": top["Alert"],
        })
        for _, r in ranked.iloc[1:].iterrows():
            if r["Alert"] != "-":
                summary_rows.append({
                    "Race": f"R{r_num}",
                    "Tag": "⚡ Alert Runner",
                    "No": int(r["No"]) if pd.notna(r.get("No")) else None,
                    "Horse": r["Horse"],
                    "Last_Run": r.get("Last_Run_Info", "-"),
                    "Rel_400m": r.get("Rel_400m"),
                    "Avg_400m": r.get("Avg_400m"),
                    "Power_Score": r["Power_Score"],
                    "Alert": r["Alert"],
                })

    if summary_rows:
        st.subheader("Meeting Quick Sheet (Top Picks & Normalized Alerts)")
        df_summary = pd.DataFrame(summary_rows)
        if only_alerts:
            df_summary = df_summary[df_summary["Alert"] != "-"]
        st.dataframe(df_summary.reset_index(drop=True), use_container_width=True)

    for r_num, (title, ranked) in race_results.items():
        with st.expander(f"{title} ({len(ranked)} runners)", expanded=expand_all):
            top3 = ranked.head(3)
            cols = st.columns(min(3, len(top3)))
            for i, (_, r) in enumerate(top3.iterrows()):
                with cols[i]:
                    no_lbl = int(r["No"]) if pd.notna(r.get("No")) else "?"
                    rel400 = f"{r['Rel_400m']:+.2f}s" if pd.notna(r.get("Rel_400m")) else "N/A"
                    avg400 = f"{r['Avg_400m']:.2f}s" if pd.notna(r.get("Avg_400m")) else "N/A"
                    st.metric(
                        label=f"#{i+1}: {no_lbl}. {r['Horse']}",
                        value=f"{r['Power_Score']} pts",
                        delta=f"Rel 400m: {rel400} (Raw {avg400})",
                    )

            preferred_cols = [
                "No", "Horse", "Draw", "Wt", "Jockey", "Trainer",
                "Sec_Runs", "Last_Run_Info", "Last_Fin", "Pos_Gained",
                "Rel_400m", "Rel_200m", "Avg_400m", "Avg_200m",
                "Strong_Finish_Idx", "Form_Idx", "Power_Score", "Alert",
            ]
            show_cols = [c for c in preferred_cols if c in ranked.columns]
            st.dataframe(ranked[show_cols].reset_index(drop=True), use_container_width=True)

    if not df_sec_raw.empty:
        with st.expander(f"Raw Sectional History Pool ({len(df_sec_raw)} runs across {meeting_cnt} meeting(s))", expanded=False):
            st.dataframe(df_sec_raw.reset_index(drop=True), use_container_width=True)
