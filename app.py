import pandas as pd
import streamlit as st
from parser import (
    compute_scores,
    parse_single_racecard,
    parse_single_sectionals,
    split_card_races,
    split_sec_races,
)

st.set_page_config(page_title="HKJC Strong Finish & Card Analyzer", layout="wide")
st.title("HKJC Strong Finish & Card Analyzer")
st.caption("Multi-race batch parser for HKJC Race Card & Sectional Time copy-pastes.")

# --- Sidebar Controls ---
st.sidebar.header("Scoring Weights")
weights = {
    "close": st.sidebar.slider("Strong Finish (Final 400m & 200m)", 0.0, 5.0, 3.0, 0.1),
    "gain": st.sidebar.slider("Positions Gained in Straight", 0.0, 5.0, 1.8, 0.1),
    "form": st.sidebar.slider("Recent Form & Rtg Momentum", 0.0, 5.0, 1.2, 0.1),
    "draw": st.sidebar.slider("Draw & Weight Advantage", 0.0, 3.0, 0.8, 0.1),
}

st.sidebar.header("Display Options")
expand_all = st.sidebar.checkbox("Expand All Races by Default", value=True)
only_alerts = st.sidebar.checkbox("Show Only Alert Runners in Summary", value=False)

# --- Two-Tab Input ---
tab_card, tab_sec = st.tabs(["1. Paste Race Card(s)", "2. Paste Sectional(s)"])

with tab_card:
    raw_card = st.text_area(
        "Paste raw text from one or multiple HKJC Race Card pages",
        height=200,
        placeholder="Paste Race 1, Race 2, ... or 'All Races' text from HKJC Race Card here...",
    )

with tab_sec:
    raw_sec = st.text_area(
        "Paste raw text from one or multiple HKJC Sectional Time pages",
        height=200,
        placeholder="Paste Race 1, Race 2, ... or 'All Races' text from HKJC Sectional Time & Position here...",
    )

card_races = split_card_races(raw_card)
sec_races = split_sec_races(raw_sec)

sec_dfs = [
    parse_single_sectionals(chunk, sec_race_num=s_num)
    for s_num, (_, chunk) in sorted(sec_races.items())
]
sec_dfs = [d for d in sec_dfs if not d.empty]
df_all_sectionals = pd.concat(sec_dfs, ignore_index=True) if sec_dfs else pd.DataFrame()

if not card_races and not sec_races:
    st.info("Paste single or multi-race HKJC **Race Card** text in Tab 1 and/or **Sectional Time** text in Tab 2.")
else:
    status_parts = []
    if card_races:
        status_parts.append(f"Card Races: {len(card_races)} ({', '.join(f'R{n}' for n in sorted(card_races))})")
    if sec_races:
        status_parts.append(f"Sectional Races: {len(sec_races)} ({len(df_all_sectionals)} runners parsed)")
    st.success(" | ".join(status_parts))

    summary_rows = []
    race_results = {}

    if card_races:
        for r_num, (card_title, card_chunk) in sorted(card_races.items()):
            df_c = parse_single_racecard(card_chunk)
            if not df_c.empty:
                race_results[r_num] = (card_title, compute_scores(df_c, df_all_sectionals, weights))
    else:
        for r_num, (sec_title, sec_chunk) in sorted(sec_races.items()):
            df_s = parse_single_sectionals(sec_chunk, sec_race_num=r_num)
            if not df_s.empty:
                race_results[r_num] = (sec_title, compute_scores(pd.DataFrame(), df_s, weights))

    for r_num, (title, ranked) in race_results.items():
        if ranked.empty:
            continue
        top = ranked.iloc[0]
        summary_rows.append({
            "Race": f"R{r_num}",
            "Tag": "🏆 #1 Top Pick",
            "No": int(top["No"]) if pd.notna(top.get("No")) else None,
            "Horse": top["Horse"],
            "Final_400m": top.get("Final_400m"),
            "Final_200m": top.get("Final_200m"),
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
                    "Final_400m": r.get("Final_400m"),
                    "Final_200m": r.get("Final_200m"),
                    "Power_Score": r["Power_Score"],
                    "Alert": r["Alert"],
                })

    if not race_results:
        st.warning("Headers were detected, but 0 runner rows matched. Check your pasted text.")

    if summary_rows:
        st.subheader("Meeting Quick Sheet (Top Picks & Closing Alerts)")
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
                    f400 = f"{r['Final_400m']:.2f}s" if pd.notna(r.get("Final_400m")) else "N/A"
                    f200 = f"{r['Final_200m']:.2f}s" if pd.notna(r.get("Final_200m")) else "N/A"
                    st.metric(
                        label=f"#{i+1}: {no_lbl}. {r['Horse']}",
                        value=f"{r['Power_Score']} pts",
                        delta=f"400m: {f400} | 200m: {f200}",
                    )

            preferred_cols = [
                "No", "Horse", "Draw", "Wt", "Jockey", "Trainer",
                "Sec_Race", "Last_Fin", "Early_Pos", "Pos_Gained",
                "Final_400m", "Final_200m", "Strong_Finish_Idx",
                "Form_Idx", "Power_Score", "Alert",
            ]
            show_cols = [c for c in preferred_cols if c in ranked.columns]
            st.dataframe(ranked[show_cols].reset_index(drop=True), use_container_width=True)
