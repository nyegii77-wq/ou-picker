#!/usr/bin/env python3
"""
라이브스코어(livescore.co.kr) 전 종목·전 경기 수집 → 피나클과 매칭 → 기대값 분석
(운영사 허가: 사이트 내부 스크립트/소켓 경로를 통한 경기 일정·해외 배당 자동 수집·가공·공개)

- 경기 목록: /developer/?process=score_board&sports={종목}&date=YYYY-MM-DD
- 경기별 배당: /developer/?new&&process=odds&seq={seq}&kind=(빈값=승패/승무패, 3=핸디캡, 4=언더오버) → 가장 최근 값 사용
- 피나클: PinnWire sport_id=all 1회
- 매칭: 같은 종목, 시작 ±20분, 팀명 유사도 또는 (한글 팀명이면) 승패 배당 모양
- 조건: 피나클 마진 제거 확률 기준 기대값 +2%~15%, 배당 1.70~2.00, 쿼터 핸디 제외, 경기당 1개
- 커버리지 집계: docs/ls_coverage.json
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))
from value import KST, CAP, MIN_ODDS, EDGE, novig, quarter, pin_events, fmt_line, DOCS  # noqa: E402
from update import _sim  # noqa: E402

UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36"
SPORTS = {"soccer": (1, "축구"), "basket": (3, "농구"), "hockey": (4, "하키"), "volley": (10, "배구"),
          "tennis": (2, "테니스"), "base": (6, "야구"), "baseball": (6, "야구"), "football": (5, "미식축구")}
EV_MAX = 0.15


def post(url, tries=3):
    for i in range(tries):
        try:
            r = urllib.request.Request(url, data=b"", method="POST", headers={
                "User-Agent": UA, "Referer": "https://livescore.co.kr/mobile/", "X-Requested-With": "XMLHttpRequest"})
            with urllib.request.urlopen(r, timeout=25) as f:
                return f.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            time.sleep(1 + i)
    return ""


def board(sp, date):
    q = urllib.parse.urlencode({"process": "score_board", "what_phone": "android", "sports": sp, "date": date, "reg_id": "", "data": ""})
    try:
        d = json.loads(post(f"https://livescore.co.kr/developer/?{q}") or "null")
    except ValueError:
        return []
    return d if isinstance(d, list) else []


def odds(seq):
    res = {}
    for kind in ("", "3", "4"):
        t = post(f"https://livescore.co.kr/developer/?new&&process=odds&seq={seq}&kind={kind}")
        try:
            d = json.loads(t or "null")
        except ValueError:
            d = None
        rows = ((d or {}).get("data") or {}).get("1") or [] if isinstance(d, dict) else []
        if rows:
            res[kind or "ml"] = rows[0].get("v") or {}       # 맨 앞 = 가장 최근
        time.sleep(0.05)
    return res


def fnum(x):
    try:
        v = float(x)
        return v if v > 1 else None
    except (TypeError, ValueError):
        return None


def name(x):
    if isinstance(x, list):
        x = x[0] if x else ""
    return str(x or "")


def lk(d, x):
    for k in (f"{x:g}", str(x), f"{x:.1f}"):
        if k in (d or {}):
            return d[k]
    for v in (d or {}).values():
        h = v.get("hdp", v.get("points"))
        if h is not None and abs(float(h) - x) < 1e-6:
            return v
    return None


def options(o, p0):
    """라이브스코어 배당 o, 피나클 p0 → [(ev, mkt, key, line, 배당, 공정확률, 피나클배당)]"""
    out = []
    ml, sp, tt = p0.get("money_line") or {}, p0.get("spreads") or {}, p0.get("totals") or {}
    m = o.get("ml") or {}
    w, d, l = fnum(m.get("w")), fnum(m.get("d")), fnum(m.get("l"))
    if w and l:
        if d and all(ml.get(k) for k in ("home", "draw", "away")):
            f = novig(ml["home"], ml["draw"], ml["away"])
            out += [("1X2", "H", None, w, f[0], ml["home"]), ("1X2", "D", None, d, f[1], ml["draw"]), ("1X2", "A", None, l, f[2], ml["away"])]
        elif not d and ml.get("home") and ml.get("away") and not ml.get("draw"):
            f = novig(ml["home"], ml["away"])
            out += [("ML", "H", None, w, f[0], ml["home"]), ("ML", "A", None, l, f[1], ml["away"])]
    h = o.get("3") or {}
    try:
        hl = float(str(h.get("p")).replace("+", ""))
    except (TypeError, ValueError):
        hl = None
    ho, ao = fnum(h.get("h")), fnum(h.get("a"))
    if hl is not None and ho and ao and not quarter("AHH", hl):
        s = lk(sp, hl)
        if s and s.get("home") and s.get("away"):
            f = novig(s["home"], s["away"])
            out += [("AH", "AHH", hl, ho, f[0], s["home"]), ("AH", "AHA", -hl, ao, f[1], s["away"])]
    u = o.get("4") or {}
    try:
        tl = float(u.get("p"))
    except (TypeError, ValueError):
        tl = None
    oo, uo = fnum(u.get("o")), fnum(u.get("u"))
    if tl and oo and uo:
        t = lk(tt, tl)
        if t and t.get("over") and t.get("under"):
            f = novig(t["over"], t["under"])
            out += [("OU", "O", tl, oo, f[0], t["over"]), ("OU", "U", tl, uo, f[1], t["under"])]
    return [(pf * bo - 1, mk, key, line, bo, pf, po) for mk, key, line, bo, pf, po in out]


def match(g, ts, evs, o):
    """같은 종목 피나클 경기 중 시작 ±20분, 팀명 유사도 → 안 되면 승패 배당 모양으로"""
    cand = []
    for e in evs:
        st = e.get("_ts")
        if st is None:
            for v in (e.get("start_ts"), e.get("starts")):
                try:
                    st = float(v)
                    break
                except (TypeError, ValueError):
                    try:
                        st = datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
                        break
                    except ValueError:
                        st = None
            if st is None:
                continue
            e["_ts"] = st
        if abs(st - ts) <= 20 * 60:
            cand.append(e)
    if not cand:
        return None, "피나클에 같은 시간 경기 없음"
    hn, an = name(g.get("home_name")), name(g.get("away_name"))
    best, bs = None, 0
    for e in cand:
        sc = min(_sim(hn, e.get("home", "")), _sim(an, e.get("away", "")))
        if sc > bs:
            best, bs = e, sc
    if bs >= 0.72:
        return best, None
    # 한글 이름 등: 승패 배당 모양 비교
    m = o.get("ml") or {}
    w, d, l = fnum(m.get("w")), fnum(m.get("d")), fnum(m.get("l"))
    if not (w and l):
        return None, "팀명 불일치 + 승패 배당 없음"
    mine = novig(*[x for x in (w, d, l) if x])
    scored = []
    for e in cand:
        ml = ((e.get("periods") or {}).get("num_0") or {}).get("money_line") or {}
        ps = [ml.get(k) for k in (("home", "draw", "away") if d else ("home", "away"))]
        if not all(ps):
            continue
        pin = novig(*ps)
        scored.append((max(abs(a - b) for a, b in zip(mine, pin)), e))
    scored.sort(key=lambda x: x[0])
    if scored and scored[0][0] <= 0.05 and (len(scored) == 1 or scored[1][0] - scored[0][0] >= 0.04):
        return scored[0][1], None
    return None, "팀명 불일치(배당 모양으로도 확정 못함)"


def collect(start):
    date = start.strftime("%Y-%m-%d")
    games = []
    for sp in SPORTS:
        for g in board(sp, date):
            g["_sp"] = sp
            games.append(g)
    seen, uniq = set(), []
    for g in games:
        if g.get("seq") in seen:
            continue
        seen.add(g.get("seq"))
        uniq.append(g)
    games = uniq
    with ThreadPoolExecutor(max_workers=6) as ex:
        allodds = list(ex.map(lambda g: odds(g["seq"]), games))
    cov = {"date": date, "total": len(games), "by_sport": {}, "missing": {}}
    cands = []
    for g, o in zip(games, allodds):
        sid, sko = SPORTS[g["_sp"]]
        bs = cov["by_sport"].setdefault(sko, {"total": 0, "odds": 0, "pin_matched": 0, "compared": 0, "picks": 0})
        bs["total"] += 1
        reason = None
        if not o:
            reason = "라이브스코어 배당 없음"
        try:
            k = datetime.strptime(f"{g.get('date')} {g.get('time')}", "%Y-%m-%d %H:%M").replace(tzinfo=KST)
        except (TypeError, ValueError):
            k = None
            reason = reason or "시작 시간 형식 오류"
        if not reason:
            bs["odds"] += 1
            e, reason = match(g, k.timestamp(), pin_events(sid), o)
        if not reason:
            bs["pin_matched"] += 1
            p0 = (e.get("periods") or {}).get("num_0") or {}
            ops = options(o, p0)
            if not ops:
                reason = "같은 마켓·기준점 피나클 배당 없음"
        if reason:
            cov["missing"][reason] = cov["missing"].get(reason, 0) + 1
            continue
        bs["compared"] += 1
        good = [x for x in ops if MIN_ODDS <= x[4] < CAP and EDGE <= x[0] <= EV_MAX]
        if not good:
            continue
        ev, mk, key, line, bo, pf, po = max(good, key=lambda x: x[0])
        lab = {"H": "홈승", "D": "무승부", "A": "원정승"}.get(key) or (
            f"홈 {fmt_line(line)}" if key == "AHH" else f"원정 {fmt_line(line)}" if key == "AHA" else f"오버 {line:g}" if key == "O" else f"언더 {line:g}")
        bs["picks"] += 1
        cands.append({"sport": sko, "league": g.get("leagueName") or "", "kickoff": k.strftime("%m/%d %H:%M"), "kickoff_unix": int(k.timestamp()),
                      "home": name(g.get("home_name")), "away": name(g.get("away_name")), "mkt": mk, "pick": lab, "key": key, "line": line,
                      "best_odds": round(bo, 2), "pin_odds": round(po, 3), "fair_odds": round(1 / pf, 2), "ev": round(ev * 100, 1),
                      "book": "livescore", "ls_seq": str(g.get("seq")), "ls_sport": g["_sp"], "pin_id": e.get("event_id"),
                      "pin_home": e.get("home"), "pin_away": e.get("away")})
    tot = cov["total"]
    s = lambda k: sum(v[k] for v in cov["by_sport"].values())  # noqa: E731
    cov.update({"odds": s("odds"), "pin_matched": s("pin_matched"), "compared": s("compared"), "picks": s("picks"),
                "coverage_pct": round(s("compared") / tot * 100, 1) if tot else 0,
                "generated_at": datetime.now(KST).strftime("%Y-%m-%d %H:%M KST")})
    json.dump(cov, open(os.path.join(DOCS, "ls_coverage.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("라이브스코어", json.dumps({k: cov[k] for k in ("total", "odds", "pin_matched", "compared", "picks", "coverage_pct")}, ensure_ascii=False))
    return cands


def ls_result(p):
    """라이브스코어 경기 결과 (종료면 (홈, 원정) 점수)"""
    d = datetime.fromtimestamp(p["kickoff_unix"], KST).strftime("%Y-%m-%d")
    for g in board(p.get("ls_sport", "soccer"), d):
        if str(g.get("seq")) == p.get("ls_seq"):
            if g.get("states") in ("END", "FIN", "FT", "AET", "PEN"):
                try:
                    return int(g.get("h_s_t") or 0), int(g.get("a_s_t") or 0), g.get("states")
                except ValueError:
                    return None
            return None
    return None


if __name__ == "__main__":
    now = datetime.now(KST)
    st = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1 if now.hour >= 18 else 0)
    c = collect(st)
    print(len(c))
    for x in sorted(c, key=lambda x: -x["ev"])[:20]:
        print(x["sport"], x["league"], x["kickoff"], x["home"], x["away"], x["pick"], x["best_odds"], x["fair_odds"], x["ev"])
    import collections
    b = board("soccer", now.strftime("%Y-%m-%d"))
    print("states", collections.Counter(g.get("states") for g in b).most_common())
    fin = [g for g in b if g.get("states") not in ("PREP",)][:5]
    for g in fin:
        print({k: g.get(k) for k in ("states", "stateCode", "h_s_t", "a_s_t", "home_name", "away_name", "time", "date", "Qtime")})
