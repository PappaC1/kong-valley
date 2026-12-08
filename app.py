import re
import pandas as pd
import streamlit as st

st.set_page_config(page_title="HKJC Strong Finish & Card Analyzer", layout="wide")
st.title("🏇 HKJC Strong Finish & Card Analyzer")

def score_hkjc_df(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    df["400m_Diff"] = (df["Last_400m"].mean() - df["Last_400m"]).round(2)
    df["200m_Diff"] = (df["Last_200m"].mean() - df["Last_200m"]).round(2)
    df["Score"] = ((df["400m_Diff"] * 1.5) + (df["200m_Diff"] * 2.0)).round(2)
    return df.sort_values(by="Score", ascending=False)[["No", "Horse", "Score", "Pos", "Last_400m", "Last_200m"]]

def score_card_df(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    df["Score"] = (15.0 - (df["Last_Pos"].clip(upper=12) * 1.1) + df["Last_6_Runs"].apply(lambda x: x.count("1") * 3.0 + x.count("2") * 1.8 + x.count("3") * 1.0)).round(2)
    return df.sort_values(by="Score", ascending=False)[["No", "Horse", "Score", "Last_6_Runs"]]

def parse_pasted_card(raw_text: str) -> pd.DataFrame:
    runners = []
    for line in raw_text.splitlines():
        m = re.match(r"^(\d{1,2})\s+([\d\-/]+)\s+([A-Z][A-Z\s\'\-]+?)(?:\s*\([A-Z0-9]+\)|\s+\d|\s*$)", line.strip())
        if m:
            pos_m = re.search(r"(\d+)$", m.group(2))
            runners.append({"No": int(m.group(1)), "Horse": m.group(3).strip().upper(), "Last_6_Runs": m.group(2), "Last_Pos": int(pos_m.group(1)) if pos_m else 7})
    return score_card_df(pd.DataFrame(runners).drop_duplicates(subset=["No"])) if runners else pd.DataFrame()

def parse_pasted_hkjc(raw_text: str) -> pd.DataFrame:
    """Handles multi-line Android pastes from HKJC Sectional Time & Position."""
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    rows = []
    current_horse = None

    for i, line in enumerate(lines):
        # Match horse line like "WINNING NOW (K532)" or "8 WINNING NOW (K532)"
        hm = re.search(r"(?:^(\d{1,2})\s+)?([A-Z][A-Z\s\'\-]{2,25}?)\s*\(([A-Z0-9]{4})\)", line)
        if hm:
            h_no = hm.group(1) if hm.group(1) else ""
            h_name = hm.group(2).strip()
            pos = ""
            # Look 1-2 lines above for Pos and Horse No if not on same line
            if not h_no and i >= 1 and re.match(r"^\d{1,2}$", lines[i - 1]):
                h_no = lines[i - 1]
                if i >= 2 and re.match(r"^\d{1,2}$", lines[i - 2]):
                    pos = lines[i - 2]
            elif h_no and i >= 1 and re.match(r"^\d{1,2}$", lines[i - 1]):
                pos = lines[i - 1]
            current_horse = {"Pos": pos or "-", "No": h_no or "-", "Horse": h_name, "Triplets": []}
            rows.append(current_horse)
            continue

        # Match split triplet like "23.68 11.57 12.11" (400m_split, first_200m, last_200m)
        if current_horse is not None:
            tm = re.match(r"^(\d{2}\.\d{2})\s+(\d{2}\.\d{2})\s+(\d{2}\.\d{2})$", line)
            if tm:
                current_horse["Triplets"].append((float(tm.group(1)), float(tm.group(3))))

    clean_rows = []
    for r in rows:
        if r["Triplets"]:
            last_400m, last_200m = r["Triplets"][-1]
            clean_rows.append({"Pos": r["Pos"], "No": r["No"], "Horse": r["Horse"], "Last_400m": last_400m, "Last_200m": last_200m})
    return score_hkjc_df(pd.DataFrame(clean_rows))

tab1, tab2 = st.tabs(["🔮 Rank HKJC Racecard", "⚡ Analyze Sectionals"])

with tab1:
    st.markdown("**Step 1:** Open HKJC Racecard on Android -> **Select All & Copy** -> Paste below:")
    card_paste = st.text_area("Paste HKJC Racecard here:", height=160, key="card_paste")
    if st.button("⚡ Rank Racecard Runners", type="primary", use_container_width=True):
        p_df = parse_pasted_card(card_paste)
        if not p_df.empty:
            st.dataframe(p_df, use_container_width=True, hide_index=True)
        else:
            st.warning("No racecard rows detected.")

with tab2:
    st.markdown("**Step 2:** Open HKJC Sectional Time page -> **Select All & Copy** -> Paste below:")
    hk_paste = st.text_area("Paste HKJC Sectional Table here:", height=160, key="sec_paste")
    if st.button("🚀 Rank Strong Finishers", type="primary", use_container_width=True):
        df_pasted = parse_pasted_hkjc(hk_paste)
        if not df_pasted.empty:
            st.dataframe(df_pasted, use_container_width=True, hide_index=True)
        else:
            st.warning("No sectional rows detected.")
