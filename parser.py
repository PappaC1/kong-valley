
import re
import pandas as pd


def _norm_name(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(s).upper())


def _extract_race_meta(text: str) -> tuple[str, int | None, str]:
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


def parse_single_racecard(chunk: str) -> tuple[pd.DataFrame, str, int | None, str]:
    course, dist, surface = _extract_race_meta(chunk[:500])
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
    return pd.DataFrame(rows), course, dist, surface


def parse_all_sectionals_multi_meeting(text: str) -> tuple[pd.DataFrame, int]:
    if not text.strip():
        return pd.DataFrame(), 0

    token_re = re.compile(
        r"(?m)(?:Meeting Date\s*:\s*(\d{2}/\d{2}/\d{4})([^\n]*)|^\s*Race\s*(\d{1,2})\s*$)",
        re.IGNORECASE,
    )
    matches = list(token_re.finditer(text))
    if not matches:
        df_single = _parse_sec_chunk(text, meeting_date="Unknown", course="", race_num=1)
        return df_single, (1 if not df_single.empty else 0)

    current_date = "M1"
    current_course = ""
    meeting_count = 0
    seen_dates = set()
    all_dfs = []

    for idx, m in enumerate(matches):
        if m.group(1):
            current_date = m.group(1).strip()
            tail = m.group(2) or ""
            current_course = "ST" if "Sha Tin" in tail else ("HV" if "Happy Valley" in tail else current_course)
            if current_date not in seen_dates:
                seen_dates.add(current_date)
                meeting_count += 1
            continue

        race_num = int(m.group(3))
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        chunk = text[start:end]
        df_part = _parse_sec_chunk(chunk, meeting_date=current_date, course=current_course, race_num=race_num)
        if not df_part.empty:
            all_dfs.append(df_part)

    if not all_dfs:
        return pd.DataFrame(), 0

    return pd.concat(all_dfs, ignore_index=True), max(meeting_count, 1)


def _parse_sec_chunk(chunk: str, meeting_date: str, course: str, race_num: int) -> pd.DataFrame:
    _, dist, surface = _extract_race_meta(chunk[:350])
    clean_text = chunk.split("Play Responsibly")[0]
    if "Finishing Order" in clean_text:
        clean_text = clean_text.split("Finishing Order", 1)[1]

    header_re = re.compile(
        r"(?:^|\n)\s*(\d{1,2})\s+(\d{1,2})\s+([A-Z0-9'’\-\s]+?)\s*\(([A-Z]\d{3})\)"
    )
    matches = list(header_re.finditer(clean_text))

    rows = []
    for idx, m in enumerate(matches):
        fin_pos = int(m.group(1))
        horse_no = int(m.group(2))
        horse = re.sub(r"\s+", " ", m.group(3)).strip().upper()
        brand_code = m.group(4).strip()

        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(clean_text)
        body = clean_text[start:end]

        time_match = re.search(r"\b(\d:\d{2}\.\d{2})\b", body)
        body_no_total = body[:time_match.start()] if time_match else body
        nums = [float(x) for x in re.findall(r"\b\d{2}\.\d{2}\b", body_no_total)]

        pos_tokens = []
        for line in body_no_total.splitlines():
            s = line.strip()
            if not s or "." in s:
                continue
            pm = re.match(r"^(1[0-4]|[1-9])(?:[^\d]|$)", s)
            if pm:
                pos_tokens.append(int(pm.group(1)))

        early_pos = pos_tokens[0] if pos_tokens else fin_pos
        rows.append({
            "Meeting": meeting_date,
            "Course": course,
            "Surface": surface,
            "Dist": dist,
            "Sec_Race": f"R{race_num}",
            "No": horse_no,
            "Horse": horse,
            "Code": brand_code,
            "Last_Fin": fin_pos,
            "Early_Pos": early_pos,
            "Pos_Gained": early_pos - fin_pos,
            "Final_400m": nums[-3] if len(nums) >= 3 else None,
            "Final_200m": nums[-1] if len(nums) >= 1 else None,
        })

    df = pd.DataFrame(rows)
    if not df.empty:
        if df["Final_400m"].notna().any():
            med_400 = df["Final_400m"].median()
            df["Rel_400m"] = (df["Final_400m"] - med_400).round(2)
        else:
            df["Rel_400m"] = None

        if df["Final_200m"].notna().any():
            med_200 = df["Final_200m"].median()
            df["Rel_200m"] = (df["Final_200m"] - med_200).round(2)
        else:
            df["Rel_200m"] = None

    return df


def aggregate_sectional_history(
    df_sec_pool: pd.DataFrame,
    max_runs: int = 3,
    target_surface: str = "",
    strict_surface: bool = False,
) -> pd.DataFrame:
    if df_sec_pool.empty:
        return pd.DataFrame()

    pool = df_sec_pool.copy()
    pool["_key"] = pool["Horse"].apply(_norm_name)

    agg_rows = []
    for key, full_grp in pool.groupby("_key", sort=False):
        surf_match = True
        if target_surface and "Surface" in full_grp.columns:
            same_surf = full_grp[full_grp["Surface"] == target_surface]
            if not same_surf.empty:
                grp = same_surf.tail(max_runs)
            elif strict_surface:
                continue
            else:
                grp = full_grp.tail(max_runs)
                surf_match = False
        else:
            grp = full_grp.tail(max_runs)

        latest = grp.iloc[-1]
        c_lbl = latest["Course"] if latest["Course"] else ""
        s_lbl = latest["Surface"] if latest["Surface"] else ""
        d_lbl = f"{int(latest['Dist'])}m" if pd.notna(latest["Dist"]) else ""
        cd_tag = " ".join(x for x in [c_lbl, d_lbl, s_lbl] if x)
        last_tag = f"{latest['Meeting']} {latest['Sec_Race']} ({cd_tag})".strip()

        agg_rows.append({
            "_key": key,
            "Horse_Sec": latest["Horse"],
            "Sec_Runs": len(grp),
            "Last_Run_Info": last_tag,
            "Last_Course": c_lbl,
            "Last_Surface": s_lbl,
            "Surf_Match": surf_match,
            "Last_Dist": latest["Dist"],
            "Last_Fin": int(latest["Last_Fin"]),
            "Pos_Gained": round(grp["Pos_Gained"].mean(), 1),
            "Avg_400m": round(grp["Final_400m"].mean(), 2) if grp["Final_400m"].notna().any() else None,
            "Avg_200m": round(grp["Final_200m"].mean(), 2) if grp["Final_200m"].notna().any() else None,
            "Rel_400m": round(grp["Rel_400m"].mean(), 2) if grp["Rel_400m"].notna().any() else None,
            "Rel_200m": round(grp["Rel_200m"].mean(), 2) if grp["Rel_200m"].notna().any() else None,
        })
    return pd.DataFrame(agg_rows)


def compute_scores(
    df_card: pd.DataFrame,
    df_sec_pool: pd.DataFrame,
    weights: dict,
    max_runs: int = 3,
    target_course: str = "",
    target_dist: int | None = None,
    target_surface: str = "",
    strict_surface: bool = False,
) -> pd.DataFrame:
    df_sec_agg = aggregate_sectional_history(
        df_sec_pool,
        max_runs=max_runs,
        target_surface=target_surface,
        strict_surface=strict_surface,
    )

    if not df_card.empty and not df_sec_agg.empty:
        card_c = df_card.copy()
        card_c["_key"] = card_c["Horse"].apply(_norm_name)
        df = pd.merge(card_c, df_sec_agg.drop(columns=["Horse_Sec"], errors="ignore"), on="_key", how="left").drop(columns=["_key"])
    elif not df_card.empty:
        df = df_card.copy()
    else:
        df = df_sec_agg.rename(columns={"Horse_Sec": "Horse"}).drop(columns=["_key"], errors="ignore").copy()

    if "Rel_400m" in df.columns and df["Rel_400m"].notna().any():
        s400 = 70.0 - (df["Rel_400m"].fillna(0.0) * 25.0)
        s200 = 70.0 - (df["Rel_200m"].fillna(0.0) * 30.0)
        base_sf = 0.6 * s400 + 0.4 * s200

        if "Surf_Match" in df.columns:
            mismatch = df["Surf_Match"] == False
            base_sf = base_sf - mismatch.astype(float) * 5.0

        fit_bonus = pd.Series(0.0, index=df.index)

