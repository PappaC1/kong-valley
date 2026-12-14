import re
import pandas as pd


def _norm_name(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(s).upper())


def _extract_race_meta(text: str) -> tuple:
    course = "ST" if "Sha Tin" in text else ("HV" if "Happy Valley" in text else "")
    dist_m = re.search(r"\b(1000|1200|1400|1600|1650|1800|2000|2200|2400)M\b", text, re.IGNORECASE)
    dist = int(dist_m.group(1)) if dist_m else None
    if re.search(r"All\s*Weather|AWT", text, re.IGNORECASE):
        surface = "AWT"
    elif re.search(r"\bTurf\b", text, re.IGNORECASE):
        surface = "Turf"
    else:
        surface = ""
    return course, dist, surface


def split_card_races(text: str) -> dict:
    if not text.strip():
        return {}
    matches = list(re.finditer(r"(?m)^(Race\s*(\d{1,2})\s*-\s*[^\n]+)$", text, re.IGNORECASE))
    if not matches:
        return {1: ("Race 1", text)}
    chunks = {}
    for idx, m in enumerate(matches):
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        chunks[int(m.group(2))] = (m.group(1).strip(), text[m.start():end])
    return chunks


def parse_single_racecard(chunk: str) -> tuple:
    course, dist, surface = _extract_race_meta(chunk[:500])
    main_block = chunk.split("Stand-by Starter")[0]
    if "MY Race Card LIST" in main_block:
        main_block = main_block.split("MY Race Card LIST", 1)[1]

    pattern = re.compile(
        r"(?m)^\s*(\d{1,2})\s+([0-9/\-]+)\s+([A-Z0-9'’\-\s]+?)\s+(\d{3})\s+"
        r"([A-Za-z\.\-\s]+?)\s+(\d{1,2})\s+([A-Za-z\.\-\s]+?)\s+(\d{2,3})\s+"
        r"([+\-]?\d+|\-)\s+(\d{3,4})\s+([+*\d\s]+?)\s+([A-Za-z0-9/\-\+]*)\s*$"
    )
    rows = []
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
    return pd.DataFrame(rows), course, dist, surface


def _parse_sec_chunk(chunk: str, meeting_date: str, course: str, race_num: int) -> pd.DataFrame:
    _, dist, surface = _extract_race_meta(chunk[:350])
    clean_text = chunk.split("Play Responsibly")[0]
    if "Finishing Order" in clean_text:
        clean_text = clean_text.split("Finishing Order", 1)[1]

    matches = list(re.finditer(r"(?:^|\n)\s*(\d{1,2})\s+(\d{1,2})\s+([A-Z0-9'’\-\s]+?)\s*\(([A-Z]\d{3})\)", clean_text))
    rows = []
    for idx, m in enumerate(matches):
        fin_pos = int(m.group(1))
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(clean_text)
        body = clean_text[m.end():end]
        tm = re.search(r"\b(\d:\d{2}\.\d{2})\b", body)
        body_sub = body[:tm.start()] if tm else body
        nums = [float(x) for x in re.findall(r"\b\d{2}\.\d{2}\b", body_sub)]
        pos_tokens = [int(pm.group(1)) for ln in body_sub.splitlines() if "." not in ln and (pm := re.match(r"^(1[0-4]|[1-9])(?:[^\d]|$)", ln.strip()))]
        early_pos = pos_tokens[0] if pos_tokens else fin_pos
        rows.append({
            "Meeting": meeting_date, "Course": course, "Surface": surface, "Dist": dist,
            "Sec_Race": f"R{race_num}", "No": int(m.group(2)),
            "Horse": re.sub(r"\s+", " ", m.group(3)).strip().upper(),
            "Last_Fin": fin_pos, "Pos_Gained": early_pos - fin_pos,
            "Final_400m": nums[-3] if len(nums) >= 3 else None,
            "Final_200m": nums[-1] if len(nums) >= 1 else None,
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df["Rel_400m"] = (df["Final_400m"] - df["Final_400m"].median()).round(2) if df["Final_400m"].notna().any() else None
        df["Rel_200m"] = (df["Final_200m"] - df["Final_200m"].median()).round(2) if df["Final_200m"].notna().any() else None
    return df


def parse_all_sectionals_multi_meeting(text: str) -> tuple:
    if not text.strip():
        return pd.DataFrame(), 0
    matches = list(re.finditer(r"(?m)(?:Meeting Date\s*:\s*(\d{2}/\d{2}/\d{4})([^\n]*)|^\s*Race\s*(\d{1,2})\s*$)", text, re.IGNORECASE))
    if not matches:
        df_s = _parse_sec_chunk(text, "Unknown", "", 1)
        return df_s, (1 if not df_s.empty else 0)

    curr_date, curr_course, seen, all_dfs = "M1", "", set(), []
    for idx, m in enumerate(matches):
        if m.group(1):
            curr_date = m.group(1).strip()
            tail = m.group(2) or ""
            curr_course = "ST" if "Sha Tin" in tail else ("HV" if "Happy Valley" in tail else curr_course)
            seen.add(curr_date)
            continue
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        df_part = _parse_sec_chunk(text[m.end():end], curr_date, curr_course, int(m.group(3)))
        if not df_part.empty:
            all_dfs.append(df_part)
    return (pd.concat(all_dfs, ignore_index=True), max(len(seen), 1)) if all_dfs else (pd.DataFrame(), 0)


def compute_scores(df_card: pd.DataFrame, df_sec_pool: pd.DataFrame, weights: dict, max_runs: int = 3, target_course: str = "", target_dist=None, target_surface: str = "", strict_surface: bool = False) -> pd.DataFrame:
    agg_rows = []
    if not df_sec_pool.empty:
        pool = df_sec_pool.copy()
        pool["_key"] = pool["Horse"].apply(_norm_name)
        for key, fgrp in pool.groupby("_key", sort=False):
            surf_ok = True
            if target_surface and "Surface" in fgrp.columns:
                sub = fgrp[fgrp["Surface"] == target_surface]
                if not sub.empty:
                    grp = sub.tail(max_runs)
                elif strict_surface:
                    continue
                else:
                    grp, surf_ok = fgrp.tail(max_runs), False
            else:
                grp = fgrp.tail(max_runs)
            lat = grp.iloc[-1]
            cd = " ".join(x for x in [lat["Course"], f"{int(lat['Dist'])}m" if pd.notna(lat["Dist"]) else "", lat["Surface"]] if x)
            agg_rows.append({
                "_key": key, "Horse_Sec": lat["Horse"], "Sec_Runs": len(grp),
                "Last_Run_Info": f"{lat['Meeting']} {lat['Sec_Race']} ({cd})".strip(),
                "Last_Course": lat["Course"], "Last_Surface": lat["Surface"], "Surf_Match": surf_ok,
                "Last_Dist": lat["Dist"], "Last_Fin": int(lat["Last_Fin"]), "Pos_Gained": round(grp["Pos_Gained"].mean(), 1),
                "Avg_400m": round(grp["Final_400m"].mean(), 2) if grp["Final_400m"].notna().any() else None,
                "Avg_200m": round(grp["Final_200m"].mean(), 2) if grp["Final_200m"].notna().any() else None,
                "Rel_400m": round(grp["Rel_400m"].mean(), 2) if grp["Rel_400m"].notna().any() else None,
                "Rel_200m": round(grp["Rel_200m"].mean(), 2) if grp["Rel_200m"].notna().any() else None,
            })
    df_agg = pd.DataFrame(agg_rows)

    if not df_card.empty and not df_agg.empty:
        c = df_card.copy()
        c["_key"] = c["Horse"].apply(_norm_name)
        df = pd.merge(c, df_agg.drop(columns=["Horse_Sec"]), on="_key", how="left").drop(columns=["_key"])
    elif not df_card.empty:
        df = df_card.copy()
    else:
        df = df_agg.rename(columns={"Horse_Sec": "Horse"}).drop(columns=["_key"], errors="ignore").copy()

    if "Rel_400m" in df.columns and df["Rel_400m"].notna().any():
        base_sf = 0.6 * (70.0 - df["Rel_400m"].fillna(0.0) * 25.0) + 0.4 * (70.0 - df["Rel_200m"].fillna(0.0) * 30.0)
        if "Surf_Match" in df.columns:
            base_sf = base_sf - (df["Surf_Match"] == False).astype(float) * 5.0
        fit = pd.Series(0.0, index=df.index)
        if target_surface and "Last_Surface" in df.columns:
            fit += (df["Last_Surface"] == target_surface).astype(float) * 3.5
        if target_course and "Last_Course" in df.columns:
            fit += (df["Last_Course"] == target_course).astype(float) * 3.0
        if target_dist and "Last_Dist" in df.columns:
            fit += ((df["Last_Dist"] - target_dist).abs() <= 200).astype(float) * 3.5
        df["Strong_Finish_Idx"] = (base_sf + fit).clip(15, 105).round(1)
    else:
        df["Strong_Finish_Idx"] = 50.0

    df["Closing_Gain_Idx"] = (55.0 + df["Pos_Gained"].fillna(0) * 5.5).clip(20, 100).round(1) if "Pos_Gained" in df.columns and df["Pos_Gained"].notna().any() else 50.0

    def calc_form(row):
        pts = 50.0 + (float(row["Rtg_Diff"]) * 1.5 if pd.notna(row.get("Rtg_Diff")) else 0.0)
        for i, r in enumerate(reversed([int(x) for x in re.findall(r"\d+", str(row.get("Last6", "")))][-4:])):
            w = 1.0 - i * 0.2
            pts += (14 if r == 1 else 9 if r == 2 else 5 if r == 3 else -3 if r >= 10 else 0) * w
        return round(min(max(pts, 10.0), 100.0), 1)

    df["Form_Idx"] = df.apply(calc_form, axis=1)
    draw_sc = 72.0 - ((df["Draw"].fillna(6) - 1) / (max(df["Draw"].max(), 12) - 1)) * (36.0 if target_surface == "AWT" else 30.0) if "Draw" in df.columns and df["Draw"].notna().any() else 50.0
    wt_sc = (128.0 - df["Wt"].fillna(126)) * 0.8 if "Wt" in df.columns and df["Wt"].notna().any() else 0.0
    df["Draw_Wt_Idx"] = (draw_sc + wt_sc).clip(20, 100).round(1)

    df["Power_Score"] = ((df["Strong_Finish_Idx"] * weights["close"] + df["Closing_Gain_Idx"] * weights["gain"] + df["Form_Idx"] * weights["form"] + df["Draw_Wt_Idx"] * weights["draw"]) / max(sum(weights.values()), 0.01)).round(2)

    def badge(row):
        b = []
        if row.get("Strong_Finish_Idx", 0) >= 88:
            b.append("🔥 Elite Closer")
        if pd.notna(row.get("Pos_Gained")) and row["Pos_Gained"] >= 4.0:
            b.append(f"🚀 +{row['Pos_Gained']:.1f} Avg Pos")

