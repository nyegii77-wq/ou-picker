#!/usr/bin/env python3
"""
FootyStats 오버/언더 픽 자동 생성기

로직
  1) 오늘(한국시간) 경기 전체를 FootyStats API에서 가져온다.
  2) 경기마다 기준점 = 북메이커 메인 라인
     (0.5~4.5 중 오버/언더 배당이 가장 비슷한 라인, 예: 2.5 / 3.5)
  3) 각 팀의 (평균득점 + 평균실점) = 그 팀 경기의 평균 총골수
  4) 홈팀, 원정팀 각각 이 값과 그 경기 기준점의 차이를 구한다.
  5) 두 팀 모두 기준점보다 높으면 오버, 둘 다 낮으면 언더 (엇갈리면 제외)
  6) 오버/언더 구분 없이 두 팀 차이의 합이 가장 큰 경기 TOP 2를 뽑는다.
결과는 docs/picks.json 으로 저장되고 docs/index.html 이 읽어서 보여준다.

표준 라이브러리만 사용 (설치할 패키지 없음).
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

API = "https://api.football-data-api.com"
KEY = os.environ.get("FOOTYSTATS_KEY", "example")
FALLBACK_LINE = os.environ.get("OU_LINE", "")           # 배당 없을 때 쓸 기준점 (빈칸이면 그 경기 제외)
TOP_N = int(os.environ.get("TOP_N", "2"))
LINES = [("05", 0.5), ("15", 1.5), ("25", 2.5), ("35", 3.5), ("45", 4.5)]
MIN_PLAYED = int(os.environ.get("MIN_PLAYED", "4"))     # 시즌 경기수가 이보다 적으면 제외
# overall: 시즌 전체 평균 / venue: 홈팀은 홈경기 평균, 원정팀은 원정경기 평균
SPLIT = os.environ.get("SPLIT", "overall")
TZ_NAME = "Asia/Seoul"
KST = timezone(timedelta(hours=9))
MOCK_DIR = os.environ.get("FOOTY_MOCK_DIR")              # 테스트용

OUT = os.path.join(os.path.dirname(__file__), "..", "docs", "picks.json")


def get(endpoint, **params):
    if MOCK_DIR:
        name = endpoint + ("_" + str(params.get("season_id")) if "season_id" in params else "")
        with open(os.path.join(MOCK_DIR, name + ".json"), encoding="utf-8") as f:
            return json.load(f)
    params["key"] = KEY
    url = f"{API}/{endpoint}?{urllib.parse.urlencode(params)}"
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            print(f"[warn] {endpoint} 실패 ({e}), 재시도 {attempt + 1}/3", file=sys.stderr)
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"API 호출 실패: {endpoint}")


def todays_matches(date_str):
    matches, page = [], 1
    while True:
        res = get("todays-matches", date=date_str, timezone=TZ_NAME, page=page)
        matches += res.get("data") or []
        pager = res.get("pager") or {}
        if page >= int(pager.get("max_page", 1) or 1):
            break
        page += 1
    return matches


def league_names():
    """season_id -> '국가 리그명'"""
    names = {}
    try:
        res = get("league-list", chosen_leagues_only="true")
    except Exception:  # noqa: BLE001
        return names
    for lg in res.get("data") or []:
        label = lg.get("name") or lg.get("league_name") or ""
        for s in lg.get("season") or []:
            names[s.get("id")] = label
    return names


_team_cache = {}


def season_teams(season_id):
    """season_id -> {team_id: stats}"""
    if season_id in _team_cache:
        return _team_cache[season_id]
    res = get("league-teams", season_id=season_id, include="stats")
    teams = {}
    for t in res.get("data") or []:
        teams[t.get("id")] = t
    _team_cache[season_id] = teams
    return teams


def num(d, *keys):
    for k in keys:
        v = d.get(k)
        if v not in (None, "", -1):
            try:
                return float(v)
            except (TypeError, ValueError):
                pass
    return None


def team_avg(team, venue):
    """(평균득점, 평균실점, 경기수) 반환. venue: 'home' | 'away' | 'overall'"""
    s = team.get("stats") or {}
    sfx = venue if SPLIT == "venue" else "overall"
    scored = num(s, f"seasonScoredAVG_{sfx}", "seasonScoredAVG_overall")
    conceded = num(s, f"seasonConcededAVG_{sfx}", "seasonConcededAVG_overall")
    played = num(s, f"seasonMatchesPlayed_{sfx}", "seasonMatchesPlayed_overall") or 0
    return scored, conceded, int(played)


def main_line(m):
    """오버/언더 배당이 가장 비슷한 라인 = 메인 라인. (line, over배당, under배당)"""
    best = None
    for code, line in LINES:
        o, u = num(m, f"odds_ft_over{code}"), num(m, f"odds_ft_under{code}")
        if not o or not u or o <= 1.0 or u <= 1.0:
            continue
        gap = abs(o - u)
        if best is None or gap < best[0]:
            best = (gap, line, o, u)
    if best:
        return best[1], best[2], best[3]
    if FALLBACK_LINE:
        return float(FALLBACK_LINE), None, None
    return None, None, None


def analyse(matches, leagues):
    rows = []
    for m in matches:
        sid = m.get("competition_id")
        if sid is None:
            continue
        try:
            teams = season_teams(sid)
        except Exception as e:  # noqa: BLE001
            print(f"[warn] 시즌 {sid} 팀 데이터 없음: {e}", file=sys.stderr)
            continue
        home, away = teams.get(m.get("homeID")), teams.get(m.get("awayID"))
        if not home or not away:
            continue
        hs, hc, hp = team_avg(home, "home")
        as_, ac, ap = team_avg(away, "away")
        if None in (hs, hc, as_, ac) or min(hp, ap) < MIN_PLAYED:
            continue
        line, odds_o, odds_u = main_line(m)
        if line is None:
            continue
        h_total, a_total = hs + hc, as_ + ac
        h_diff, a_diff = h_total - line, a_total - line
        if h_diff > 0 and a_diff > 0:
            side = "OVER"
        elif h_diff < 0 and a_diff < 0:
            side = "UNDER"
        else:
            side = None
        rows.append({
            "id": m.get("id"),
            "league": leagues.get(sid, ""),
            "kickoff": datetime.fromtimestamp(int(m.get("date_unix", 0)), KST).strftime("%H:%M"),
            "kickoff_unix": int(m.get("date_unix", 0)),
            "home": m.get("home_name") or home.get("name") or home.get("cleanName"),
            "away": m.get("away_name") or away.get("name") or away.get("cleanName"),
            "home_scored": round(hs, 2), "home_conceded": round(hc, 2), "home_total": round(h_total, 2),
            "away_scored": round(as_, 2), "away_conceded": round(ac, 2), "away_total": round(a_total, 2),
            "home_diff": round(h_diff, 2), "away_diff": round(a_diff, 2),
            "line": line,
            "side": side,
            "score": round(abs(h_diff) + abs(a_diff), 2) if side else 0,
            "odds_over": odds_o, "odds_under": odds_u,
        })
    return rows


def main():
    date_str = os.environ.get("TARGET_DATE") or datetime.now(KST).strftime("%Y-%m-%d")
    leagues = league_names()
    matches = todays_matches(date_str)
    rows = analyse(matches, leagues)


    out = {
        "date": date_str,
        "generated_at": datetime.now(KST).strftime("%Y-%m-%d %H:%M KST"),
        "split": SPLIT,
        "total_matches": len(matches),
        "analysed": len(rows),
        "picks": sorted([r for r in rows if r["side"]], key=lambda r: -r["score"])[:TOP_N],
        "all": sorted(rows, key=lambda r: (-r["score"], r["kickoff_unix"])),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"{date_str}: 경기 {len(matches)}개 중 {len(rows)}개 분석, "
          f"픽 {len(out['picks'])}개")


if __name__ == "__main__":
    main()
