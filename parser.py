import re
import pandas as pd


def split_card_races(text: str) -> dict:
    if not text.strip():
        return {}
    header_re = re.compile(r"(?m)^(Race\s*(\d{1,2})\s*-\s*[^\n]+)$", re.IGNORECASE)
    matches = list(header_re.finditer(text))
    if not matches:
        return {1: ("Race 1", text)}
    chunks = {}
    for idx, m in enumerate(matches):
        full_title = m.group(1).strip()
        race_num = int(m.group(2))
        start = m.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        chunks[race_num] = (full_title, text[start:end])
    return chunks


def split_sec_races(text: str) -> dict:
    if not text.strip():
        return {}
    header_re = re.compile(r"(?m)^\s*(Race\s*(\d{1,2}))\s*$", re.IGNORECASE)
    matches = list(header_re.finditer(text))
    if not matches:
        return {1: ("Race 1", text)}
    chunks = {}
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
        rtg_raw = m.group(9).strip()
        rows.append({
            "No": int(m.group(1)),
            "Last6": m.group(2).strip(),
            "Horse": re.sub(r"\s+", " ", m.group(3)).strip().upper(),
            "Wt": int(m.group(4)),
            "Jockey": re.sub(r"\s+", " ", m.group(5)).strip(),
            "Draw": int(m.group(6)),
            "Trainer": re.sub(r"\s+", " ", m.group(7)).strip(),
            "Rtg": int(m.group(8)),
            "Rtg_Diff": 0 if rtg_raw == "-" else int(rtg_raw),
            "Gear": m.group(12).strip(),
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
        body = m.group(5)
        nums = [float(x) for x in re.findall(r"\b\d{2}\.\d{2}\b", body)]

        pos_tokens = []
        for line in body.splitlines():
            s = line.strip()
            if not s or "." in s:
                continue
            pm = re.match(r"^(1[0-4]|[1-9])(?:[^\d]|$)", s)
            if pm:
                pos_tokens.append(int(pm.group(1)))

        early_pos = pos_tokens[0] if pos_tokens else fin_pos
        rows.append({
            "Sec_Race": f"R{sec_race_num}",
            "No": int(m.group(2)),
            "Horse": re.sub(r"\s+", " ", m.group(3)).strip().upper(),
            "Code": m.group(4).strip(),
            "Last_Fin": fin_pos,
            "Early_Pos": early_pos,
            "Pos_Gained": early_pos - fin_pos,
            "Sec1": nums[0] if len(nums) >= 1 else None,
            "Final_400m": nums[-3] if len(nums) >= 3 else None,
            "Sub_200m": nums[-2] if len(nums) >= 2 else None,
            "Final_200m": nums[-1] if len(nums) >= 1 else None,
            "Finish_Time": m.group(6).strip(),
        })
    return pd.DataFrame(rows)


def compute_scores(df_card: pd.DataFrame, df_sec_pool: pd.DataFrame, weights: dict) -> pd.DataFrame:
    if not df_card.empty and not df_sec_pool.empty:
        sec_lookup = df_sec_pool.drop(columns=["No"], errors="ignore").drop_duplicates(subset=["Horse"], keep="last")
        df = pd.merge(df_card, sec_lookup, on="Horse", how="left")
    elif not df_card.empty:
        df = df_card.copy()
    else:
        df = df_sec_pool.copy()

    if "Final_400m" in df.columns and df["Final_400m"].notna().any():
        min_400 = df["Final_400m"].min()
        min_200 = df["Final_200m"].min()
        s400 = 100.0 - ((df["Final_400m"].fillna(df["Final_400m"].median()) - min_400) * 18.0)
        s200 = 100.0 - ((df["Final_200m"].fillna(df["Final_200m"].median()) - min_200) * 22.0)
        df["Strong_Finish_Idx"] = (0.6 * s400 + 0.4 * s200).clip(0, 105).round(1)
    else:
        df["Strong_Finish_Idx"] = 50.0

    if "Pos_Gained" in df.columns and df["Pos_Gained"].notna().any():
        df["Closing_Gain_Idx"] = (55.0 + df["Pos_Gained"].fillna(0) * 5.5).clip(20, 100).round(1)
    else:
        df["Closing_Gain_Idx"] = 50.0

    def calc_form(row):
        pts = 50.0
        runs = [int(x) for x in re.findall(r"\d+", str(row.get("Last6", "")))]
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

    draw_score = (
        70.0 - ((df["Draw"].fillna(6) - 1) / (max(df["Draw"].max(), 12) - 1)) * 30.0
        if "Draw" in df.columns and df["Draw"].notna().any()
        else 50.0
    )
    wt_bonus = (128.0 - df["Wt"].fillna(126)) * 0.8 if "Wt" in df.columns and df["Wt"].notna().any() else 0.0
    df["Draw_Wt_Idx"] = (draw_score + wt_bonus).clip(20, 100).round(1)

    tot_w = max(sum(weights.values()), 0.01)
    df["Power_Score"] = (
        (
            df["Strong_Finish_Idx"] * weights["close"]
            + df["Closing_Gain_Idx"] * weights["gain"]
            + df["Form_Idx"] * weights["form"]
            + df["Draw_Wt_Idx"] * weights["draw"]
        )
        / tot_w
    ).round(2)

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
