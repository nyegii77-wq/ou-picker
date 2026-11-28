#!/usr/bin/env python3
"""
무료 오버/언더 픽 자동 생성기 (가입·API 키 불필요)

데이터: football-data.co.uk (무료 CSV)
  - fixtures.csv          : 이번 주 유럽 주요 리그 경기 + 배당
  - mmz4281/<시즌>/<리그>.csv : 이번 시즌 경기 결과 (팀 평균 득·실점 계산용)

로직
  1) 오늘 밤 경기(한국시간 오늘 12:00 ~ 내일 11:59 킥오프)를 고른다.
  2) 경기마다 기준점 = 메인 라인
     오버/언더 2.5 배당에서 마진을 뺀 확률로 경기 기대골을 역산(포아송)하고,
     0.5~4.5 중 오버 확률이 50%에 가장 가까운 라인을 메인 라인으로 쓴다.
  3) 팀별 (평균득점 + 평균실점) 을 이번 시즌 결과로 계산한다.
  4) 홈·원정 팀 각각 이 값과 기준점의 차이를 구해
     둘 다 위면 오버, 둘 다 아래면 언더 (엇갈리면 제외).
  5) 오버/언더 구분 없이 두 팀 차이 합이 가장 큰 경기 TOP N.

표준 라이브러리만 사용.
"""
import csv
import io
import json
import math
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

BASE = "https://www.football-data.co.uk"
TOP_N = int(os.environ.get("TOP_N", "2"))
MIN_PLAYED = int(os.environ.get("MIN_PLAYED", "4"))
SPLIT = os.environ.get("SPLIT", "overall")   # overall | venue
KST = timezone(timedelta(hours=9))
UK = ZoneInfo("Europe/London")
MOCK_DIR = os.environ.get("MOCK_DIR")        # 테스트용
OUT = os.path.join(os.path.dirname(__file__), "..", "docs", "picks.json")

LEAGUES = {
    "E0": "잉글랜드 프리미어리그", "E1": "잉글랜드 챔피언십", "E2": "잉글랜드 리그1",
    "E3": "잉글랜드 리그2", "EC": "잉글랜드 내셔널리그", "SC0": "스코틀랜드 프리미어십",
    "SC1": "스코틀랜드 챔피언십", "D1": "독일 분데스리가", "D2": "독일 2.분데스리가",
    "I1": "이탈리아 세리에A", "I2": "이탈리아 세리에B", "SP1": "스페인 라리가",
    "SP2": "스페인 세군다", "F1": "프랑스 리그1", "F2": "프랑스 리그2",
    "N1": "네덜란드 에레디비시", "B1": "벨기에 프로리그", "P1": "포르투갈 프리메이라리가",
    "T1": "튀르키예 쉬페르리그", "G1": "그리스 슈퍼리그",
}


def fetch_csv(path):
    if MOCK_DIR:
        with open(os.path.join(MOCK_DIR, path.replace("/", "_")), encoding="utf-8") as f:
            text = f.read()
    else:
        text = None
        for attempt in range(3):
            try:
                req = urllib.request.Request(f"{BASE}/{path}", headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    text = r.read().decode("utf-8-sig", errors="replace")
                break
            except Exception as e:  # noqa: BLE001
                print(f"[warn] {path}: {e} ({attempt + 1}/3)", file=sys.stderr)
                time.sleep(3 * (attempt + 1))
        if text is None:
            raise RuntimeError(path)
    return [r for r in csv.DictReader(io.StringIO(text)) if r.get("HomeTeam")]


def fnum(row, *keys):
    for k in keys:
        try:
            v = float(row.get(k) or "")
            if v > 1.0:
                return v
        except ValueError:
            pass
    return None


def kickoff_kst(row):
    d = row.get("Date", "")
    t = row.get("Time") or "15:00"
    for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%y %H:%M"):
        try:
            return datetime.strptime(f"{d} {t}", fmt).replace(tzinfo=UK).astimezone(KST)
        except ValueError:
            continue
    return None


# ---------- 메인 라인 추정 ----------
def p_over(lam, line):
    """포아송(lam)에서 총골 > line 확률"""
    k_max = int(line)  # line=2.5 -> 0,1,2 골이면 언더
    under = sum(math.exp(-lam) * lam ** k / math.factorial(k) for k in range(k_max + 1))
    return 1 - under


def main_line(row):
    o = fnum(row, "BFE>2.5", "P>2.5", "Avg>2.5", "B365>2.5", "Max>2.5")
    u = fnum(row, "BFE<2.5", "P<2.5", "Avg<2.5", "B365<2.5", "Max<2.5")
    if not o or not u:
        return None, None, None
    target = (1 / o) / (1 / o + 1 / u)          # 마진 제거한 오버2.5 확률
    lo, hi = 0.05, 8.0
    for _ in range(60):                          # 기대골 역산 (이분법)
        mid = (lo + hi) / 2
        if p_over(mid, 2.5) < target:
            lo = mid
        else:
            hi = mid
    lam = (lo + hi) / 2
    line = min((0.5, 1.5, 2.5, 3.5, 4.5), key=lambda L: abs(p_over(lam, L) - 0.5))
    return line, round(lam, 2), (o, u)


# ---------- 팀 평균 ----------
def season_code(now):
    y = now.year % 100
    return f"{y:02d}{y + 1:02d}" if now.month >= 7 else f"{y - 1:02d}{y:02d}"


def team_table(results):
    t = {}
    for r in results:
        try:
            hg, ag = int(r["FTHG"]), int(r["FTAG"])
        except (KeyError, ValueError):
            continue
        for team, gf, ga, venue in ((r["HomeTeam"], hg, ag, "home"), (r["AwayTeam"], ag, hg, "away")):
            s = t.setdefault(team, {"overall": [0, 0, 0], "home": [0, 0, 0], "away": [0, 0, 0]})
            for key in ("overall", venue):
                s[key][0] += 1
                s[key][1] += gf
                s[key][2] += ga
    return t


def team_avg(table, team, venue):
    s = table.get(team)
    if not s:
        return None
    n, gf, ga = s[venue if SPLIT == "venue" else "overall"]
    if n == 0:
        return None
    return gf / n, ga / n, n


def main():
    now = datetime.now(KST)
    start = now.replace(hour=12, minute=0, second=0, microsecond=0)
    if now.hour < 6:                     # 새벽 실행이면 전날 밤 경기
        start -= timedelta(days=1)
    end = start + timedelta(days=1)

    fixtures = fetch_csv("fixtures.csv")
    todays = []
    for r in fixtures:
        k = kickoff_kst(r)
        if k and start <= k < end:
            todays.append((k, r))

    tables, rows = {}, []
    season = season_code(now)
    for k, r in todays:
        div = r.get("Div")
        if div not in tables:
            try:
                tables[div] = team_table(fetch_csv(f"mmz4281/{season}/{div}.csv"))
            except Exception:  # noqa: BLE001
                tables[div] = {}
        h = team_avg(tables[div], r["HomeTeam"], "home")
        a = team_avg(tables[div], r["AwayTeam"], "away")
        line, xg, odds = main_line(r)
        if not h or not a or line is None or min(h[2], a[2]) < MIN_PLAYED:
            continue
        h_total, a_total = h[0] + h[1], a[0] + a[1]
        h_diff, a_diff = h_total - line, a_total - line
        side = "OVER" if h_diff > 0 and a_diff > 0 else "UNDER" if h_diff < 0 and a_diff < 0 else None
        rows.append({
            "league": LEAGUES.get(div, div),
            "kickoff": k.strftime("%m/%d %H:%M"), "kickoff_unix": int(k.timestamp()),
            "home": r["HomeTeam"], "away": r["AwayTeam"],
            "home_scored": round(h[0], 2), "home_conceded": round(h[1], 2), "home_total": round(h_total, 2),
            "away_scored": round(a[0], 2), "away_conceded": round(a[1], 2), "away_total": round(a_total, 2),
            "home_diff": round(h_diff, 2), "away_diff": round(a_diff, 2),
            "line": line, "market_xg": xg, "side": side,
            "score": round(abs(h_diff) + abs(a_diff), 2) if side else 0,
            "odds_over25": odds[0], "odds_under25": odds[1],
        })

    out = {
        "date": f"{start:%m/%d} 12:00 ~ {end:%m/%d} 11:59 KST",
        "generated_at": now.strftime("%Y-%m-%d %H:%M KST"),
        "split": SPLIT,
        "total_matches": len(todays),
        "analysed": len(rows),
        "picks": sorted([x for x in rows if x["side"]], key=lambda x: -x["score"])[:TOP_N],
        "all": sorted(rows, key=lambda x: (-x["score"], x["kickoff_unix"])),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"{out['date']}: 경기 {len(todays)}개 중 {len(rows)}개 분석, 픽 {len(out['picks'])}개")


if __name__ == "__main__":
    main()
