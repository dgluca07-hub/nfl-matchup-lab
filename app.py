import streamlit as st
import pandas as pd
import nflreadpy as nfl
from datetime import datetime

st.set_page_config(page_title="NFL Matchup Lab", page_icon="🏈", layout="wide")

st.markdown("""
<style>
    .stApp { background-color: #0b1120; color: #f8fafc; }
    .metric-card {
        background-color: #1e293b; border: 1px solid #334155;
        border-radius: 10px; padding: 14px; text-align: center;
    }
    .metric-val { font-size: 24px; font-weight: 800; color: #38bdf8; }
    .metric-lbl { font-size: 12px; color: #94a3b8; text-transform: uppercase; }
    .team-header {
        background: linear-gradient(90deg, #1e293b 0%, #0f172a 100%);
        border-left: 5px solid #38bdf8; padding: 12px 16px; border-radius: 8px;
        margin-bottom: 12px;
    }
</style>
""", unsafe_allow_html=True)

@st.cache_data(ttl=3600)
def load_nfl_data(season: int):
    schedules = nfl.load_schedules([season]).to_pandas()
    pbp = nfl.load_pbp([season]).to_pandas()
    snaps = nfl.load_snap_counts([season]).to_pandas()
    rosters = nfl.load_rosters([season]).to_pandas()
    teams = nfl.load_teams().to_pandas()
    return schedules, pbp, snaps, rosters, teams, datetime.now().strftime("%d/%m/%Y %H:%M")

st.title("🏈 NFL Matchup Lab")
st.caption("Motore di analisi Running Back vs Difesa · Dati reali da nflverse")

col_s1, col_s2, col_s3 = st.columns([1, 1.5, 2])
with col_s1:
    season = st.selectbox("Stagione NFL", [2026, 2025, 2024], index=0)

try:
    schedules, pbp, snaps, rosters, teams, last_update = load_nfl_data(season)
except Exception as e:
    st.error(f"Errore nel caricamento dei dati per la stagione {season}: {e}")
    st.stop()

reg_sched = schedules[schedules["game_type"] == "REG"].copy()
completed_games = reg_sched[reg_sched["result"].notna()]
last_completed_week = int(completed_games["week"].max()) if not completed_games.empty else 0

st.sidebar.success(f"Ultimo aggiornamento dati: {last_update}")
st.sidebar.info(f"Ultima week completata ({season}): Week {last_completed_week}")
if st.sidebar.button("🔄 Forza aggiornamento dati"):
    st.cache_data.clear()
    st.rerun()

available_weeks = sorted(reg_sched["week"].unique().tolist())
default_week_idx = available_weeks.index(min(last_completed_week + 1, max(available_weeks))) if last_completed_week > 0 else 0

with col_s2:
    selected_week = st.selectbox("Week della partita da analizzare", available_weeks, index=default_week_idx)

week_games = reg_sched[reg_sched["week"] == selected_week].copy()
week_games["label"] = week_games["away_team"] + " @ " + week_games["home_team"]

with col_s3:
    selected_match_label = st.selectbox("Seleziona la partita", week_games["label"].tolist())

match_row = week_games[week_games["label"] == selected_match_label].iloc[0]
away_team = match_row["away_team"]
home_team = match_row["home_team"]

st.markdown("---")
st.subheader("⚙️ Finestra temporale dei dati (esclude automaticamente la partita selezionata)")

max_valid_week = min(selected_week - 1, last_completed_week)
if max_valid_week < 1:
    st.warning("Nessuna settimana precedente conclusa disponibile per questa selezione.")
    st.stop()

mode = st.radio(
    "Modalità di analisi:",
    [
        f"Stagione fino alla Week precedente (Week 1 – {max_valid_week})",
        "Intervallo personalizzato di Week",
        "Ultime 3 partite effettivamente disputate (senza Bye Week)"
    ],
    horizontal=True
)

if "Intervallo personalizzato" in mode:
    w_col1, w_col2 = st.columns(2)
    with w_col1:
        start_w = st.number_input("Week iniziale", min_value=1, max_value=max_valid_week, value=max(1, max_valid_week - 4))
    with w_col2:
        end_w = st.number_input("Week finale", min_value=start_w, max_value=max_valid_week, value=max_valid_week)
else:
    start_w, end_w = 1, max_valid_week

def get_filtered_games(team_abbr):
    team_played = completed_games[
        ((completed_games["home_team"] == team_abbr) | (completed_games["away_team"] == team_abbr)) &
        (completed_games["week"] < selected_week)
    ].sort_values("week")
    if "Ultime 3 partite" in mode:
        return team_played.tail(3)["game_id"].tolist()
    else:
        return team_played[(team_played["week"] >= start_w) & (team_played["week"] <= end_w)]["game_id"].tolist()

# Pulizia Play-by-Play: solo azioni offensive reali (no special team, no penalty no-play, no kneel/spike)
valid_pbp = pbp[
    (pbp["season_type"] == "REG") &
    (pbp["play_type"].isin(["run", "pass"])) &
    (pbp["qb_kneel"] == 0) &
    (pbp["qb_spike"] == 0)
].copy()

rb_ids = set(rosters[rosters["position"] == "RB"]["gsis_id"].dropna().unique())
rb_names = dict(zip(rosters["gsis_id"], rosters["full_name"]))

def compute_rb_stats(team_abbr, game_ids):
    n_games = len(game_ids)
    if n_games == 0:
        return pd.DataFrame()
    t_pbp = valid_pbp[(valid_pbp["posteam"] == team_abbr) & (valid_pbp["game_id"].isin(game_ids))]
    team_total_plays = len(t_pbp)
    team_total_runs = len(t_pbp[t_pbp["play_type"] == "run"])

    rushes = t_pbp[(t_pbp["play_type"] == "run") & (t_pbp["rusher_player_id"].isin(rb_ids))]
    t_snaps = snaps[(snaps["team"] == team_abbr) & (snaps["game_id"].isin(game_ids))]
    team_off_snaps = t_snaps.groupby("game_id")["offense_snaps"].max().sum()

    rows = []
    for pid, grp in rushes.groupby("rusher_player_id"):
        carries = len(grp)
        yards = grp["rushing_yards"].sum()
        p_name = rb_names.get(pid, grp["rusher_player_name"].iloc[0])

        # Match snap tramite nome pulito
        last_name = p_name.split()[-1].lower()
        p_snaps = t_snaps[t_snaps["player"].str.lower().str.contains(last_name, na=False)]["offense_snaps"].sum()
        snap_share = (p_snaps / team_off_snaps * 100) if team_off_snaps > 0 else 0.0

        rows.append({
            "Running Back": p_name,
            "Partite": n_games,
            "Portate/G (A)": round(carries / n_games, 1),
            "Yard/G (B)": round(yards / n_games, 1),
            "Yard/Portata (C)": round(yards / carries, 2) if carries > 0 else 0.0,
            "Rush Share % (D)": round(carries / team_total_runs * 100, 1) if team_total_runs > 0 else 0.0,
            "Snap Share % (E)": round(snap_share, 1),
            "Team Play Share % (F)": round(carries / team_total_plays * 100, 1) if team_total_plays > 0 else 0.0,
            "_tot_carries": carries
        })
    if not rows:
        return pd.DataFrame()
    df_out = pd.DataFrame(rows).sort_values("_tot_carries", ascending=False).drop(columns=["_tot_carries"])
    return df_out

def compute_def_stats(def_team, game_ids):
    n_games = len(game_ids)
    if n_games == 0:
        return None
    d_pbp = valid_pbp[(valid_pbp["defteam"] == def_team) & (valid_pbp["game_id"].isin(game_ids))]
    opp_total_plays = len(d_pbp)
    opp_runs = d_pbp[d_pbp["play_type"] == "run"]
    opp_carries = len(opp_runs)
    opp_yards = opp_runs["rushing_yards"].sum()

    return {
        "Partite": n_games,
        "Portate concesse/G (A)": round(opp_carries / n_games, 1),
        "Run Rate avversario % (B)": round(opp_carries / opp_total_plays * 100, 1) if opp_total_plays > 0 else 0.0,
        "Yard concesse/Portata (C)": round(opp_yards / opp_carries, 2) if opp_carries > 0 else 0.0,
        "Yard concesse/G (D)": round(opp_yards / n_games, 1)
    }

team_logos = dict(zip(teams["team_abbr"], teams["team_logo_espn"]))

def render_side(att_team, def_team, side_label):
    att_games = get_filtered_games(att_team)
    def_games = get_filtered_games(def_team)

    c1, c2 = st.columns([0.15, 0.85])
    with c1:
        if att_team in team_logos:
            st.image(team_logos[att_team], width=65)
    with c2:
        st.markdown(f"<div class='team-header'><h3>{side_label}: {att_team} (Attacco) vs {def_team} (Difesa)</h3></div>", unsafe_allow_html=True)

    st.markdown(f"**Running Back — {att_team}** (su {len(att_games)} partite nel periodo)")
    df_rb = compute_rb_stats(att_team, att_games)
    if not df_rb.empty:
        st.dataframe(df_rb, use_container_width=True, hide_index=True)
    else:
        st.info("Nessun dato disponibile per i Running Back nel periodo selezionato.")

    st.markdown(f"**Difesa avversaria contro le corse — {def_team}** (su {len(def_games)} partite nel periodo)")
    d_stats = compute_def_stats(def_team, def_games)
    if d_stats:
        mc1, mc2, mc3, mc4 = st.columns(4)
        mc1.markdown(f"<div class='metric-card'><div class='metric-lbl'>Portate Concesse/G (A)</div><div class='metric-val'>{d_stats['Portate concesse/G (A)']}</div></div>", unsafe_allow_html=True)
        mc2.markdown(f"<div class='metric-card'><div class='metric-lbl'>Run Rate Avversario (B)</div><div class='metric-val'>{d_stats['Run Rate avversario % (B)']}%</div></div>", unsafe_allow_html=True)
        mc3.markdown(f"<div class='metric-card'><div class='metric-lbl'>Yard Concesse/Portata (C)</div><div class='metric-val'>{d_stats['Yard concesse/Portata (C)']}</div></div>", unsafe_allow_html=True)
        mc4.markdown(f"<div class='metric-card'><div class='metric-lbl'>Yard Concesse/G (D)</div><div class='metric-val'>{d_stats['Yard concesse/G (D)']}</div></div>", unsafe_allow_html=True)

st.markdown("---")
render_side(away_team, home_team, "Ospiti")
st.markdown("---")
render_side(home_team, away_team, "Casa")
