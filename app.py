import streamlit as st
import pandas as pd
from PIL import Image
import pytesseract
import re
import io
from collections import defaultdict

st.set_page_config(page_title="F1 Settlement Tool • Binder", layout="wide")

st.markdown(
    """
    <style>
      .muted {color:#64748b;}
      .card {background:#ffffff; padding:16px; border-radius:12px; box-shadow:0 6px 18px rgba(0,0,0,.06);}
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("🏁 F1 Weekly Settlement Generator (Binder)")
st.caption("Upload session screenshots (FP1/FP2/FP3, Qualifying, Race) → OCR → apply rules → download an Excel of winners/voids only.")

# ---------- Regex helpers ----------
POS_LINE = re.compile(r"^(?:P?)(\d{1,2})\s+([A-Za-z.'\- ]{3,})", re.I)
STATUS_RE = re.compile(r"\b(DNF|DNS|DSQ)\b", re.I)
LAPS_RE = re.compile(r"(\d{1,3})\s*laps?", re.I)
GAP_RE = re.compile(r"(\+\d+\.\d{3}|\+\d+:\d{2}\.\d{3}|\d+:\d{2}\.\d{3})")
FASTEST_LAP_RE = re.compile(r"fastest\s*lap.*?([A-Za-z.'\- ]{3,})", re.I)
SPEED_RE_A = re.compile(r"(\d{3}(?:\.\d)?)\s*(?:km/h|kph)?\s*[-–]?\s*([A-Za-z.'\- ]{2,})$", re.I)
SPEED_RE_B = re.compile(r"^([A-Za-z.'\- ]{2,})\s*[-–]?\s*(\d{3}(?:\.\d)?)\s*(?:km/h|kph)?$", re.I)

def ocr_text(img: Image.Image) -> str:
    return pytesseract.image_to_string(img)

def parse_text(text: str):
    positions = []
    fastest_lap_driver = None
    speeds = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = POS_LINE.match(line)
        if m:
            pos = int(m.group(1))
            name = m.group(2).strip()
            status_m = STATUS_RE.search(line)
            laps_m = LAPS_RE.search(line)
            gap = None
            gg = GAP_RE.search(line)
            if gg:
                gap = gg.group(1)
            positions.append({
                "pos": pos,
                "name": name,
                "status": status_m.group(1).upper() if status_m else "FIN",
                "laps": int(laps_m.group(1)) if laps_m else None,
                "gap": gap
            })
            continue
        fl = FASTEST_LAP_RE.search(line)
        if fl:
            fastest_lap_driver = fl.group(1).strip()
        sa = SPEED_RE_A.search(line)
        if sa:
            speeds.append((float(sa.group(1)), sa.group(2).strip()))
            continue
        sb = SPEED_RE_B.search(line)
        if sb:
            speeds.append((float(sb.group(2)), sb.group(1).strip()))

    positions = sorted(positions, key=lambda x: x["pos"] if x["pos"] is not None else 999)
    speeds = sorted(speeds, key=lambda x: -x[0])
    return {"positions": positions, "fastest_lap_driver": fastest_lap_driver, "speeds": speeds}

def is_classified(rec, total_laps):
    # DNS is not classified; DNF is classified if >=90% race distance
    if rec["status"] == "DNS":
        return False
    if total_laps is None:
        return rec["status"] == "FIN"
    laps = rec["laps"] if rec["laps"] is not None else total_laps
    return laps >= int(0.9 * total_laps)

def settle(parsed, roster):
    out = []
    pos = parsed.get("positions", [])
    if not pos:
        return out
    total_laps = max([p["laps"] or 0 for p in pos]) or None

    def add(m, s, val="1"):
        out.append({"Market": m, "Selection": s, "Settlement": val})

    # Race Winner / Race Winning Car
    p1 = pos[0]["name"]
    add("Race Winner", p1)
    t1 = roster.get(p1)
    if t1:
        add("Race Winning Car", t1)

    # Podium & Top N
    for r in pos:
        if r["pos"] <= 3:
            add("Podium Finish", r["name"])
    for N in [2, 4, 6, 10]:
        for r in pos:
            if r["pos"] <= N:
                add(f"Top {N} Finish", r["name"]) 

    # Fastest Lap driver
    if parsed.get("fastest_lap_driver"):
        add("Fastest Lap", parsed["fastest_lap_driver"])

    # Classified / Not Classified
    for r in pos:
        if is_classified(r, total_laps):
            add("To Be Classified", r["name"])
        else:
            add("Not To Be Classified", r["name"])

    # Winning Margin
    if len(pos) >= 2 and pos[1].get("gap"):
        add("Winning Margin", pos[1]["gap"])

    # First Driver Retirement
    with_laps = [r for r in pos if r["status"] != "DNS" and r["laps"] is not None]
    if with_laps:
        min_laps = min(r["laps"] for r in with_laps)
        first_ret = [r for r in with_laps if r["laps"] == min_laps and r["status"] != "FIN"]
        for r in first_ret:
            add("First Driver Retirement", r["name"])

    # Top speed
    speeds = parsed.get("speeds", [])
    if speeds:
        driver_fast = speeds[0][1]
        add("Driver to Set Fastest Speed", driver_fast)
        team = roster.get(driver_fast)
        if team:
            add("Car to Set Race Fastest Speed", team)

    # Last Classified Finisher
    classified = [r for r in pos if is_classified(r, total_laps)]
    if classified:
        add("Race Last Classified Finisher", classified[-1]["name"]) 

    # Team-derived markets
    team_map = defaultdict(list)
    for r in pos:
        team = roster.get(r["name"])
        if team:
            team_map[team].append(r)

    for team, recs in team_map.items():
        dns_ct = sum(1 for r in recs if r["status"] == "DNS")
        if len(recs) >= 2 and dns_ct == 2:
            for m in [
                "Double Podium Finish","Double Top 6 Finish","Double Top 10 Finish",
                "Both Cars To Be Classified","First Car Retirement",
            ]:
                add(m, team, "void")
            continue

        if sum(1 for r in recs if r["pos"] <= 3) >= 2:
            add("Double Podium Finish", team)
        if sum(1 for r in recs if r["pos"] <= 6) >= 2:
            add("Double Top 6 Finish", team)
        if sum(1 for r in recs if r["pos"] <= 10) >= 2:
            add("Double Top 10 Finish", team)
        if all(is_classified(r, total_laps) for r in recs):
            add("Both Cars To Be Classified", team)

    # First Car Retirement (map first retiring drivers to teams)
    if with_laps:
        min_laps = min(r["laps"] for r in with_laps)
        first_ret = [r for r in with_laps if r["laps"] == min_laps and r["status"] != "FIN"]
        teams = {roster.get(r["name"]) for r in first_ret if roster.get(r["name"]) }
        for tm in teams:
            add("First Car Retirement", tm)

    # Deduplicate Market + Selection rows
    seen = set()
    uniq = []
    for r in out:
        key = (r["Market"], r["Selection"])
        if key not in seen:
            seen.add(key)
            uniq.append(r)
    return uniq

# -------------- UI --------------
tabs = st.tabs(["FP1", "FP2", "FP3", "Qualifying", "Race", "Roster & Export"])

session_texts = {}

for label in ["FP1","FP2","FP3","Qualifying","Race"]:
    with tabs[["FP1","FP2","FP3","Qualifying","Race"].index(label)]:
        st.subheader(f"📸 {label} Screenshot")
        f = st.file_uploader(f"Upload {label} image", type=["png","jpg","jpeg"], key=f"u_{label}")
        if f:
            img = Image.open(f)
            st.image(img, use_column_width=True)
            if st.button(f"Run OCR for {label}", key=f"b_{label}"):
                with st.spinner("Running OCR..."):
                    text = ocr_text(img)
                st.session_state[f"text_{label}"] = text
        txt = st.text_area(f"{label} OCR text (editable)", value=st.session_state.get(f"text_{label}",""), height=200, key=f"t_{label}")
        session_texts[label] = txt

with tabs[5-1]:  # "Roster & Export"
    st.subheader("👥 Driver → Team Roster")
    roster_file = st.file_uploader("Upload roster CSV (Driver,Team,Nationality optional)", type=["csv"], key="roster")
    roster_map = {}
    if roster_file:
        try:
            df_roster = pd.read_csv(roster_file)
            for _, row in df_roster.iterrows():
                d = str(row.get("Driver","")).strip()
                t = str(row.get("Team","")).strip()
                if d and t:
                    roster_map[d] = t
            st.success(f"Loaded {len(roster_map)} drivers")
        except Exception as e:
            st.error(f"Roster CSV error: {e}")
    else:
        st.info("No roster uploaded. Team-based markets will be limited.")

    st.subheader("🧾 Generate Settlements")
    if st.button("Parse all & Generate Excel"):
        all_rows = []
        # Race & Qualifying are primary; FP sessions included if provided
        for label in ["Race","Qualifying","FP3","FP2","FP1"]:
            txt = session_texts.get(label) or ""
            if not txt.strip(): 
                continue
            parsed = parse_text(txt)
            rows = settle(parsed, roster_map)
            # tag session
            for r in rows:
                r["Session"] = label
            all_rows.extend(rows)

        if not all_rows:
            st.warning("Please provide OCR (image or text) for at least one session.")
        else:
            df = pd.DataFrame(all_rows, columns=["Session","Market","Selection","Settlement"])[["Session","Market","Selection","Settlement"]]
            st.markdown("<div class='card'>", unsafe_allow_html=True)
            st.dataframe(df, use_container_width=True, height=420)
            st.markdown("</div>", unsafe_allow_html=True)

            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name="Settlements")
            buf.seek(0)
            st.download_button(
                "📥 Download Excel",
                data=buf,
                file_name="f1_weekly_settlement.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )

st.markdown("---")
st.markdown("<span class='muted'>Tip: If OCR misses fastest lap or speeds, paste them into the session text box before exporting.</span>", unsafe_allow_html=True)
