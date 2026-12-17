#!/usr/bin/env python3
"""
멀티 종목 오버/언더 픽 자동 생성기 (무료, 가입·키 불필요)

데이터: ESPN 공개 데이터
  - scoreboard : 경기 일정 + 북메이커(DraftKings 등) 언더오버 기준점
  - standings  : 팀별 시즌 득점/실점/경기수

로직
  1) 대상 날짜(한국시간 하루 00:00~23:59)의 모든 종목·리그 경기를 모은다.
     18시 이후 실행하면 다음 날, 그 전이면 오늘. (매일 23시쯤 실행 → 다음 날 픽)
  2) 경기마다 기준점 = 북메이커 언더오버 라인 (예: 축구 2.5/3.5, 농구 222.5)
  3) 이번 시즌 그 리그 경기만으로 홈팀은 홈경기, 원정팀은 원정경기 평균을 구해
     득점 합(홈 평균득점 + 원정 평균득점), 실점 합(홈 평균실점 + 원정 평균실점)을
     각각 기준점과 비교. 둘 다 위면 오버, 둘 다 아래면 언더.
  4) 두 팀 모두 위면 오버, 모두 아래면 언더 (엇갈리면 제외).
  5) 종목마다 점수 단위가 달라서(축구 1골 ≠ 농구 1점) 차이를
     그 종목 총점의 보통 흔들림 폭(표준편차)으로 나눠 '차이 강도'로 환산하고,
     (홈 + 원정) 강도가 가장 큰 경기 TOP N 을 고른다.
"""
import json
import math
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

TOP_N = int(os.environ.get("TOP_N", "2"))
MIN_PLAYED = int(os.environ.get("MIN_PLAYED", "3"))   # 홈팀 홈경기수 / 원정팀 원정경기수 최소
KST = timezone(timedelta(hours=9))
MOCK_DIR = os.environ.get("MOCK_DIR")
OUT = os.path.join(os.path.dirname(__file__), "..", "docs", "picks.json")
SITE = "https://site.api.espn.com/apis/site/v2/sports"
STAND = "https://site.api.espn.com/apis/v2/sports"

# (종목, 리그 코드, 표시 이름, 종목 한글)
# (종목, 리그 코드, 표시 이름, 종목 한글) — ESPN에 없는 코드는 자동으로 건너뜀
LEAGUES = [
    ("soccer", "eng.1", "EPL", "축구"),
    ("soccer", "eng.2", "잉글랜드 챔피언십", "축구"),
    ("soccer", "eng.3", "잉글랜드 리그1", "축구"),
    ("soccer", "eng.4", "잉글랜드 리그2", "축구"),
    ("soccer", "eng.5", "잉글랜드 내셔널리그", "축구"),
    ("soccer", "eng.fa", "FA컵", "축구"),
    ("soccer", "eng.league_cup", "EFL컵", "축구"),
    ("soccer", "sco.1", "스코틀랜드 1부", "축구"),
    ("soccer", "sco.2", "스코틀랜드 2부", "축구"),
    ("soccer", "sco.3", "스코틀랜드 3부", "축구"),
    ("soccer", "sco.4", "스코틀랜드 4부", "축구"),
    ("soccer", "esp.1", "라리가", "축구"),
    ("soccer", "esp.2", "스페인 2부", "축구"),
    ("soccer", "esp.copa_del_rey", "코파델레이", "축구"),
    ("soccer", "ger.1", "분데스리가", "축구"),
    ("soccer", "ger.2", "독일 2부", "축구"),
    ("soccer", "ger.3", "독일 3부", "축구"),
    ("soccer", "ger.dfb_pokal", "DFB포칼", "축구"),
    ("soccer", "ita.1", "세리에A", "축구"),
    ("soccer", "ita.2", "세리에B", "축구"),
    ("soccer", "ita.coppa_italia", "코파이탈리아", "축구"),
    ("soccer", "fra.1", "리그1", "축구"),
    ("soccer", "fra.2", "프랑스 2부", "축구"),
    ("soccer", "fra.coupe_de_france", "쿠프드프랑스", "축구"),
    ("soccer", "ned.1", "에레디비시", "축구"),
    ("soccer", "ned.2", "네덜란드 2부", "축구"),
    ("soccer", "por.1", "포르투갈 1부", "축구"),
    ("soccer", "por.2", "포르투갈 2부", "축구"),
    ("soccer", "bel.1", "벨기에 1부", "축구"),
    ("soccer", "tur.1", "튀르키예 1부", "축구"),
    ("soccer", "gre.1", "그리스 1부", "축구"),
    ("soccer", "aut.1", "오스트리아 1부", "축구"),
    ("soccer", "sui.1", "스위스 1부", "축구"),
    ("soccer", "den.1", "덴마크 1부", "축구"),
    ("soccer", "nor.1", "노르웨이 1부", "축구"),
    ("soccer", "swe.1", "스웨덴 1부", "축구"),
    ("soccer", "fin.1", "핀란드 1부", "축구"),
    ("soccer", "irl.1", "아일랜드 1부", "축구"),
    ("soccer", "pol.1", "폴란드 1부", "축구"),
    ("soccer", "cze.1", "체코 1부", "축구"),
    ("soccer", "cro.1", "크로아티아 1부", "축구"),
    ("soccer", "srb.1", "세르비아 1부", "축구"),
    ("soccer", "rou.1", "루마니아 1부", "축구"),
    ("soccer", "rus.1", "러시아 1부", "축구"),
    ("soccer", "ukr.1", "우크라이나 1부", "축구"),
    ("soccer", "isr.1", "이스라엘 1부", "축구"),
    ("soccer", "cyp.1", "키프로스 1부", "축구"),
    ("soccer", "usa.1", "MLS", "축구"),
    ("soccer", "usa.usl.1", "USL 챔피언십", "축구"),
    ("soccer", "mex.1", "멕시코 1부", "축구"),
    ("soccer", "mex.2", "멕시코 2부", "축구"),
    ("soccer", "crc.1", "코스타리카 1부", "축구"),
    ("soccer", "bra.1", "브라질 1부", "축구"),
    ("soccer", "bra.2", "브라질 2부", "축구"),
    ("soccer", "arg.1", "아르헨티나 1부", "축구"),
    ("soccer", "chi.1", "칠레 1부", "축구"),
    ("soccer", "col.1", "콜롬비아 1부", "축구"),
    ("soccer", "per.1", "페루 1부", "축구"),
    ("soccer", "ecu.1", "에콰도르 1부", "축구"),
    ("soccer", "uru.1", "우루과이 1부", "축구"),
    ("soccer", "par.1", "파라과이 1부", "축구"),
    ("soccer", "jpn.1", "J리그", "축구"),
    ("soccer", "jpn.2", "J2리그", "축구"),
    ("soccer", "kor.1", "K리그1", "축구"),
    ("soccer", "kor.2", "K리그2", "축구"),
    ("soccer", "chn.1", "중국 슈퍼리그", "축구"),
    ("soccer", "aus.1", "A리그", "축구"),
    ("soccer", "ksa.1", "사우디 1부", "축구"),
    ("soccer", "uae.1", "UAE 1부", "축구"),
    ("soccer", "qat.1", "카타르 1부", "축구"),
    ("soccer", "tha.1", "태국 1부", "축구"),
    ("soccer", "ind.1", "인도 1부", "축구"),
    ("soccer", "rsa.1", "남아공 1부", "축구"),
    ("soccer", "egy.1", "이집트 1부", "축구"),
    ("soccer", "uefa.champions", "챔피언스리그", "축구"),
    ("soccer", "uefa.europa", "유로파리그", "축구"),
    ("soccer", "uefa.europa.conf", "컨퍼런스리그", "축구"),
    ("soccer", "conmebol.libertadores", "코파 리베르타도레스", "축구"),
    ("soccer", "conmebol.sudamericana", "코파 수다메리카나", "축구"),
    ("soccer", "concacaf.champions", "CONCACAF 챔피언스컵", "축구"),
    ("soccer", "afc.champions", "AFC 챔피언스리그", "축구"),
    ("soccer", "fifa.worldq.uefa", "월드컵 예선(유럽)", "축구"),
    ("soccer", "uefa.nations", "UEFA 네이션스리그", "축구"),
    ("soccer", "fifa.friendly", "A매치 친선", "축구"),
    ("soccer", "eng.w.1", "잉글랜드 여자 WSL", "축구"),
    ("soccer", "usa.nwsl", "미국 여자 NWSL", "축구"),
    ("basketball", "nba", "NBA", "농구"), ("basketball", "wnba", "WNBA", "농구"),
    ("basketball", "mens-college-basketball", "NCAA 남자농구", "농구"),
    ("basketball", "womens-college-basketball", "NCAA 여자농구", "농구"),
    ("baseball", "mlb", "MLB", "야구"), ("baseball", "college-baseball", "NCAA 야구", "야구"),
    ("hockey", "nhl", "NHL", "하키"), ("hockey", "mens-college-hockey", "NCAA 하키", "하키"),
    ("football", "nfl", "NFL", "미식축구"), ("football", "college-football", "NCAA 풋볼", "미식축구"),
    ("football", "cfl", "CFL", "미식축구"), ("football", "ufl", "UFL", "미식축구"),
]


# 경기 총점의 대략적인 표준편차 (종목 간 비교용)
SPREAD = {"soccer": 1.6, "basketball": 18.0, "mens-college-basketball": 19.0, "wnba": 15.0,
          "womens-college-basketball": 17.0, "college-baseball": 5.5, "cfl": 15.0, "ufl": 13.5,
          "baseball": 4.4, "hockey": 2.3, "nfl": 13.5, "college-football": 17.0}


def get_json(url, mock_name):
    if MOCK_DIR:
        p = os.path.join(MOCK_DIR, mock_name + ".json")
        if not os.path.exists(p):
            return None
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):
                return None
            print(f"[warn] {url}: {e}", file=sys.stderr)
        except Exception as e:  # noqa: BLE001
            print(f"[warn] {url}: {e}", file=sys.stderr)
        time.sleep(2)
    return None


def walk_entries(node, out):
    """standings JSON 어디에 있든 entries 를 모은다 (컨퍼런스/디비전 중첩 대응)"""
    if isinstance(node, dict):
        st = node.get("standings")
        if isinstance(st, dict):
            out.extend(st.get("entries") or [])
        for v in node.values():
            if isinstance(v, (dict, list)):
                walk_entries(v, out)
    elif isinstance(node, list):
        for v in node:
            walk_entries(v, out)


def venue_table(sport, league, season, today):
    """이번 시즌 이 리그 경기 결과로 팀별 홈/원정 평균 득·실점 계산.
    반환: {team_id: {"home": (득점평균, 실점평균, 경기수), "away": (...)}}"""
    start = (season or {}).get("startDate", "")[:10].replace("-", "")
    stype = ((season or {}).get("type") or {}).get("type")
    if not start:
        return {}
    end = (today - timedelta(days=1)).strftime("%Y%m%d")
    if end < start:
        return {}
    url = f"{SITE}/{sport}/{league}/scoreboard?dates={start}-{end}&limit=1000"
    if league == "mens-college-basketball":
        url += "&groups=50"
    if league == "college-football":
        url += "&groups=80"
    d = get_json(url, f"range_{league}")
    acc = {}
    for ev in (d or {}).get("events") or []:
        st = ((ev.get("status") or {}).get("type") or {})
        if not st.get("completed"):
            continue
        if stype is not None and ((ev.get("season") or {}).get("type")) not in (None, stype):
            continue                      # 프리시즌/플레이오프 등 다른 시즌 구간 제외
        comp = (ev.get("competitions") or [{}])[0] or {}
        cs = {c.get("homeAway"): c for c in comp.get("competitors") or [] if isinstance(c, dict)}
        if "home" not in cs or "away" not in cs:
            continue
        try:
            hs, as_ = float(cs["home"].get("score")), float(cs["away"].get("score"))
        except (TypeError, ValueError):
            continue
        for side, me, opp in (("home", hs, as_), ("away", as_, hs)):
            tid = str((cs[side].get("team") or {}).get("id"))
            a = acc.setdefault(tid, {"home": [0, 0, 0], "away": [0, 0, 0]})
            a[side][0] += me
            a[side][1] += opp
            a[side][2] += 1
    out = {}
    for tid, a in acc.items():
        out[tid] = {k: ((v[0] / v[2], v[1] / v[2], v[2]) if v[2] else None) for k, v in a.items()}
    return out


def _score(c):
    v = c.get("score")
    if isinstance(v, dict):
        v = v.get("value", v.get("displayValue"))
    return float(v)


_sched = {}
# 기준 시각: 이 시각 이전에 시작한 경기만 팀 기록에 반영 (과거 시점 재계산용)
AS_OF = os.environ.get("AS_OF", "")
AS_OF_TS = datetime.fromisoformat(AS_OF).timestamp() if AS_OF else None


def ev_ts(ev):
    try:
        return datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).timestamp()
    except (KeyError, ValueError, TypeError):
        return None


def team_venue(sport, league, tid, stype):
    """예비 방법: 팀 시즌 일정에서 홈/원정 평균 득·실점"""
    key = (league, tid)
    if key in _sched:
        return _sched[key]
    d = get_json(f"{SITE}/{sport}/{league}/teams/{tid}/schedule", f"sched_{league}_{tid}")
    acc = {"home": [0, 0, 0], "away": [0, 0, 0]}
    for ev in (d or {}).get("events") or []:
        if AS_OF_TS and (ev_ts(ev) or 0) >= AS_OF_TS:
            continue
        comp = (ev.get("competitions") or [{}])[0] or {}
        st = (((comp.get("status") or ev.get("status") or {}).get("type")) or {})
        if not st.get("completed"):
            continue
        et = (ev.get("seasonType") or ev.get("season") or {}).get("type")
        if stype is not None and et not in (None, stype):
            continue
        cs = {c.get("homeAway"): c for c in comp.get("competitors") or [] if isinstance(c, dict)}
        if "home" not in cs or "away" not in cs:
            continue
        try:
            hs, as_ = _score(cs["home"]), _score(cs["away"])
        except (TypeError, ValueError):
            continue
        side = "home" if str((cs["home"].get("team") or {}).get("id")) == str(tid) else "away"
        me, opp = (hs, as_) if side == "home" else (as_, hs)
        acc[side][0] += me
        acc[side][1] += opp
        acc[side][2] += 1
    res = {k: ((v[0] / v[2], v[1] / v[2], v[2]) if v[2] else None) for k, v in acc.items()}
    _sched[key] = res
    return res


# 시즌 진행률: 이 비율 이상 진행된 리그만 다룸
MIN_PROGRESS = float(os.environ.get("MIN_PROGRESS", "0.5"))
# 팀당 정규시즌 경기 수 (없으면 축구는 팀 수로 2라운드로빈 계산)
SEASON_GAMES = {
    "nba": 82, "wnba": 44, "nhl": 82, "nfl": 17, "mlb": 162, "cfl": 18, "ufl": 10,
    "mens-college-basketball": 31, "womens-college-basketball": 30, "college-football": 12,
    "college-baseball": 56, "mens-college-hockey": 34,
    "usa.1": 34, "usa.usl.1": 34, "usa.nwsl": 26, "sco.1": 38, "sco.2": 36, "sco.3": 36, "sco.4": 36,
    "bel.1": 30, "aut.1": 22, "sui.1": 38, "den.1": 22, "eng.5": 46,
    "uefa.champions": 8, "uefa.europa": 8, "uefa.europa.conf": 6,
    "mex.1": 17, "mex.2": 15, "arg.1": 16, "col.1": 19, "per.1": 18, "uru.1": 15, "par.1": 22,
    "crc.1": 22, "ecu.1": 30, "chi.1": 30,
}


def season_progress(sport, league, as_of=None):
    """(진행률, 팀당 치른 경기 중앙값, 시즌 경기수) — 순위표 없으면 None"""
    data = get_json(f"{STAND}/{sport}/{league}/standings", f"stand_{league}")
    entries = []
    walk_entries(data or {}, entries)
    gps = []
    for e in entries:
        st = {x.get("name"): x.get("value") for x in e.get("stats") or [] if x.get("value") is not None}
        gp = st.get("gamesPlayed") or sum(st.get(k, 0) or 0 for k in ("wins", "losses", "ties", "otLosses"))
        if gp:
            gps.append(gp)
    if not gps:
        return None
    gps.sort()
    med = gps[len(gps) // 2]
    total = SEASON_GAMES.get(league) or (2 * (len(gps) - 1) if sport == "soccer" else None)
    if not total:
        return None
    return min(med / total, 1.0), int(med), total


def team_table(sport, league):
    data = get_json(f"{STAND}/{sport}/{league}/standings", f"stand_{league}")
    entries = []
    walk_entries(data or {}, entries)
    table = {}
    for e in entries:
        tid = str((e.get("team") or {}).get("id"))
        s = {x.get("name"): x.get("value") for x in e.get("stats") or [] if x.get("value") is not None}
        gp = s.get("gamesPlayed") or sum(s.get(k, 0) or 0 for k in ("wins", "losses", "ties", "otLosses"))
        if s.get("avgPointsFor") is not None and s.get("avgPointsAgainst") is not None:
            pf, pa = s["avgPointsFor"], s["avgPointsAgainst"]
        elif gp and s.get("pointsFor") is not None and s.get("pointsAgainst") is not None:
            pf, pa = s["pointsFor"] / gp, s["pointsAgainst"] / gp
        else:
            continue
        table[tid] = (float(pf), float(pa), int(gp or 0))
    return table


# ---------- ESPN에 배당이 없을 때: football-data.co.uk 2.5 배당으로 메인 라인 추정 ----------
FD_DIV = {"eng.1": "E0", "eng.2": "E1", "eng.3": "E2", "eng.4": "E3", "eng.5": "EC",
          "sco.1": "SC0", "sco.2": "SC1", "sco.3": "SC2", "sco.4": "SC3", "ger.1": "D1", "ger.2": "D2",
          "ita.1": "I1", "ita.2": "I2", "esp.1": "SP1", "esp.2": "SP2", "fra.1": "F1", "fra.2": "F2",
          "ned.1": "N1", "bel.1": "B1", "por.1": "P1", "tur.1": "T1", "gre.1": "G1"}
_fd = None


def fd_fixtures():
    global _fd
    if _fd is not None:
        return _fd
    _fd = []
    import csv
    import io
    from zoneinfo import ZoneInfo
    try:
        if MOCK_DIR:
            text = open(os.path.join(MOCK_DIR, "fixtures.csv"), encoding="utf-8").read()
        else:
            req = urllib.request.Request("https://www.football-data.co.uk/fixtures.csv",
                                         headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                text = r.read().decode("utf-8-sig", errors="replace")
    except Exception as e:  # noqa: BLE001
        print(f"[warn] football-data fixtures: {e}", file=sys.stderr)
        return _fd
    uk = ZoneInfo("Europe/London")
    for row in csv.DictReader(io.StringIO(text)):
        try:
            k = datetime.strptime(f"{row['Date']} {row.get('Time') or '15:00'}", "%d/%m/%Y %H:%M").replace(tzinfo=uk)
        except (KeyError, ValueError):
            continue
        row["_ts"] = k.timestamp()
        _fd.append(row)
    return _fd


def _norm(n):
    import re
    import unicodedata
    n = unicodedata.normalize("NFKD", n or "").encode("ascii", "ignore").decode().lower()
    n = re.sub(r"\b(fc|afc|cf|sc|ac|as|sv|vfb|vfl|fk|kv|kvc|krc|rsc|royal|club|de|the|cd|ud|sd|rc|ss|us|calcio|1\.)\b", " ", n)
    return re.sub(r"[^a-z0-9]", "", n)


def _sim(a, b):
    import difflib
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return 0
    if a in b or b in a:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def fd_lookup(league, ts, home_names, away_names):
    div = FD_DIV.get(league)
    if not div:
        return None
    best, best_s = None, 0
    for row in fd_fixtures():
        if row.get("Div") != div or abs(row["_ts"] - ts) > 4 * 3600:
            continue
        sh = max(_sim(n, row.get("HomeTeam", "")) for n in home_names)
        sa = max(_sim(n, row.get("AwayTeam", "")) for n in away_names)
        sc = min(sh, sa)
        if sc > best_s:
            best, best_s = row, sc
    if not best or best_s < 0.6:
        return None
    o = next((float(best[k]) for k in ("BFE>2.5", "P>2.5", "Avg>2.5", "B365>2.5", "Max>2.5")
              if (best.get(k) or "").replace(".", "", 1).isdigit()), None)
    u = next((float(best[k]) for k in ("BFE<2.5", "P<2.5", "Avg<2.5", "B365<2.5", "Max<2.5")
              if (best.get(k) or "").replace(".", "", 1).isdigit()), None)
    if not o or not u or o <= 1 or u <= 1:
        return None
    import math

    def p_over(lam, line):
        return 1 - sum(math.exp(-lam) * lam ** k / math.factorial(k) for k in range(int(line) + 1))
    target = (1 / o) / (1 / o + 1 / u)
    lo, hi = 0.05, 8.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if p_over(mid, 2.5) < target else (lo, mid)
    lam = (lo + hi) / 2
    line = min((0.5, 1.5, 2.5, 3.5, 4.5), key=lambda L: abs(p_over(lam, L) - 0.5))
    return line, (o, u) if line == 2.5 else (None, None)


def to_decimal(v):
    """미국식 배당(-113, +120) → 소수 배당(1.88, 2.20)"""
    try:
        v = str(v).strip().upper()
        if v in ("EVEN", "EV"):
            return 2.0
        a = float(v.replace("+", ""))
    except (TypeError, ValueError):
        return None
    if a == 0:
        return None
    if abs(a) < 30:            # 이미 소수 배당
        return round(a, 2)
    return round(1 + a / 100, 2) if a > 0 else round(1 + 100 / abs(a), 2)


def ou_odds(o):
    tot = o.get("total") or {}
    res = []
    for side, legacy in (("over", "overOdds"), ("under", "underOdds")):
        node = tot.get(side) or {}
        val = ((node.get("close") or {}).get("odds") or (node.get("current") or {}).get("odds")
               or (node.get("open") or {}).get("odds") or o.get(legacy))
        res.append(to_decimal(val))
    return res


# ---------- 한 단계 유리한 라인 ----------
ALT_STEP = {"soccer": 1.0, "hockey": 1.0, "baseball": 1.0, "basketball": 5.0, "football": 3.0}


def _pois_over(lam, line):
    k = int(math.floor(line))
    term, cdf = math.exp(-lam), 0.0
    for i in range(k + 1):
        if i:
            term *= lam / i
        cdf += term
    return 1 - cdf


def _ncdf(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def _nppf(p):
    lo, hi = -8.0, 8.0
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if _ncdf(mid) < p else (lo, mid)
    return (lo + hi) / 2


def _pmf(lam, k):
    return math.exp(-lam) * lam ** k / math.factorial(k) if k >= 0 else 0.0


def _ou_eff(lam, line, side):
    """포아송 총점에서 라인별 '환불 제외' 적중 확률 (쿼터 라인은 반반 평균)"""
    parts = [line] if abs(line * 4) % 2 == 0 else [line - 0.25, line + 0.25]
    res = []
    for L in parts:
        over = _pois_over(lam, L)                       # P(X > L)
        push = _pmf(lam, int(L)) if L == int(L) else 0.0
        under = 1 - over - push
        win, lose = (over, under) if side == "OVER" else (under, over)
        res.append(win / (win + lose) if win + lose > 0 else 0.5)
    return sum(res) / len(res)


def est_hit(r):
    """예상 적중 확률 (대략): 팀 기록 모델 50% + 시장(배당, 마진 제거) 50%"""
    if not r.get("side"):
        return None
    try:
        g, c = float(r["goal_sum"]), float(r["concede_sum"])
    except (KeyError, TypeError, ValueError):
        return None
    sp, line = r.get("sport_code", "soccer"), float(r["line"])
    mean = (g + c) / 2                      # 예상 총점
    if sp in ("soccer", "hockey", "baseball"):
        p_model = _ou_eff(max(mean, 0.05), line, r["side"])
    else:
        sd = SPREAD.get(r.get("league_code")) or SPREAD.get(sp) or 13.5
        po = 1 - _ncdf((line - mean) / sd)
        p_model = po if r["side"] == "OVER" else 1 - po
    o, u = r.get("odds_over"), r.get("odds_under")
    if o and u:
        pm = (1 / o) / (1 / o + 1 / u)
        p_mkt = pm if r["side"] == "OVER" else 1 - pm
        p = 0.5 * p_model + 0.5 * p_mkt
    else:
        p = p_model
    return round(min(max(p, 0.01), 0.99), 3)


def apply_alt(r):
    """분석 결과 라인을 한 단계 유리하게 바꾸고, 바뀐 라인의 배당·예상 적중 확률을 추정"""
    if r.get("alt") or not r.get("side"):
        return r
    sp = r.get("sport_code", "soccer")
    step = ALT_STEP.get(sp, 1.0)
    line, o, u = float(r["line"]), r.get("odds_over"), r.get("odds_under")
    if o and u:
        po = (1 / o) / (1 / o + 1 / u)
        margin = 1 / o + 1 / u - 1
    else:
        po, margin = 0.5, 0.05
    new = line - step if r["side"] == "OVER" else line + step
    if sp in ("soccer", "hockey", "baseball"):
        lo, hi = 0.01, 30.0
        for _ in range(80):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if _ou_eff(mid, line, "OVER") < po else (lo, mid)
        lam = (lo + hi) / 2
        p_hit = 1.0 if (r["side"] == "OVER" and new < 0) else _ou_eff(lam, new, r["side"])
    else:
        sd = SPREAD.get(r.get("league_code")) or SPREAD.get(sp) or 13.5
        mean = line + sd * _nppf(min(max(po, 1e-4), 1 - 1e-4))
        p_over_new = 1 - _ncdf((new - mean) / sd)
        p_hit = p_over_new if r["side"] == "OVER" else 1 - p_over_new
    p_hit = min(max(p_hit, 0.01), 0.995)
    odds_new = max(1.01, round(1 / (p_hit * (1 + margin / 2)), 2))
    r.update({"orig_line": line, "orig_odds": (o if r["side"] == "OVER" else u),
              "line": new, "p_hit": round(p_hit, 3), "alt": True, "pick_odds": odds_new})
    if r["side"] == "OVER":
        r["odds_over"], r["odds_under"] = odds_new, None
    else:
        r["odds_under"], r["odds_over"] = odds_new, None
    return r


def fmt(x):
    return f"{x:.2f}" if abs(x) < 20 else f"{x:.1f}"


HIST = os.path.join(os.path.dirname(__file__), "..", "docs", "history")


def save_history(date_key, out):
    """그날 TOP 픽을 기록. 이미 결과가 나온 날은 덮어쓰지 않는다."""
    os.makedirs(HIST, exist_ok=True)
    path = os.path.join(HIST, f"{date_key}.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            old = json.load(f)
        if os.environ.get("REWRITE_HISTORY") != "1" and \
                any(p.get("result") for p in old.get("picks", [])):
            return
    rec = {"date_key": date_key, "date": out["date"], "picks": out["picks"]}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)


FINAL_SCORE = {}


def final_total(p):
    """ESPN 경기 결과 → (상태, 총점). 상태: done / void / wait"""
    k = datetime.fromtimestamp(p["kickoff_unix"], timezone.utc)
    for day in sorted({(k + timedelta(hours=h)).strftime("%Y%m%d") for h in (-12, 0, 12)}):
        url = f"{SITE}/{p['sport_code']}/{p['league_code']}/scoreboard?dates={day}&limit=400"
        if p["league_code"] == "mens-college-basketball":
            url += "&groups=50"
        if p["league_code"] == "college-football":
            url += "&groups=80"
        d = get_json(url, f"score_{p['league_code']}_{day}")
        for ev in (d or {}).get("events") or []:
            if str(ev.get("id")) != str(p.get("event_id")):
                continue
            st = ((ev.get("status") or {}).get("type") or {})
            name = st.get("name", "")
            if "POSTPONED" in name or "CANCEL" in name or "ABANDON" in name:
                return "void", None
            if not st.get("completed"):
                return "wait", None
            comp = (ev.get("competitions") or [{}])[0]
            try:
                total = sum(float(c.get("score") or 0) for c in comp.get("competitors") or [])
                cs = {c.get("homeAway"): c for c in comp.get("competitors") or []}
                if "home" in cs and "away" in cs:
                    FINAL_SCORE[str(p.get("event_id"))] = f"{int(float(cs['home'].get('score') or 0))}-{int(float(cs['away'].get('score') or 0))}"
            except (TypeError, ValueError):
                return "wait", None
            return "done", total
    return "wait", None


def settle_ou(side, line, total):
    """오버/언더 정산 (정수 라인 적특, 쿼터 라인 반적중/반미적중)"""
    parts = [line] if abs(line * 4) % 2 == 0 else [line - 0.25, line + 0.25]
    sc = []
    for L in parts:
        sc.append(0 if total == L else 1 if (side == "OVER") == (total > L) else -1)
    v = sum(sc) / len(sc)
    # 반환금 > 베팅금 → 적중, 같으면 → 적특, 적으면 → 미적중 (쿼터 라인 절반 결과는 '(반)')
    return "적중" if v == 1 else "적중(반)" if v > 0 else "적특" if v == 0 else "미적중" if v == -1 else "미적중(반)"


def grade_pick(p, now):
    """오버/언더 픽 하나 채점. 바뀌었으면 True"""
    if not p.get("event_id"):
        return False
    if p.get("result"):
        if p.get("final_score") or p["result"] == "취소":
            return False
        state, _ = final_total(p)          # 예전에 채점된 경기: 최종 스코어만 채움
        if state == "done" and FINAL_SCORE.get(str(p["event_id"])):
            p["final_score"] = FINAL_SCORE[str(p["event_id"])]
            return True
        return False
    if now.timestamp() < p["kickoff_unix"] + 100 * 60:   # 시작 100분 후부터 확인 (끝났는지는 ESPN 상태로 판단)
        return False
    state, total = final_total(p)
    if state == "void":
        p["result"] = "취소"
        return True
    if state == "done":
        p["final_total"] = int(total) if total == int(total) else total
        if FINAL_SCORE.get(str(p["event_id"])):
            p["final_score"] = FINAL_SCORE[str(p["event_id"])]
        p["result"] = settle_ou(p["side"], p["line"], total)
        return True
    return False


DAILY = os.path.join(os.path.dirname(__file__), "..", "docs", "daily")
KEEP_DAYS = 3650   # 달력으로 지난 날짜를 다 볼 수 있게 계속 보관


def save_daily(date_key, out):
    """그날 전체픽 저장 (이미 채점된 경기는 결과 유지). 최근 5일만 보관"""
    os.makedirs(DAILY, exist_ok=True)
    path = os.path.join(DAILY, f"{date_key}.json")
    old = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for p in json.load(f).get("picks", []):
                if p.get("result"):
                    old[p.get("event_id")] = p
    picks = []
    for i, p in enumerate(out["all"], 1):
        q = dict(p)
        q["rank"] = i
        q["top"] = i <= TOP_N
        if q.get("event_id") in old:
            for k in ("result", "final_total"):
                q[k] = old[q["event_id"]].get(k)
        picks.append(q)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"date_key": date_key, "date": out["date"], "picks": picks}, f, ensure_ascii=False, indent=1)
    prune_daily()


def prune_daily():
    files = sorted(fn for fn in os.listdir(DAILY) if fn.endswith(".json") and fn != "index.json")
    for fn in files[:-KEEP_DAYS]:
        os.remove(os.path.join(DAILY, fn))
    days = []
    for fn in sorted(fn for fn in os.listdir(DAILY) if fn.endswith(".json") and fn != "index.json"):
        with open(os.path.join(DAILY, fn), encoding="utf-8") as f:
            d = json.load(f)
        res = [p.get("result") for p in d["picks"]]
        days.append({"date_key": d["date_key"], "date": d["date"], "n": len(res),
                     "hit": sum(1 for x in res if x and x.startswith("적중")), "miss": sum(1 for x in res if x and x.startswith("미적중")),
                     "push": res.count("적특") + res.count("취소"), "wait": sum(1 for r in res if not r)})
    with open(os.path.join(DAILY, "index.json"), "w", encoding="utf-8") as f:
        json.dump(days, f, ensure_ascii=False, indent=1)


def grade_daily(now):
    if not os.path.isdir(DAILY):
        return
    for fn in os.listdir(DAILY):
        if not fn.endswith(".json") or fn == "index.json":
            continue
        path = os.path.join(DAILY, fn)
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        changed = False
        for p in d["picks"]:
            changed = grade_pick(p, now) or changed
        if changed:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
    prune_daily()


def grade_history(now):
    """지난 픽 채점 + 전체 기록 목록(index.json) 갱신"""
    if not os.path.isdir(HIST):
        return
    index = []
    for fn in sorted(os.listdir(HIST), reverse=True):
        if not fn.endswith(".json") or fn == "index.json":
            continue
        path = os.path.join(HIST, fn)
        with open(path, encoding="utf-8") as f:
            rec = json.load(f)
        changed = False
        for p in rec.get("picks", []):
            changed = grade_pick(p, now) or changed
        if changed:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(rec, f, ensure_ascii=False, indent=1)
        entry = {"date_key": rec["date_key"], "date": rec["date"]}
        for key in ("picks",):
            lst = rec.get(key, [])
            res = [p.get("result") for p in lst]
            entry[key] = {"hit": sum(1 for x in res if x and x.startswith("적중")), "miss": sum(1 for x in res if x and x.startswith("미적중")),
                          "push": res.count("적특") + res.count("취소"),
                          "wait": sum(1 for r in res if not r), "list": lst}
        index.append(entry)
    with open(os.path.join(HIST, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)


def main():
    now = datetime.now(KST)
    if os.environ.get("TARGET_DATE"):
        start = datetime.strptime(os.environ["TARGET_DATE"], "%Y-%m-%d").replace(tzinfo=KST)
    else:
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        nxt = start + timedelta(days=1)
        # value.py와 동일: '내일'은 23:30 KST 이후에만. 단 이미 생성된 날이면 유지
        ha = os.path.join(os.path.dirname(__file__), "..", "docs", "history_all", nxt.strftime("%Y-%m-%d") + ".json")
        if (now.hour, now.minute) >= (23, 30) or os.path.exists(ha):
            start = nxt
    end = start + timedelta(days=1)
    utc_days = sorted({(start + timedelta(hours=h)).astimezone(timezone.utc).strftime("%Y%m%d")
                       for h in range(-12, 37, 6)})
    rows, total = [], 0
    for sport, league, lname, kind in LEAGUES:
        events, season = {}, None
        for day in utc_days:
            url = f"{SITE}/{sport}/{league}/scoreboard?dates={day}&limit=400"
            if league == "mens-college-basketball" or league == "college-football":
                url += "&groups=50" if sport == "basketball" else "&groups=80"
            d = get_json(url, f"score_{league}_{day}")
            for ev in (d or {}).get("events") or []:
                events[ev.get("id")] = ev
            if season is None and (d or {}).get("leagues"):
                season = (d["leagues"][0] or {}).get("season")
        todays = []
        for ev in events.values():
            try:
                k = datetime.strptime(ev["date"].replace("Z", ""), "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)
            except (KeyError, ValueError):
                try:
                    k = datetime.strptime(ev["date"].replace("Z", ""), "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
                except (KeyError, ValueError):
                    continue
            if start <= k.astimezone(KST) < end:
                todays.append((k.astimezone(KST), ev))
        if not todays:
            continue
        total += len(todays)
        prog = season_progress(sport, league) or (0.0, 0, 0)   # 진행률 모르면 0% 취급 (맨 뒤 보충용)
        table = {} if AS_OF_TS else venue_table(sport, league, season, now)
        stype = ((season or {}).get("type") or {}).get("type")
        src = "range" if table else "schedule"
        n_before = len(rows)
        for k, ev in todays:
            comp = (ev.get("competitions") or [{}])[0] or {}
            odds = [o for o in (comp.get("odds") or []) if isinstance(o, dict)]
            line = next((o.get("overUnder") for o in odds if o.get("overUnder")), None)
            teams = {c.get("homeAway"): c for c in comp.get("competitors") or []
                     if isinstance(c, dict) and isinstance(c.get("team"), dict)}
            if "home" not in teams or "away" not in teams:
                continue
            line_src, fd_odds = "book", None
            if not line and sport == "soccer":
                names = lambda t: [t.get(x) for x in ("displayName", "shortDisplayName", "name", "location") if t.get(x)]  # noqa: E731
                got = fd_lookup(league, k.timestamp(), names(teams["home"]["team"]), names(teams["away"]["team"]))
                if got:
                    line, fd_odds = got
                    line_src = "est"
            if not line:
                continue
            try:
                line = float(line)
            except (TypeError, ValueError):
                continue
            if line <= 0:
                continue
            h_id, a_id = str(teams["home"]["team"].get("id")), str(teams["away"]["team"].get("id"))
            if h_id not in table:
                table[h_id] = team_venue(sport, league, h_id, stype)
            if a_id not in table:
                table[a_id] = team_venue(sport, league, a_id, stype)
            h = (table.get(h_id) or {}).get("home")   # 홈팀은 홈경기 기록
            a = (table.get(a_id) or {}).get("away")   # 원정팀은 원정경기 기록
            if not h or not a or min(h[2], a[2]) < MIN_PLAYED:
                continue
            # 득점 합 = 홈팀 평균득점 + 원정팀 평균득점 / 실점 합 = 홈팀 평균실점 + 원정팀 평균실점
            h_total, a_total = h[0] + a[0], h[1] + a[1]
            h_diff, a_diff = h_total - line, a_total - line
            side = "OVER" if h_diff > 0 and a_diff > 0 else "UNDER" if h_diff < 0 and a_diff < 0 else None
            o_src = next((o for o in odds if o.get("overUnder")), {})
            odds_over, odds_under = ou_odds(o_src) if line_src == "book" else fd_odds
            sd = SPREAD.get(league) or SPREAD.get(sport) or SPREAD.get("nfl")
            score = (abs(h_diff) + abs(a_diff)) / sd if side else 0
            name = lambda c: c["team"].get("shortDisplayName") or c["team"].get("displayName")  # noqa: E731
            rows.append({
                "sport": kind, "league": lname, "progress": round(prog[0] * 100),
                "kickoff": k.strftime("%m/%d %H:%M"), "kickoff_unix": int(k.timestamp()),
                "home": name(teams["home"]), "away": name(teams["away"]),
                "home_n": h[2], "away_n": a[2],
                "home_scored": fmt(h[0]), "home_conceded": fmt(h[1]), "home_total": fmt(h_total),
                "away_scored": fmt(a[0]), "away_conceded": fmt(a[1]), "away_total": fmt(a_total),
                "home_diff": round(h_diff, 2), "away_diff": round(a_diff, 2),
                "goal_sum": fmt(h_total), "concede_sum": fmt(a_total),
                "goal_diff": round(h_diff, 2), "concede_diff": round(a_diff, 2),
                "line": line, "line_src": line_src, "side": side, "score": round(score, 2),
                "odds_over": odds_over, "odds_under": odds_under,
                "pick_odds": (odds_over if side == "OVER" else odds_under) if side else None,
                "provider": (((odds[0].get("provider") or {}).get("name", "")) if odds else "") if line_src == "book" else "football-data 2.5배당 추정",
                "event_id": str(ev.get("id")), "sport_code": sport, "league_code": league,
            })
        print(f"  {lname} ({round(prog[0] * 100)}%): 경기 {len(todays)} / 분석 {len(rows) - n_before} / 팀기록 {len(table)} ({src})")

    thr = MIN_PROGRESS * 100
    # 시즌 진행률 기준 미만 리그는 제외 (보충 없음 — 부족하면 픽이 2개 미만)
    def is_fav(r):
        """뽑힌 쪽이 정배(배당이 더 낮은 쪽)인지. 배당 없거나 같으면 False"""
        o, u = r.get("odds_over"), r.get("odds_under")
        if not o or not u:
            return False
        return o < u if r["side"] == "OVER" else u < o
    for r in rows:
        r["favorite"] = bool(r["side"]) and is_fav(r)
    ranked = sorted([r for r in rows if r["side"] and r["progress"] >= thr and r["favorite"]
                     and not (r.get("pick_odds") and not 1.70 <= r["pick_odds"] < 2.0)],     # 배당 1.70 미만·2.0 이상 제외
                    key=lambda r: -r["score"])
    for i, r in enumerate(ranked, 1):
        r["rank"] = i
    mixed = sorted([r for r in rows if not r["side"]], key=lambda r: r["kickoff_unix"])
    for r in ranked:
        r["p_hit"] = est_hit(r)
    picks = ranked[:TOP_N]
    date_key = start.strftime("%Y-%m-%d")
    out = {
        "date": f"{start:%m월 %d일} ({'월화수목금토일'[start.weekday()]}) 경기",
        "generated_at": (datetime.fromtimestamp(AS_OF_TS, KST) if AS_OF_TS else now).strftime("%Y-%m-%d %H:%M KST"),
        "total_matches": total, "analysed": len(rows),
        "sports": sorted({r["sport"] for r in rows}),
        "date_key": date_key,
        "min_progress": round(MIN_PROGRESS * 100),
        "picks": picks,
        "all": ranked,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    save_history(date_key, out)
    save_daily(date_key, out)
    grade_history(now)
    grade_daily(now)
    print(f"{out['date']}: 경기 {total}개 중 기준점 있는 {len(rows)}개 분석, 픽 {len(picks)}개")


if __name__ == "__main__":
    main()
