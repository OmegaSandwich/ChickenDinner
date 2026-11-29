#!/usr/bin/env python3
"""
《天生賭徒》雲端自動抓取與算盤腳本 (NBA + NFL)
- 自動抓取 ESPN 公開賽程、即時比分、共識盤口、官方傷病名單
- 套用書中 90%/10% (NFL) 與 94%/6% (NBA) 戰力評分滾動更新
- 套用多人傷病複利與表 3 分數價值，輸出 latest.json 供網頁讀取
"""
import json
import math
import urllib.request
from datetime import datetime, timezone, timedelta

CST = timezone(timedelta(hours=8))

NFL_POINT_VALUE = {
    1: 3, 2: 3, 3: 8, 4: 3, 5: 3, 6: 5, 7: 6, 8: 3, 9: 2,
    10: 4, 11: 2, 12: 2, 13: 2, 14: 5, 15: 2, 16: 3, 17: 3, 18: 3
}

TEAM_ZH = {
    # NBA
    "ATL": "老鷹", "BOS": "塞爾蒂克", "BKN": "籃網", "CHA": "黃蜂", "CHI": "公牛",
    "CLE": "騎士", "DAL": "獨行俠", "DEN": "金塊", "DET": "活塞", "GSW": "勇士",
    "GS": "勇士", "HOU": "火箭", "IND": "溜馬", "LAC": "快艇", "LAL": "湖人",
    "MEM": "灰熊", "MIA": "熱火", "MIL": "公鹿", "MIN": "灰狼", "NOP": "鵜鶘",
    "NO": "鵜鶘", "NYK": "尼克", "NY": "尼克", "OKC": "雷霆", "ORL": "魔術",
    "PHI": "76人", "PHX": "太陽", "POR": "拓荒者", "SAC": "國王", "SAS": "馬刺",
    "SA": "馬刺", "TOR": "暴龍", "UTA": "爵士", "UTAH": "爵士", "WAS": "巫師",
    "WSH": "巫師",
    # NFL
    "ARI": "紅雀", "BAL": "烏鴉", "BUF": "比爾", "CAR": "黑豹", "CIN": "孟加拉虎",
    "GB": "包裝工", "JAX": "美洲虎", "KC": "酋長", "LV": "突襲者", "LAR": "公羊",
    "NE": "愛國者", "NYG": "巨人", "NYJ": "噴射機", "PIT": "鋼人", "SEA": "海鷹",
    "SF": "49人", "TB": "海盜", "TEN": "泰坦"
}

ABBR_NORM = {
    "GS": "GSW", "NO": "NOP", "NY": "NYK", "SA": "SAS", "UTAH": "UTA", "WSH": "WAS"
}

def norm_abbr(abbr, league):
    if league == "NBA":
        return ABBR_NORM.get(abbr, abbr)
    return "WAS" if abbr == "WSH" else abbr

def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))

def calc_nfl_edge(model_spread, market_spread):
    """書中表 3 分數價值＋整數折半＋跨零扣 3%"""
    if abs(model_spread - market_spread) < 0.05:
        return 0.0
    lo, hi = sorted([model_spread, market_spread])
    total = 0.0
    start_int = math.ceil(lo)
    end_int = math.floor(hi)
    for k in range(start_int, end_int + 1):
        if k == 0:
            continue
        val = NFL_POINT_VALUE.get(abs(k), 2.0)
        if abs(k - lo) < 1e-6 or abs(k - hi) < 1e-6:
            total += val * 0.5
        else:
            total += val
    if lo < 0 < hi:
        total = max(0.0, total - 3.0)
    return round(total, 1)

def calc_nba_edge(model_spread, market_spread):
    """NBA 每 1 分差約值 2.7%，跨零扣 2.7%"""
    diff = abs(model_spread - market_spread)
    edge = diff * 2.7
    if (model_spread < 0 < market_spread) or (market_spread < 0 < model_spread):
        edge = max(0.0, edge - 2.7)
    return round(edge, 1)

def edge_to_stars_and_stake(edge):
    if edge >= 15.0:
        return 3.0, 3000
    if edge >= 13.0:
        return 2.5, 2500
    if edge >= 11.0:
        return 2.0, 2000
    if edge >= 9.0:
        return 1.5, 1500
    if edge >= 7.0:
        return 1.0, 1000
    if edge >= 5.5:
        return 0.5, 500
    return 0.0, 0

def get_injuries(league, star_values):
    sport = "basketball/nba" if league == "NBA" else "football/nfl"
    url = f"https://site.api.espn.com/apis/site/v2/sports/{sport}/injuries"
    team_inj = {}
    team_notes = {}
    try:
        data = fetch_json(url)
    except Exception as e:
        print(f"[{league}] 傷病抓取略過: {e}")
        return team_inj, team_notes

    status_mult = {
        "out": 1.0, "injured reserve": 1.0, "suspension": 1.0,
        "doubtful": 0.75, "questionable": 0.5, "day-to-day": 0.4
    }
    for team_entry in data.get("injuries", []):
        abbr = norm_abbr(team_entry.get("team", {}).get("abbreviation", ""), league)
        if not abbr:
            continue
        deductions = []
        notes = []
        for item in team_entry.get("injuries", []):
            athlete = item.get("athlete", {}).get("displayName", "")
            status = (item.get("status") or "").lower()
            mult = 0.0
            for k, v in status_mult.items():
                if k in status:
                    mult = v
                    break
            if mult <= 0:
                continue
            base_val = star_values.get(athlete, 0.0)
            if base_val > 0:
                deductions.append(base_val * mult)
                short_st = "缺" if mult >= 0.75 else "疑"
                notes.append(f"{athlete.split()[-1]}({short_st})")
        total_ded = sum(deductions)
        # 書中多人傷病複利：2 名以上核心主力缺陣/存疑時乘以 1.4
        if len(deductions) >= 2:
            total_ded *= 1.4
        team_inj[abbr] = round(total_ded, 2)
        team_notes[abbr] = ", ".join(notes[:3])
    return team_inj, team_notes

def parse_espn_spread(comp, home_abbr, away_abbr):
    """回傳以主隊視角的讓分 (負數代表主隊讓分，正數代表客隊讓分)"""
    odds_list = comp.get("odds") or []
    if not odds_list:
        return None, "未開盤"
    odds = odds_list[0]
    details = odds.get("details", "")
    spread = odds.get("spread")
    if spread is not None:
        try:
            val = float(spread)
            return val, details or f"{home_abbr} {val:+.1f}"
        except ValueError:
            pass
    return None, details or "未開盤"

def process_league(league, ratings_data):
    sport = "basketball/nba" if league == "NBA" else "football/nfl"
    url = f"https://site.api.espn.com/apis/site/v2/sports/{sport}/scoreboard"
    games_out = []
    try:
        sb = fetch_json(url)
    except Exception as e:
        print(f"[{league}] 賽程抓取失敗: {e}")
        return games_out

    league_ratings = ratings_data[league]
    star_vals = ratings_data["star_values"][league]
    team_inj, team_notes = get_injuries(league, star_vals)
    alpha = ratings_data["meta"]["nba_alpha"] if league == "NBA" else ratings_data["meta"]["nfl_alpha"]
    base_hfa = ratings_data["meta"]["nba_hfa"] if league == "NBA" else ratings_data["meta"]["nfl_hfa"]

    for ev in sb.get("events", []):
        gid = f"{league.lower()}-{ev.get('id')}"
        comp = (ev.get("competitions") or [{}])[0]
        competitors = comp.get("competitors", [])
        if len(competitors) < 2:
            continue
        home_c = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0])
        away_c = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1])

        h_abbr = norm_abbr(home_c.get("team", {}).get("abbreviation", ""), league)
        a_abbr = norm_abbr(away_c.get("team", {}).get("abbreviation", ""), league)
        h_name = TEAM_ZH.get(h_abbr, home_c.get("team", {}).get("shortDisplayName", h_abbr))
        a_name = TEAM_ZH.get(a_abbr, away_c.get("team", {}).get("shortDisplayName", a_abbr))
        h_score = int(home_c.get("score") or 0)
        a_score = int(away_c.get("score") or 0)

        st_obj = ev.get("status", {}).get("type", {})
        state = st_obj.get("state", "pre")  # pre / in / post
        status_text = st_obj.get("shortDetail", "未開賽")
        if state == "pre":
            status_text = "未開賽"
        elif state == "post":
            status_text = "終場"

        # 轉換開賽時間為 CST
        date_str = ev.get("date", "")
        time_cst = ""
        try:
            dt = datetime.fromisoformat(date_str.replace("Z", "+00:00")).astimezone(CST)
            time_cst = dt.strftime("%m/%d %H:%M")
        except Exception:
            time_cst = date_str[:16]

        h_rating = league_ratings.get(h_abbr, 0.0)
        a_rating = league_ratings.get(a_abbr, 0.0)
        hfa = 2.7 if (league == "NBA" and h_abbr in ("DEN", "UTA")) else base_hfa
        h_inj = team_inj.get(h_abbr, 0.0)
        a_inj = team_inj.get(a_abbr, 0.0)

        # 賽後自動滾動更新實力評分 (每場只更新一次)
        if state == "post" and gid not in ratings_data["processed_games"] and (h_score > 0 or a_score > 0):
            margin_h = h_score - a_score
            true_h = margin_h + a_rating + (h_inj - a_inj) - hfa
            true_a = (-margin_h) + h_rating + (a_inj - h_inj) + hfa
            league_ratings[h_abbr] = round(h_rating * (1 - alpha) + true_h * alpha, 2)
            league_ratings[a_abbr] = round(a_rating * (1 - alpha) + true_a * alpha, 2)
            ratings_data["processed_games"].append(gid)
            h_rating = league_ratings[h_abbr]
            a_rating = league_ratings[a_abbr]

        # 模型預測分差 (以主隊讓分視角：負數代表主隊贏、正數代表客隊贏)
        expected_home_margin = (h_rating - a_rating) + hfa - h_inj + a_inj
        model_home_spread = round(-expected_home_margin, 1)

        market_home_spread, market_text = parse_espn_spread(comp, h_abbr, a_abbr)
        if market_home_spread is None:
            market_home_spread = model_home_spread
            market_text = "尚無國際盤"

        edge = calc_nba_edge(model_home_spread, market_home_spread) if league == "NBA" else calc_nfl_edge(model_home_spread, market_home_spread)
        stars, stake = edge_to_stars_and_stake(edge)

        if stars > 0:
            if model_home_spread < market_home_spread:
                # 看好主隊過盤
                sign = "" if market_home_spread < 0 else "+"
                pick = f"{h_name} {sign}{market_home_spread:g}"
            else:
                # 看好客隊過盤
                away_sp = -market_home_spread
                sign = "" if away_sp < 0 else "+"
                pick = f"{a_name} {sign}{away_sp:g}"
        else:
            pick = "放棄"

        inj_parts = []
        if team_notes.get(a_abbr):
            inj_parts.append(f"{a_name}:{team_notes[a_abbr]}")
        if team_notes.get(h_abbr):
            inj_parts.append(f"{h_name}:{team_notes[h_abbr]}")
        inj_summary = " ｜ ".join(inj_parts) if inj_parts else "主力無重大傷停"

        games_out.append({
            "id": gid,
            "league": league,
            "time": time_cst,
            "status": status_text,
            "state": state,
            "away": a_abbr,
            "awayName": a_name,
            "awayScore": a_score,
            "home": h_abbr,
            "homeName": h_name,
            "homeScore": h_score,
            "marketText": market_text,
            "marketHomeSpread": market_home_spread,
            "water": 0.95,
            "homeInjAdj": -h_inj,
            "awayInjAdj": -a_inj,
            "injSummary": inj_summary,
            "modelHomeSpread": model_home_spread,
            "edge": edge,
            "stars": stars,
            "stake": stake,
            "pick": pick
        })
    return games_out

def main():
    with open("ratings.json", "r", encoding="utf-8") as f:
        ratings_data = json.load(f)

    all_games = []
    all_games.extend(process_league("NBA", ratings_data))
    all_games.extend(process_league("NFL", ratings_data))

    now_cst = datetime.now(CST).strftime("%Y-%m-%d %H:%M CST")
    ratings_data["meta"]["updated_at"] = now_cst

    # 依星級由高到低、開賽時間排序
    all_games.sort(key=lambda g: (-g["stars"], -g["edge"], g["time"]))

    latest_payload = {
        "updated_at": now_cst,
        "source": "ESPN 自動抓取（GitHub Actions）",
        "games": all_games
    }

    with open("ratings.json", "w", encoding="utf-8") as f:
        json.dump(ratings_data, f, ensure_ascii=False, indent=2)

    with open("latest.json", "w", encoding="utf-8") as f:
        json.dump(latest_payload, f, ensure_ascii=False, indent=2)

    print(f"更新完成：{now_cst}，共 {len(all_games)} 場賽事。")

if __name__ == "__main__":
    main()
