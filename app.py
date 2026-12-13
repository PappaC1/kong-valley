import re
import pandas as pd
import streamlit as st

st.set_page_config(page_title="HKJC Strong Finish & Card Analyzer", layout="wide")
st.title("HKJC Strong Finish & Card Analyzer")
st.caption("Multi-race batch parser for HKJC Android/Desktop Race Card & Sectional Time copy-pastes.")

# --- Sidebar Controls ---
st.sidebar.header("Scoring Weights")
w_close = st.sidebar.slider("Strong Finish (Final 400m & 200m)", 0.0, 5.0, 3.0, 0.1)
w_gain = st.sidebar.slider("Positions Gained in Straight", 0.0, 5.0, 1.8, 0.1)
w_form = st.sidebar.slider("Recent Form & Rtg Momentum", 0.0, 5.0, 1.2, 0.1)
w_draw = st.sidebar.slider("Draw & Weight Advantage", 0.0, 3.0, 0.8, 0.1)

st.sidebar.header("Display Options")
expand_all = st.sidebar.checkbox("Expand All Races by Default", value=True)
only_alerts = st.sidebar.checkbox("Show Only Alert Runners in Summary", value=False)

# --- Two-Tab Input Matching HKJC Copy-Paste ---
tab_card, tab_sec = st.tabs(["1. Paste Race Card(s)", "2. Paste Sectional(s)"])

with tab_card:
    raw_card = st.text_area(
        "Paste raw text from one or multiple HKJC Race Card pages",
        height=220,
        placeholder="Paste Race 1, Race 2, ... or 'All Races' text from HKJC Race Card here..."
    )

with tab_sec:
    raw_sec = st.text_area(
        "Paste raw text from one or multiple HKJC Sectional Time pages",
        height=220,
        placeholder="Paste Race 1, Race 2, ... or 'All Races' text from HKJC Sectional Time & Position here..."
    )


def split_card_races(text: str) -> dict[int, tuple[str, str]]:
    """Splits pasted Race Card text into {race_num: (race_title, chunk_text)}."""
    if not text.strip():
        return {}

    header_re = re.compile(r"(?m)^(Race\s*(\d{1,2})\s*-\s*[^\n]+)$", re.IGNORECASE)
    matches = list(header_re.finditer(text))
    if not matches:
        return {1: ("Race 1", text)}

    chunks: dict[int, tuple[str, str]] = {}
    for idx, m in enumerate(matches):
        full_title = m.group(1).strip()
        race_num = int(m.group(2))
        start = m.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        chunks[race_num] = (full_title, text[start:end])

    return chunks


def split_sec_races(text: str) -> dict[int, tuple[str, str]]:
    """Splits pasted Sectional text into {race_num: (race_title, chunk_text)}."""
    if not text.strip():
        return {}

    header_re = re.compile(r"(?m)^\s*(Race\s*(\d{1,2}))\s*$", re.IGNORECASE)
    matches = list(header_re.finditer(text))
    if not matches:
        return {1: ("Race 1", text)}

    chunks: dict[int, tuple[str, str]] = {}
    for idx, m in enumerate(matches):
        full_title = m.group(1).strip()
        race_num = int(m.group(2))
        start = m.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        chunk = text[start:end]

        lines = [ln.strip() for ln in chunk.splitlines() if ln.strip()]
        if len(lines) > 1 and not lines[1].startswith("Race Time"):
            full_title = f"{full_title} - {lines[1]}"

        chunks[race_num] = (full_title, chunk)

    return chunks


def parse_single_racecard(chunk: str) -> pd.DataFrame:
    main_block = chunk.split("Stand-by Starter")[0]
    if "MY Race Card LIST" in main_block:
        main_block = main_block.split("MY Race Card LIST", 1)[1]

    rows = []
    pattern = re.compile(
        r"(?m)^\s*(\d{1,2})\s+"
        r"([0-9/\-]+)\s+"
        r"([A-Z0-9'’\-\s]+?)\s+"
        r"(\d{3})\s+"
        r"([A-Za-z\.\-\s]+?)\s+"
        r"(\d{1,2})\s+"
        r"([A-Za-z\.\-\s]+?)\s+"
        r"(\d{2,3})\s+"
        r"([+\-]?\d+|\-)\s+"
        r"(\d{3,4})\s+"
        r"([+*\d\s]+?)\s+"
        r"([A-Za-z0-9/\-\+]*)\s*$"
    )

    for m in pattern.finditer(main_block):
        no = int(m.group(1))
        last6 = m.group(2).strip()
        horse = re.sub(r"\s+", " ", m.group(3)).strip().upper()
        wt = int(m.group(4))
        jockey = re.sub(r"\s+", " ", m.group(5)).strip()
        draw = int(m.group(6))
        trainer = re.sub(r"\s+", " ", m.group(7)).strip()
        rtg = int(m.group(8))
        rtg_diff_raw = m.group(9).strip()
        rtg_diff = 0 if rtg_diff_raw == "-" else int(rtg_diff_raw)
        gear = m.group(12).strip()

        rows.append({
            "No": no,
            "Horse": horse,
            "Last6": last6,
            "Wt": wt,
            "Jockey": jockey,
            "Draw": draw,
            "Trainer": trainer,
            "Rtg": rtg,
            "Rtg_Diff": rtg_diff,
            "Gear": gear,
        })

    return pd.DataFrame(rows)


def parse_single_sectionals(chunk: str, sec_race_num: int = 1) -> pd.DataFrame:
    clean_text = chunk.split("Play Responsibly")[0]

    entry_pattern = re.compile(
        r"(?ms)^\s*(\d{1,2})\s+(\d{1,2})\s+([A-Z0-9'’\-\s]+?)\s*\(([A-Z]\d{3})\)(.*?)(^\s*\d:\d{2}\.\d{2})\s*$"
    )

    rows = []
    for m in entry_pattern.finditer(clean_text):
        fin_pos = int(m.group(1))
        horse_no = int(m.group(2))
        horse = re.sub(r"\s+", " ", m.group(3)).strip().upper()
        brand_code = m.group(4).strip()
        body = m.group(5)
        finish_time = m.group(6).strip()

        nums = [float(x) for x in re.findall(r"\b\d{2}\.\d{2}\b", body)]
        final_400 = nums[-3] if len(nums) >= 3 else None
        sub_200_a = nums[-2] if len(nums) >= 2 else None
        final_200 = nums[-1] if len(nums) >= 1 else None
        sec1_time = nums[0] if len(nums) >= 1 else None

        pos_tokens = []
        for line in body.splitlines():
            s = line.strip()
            if not s or "." in s:
                continue
            pm = re.match(r"^(1[0-4]|[1-9])(?:[^\d]|$)", s)
            if pm:
                pos_tokens.append(int(pm.group(1)))

        early_pos = pos_tokens[0] if pos_tokens else fin_pos
        pos_gained = early_pos - fin_pos

        rows.append({
            "Sec_Race": f"R{sec_race_num}",
            "No": horse_no,
            "Horse": horse,
            "Code": brand_code,
            "Last_Fin": fin_pos,
            "Early_Pos": early_pos,
            "Pos_Gained": pos_gained,
            "Sec1": sec1_time,
            "Final_400m": final_400,
            "Sub_200m": sub_200_a,
            "Final_200m": final_200,
            "Finish_Time": finish_time,
        })

    return pd.DataFrame(rows)


def compute_scores(df_card: pd.DataFrame, df_sec_pool: pd.DataFrame) -> pd.DataFrame:
    if not df_card.empty and not df_sec_pool.empty:
        sec_lookup = df_sec_pool.drop(columns=["No"], errors="ignore").drop_duplicates(subset=["Horse"], keep="last")
        df = pd.merge(df_card, sec_lookup, on="Horse", how="left")
    elif not df_card.empty:
        df = df_card.copy()
    else:
        df = df_sec_pool.copy()

    # 1. Strong Finish Index (Final 400m + Final 200m kick)
    if "Final_400m" in df.columns and df["Final_400m"].notna().any():
        min_400 = df["Final_400m"].min()
        min_200 = df["Final_200m"].min()
        s400 = 100.0 - ((df["Final_400m"].fillna(df["Final_400m"].median()) - min_400) * 18.0)
        s200 = 100.0 - ((df["Final_200m"].fillna(df["Final_200m"].median()) - min_200) * 22.0)
        df["Strong_Finish_Idx"] = (0.6 * s400 + 0.4 * s200).clip(0, 105).round(1)
    else:
        df["Strong_Finish_Idx"] = 50.0

    # 2. Straight Run / Positions Gained Index
    if "Pos_Gained" in df.columns and df["Pos_Gained"].notna().any():
        df["Closing_Gain_Idx"] = (55.0 + df["Pos_Gained"].fillna(0) * 5.5).clip(20, 100).round(1)
    else:
        df["Closing_Gain_Idx"] = 50.0

    # 3. Form & Rating Index
    def calc_form(row):
        pts = 50.0
        last6 = str(row.get("Last6", ""))
        runs = [int(x) for x in re.findall(r"\d+", last6)]
        for i, r in enumerate(reversed(runs[-4:])):
            w = 1.0 - (i * 0.2)
            if r == 1:
                pts += 14 * w
            elif r == 2:
                pts += 9 * w
            elif r == 3:
                pts += 5 * w
            elif r >= 10:
                pts -= 3 * w
        rtg_diff = row.get("Rtg_Diff", 0)
        if pd.notna(rtg_diff):
            pts += float(rtg_diff) * 1.5
        return round(min(max(pts, 10.0), 100.0), 1)

    df["Form_Idx"] = df.apply(calc_form, axis=1)

    # 4. Draw & Weight Index
    if "Draw" in df.columns and df["Draw"].notna().any():
        max_d = max(df["Draw"].max(), 12)
        draw_score = 70.0 - ((df["Draw"].fillna(6) - 1) / (max_d - 1)) * 30.0
    else:
        draw_score = 50.0

    if "Wt" in df.columns and df["Wt"].notna().any():
        wt_bonus = (128.0 - df["Wt"].fillna(126)) * 0.8
    else:
        wt_bonus = 0.0

    df["Draw_Wt_Idx"] = (draw_score + wt_bonus).clip(20, 100).round(1)

    # Master Power Score
    tot_w = max(w_close + w_gain + w_form + w_draw, 0.01)
    df["Power_Score"] = (
        (
            df["Strong_Finish_Idx"] * w_close
            + df["Closing_Gain_Idx"] * w_gain
            + df["Form_Idx"] * w_form
            + df["Draw_Wt_Idx"] * w_draw
        )
        / tot_w
    ).round(2)

    # Badges
    def make_badge(row):
        badges = []
        if row.get("Strong_Finish_Idx", 0) >= 92:
            badges.append("🔥 Elite Closer")
        if pd.notna(row.get("Pos_Gained")) and row["Pos_Gained"] >= 5:
            badges.append(f"🚀 +{int(row['Pos_Gained'])} Pos")
        if pd.notna(row.get("Last_Fin")) and row["Last_Fin"] >= 5 and row.get("Strong_Finish_Idx", 0) >= 90:
            badges.append("💎 Unlucky / Eye-Catcher")
        return " | ".join(badges) if badges else "-"

    df["Alert"] = df.apply(make_badge, axis=1)
    return df.sort_values("Power_Score", ascending=False).reset_index(drop=True)


# --- Execute Multi-Race Batch Processing ---
card_races = split_card_races(raw_card)
sec_races = split_sec_races(raw_sec)

# Build a master lookup table of all pasted sectionals across all races
sec_dfs = []
for s_num in sorted(sec_races.keys()):
    _, s_chunk = sec_races[s_num]
