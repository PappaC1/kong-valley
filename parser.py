import re
import pandas as pd


def _norm(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(s).upper())


def _meta(text: str) -> tuple:
    c = "ST" if "Sha Tin" in text else ("HV" if "Happy Valley" in text else "")
    dm = re.search(r"\b(1000|1200|1400|1600|1650|1800|2000|2200|2400)M\b", text, re.I)
    d = int(dm.group(1)) if dm else None
    s = "AWT" if re.search(r"All\s*Weather|AWT", text, re.I) else ("Turf" if re.search(r"\bTurf\b", text, re.I) else "")
    return c, d, s


def split_card_races(text: str) -> dict:
    if not text.strip():
        return {}
    ms = list(re.finditer(r"(?m)^(Race\s*(\d{1,2})\s*-\s*[^\n]+)$", text, re.I))
    if not ms:
        return {1: ("Race 1", text)}
    return {int(m.group(2)): (m.group(1).strip(), text[m.start():(ms[i + 1].start() if i + 1 < len(ms) else len(text))]) for i, m in enumerate(ms)}


def parse_single_racecard(chunk: str) -> tuple:
    course, dist, surf = _meta(chunk[:500])
    blk = chunk.split("Stand-by Starter")[0].split("MY Race Card LIST")[-1]
    pat = re.compile(r"(?m)^\s*(\d{1,2})\s+([0-9/\-]+)\s+([A-Z0-9'’\-\s]+?)\s+(\d{3})\s+([A-Za-z\.\-\s]+?)\s+(\d{1,2})\s+([A-Za-z\.\-\s]+?)\s+(\d{2,3})\s+([+\-]?\d+|\-)\s+(\d{3,4})\s+([+*\d\s]+?)\s+([A-Za-z0-9/\-\+]*)\s*$")
    rows = [{"No": int(m.group(1)), "Last6": m.group(2).strip(), "Horse": re.sub(r"\s+", " ", m.group(3)).strip().upper(), "Wt": int(m.group(4)), "Jockey": re.sub(r"\s+", " ", m.group(5)).strip(), "Draw": int(m.group(6)), "Trainer": re.sub(r"\s+", " ", m.group(7)).strip(), "Rtg": int(m.group(8)), "Rtg_Diff": 0 if m.group(9).strip() == "-" else int(m.group(9).strip()), "Gear": m.group(12).strip()} for m in pat.finditer(blk)]
    return pd.DataFrame(rows), course, dist, surf


def _sec_chunk(chunk: str, m_date: str, course: str, r_num: int) -> pd.DataFrame:
    _, dist, surf = _meta(chunk[:350])
    txt = chunk.split("Play Responsibly")[0].split("Finishing Order")[-1]
    ms = list(re.finditer(r"(?:^|\n)\s*(\d{1,2})\s+(\d{1,2})\s+([A-Z0-9'’\-\s]+?)\s*\(([A-Z]\d{3})\)", txt))
    rows = []
    for i, m in enumerate(ms):
        fin = int(m.group(1))
        body = txt[m.end():(ms[i + 1].start() if i + 1 < len(ms) else len(txt))]
        tm = re.search(r"\b(\d:\d{2}\.\d{2})\b", body)
        sub = body[:tm.start()] if tm else body
        nums = [float(x) for x in re.findall(r"\b\d{2}\.\d{2}\b", sub)]
        pos = [int(pm.group(1)) for ln in sub.splitlines() if "." not in ln and (pm := re.match(r"^(1[0-4]|[1-9])(?:[^\d]|$)", ln.strip()))]
        early = pos[0] if pos else fin
        rows.append({"Meeting": m_date, "Course": course, "Surface": surf, "Dist": dist, "Sec_Race": f"R{r_num}", "No": int(m.group(2)), "Horse": re.sub(r"\s+", " ", m.group(3)).strip().upper(), "Last_Fin": fin, "Pos_Gained": early - fin, "Final_400m": nums[-3] if len(nums) >= 3 else None, "Final_200m": nums[-1] if nums else None})
    df = pd.DataFrame(rows)
    if not df.empty:
        df["Rel_400m"] = (df["Final_400m"] - df["Final_400m"].median()).round(2) if df["Final_400m"].notna().any() else None
        df["Rel_200m"] = (df["Final_200m"] - df["Final_200m"].median()).round(2) if df["Final_200m"].notna().any() else None
    return df


def parse_all_sectionals_multi_meeting(text: str) -> tuple:
    if not text.strip():
        return pd.DataFrame(), 0
    ms = list(re.finditer(r"(?m)(?:Meeting Date\s*:\s*(\d{2}/\d{2}/\d{4})([^\n]*)|^\s*Race\s*(\d{1,2})\s*$)", text, re.I))
    if not ms:
        df_s = _sec_chunk(text, "Unknown", "", 1)
        return df_s, (1 if not df_s.empty else 0)
    c_date, c_course, seen, dfs = "M1", "", set(), []
    for i, m in enumerate(ms):
        if m.group(1):
            c_date = m.group(1).strip()
            tail = m.group(2) or ""
            c_course = "ST" if "Sha Tin" in tail else ("HV" if "Happy Valley" in tail else c_course)
            seen.add(c_date)
            continue
        end = ms[i + 1].start() if i + 1 < len(ms) else len(text)
        part = _sec_chunk(text[m.end():end], c_date, c_course, int(m.group(3)))
        if not part.empty:
            dfs.append(part)
    return (pd.concat(dfs, ignore_index=True), max(len(seen), 1)) if dfs else (pd.DataFrame(), 0)


def compute_scores(df_card: pd.DataFrame, df_sec_pool: pd.DataFrame, weights: dict, max_runs: int = 3, target_course: str = "", target_dist=None, target_surface: str = "", strict_surface: bool = False) -> pd.DataFrame:
    agg = []
    if not df_sec_pool.empty:
        pool = df_sec_pool.assign(_k=df_sec_pool["Horse"].apply(_norm))
        for k, fg in pool.groupby("_k", sort=False):
            s_ok = True
            if target_surface and "Surface" in fg.columns:
                sub = fg[fg["Surface"] == target_surface]
                if not sub.empty:
                    g = sub.tail(max_runs)
                elif strict_surface:
                    continue
                else:
                    g, s_ok = fg.tail(max_runs), False
            else:
                g = fg.tail(max_runs)
            lat = g.iloc[-1]
            cd = " ".join(x for x in [lat["Course"], f"{int(lat['Dist'])}m" if pd.notna(lat["Dist"]) else "", lat["Surface"]] if x)
            agg.append({"_k": k, "Horse_Sec": lat["Horse"], "Sec_Runs": len(g), "Last_Run_Info": f"{lat['Meeting']} {lat['Sec_Race']} ({cd})".strip(), "Last_Course": lat["Course"], "Last_Surface": lat["Surface"], "Surf_Match": s_ok, "Last_Dist": lat["Dist"], "Last_Fin": int(lat["Last_Fin"]), "Pos_Gained": round(g["Pos_Gained"].mean(), 1), "Avg_400m": round(g["Final_400m"].mean(), 2) if g["Final_400m"].notna().any() else None, "Avg_200m": round(g["Final_200m"].mean(), 2) if g["Final_200m"].notna().any() else None, "Rel_400m": round(g["Rel_400m"].mean(), 2) if g["Rel_400m"].notna().any() else None, "Rel_200m": round(g["Rel_200m"].mean(), 2) if g["Rel_200m"].notna().any() else None})
    df_agg = pd.DataFrame(agg)
    if not df_card.empty and not df_agg.empty:
        df = pd.merge(df_card.assign(_k=df_card["Horse"].apply(_norm)), df_agg.drop(columns=["Horse_Sec"]), on="_k", how="left").drop(columns=["_k"])
    elif not df_card.empty:
        df = df_card.copy()
    else:
        df = df_agg.rename(columns={"Horse_Sec": "Horse"}).drop(columns=["_k"], errors="ignore").copy()

    if "Rel_400m" in df.columns and df["Rel_400m"].notna().any():
        sf = 0.6 * (70.0 - df["Rel_400m"].fillna(0.0) * 25.0) + 0.4 * (70.0 - df["Rel_200m"].fillna(0.0) * 30.0)
        if "Surf_Match" in df.columns:
            sf = sf - (df["Surf_Match"] == False).astype(float) * 5.0
        fit = pd.Series(0.0, index=df.index)
        if target_surface and "Last_Surface" in df.columns:
            fit += (df["Last_Surface"] == target_surface).astype(float) * 3.5
        if target_course and "Last_Course" in df.columns:
            fit += (df["Last_Course"] == target_course).astype(float) * 3.0
        if target_dist and "Last_Dist" in df.columns:
            fit += ((df["Last_Dist"] - target_dist).abs() <= 200).astype(float) * 3.5
        df["Strong_Finish_Idx"] = (sf + fit).clip(15, 105).round(1)
    else:
        df["Strong_Finish_Idx"] = 50.0

    df["Closing_Gain_Idx"] = (55.0 + df["Pos_Gained"].fillna(0) * 5.5).clip(20, 100).round(1) if "Pos_Gained" in df.columns and df["Pos_Gained"].notna().any() else 50.0
    df["Form_Idx"] = [round(min(max(50.0 + (float(r["Rtg_Diff"]) * 1.5 if pd.notna(r.get("Rtg_Diff")) else 0.0) + sum((14 if x == 1 else 9 if x == 2 else 5 if x == 3 else -3 if x >= 10 else 0) * (1.0 - i * 0.2) for i, x in enumerate(reversed([int(n) for n in re.findall(r"\d+", str(r.get("Last6", "")))][-4:]))), 10.0), 100.0), 1) for _, r in df.iterrows()]
    d_sc = 72.0 - ((df["Draw"].fillna(6) - 1) / (max(df["Draw"].max(), 12) - 1)) * (36.0 if target_surface == "AWT" else 30.0) if "Draw" in df.columns and df["Draw"].notna().any() else 50.0
    w_sc = (128.0 - df["Wt"].fillna(126)) * 0.8 if "Wt" in df.columns and df["Wt"].notna().any() else 0.0
    df["Draw_Wt_Idx"] = (d_sc + w_sc).clip(20, 100).round(1)
    df["Power_Score"] = ((df["Strong_Finish_Idx"] * weights["close"] + df["Closing_Gain_Idx"] * weights["gain"] + df["Form_Idx"] * weights["form"] + df["Draw_Wt_Idx"] * weights["draw"]) / max(sum(weights.values()), 0.01)).round(2)

    alerts = []
    for _, r in df.iterrows():
        b = []
        if r.get("Strong_Finish_Idx", 0) >= 88: b.append("🔥 Elite Closer")
        if pd.notna(r.get("Pos_Gained")) and r["Pos_Gained"] >= 4.0: b.append(f"🚀 +{r['Pos_Gained']:.1f} Avg Pos")
        if pd.notna(r.get("Last_Fin")) and r["Last_Fin"] >= 5 and r.get("Strong_Finish_Idx", 0) >= 85: b.append("💎 Unlucky / Eye-Catcher")
        if (not target_course or r.get("Last_Course") == target_course) and (not target_surface or r.get("Last_Surface") == target_surface) and target_dist and pd.notna(r.get("Last_Dist")) and abs(r["Last_Dist"] - target_dist) <= 200: b.append("🎯 C&D+Surf")
        elif r.get("Surf_Match") is False and r.get("Last_Surface"): b.append(f"⚠️ {r['Last_Surface']}->{target_surface}")
        alerts.append(" | ".join(b) if b else "-")
    df["Alert"] = alerts
    return df.sort_values("Power_Score", ascending=False).reset_index(drop=True)


