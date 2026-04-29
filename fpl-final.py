import streamlit as st
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from collections import defaultdict
import time

LEAGUE_ID = 487738
MAX_GW = 33

st.set_page_config(page_title="FPL Dashboard", layout="wide")

HEADERS = {"User-Agent": "Mozilla/5.0"}

session = requests.Session()
retries = Retry(total=5, backoff_factor=0.5,
                status_forcelist=[429, 500, 502, 503, 504])
session.mount("https://", HTTPAdapter(max_retries=retries))


def get_json(url):
    try:
        r = session.get(url, headers=HEADERS, timeout=10)
        r.raise_for_status()
        return r.json()
    except:
        return None


@st.cache_data(ttl=3600)
def load_data():

    bootstrap = get_json("https://fantasy.premierleague.com/api/bootstrap-static/")
    players = {p["id"]: p["web_name"] for p in bootstrap["elements"]}

    league = get_json(
        f"https://fantasy.premierleague.com/api/leagues-classic/{LEAGUE_ID}/standings/"
    )
    managers = league["standings"]["results"]

    manager_ids = {m["player_name"]: m["entry"] for m in managers}

    gw_points = {}
    for gw in range(1, MAX_GW + 1):
        data = get_json(f"https://fantasy.premierleague.com/api/event/{gw}/live/")
        gw_points[gw] = {
            p["id"]: p["stats"]["total_points"]
            for p in data["elements"]
        }
        time.sleep(0.2)

    results = {}
    bench_points_total = defaultdict(int)
    captain_points_total = defaultdict(int)
    unique_points_total = defaultdict(int)
    scout_score = defaultdict(int)

    all_gw_teams = defaultdict(dict)

    for manager in managers:
        name = manager["player_name"]
        results[name] = {
            "weeks": defaultdict(int),
            "points": defaultdict(int),
            "games": defaultdict(int)
        }

    # -----------------------------
    # DATA LOOP
    # -----------------------------
    for gw in range(1, MAX_GW + 1):

        gw_teams = {}

        for manager in managers:
            team_id = manager["entry"]
            name = manager["player_name"]

            picks = get_json(
                f"https://fantasy.premierleague.com/api/entry/{team_id}/event/{gw}/picks/"
            )

            if not picks:
                continue

            chip = picks.get("active_chip")
            bench_boost = chip == "bboost"

            team_players = []

            for pick in picks["picks"]:
                pid = pick["element"]
                multiplier = pick["multiplier"]
                pts = gw_points[gw].get(pid, 0)

                # weeks owned
                results[name]["weeks"][pid] += 1

                # punten + PPG
                if multiplier > 0:
                    results[name]["points"][pid] += pts
                    results[name]["games"][pid] += 1
                    team_players.append(pid)

                elif bench_boost:
                    results[name]["points"][pid] += pts
                    results[name]["games"][pid] += 1

                # bench
                if multiplier == 0 and not bench_boost:
                    bench_points_total[name] += pts

                # captain
                if multiplier > 1:
                    captain_points_total[name] += pts * (multiplier - 1)

            gw_teams[name] = team_players
            all_gw_teams[name][gw] = set(team_players)

        # differential
        all_players = []
        for team in gw_teams.values():
            all_players.extend(team)

        counts = defaultdict(int)
        for pid in all_players:
            counts[pid] += 1

        for manager, team in gw_teams.items():
            for pid in team:
                if counts[pid] == 1:
                    unique_points_total[manager] += gw_points[gw].get(pid, 0)

    # -----------------------------
    # CHIEF SCOUT
    # -----------------------------
    for manager in all_gw_teams:

        for gw in range(2, MAX_GW + 1):

            team_id = manager_ids[manager]

            picks = get_json(
                f"https://fantasy.premierleague.com/api/entry/{team_id}/event/{gw}/picks/"
            )

            if not picks:
                continue

            if picks.get("active_chip") == "freehit":
                continue

            prev_team = all_gw_teams[manager].get(gw-1, set())
            curr_team = all_gw_teams[manager].get(gw, set())

            transfers_in = curr_team - prev_team

            for pid in transfers_in:
                pts = gw_points[gw].get(pid, 0)
                scout_score[manager] += pts

    return players, results, bench_points_total, captain_points_total, unique_points_total, scout_score


players, results, bench_points_total, captain_points_total, unique_points_total, scout_score = load_data()

# -----------------------------
# UI
# -----------------------------
st.title("⚽ FPL Dashboard")

st.info("Alle statistieken tot en met Gameweek 33")

page = st.sidebar.selectbox("Kies pagina", ["Per manager", "Awards"])

# -----------------------------
# PER MANAGER
# -----------------------------
if page == "Per manager":

    for manager, data in results.items():

        st.subheader(f"👤 {manager}")

        rows = []
        for pid in data["points"]:
            pts = data["points"][pid]
            g = data["games"][pid]

            rows.append({
                "Player": players[pid],
                "Points": pts,
                "Games": g,
                "PPG": round(pts / g, 2) if g > 0 else 0,
                "Weeks owned": data["weeks"][pid]
            })

        df = pd.DataFrame(rows)

        col1, col2, col3 = st.columns(3)

        col1.write("📅 Langst gehouden")
        col1.caption("Bank telt mee")
        col1.dataframe(df.sort_values("Weeks owned", ascending=False).head(5), width="stretch")

        col2.write("🔥 Meeste punten")
        col2.caption("Geen captain bonus, geen bank (behalve bench boost)")
        col2.dataframe(df.sort_values("Points", ascending=False).head(5), width="stretch")

        col3.write("⚡ Beste PPG")
        col3.caption("Minimaal 3 GW, geen captain bonus")
        col3.dataframe(
            df[df["Games"] >= 3]
            .sort_values("PPG", ascending=False)
            .head(5),
            width="stretch"
        )

        st.divider()

# -----------------------------
# AWARDS
# -----------------------------
else:

    st.header("🏆 Awards")

    def show(title, data, text):
        st.subheader(title)
        st.caption(text)
        df = pd.DataFrame(list(data.items()), columns=["Manager", "Points"])
        st.dataframe(df.sort_values("Points", ascending=False), width="stretch")

    show("🪑 Bench Point King",
         bench_points_total,
         "Punten op de bank (bench boost niet meegerekend)")

    show("👑 Captaincy King",
         captain_points_total,
         "Extra punten via captain en triple captain")

    show("👑 Differential King",
         unique_points_total,
         "Punten van unieke spelers (alleen basiself)")

    show("🧠 Chief Scout",
         scout_score,
         "Punten van nieuwe transfers in hun eerste GW. Free Hit uitgesloten.")
