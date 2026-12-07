import re
import pandas as pd
import requests
from bs4 import BeautifulSoup
import streamlit as st

st.set_page_config(page_title="HKJC Strong Finish & Card Analyzer", layout="wide")
st.title("🏇 HKJC Strong Finish & Card Analyzer")

def parse_lengths_behind(lb_str: str) -> float:
    lb_str = str(lb_str).strip().upper()
    if lb_str in ["-", "", "NAN", "NONE"]:
        return 0.0
    special = {"NOSE": 0.05, "N": 0.05, "SH": 0.1, "HD": 0.2, "NK": 0.3}
    if lb_str in special:
        return special[lb_str]
    total = 0.0
    for part in lb_str.split("-"):
        if "/" in part:
            num, den = part.split("/")
            total += float(num) / float(den)
        else:
            try:
                total += float(part)
            except ValueError:
                pass
    return round(total, 2)

def extract_rows_from_soup(soup: BeautifulSoup) -> pd.DataFrame:
    rows = []
    for table in soup.find_all("table"):
        for tr in table.find_all("tr"):
            cols = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
            if len(cols) < 5 or not re.match(r"^\d{1,2}$", cols[0]) or not re.match(r"^\d{1,2}$", cols[1]):
                continue
            splits = [float(re.findall(r"\b\d{2}\.\d{2}\b", c)[-1]) for c in cols[3:-1] if re.findall(r"\b\d{2}\.\d{2}\b", c)]
            if len(splits) >= 2:
                rows.append({
                    "Pos": cols[0],
                    "No": cols[1],
                    "Horse": re.sub(r"\s*\([A-Z0-9]+\)", "", cols[2]).strip(),
                    "Last_400m": round(splits[-2] + splits[-1], 2),
                    "Last_200m": splits[-1],
                    "Final_Time": cols[-1],
                })
    return pd.DataFrame(rows)

def score_hkjc_df(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    df["400m_Diff"] = (df["Last_400m"].mean() - df["Last_400m"]).round(2)
    df["200m_Diff"] = (df["Last_200m"].mean() - df["Last_200m"]).round(2)
    df["Strong_Finish_Score"] = ((df["400m_Diff"] * 1.5) + (df["200m_Diff"] * 2.0) - (df.get("Lengths_Behind", 0) * 0.15)).round(2)
    return df.sort_values(by="Strong_Finish_Score", ascending=False)

@st.cache_data(ttl=3600)
def scrape_hkjc_race(race_date: str, venue: str, race_no: int) -> pd.DataFrame:
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Accept-Language": "en-US,en;q=0.9"}
    p_en = "/".join(["https://hkjc.com", "en-us", "local", "information"])
    p_old = "/".join(["https://hkjc.com", "racing", "information", "English", "Racing"])
    urls = [
        f"{p_en}/displaysectionaltime?racedate={race_date}&RaceNo={race_no}",
        f"{p_en}/archive/displaysectionaltime?racedate={race_date}&RaceNo={race_no}",
        f"{p_old}/DisplaySectionalTime.aspx?RaceDate={race_date}&Racecourse={venue}&RaceNo={race_no}",
    ]
    df = pd.DataFrame()
    for url in urls:
        try:
            resp = requests.get(url, headers=headers, timeout=15)
            if resp.status_code == 200:
                df = extract_rows_from_soup(BeautifulSoup(resp.text, "lxml"))
                if not df.empty:
                    break
        except Exception:
            continue
    if df.empty:
        return df
    for r_url in [f"{p_en}/localresults?racedate={race_date}&Racecourse={venue}&RaceNo={race_no}", f"{p_old}/LocalResults.aspx?RaceDate={race_date}&Racecourse={venue}&RaceNo={race_no}"]:
        try:
            r_resp = requests.get(r_url, headers=headers, timeout=15)
            if r_resp.status_code == 200:
                lb_map = {}
                for tr in BeautifulSoup(r_resp.text, "lxml").find_all("tr"):
                    tds = [td.get_text(strip=True) for td in tr.find_all("td")]
                    if len(tds) >= 9 and re.match(r"^\d{1,2}$", tds[0]) and re.match(r"^\d{1,2}$", tds[1]):
                        lb_map[tds[1]] = parse_lengths_behind(tds[8])
                if lb_map:
                    df["Lengths_Behind"] = df["No"].map(lb_map).fillna(0.0)
                    break
        except Exception:
            continue
    return score_hkjc_df(df)

def score_card_df(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    df["Momentum_Score"] = (15.0 - (df["Last_Pos"].clip(upper=12) * 1.1) + df["Last_6_Runs"].apply(lambda x: x.count("1") * 3.0 + x.count("2") * 1.8 + x.count("3") * 1.0)).round(2)
    return df.sort_values(by="Momentum_Score", ascending=False)

def parse_racecard_soup(soup: BeautifulSoup) -> pd.DataFrame:
    runners = []
    for tr in soup.find_all("tr"):
        tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if len(tds) >= 5 and re.match(r"^\d{1,2}$", tds[0]):
            h_no = int(tds[0])
            h_name = ""
            last_6 = ""
            for idx in range(1, min(5, len(tds))):
                val = tds[idx]
                if re.match(r"^[\d\-/]+$", val) and not last_6:
                    last_6 = val
                elif re.search(r"[A-Z]{3,}", val) and not h_name:
                    h_name = re.sub(r"\s*\([A-Z0-9]+\)", "", val).strip().upper()
            if h_name and len(h_name) >= 3 and not h_name.isdigit():
                pos_m = re.search(r"(\d+)$", last_6)
                runners.append({"No": h_no, "Horse": h_name, "Last_6_Runs": last_6 if last_6 else "New", "Last_Pos": int(pos_m.group(1)) if pos_m else 7})
    if not runners:
        return pd.DataFrame()
    return score_card_df(pd.DataFrame(runners).drop_duplicates(subset=["No"]))

@st.cache_data(ttl=1800)
def get_upcoming_card(race_date: str, venue: str, race_no: int) -> pd.DataFrame:
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Accept-Language": "en-US,en;q=0.9"}
    parts = race_date.split("/")
    ymd = f"{parts[2]}/{parts[1]}/{parts[0]}" if len(parts) == 3 else race_date
    p_en = "/".join(["https://hkjc.com", "en-us", "local", "information"])
    p_old = "/".join(["https://hkjc.com", "racing", "information", "English", "Racing"])
    for url in [f"{p_en}/racecard?racedate={ymd}&Racecourse={venue}&RaceNo={race_no}", f"{p_old}/RaceCard.aspx?RaceDate={ymd}&Racecourse={venue}&RaceNo={race_no}"]:
        try:
            resp = requests.get(url, headers=headers, timeout=15)
            if resp.status_code == 200:
                df = parse_racecard_soup(BeautifulSoup(resp.text, "lxml"))
                if not df.empty:
                    return df
        except Exception:
            continue
    return pd.DataFrame()

def parse_pasted_card(raw_text: str) -> pd.DataFrame:
    runners = []
    for line in raw_text.splitlines():
        m = re.match(r"^(\d{1,2})\s+([\d\-/]+)\s+([A-Z][A-Z\s\'\-]+?)(?:\s*\([A-Z0-9]+\)|\s+\d|\s*$)", line.strip())
        if m:
            pos_m = re.search(r"(\d+)$", m.group(2))
            runners.append({"No": int(m.group(1)), "Horse": m.group(3).strip().upper(), "Last_6_Runs": m.group(2), "Last_Pos": int(pos_m.group(1)) if pos_m else 7})
    if not runners:
        return pd.DataFrame()
    return score_card_df(pd.DataFrame(runners).drop_duplicates(subset=["No"]))

def parse_pasted_hkjc(raw_text: str) -> pd.DataFrame:
    rows = []
    for line in raw_text.splitlines():
        m = re.match(r"^(\d{1,2})\s+(\d{1,2})\s+([A-Z][A-Z\s\'\-]+?)\s*\([A-Z0-9]+\)\s+(.+)$", line.strip())
        if m:
            splits = [float(x) for x in re.findall(r"\b\d{2}\.\d{2}\b", m.group(4))]
            time_m = re.search(r"\b\d:\d{2}\.\d{2}\b", m.group(4))
            if len(splits) >= 2:
                rows.append({"Pos": m.group(1), "No": m.group(2), "Horse": m.group(3).strip(), "Last_400m": round(splits[-2] + splits[-1], 2), "Last_200m": splits[-1], "Final_Time": time_m.group(0) if time_m else ""})
    return score_hkjc_df(pd.DataFrame(rows))

tab1, tab2, tab3 = st.tabs(["🔮 Upcoming Card", "📊 Past Sectionals", "📋 Paste Sectionals"])

with tab1:
    c1, c2, c3 = st.columns([2, 1, 1])
    with c1:
        up_date = st.text_input("Date (DD/MM/YYYY)", value="09/12/2026", key="up_date")
    with c2:
        up_venue = st.selectbox("Track", options=["HV", "ST"], index=0, key="up_venue")
    with c3:
        up_race = st.number_input("Race", min_value=1, max_value=11, value=1, key="up_race")
    if st.button("🔮 Auto-Fetch Racecard", type="primary", use_container_width=True):
        up_df = get_upcoming_card(up_date, up_venue, up_race)
        if up_df.empty:
            st.warning("HKJC did not return static HTML for this card. Paste the HKJC Racecard text below instead:")
        else:
            st.dataframe(up_df, use_container_width=True, hide_index=True)

    card_paste = st.text_area("Or Paste HKJC Racecard here:", height=130, key="card_paste")
    if st.button("⚡ Rank Pasted Card", use_container_width=True):
        p_df = parse_pasted_card(card_paste)
        if p_df.empty:
            st.warning("No racecard rows detected.")
        else:
            st.dataframe(p_df, use_container_width=True, hide_index=True)

with tab2:
    col1, col2, col3 = st.columns([2, 1, 1])
    with col1:
        date_input = st.text_input("Race Date (DD/MM/YYYY)", value="06/12/2026", key="sec_date")
    with col2:
        venue_input = st.selectbox("Track", options=["ST", "HV"], index=0, key="sec_venue")
    with col3:
        race_number = st.number_input("Race", min_value=1, max_value=11, value=1, key="sec_race")
    if st.button("🚀 Pull Sectional Data", type="primary", use_container_width=True):
        result_df = scrape_hkjc_race(date_input, venue_input, race_number)
        if result_df.empty:
            st.warning("No sectional data found for that date/race.")
        else:
            st.dataframe(result_df, use_container_width=True, hide_index=True)

with tab3:
    hk_paste = st.text_area("Paste HKJC Sectional Table here:", height=180)
    if st.button("⚡ Analyze Pasted Sectionals", type="primary", use_container_width=True):
