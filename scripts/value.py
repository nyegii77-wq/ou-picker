#!/usr/bin/env python3
"""
[실험] 가치 픽: 피나클 공정 확률 vs 업체 최고 배당

  - 피나클 배당(PinnWire)에서 마진을 빼 공정 확률 계산
  - football-data.co.uk fixtures.csv 의 업체 최고 배당(Max)과 비교
  - 기대값 = 공정확률 × 최고배당 − 1 ≥ 2%, 배당 ≤ 2.5
  - 마켓: 승무패 / 오버·언더 2.5 / 아시안 핸디캡(그 경기 기준 라인)
  - 한 경기에서는 기대값 최고 1개, 하루 기대값 상위 3경기 단폴 × 10만원 (모의 운용)
백테스트(2021-24 학습 +10.8%, 2024-25 검증 +15.7%, 피나클 기준)를 바탕으로 한 실험이며 수익을 보장하지 않음.
"""
import csv
import io
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(__file__))
from update import _sim  # noqa: E402  (팀 이름 유사도)

KST = timezone(timedelta(hours=9))
UK = ZoneInfo("Europe/London")
KEY = os.environ.get("PINNWIRE_KEY", "")
EDGE = float(os.environ.get("VALUE_EDGE", "0.02"))
CAP = float(os.environ.get("VALUE_CAP", "2.5"))
TOP_N = int(os.environ.get("VALUE_TOP_N", "3"))        # 베팅 조합 계산에 넣을 최대 경기 수 (실제로 쓸지는 계산이 정함)
PLAN_FOLD = int(os.environ.get("PLAN_FOLD", "3"))      # 최대 몇 폴더까지 후보로 볼지
STAKE = int(os.environ.get("VALUE_STAKE", "100000"))   # (예전 단폴 기록용)
BUDGET = int(os.environ.get("VALUE_BUDGET", "300000"))  # 하루 예산 30만원 (모의 운용)
# 백테스트 최적: 상위 3경기로 2폴더 3개(A+B, A+C, B+C) × 10만원. 2경기면 2폴더 1개, 1경기면 단폴더 1개


def make_bets(n):
    """픽 개수 → 베팅 구성 [(다리 인덱스들), ...]"""
    if n >= 3:
        return [(0, 1), (0, 2), (1, 2)]
    if n == 2:
        return [(0, 1)]
    if n == 1:
        return [(0,)]
    return []


def kelly_weights(p, o, base_ratio, iters=800, max_fold=3):
    """
    p: 경기별 적중 확률, o: 배당. 후보 = 단폴더·2폴더·3폴더 전부.
    하루 예산을 1로 보고, 잔고(= 예산 × base_ratio + 예산)의 기대 로그값을 최대로 하는 예산 비율.
    반환: [(다리 튜플, 비율), ...]
    """
    import itertools
    import math
    n = len(p)
    combos = [c for k in range(1, max_fold + 1) for c in itertools.combinations(range(n), k)]
    scen = list(itertools.product((1, 0), repeat=n))
    sp = [math.prod(p[i] if w else 1 - p[i] for i, w in enumerate(sc)) for sc in scen]
    R = [[math.prod(o[i] for i in c) if all(sc[i] for i in c) else 0.0 for c in combos] for sc in scen]
    m = len(combos)
    w = [1 / m] * m
    for _ in range(iters):            # 지수 경사법 (오목 함수 → 전역 최적)
        g = [0.0] * m
        for s_, r in zip(sp, R):
            inv = s_ / (base_ratio + sum(wi * ri for wi, ri in zip(w, r)))
            for j in range(m):
                g[j] += inv * r[j]
        mx = max(g)
        w = [wi * math.exp(2.0 * (gj - mx) / mx) for wi, gj in zip(w, g)]
        t = sum(w)
        w = [wi / t for wi in w]
    return list(zip(combos, w))


PLAN_BASE = float(os.environ.get("PLAN_BASE", "1000"))  # 잔고를 하루 예산의 몇 배로 볼지 (클수록 다폴더 쪽). research5 학습 구간 수익 1위
PLAN_SHRINK = float(os.environ.get("PLAN_SHRINK", "1.0"))  # 추정 기대값을 얼마나 믿을지


def plan_bets(picks, budget=BUDGET, unit=10000):
    """
    매일 그날 경기·확률을 보고 30만원을 어떻게 나눌지 정함 (고정 규칙 없음).
    후보: 단폴더 전부 + 2폴더 전부 + 3폴더 전부. 경기별 확률 = 피나클 공정 확률.
    모든 적중/미적중 경우의 수에서 잔고의 기대 로그값(켈리 기준)이 최대가 되게 배분.
    → 확률·기대값 높은 경기에 더, 묶는 게 이득이면 다폴더, 위험하면 단폴더로 감.
    설정값(PLAN_BASE, PLAN_SHRINK)은 과거 시즌 백테스트(research5)로 고름.
    """
    n = len(picks)
    if n == 0:
        return [], {}
    o = [q["best_odds"] for q in picks]
    p = [min(0.97, (1 + (q["best_odds"] / q["fair_odds"] - 1) * PLAN_SHRINK) / q["best_odds"]) for q in picks]
    ws = kelly_weights(p, o, PLAN_BASE, iters=400, max_fold=min(PLAN_FOLD, n))
    units = budget // unit
    raw = [wi * units for _, wi in ws]
    st = [int(x) for x in raw]
    for j in sorted(range(len(ws)), key=lambda j: -(raw[j] - st[j]))[: units - sum(st)]:
        st[j] += 1
    bets = [{"legs": list(c), "fold": fold_name(len(c)), "stake": st[j] * unit,
             "odds": round(prod_(o[i] for i in c), 2)} for j, (c, _) in enumerate(ws) if st[j] > 0]
    bets.sort(key=lambda b: (len(b["legs"]), b["legs"]))
    # 요약 (피나클 공정 확률 그대로 기준): 기대 손익, 수익 날 확률, 전액 잃을 확률
    import itertools
    import math
    pf = [1 / q["fair_odds"] for q in picks]
    ep = pp = pl = 0.0
    for sc in itertools.product((1, 0), repeat=n):
        pr = math.prod(pf[i] if w else 1 - pf[i] for i, w in enumerate(sc))
        x = sum(b["stake"] * b["odds"] for b in bets if all(sc[i] for i in b["legs"])) - budget
        ep += pr * x
        pp += pr * (x > 0)
        pl += pr * (x <= -budget + 1)
    plan = {"exp_profit": int(round(ep, -3)), "p_profit": round(pp * 100), "p_lose_all": round(pl * 100)}
    return bets, plan


def current_bank():
    """프로젝트 현재금액 = 30만 + 지금까지 확정 손익"""
    try:
        d = json.load(open(os.path.join(DOCS, "pnl.json"), encoding="utf-8"))
        return BUDGET + int(d["summary"].get("profit") or 0)
    except (OSError, ValueError, KeyError):
        return BUDGET


def fold_name(k):
    return "단폴더" if k == 1 else f"{k}폴더"


def settle_bets(rec):
    """다리 결과로 베팅(폴더) 정산. 다리가 다 끝나야 결과 확정"""
    picks = rec.get("picks", [])
    for b in rec.get("bets", []):
        legs = [picks[i] for i in b["legs"]]
        b["odds"] = round(prod_(lg["best_odds"] for lg in legs), 2)
        if b.get("result"):
            continue
        if any(lg.get("result") == "취소" for lg in legs):   # 취소된 다리는 배당 1로 처리
            legs = [lg for lg in legs if lg.get("result") != "취소"]
        if not all(lg.get("result") for lg in legs):
            continue
        ret = prod_(1 + lg.get("pnl", 0) for lg in legs)
        b["return"] = round(b["stake"] * ret)
        b["profit"] = b["return"] - b["stake"]
        b["result"] = "적중" if b["profit"] > 0 else "적특" if b["profit"] == 0 else "미적중"


def prod_(it):
    r = 1.0
    for x in it:
        r *= x
    return r
DOCS = os.path.join(os.path.dirname(__file__), "..", "docs")
HIST = os.path.join(DOCS, "history_value")
LEAGUE_KO = {"E0": "EPL", "E1": "잉글랜드 챔피언십", "E2": "잉글랜드 리그1", "E3": "잉글랜드 리그2", "EC": "잉글랜드 내셔널리그",
             "SC0": "스코틀랜드 1부", "SC1": "스코틀랜드 2부", "SC2": "스코틀랜드 3부", "SC3": "스코틀랜드 4부",
             "D1": "분데스리가", "D2": "독일 2부", "I1": "세리에A", "I2": "세리에B", "SP1": "라리가", "SP2": "스페인 2부",
             "F1": "리그1", "F2": "프랑스 2부", "N1": "에레디비시", "B1": "벨기에 1부", "P1": "포르투갈 1부",
             "T1": "튀르키예 1부", "G1": "그리스 1부"}


def http(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 ou-picker"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8-sig", errors="replace")


def fnum(row, k):
    try:
        v = float(row.get(k) or "")
        return v if v > 1.0 else None
    except ValueError:
        return None


def novig(*odds):
    inv = [1 / o for o in odds]
    s = sum(inv)
    return [x / s for x in inv]


def ah_pnl(margin, line, odds):
    parts = [line] if abs(line * 4) % 2 == 0 else [line - 0.25, line + 0.25]
    tot = 0
    for L in parts:
        m = margin + L
        tot += (odds - 1) if m > 0 else 0 if m == 0 else -1
    return tot / len(parts)


def season_code(d):
    y = d.year % 100
    return f"{y:02d}{y + 1:02d}" if d.month >= 7 else f"{y - 1:02d}{y:02d}"


def fmt_line(h):
    return ("+" if h > 0 else "") + (f"{h:g}" if h else "0")


def find_pin(events, ts, home, away):
    best, bs = None, 0
    for e in events:
        try:
            ets = datetime.fromisoformat(e["starts"].replace("Z", "+00:00")).timestamp()
        except (KeyError, ValueError):
            continue
        if abs(ets - ts) > 3 * 3600:
            continue
        s = min(_sim(home, e.get("home", "")), _sim(away, e.get("away", "")))
        if s > bs:
            best, bs = e, s
    return best if bs >= 0.6 else None


def build(now):
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if now.hour >= 18:
        start += timedelta(days=1)
    if os.environ.get("TARGET_DATE"):
        start = datetime.strptime(os.environ["TARGET_DATE"], "%Y-%m-%d").replace(tzinfo=KST)
    end = start + timedelta(days=1)
    events = json.loads(http(f"https://pinnwire.com/kit/v1/prematch/fixtures?sport_id=1&key={KEY}")).get("events") or []
    fx = list(csv.DictReader(io.StringIO(http("https://www.football-data.co.uk/fixtures.csv"))))
    cands, matched = [], 0
    for r in fx:
        try:
            k = datetime.strptime(f"{r['Date']} {r.get('Time') or '15:00'}", "%d/%m/%Y %H:%M").replace(tzinfo=UK)
        except (KeyError, ValueError):
            continue
        kk = k.astimezone(KST)
        if not (start <= kk < end):
            continue
        e = find_pin(events, k.timestamp(), r["HomeTeam"], r["AwayTeam"])
        if not e:
            continue
        matched += 1
        p0 = (e.get("periods") or {}).get("num_0") or {}
        opts = []
        ml = p0.get("money_line") or {}
        if all(ml.get(x) for x in ("home", "draw", "away")):
            fair = novig(ml["home"], ml["draw"], ml["away"])
            for lab, mk, pf, po in (("홈승", "1X2", fair[0], ml["home"]), ("무승부", "1X2", fair[1], ml["draw"]),
                                    ("원정승", "1X2", fair[2], ml["away"])):
                best = fnum(r, {"홈승": "MaxH", "무승부": "MaxD", "원정승": "MaxA"}[lab])
                avg = fnum(r, {"홈승": "AvgH", "무승부": "AvgD", "원정승": "AvgA"}[lab])
                opts.append({"mkt": mk, "pick": lab, "fair": pf, "pin": po, "best": best, "avg": avg,
                             "key": {"홈승": "H", "무승부": "D", "원정승": "A"}[lab]})
        t25 = (p0.get("totals") or {}).get("2.5") or {}
        if t25.get("over") and t25.get("under"):
            fair = novig(t25["over"], t25["under"])
            opts.append({"mkt": "OU", "pick": "오버 2.5", "fair": fair[0], "pin": t25["over"], "best": fnum(r, "Max>2.5"), "avg": fnum(r, "Avg>2.5"), "key": "O"})
            opts.append({"mkt": "OU", "pick": "언더 2.5", "fair": fair[1], "pin": t25["under"], "best": fnum(r, "Max<2.5"), "avg": fnum(r, "Avg<2.5"), "key": "U"})
        try:
            ahh = float(r.get("AHh") or "")
        except ValueError:
            ahh = None
        if ahh is not None:
            sp = (p0.get("spreads") or {})
            s = sp.get(f"{ahh:g}") or next((v for v in sp.values() if abs(float(v.get("hdp", 99)) - ahh) < 1e-6), None)
            if s and s.get("home") and s.get("away"):
                fair = novig(s["home"], s["away"])
                opts.append({"mkt": "AH", "pick": f"홈 {fmt_line(ahh)}", "fair": fair[0], "pin": s["home"],
                             "best": fnum(r, "MaxAHH"), "avg": fnum(r, "AvgAHH"), "key": "AHH", "line": ahh})
                opts.append({"mkt": "AH", "pick": f"원정 {fmt_line(-ahh)}", "fair": fair[1], "pin": s["away"],
                             "best": fnum(r, "MaxAHA"), "avg": fnum(r, "AvgAHA"), "key": "AHA", "line": -ahh})
        good = []
        for o in opts:
            if not o["best"] or o["best"] > CAP:
                continue
            o["ev"] = o["fair"] * o["best"] - 1
            if o["ev"] >= EDGE:
                good.append(o)
        if not good:
            continue
        o = max(good, key=lambda x: x["ev"])
        cands.append({
            "div": r["Div"], "league": LEAGUE_KO.get(r["Div"], r["Div"]), "kickoff": kk.strftime("%m/%d %H:%M"),
            "kickoff_unix": int(kk.timestamp()), "date_uk": r["Date"], "home": r["HomeTeam"], "away": r["AwayTeam"],
            "mkt": o["mkt"], "pick": o["pick"], "key": o["key"], "line": o.get("line"),
            "best_odds": round(o["best"], 2), "avg_odds": round(o["avg"], 2) if o.get("avg") else None, "pin_odds": round(o["pin"], 3), "fair_odds": round(1 / o["fair"], 2),
            "ev": round(o["ev"] * 100, 1),
        })
    cands.sort(key=lambda c: -c["ev"])
    return start, cands, len(events), matched


def settle(p, hg, ag):
    o, k = p["best_odds"], p["key"]
    if k in ("H", "D", "A"):
        win = (k == "H" and hg > ag) or (k == "D" and hg == ag) or (k == "A" and hg < ag)
        pnl = (o - 1) if win else -1
    elif k in ("O", "U"):
        win = (hg + ag > 2.5) if k == "O" else (hg + ag < 2.5)
        pnl = (o - 1) if win else -1
    else:
        pnl = ah_pnl((hg - ag) if k == "AHH" else (ag - hg), p["line"], o)
    p["score"] = f"{hg}-{ag}"
    p["pnl"] = round(pnl, 4)
    if p.get("stake"):
        p["profit"] = round(p["stake"] * pnl)
    # 반환금 > 베팅금 → 적중, 같으면 → 적특, 적으면 → 미적중 (쿼터 라인 절반 결과는 '(반)')
    full_win = (o - 1) * 0.999
    p["result"] = ("적중" if pnl >= full_win else "적중(반)") if pnl > 0 else "적특" if pnl == 0 else ("미적중" if pnl <= -0.999 else "미적중(반)")


def save_history(date_key, date_label, picks, bets=None, plan=None):
    os.makedirs(HIST, exist_ok=True)
    path = os.path.join(HIST, f"{date_key}.json")
    if os.path.exists(path):
        old = json.load(open(path, encoding="utf-8"))
        if any(p.get("result") for p in old.get("picks", [])) and os.environ.get("REWRITE_HISTORY") != "1":
            return
    rec = {"date_key": date_key, "date": date_label, "picks": picks}
    if bets is not None:
        rec["bets"] = bets
    if plan:
        rec["plan"] = plan
    json.dump(rec, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


from update import FD_DIV, SITE, get_json  # noqa: E402
ESPN_OF = {v: k for k, v in FD_DIV.items()}


def espn_event(p):
    """ESPN 경기 찾기 → (event, code) 또는 (None, code)"""
    code = ESPN_OF.get(p["div"])
    if not code:
        return None, None
    k = datetime.fromtimestamp(p["kickoff_unix"], timezone.utc)
    for day in sorted({(k + timedelta(hours=h)).strftime("%Y%m%d") for h in (-12, 0, 12)}):
        d = get_json(f"{SITE}/soccer/{code}/scoreboard?dates={day}", f"score_{code}_{day}")
        for ev in (d or {}).get("events") or []:
            comp = (ev.get("competitions") or [{}])[0] or {}
            cs = {c.get("homeAway"): c for c in comp.get("competitors") or [] if isinstance(c, dict)}
            if "home" not in cs or "away" not in cs:
                continue
            nm = lambda c: [c.get("team", {}).get(x) or "" for x in ("displayName", "shortDisplayName", "name")]  # noqa: E731
            if max(_sim(p["home"], n) for n in nm(cs["home"])) >= 0.7 and max(_sim(p["away"], n) for n in nm(cs["away"])) >= 0.7:
                return ev, code
    return None, code


def attach_espn(p):
    if p.get("event_id"):
        return
    ev, code = espn_event(p)
    if ev:
        p["event_id"], p["sport_code"], p["league_code"] = str(ev.get("id")), "soccer", code


def espn_score(p):
    """ESPN 경기 결과 (빠름). 없으면 None"""
    code = ESPN_OF.get(p["div"])
    if not code:
        return None
    k = datetime.fromtimestamp(p["kickoff_unix"], timezone.utc)
    for day in sorted({(k + timedelta(hours=h)).strftime("%Y%m%d") for h in (-12, 0, 12)}):
        d = get_json(f"{SITE}/soccer/{code}/scoreboard?dates={day}", f"score_{code}_{day}")
        for ev in (d or {}).get("events") or []:
            comp = (ev.get("competitions") or [{}])[0] or {}
            cs = {c.get("homeAway"): c for c in comp.get("competitors") or [] if isinstance(c, dict)}
            if "home" not in cs or "away" not in cs:
                continue
            nm = lambda c: [c.get("team", {}).get(x) or "" for x in ("displayName", "shortDisplayName", "name")]  # noqa: E731
            if max(_sim(p["home"], n) for n in nm(cs["home"])) < 0.7 or max(_sim(p["away"], n) for n in nm(cs["away"])) < 0.7:
                continue
            st = ((ev.get("status") or {}).get("type") or {})
            if "POSTPONED" in st.get("name", "") or "CANCEL" in st.get("name", ""):
                return "void"
            if not st.get("completed"):
                return None
            try:
                return int(float(cs["home"].get("score"))), int(float(cs["away"].get("score")))
            except (TypeError, ValueError):
                return None
    return None


def grade(now):
    if not os.path.isdir(HIST):
        return
    cache, index = {}, []
    for fn in sorted(os.listdir(HIST), reverse=True):
        if not fn.endswith(".json") or fn == "index.json":
            continue
        path = os.path.join(HIST, fn)
        rec = json.load(open(path, encoding="utf-8"))
        changed = False
        for p in rec["picks"]:
            if not p.get("event_id"):
                try:
                    attach_espn(p)
                    changed = changed or bool(p.get("event_id"))
                except Exception:  # noqa: BLE001
                    pass
            if p.get("result") or now.timestamp() < p["kickoff_unix"] + 100 * 60:
                continue
            es = espn_score(p)
            if es == "void":
                p["result"], p["pnl"], p["score"] = "취소", 0.0, "-"
                changed = True
                continue
            if es:
                hg, ag = es
                settle(p, hg, ag)
                changed = True
                continue
            d = datetime.strptime(p["date_uk"], "%d/%m/%Y")
            ck = (season_code(d), p["div"])
            if ck not in cache:
                try:
                    cache[ck] = list(csv.DictReader(io.StringIO(http(
                        f"https://www.football-data.co.uk/mmz4281/{ck[0]}/{ck[1]}.csv"))))
                except Exception:  # noqa: BLE001
                    cache[ck] = []
            row = next((x for x in cache[ck] if x.get("Date") == p["date_uk"]
                        and _sim(x.get("HomeTeam", ""), p["home"]) >= 0.9 and _sim(x.get("AwayTeam", ""), p["away"]) >= 0.9), None)
            if not row or not (row.get("FTHG") or "").strip():
                continue
            settle(p, int(float(row["FTHG"])), int(float(row["FTAG"])))
            changed = True
        if rec.get("bets"):
            before = json.dumps(rec["bets"], ensure_ascii=False)
            settle_bets(rec)
            changed = changed or json.dumps(rec["bets"], ensure_ascii=False) != before
        if changed:
            json.dump(rec, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        index.append(rec)
    json.dump(index, open(os.path.join(HIST, "index.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # 오늘 가치 픽(value.json)에도 ESPN 경기 ID 반영 (실시간 스코어용)
    vp = os.path.join(DOCS, "value.json")
    if os.path.exists(vp):
        v = json.load(open(vp, encoding="utf-8"))
        ids = {(p["home"], p["away"], p["kickoff_unix"]): p for rec in index for p in rec["picks"]}
        hit = False
        for p in v.get("picks", []):
            src = ids.get((p["home"], p["away"], p["kickoff_unix"]))
            if not src:
                continue
            for k in ("event_id", "sport_code", "league_code", "result", "score", "pnl", "profit"):
                if src.get(k) is not None and p.get(k) != src.get(k):
                    p[k] = src[k]
                    hit = True
        src_rec = next((r for r in index if r.get("date_key") == v.get("date_key")), None)
        if src_rec and src_rec.get("bets") and v.get("bets") != src_rec["bets"]:
            v["bets"] = src_rec["bets"]
            hit = True
        if src_rec and src_rec.get("plan") and v.get("plan") != src_rec["plan"]:
            v["plan"] = src_rec["plan"]
            hit = True
        if hit:
            json.dump(v, open(vp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # 수익 현황 (모의 운용)
    days, cum, rows = [], 0, {"staked": 0, "returned": 0, "hit": 0, "miss": 0, "push": 0, "wait": 0, "bets": 0}
    for rec in sorted(index, key=lambda r: r["date_key"]):
        day_profit, day_staked, done = 0, 0, False
        if rec.get("bets") is not None:
            units = [(b["stake"], b.get("result"), b.get("profit")) for b in rec["bets"]]
        else:
            units = [(p.get("stake", STAKE), p.get("result"), p.get("profit", round(p.get("stake", STAKE) * p.get("pnl", 0))))
                     for p in rec["picks"]]
        for st, r, pf in units:
            rows["bets"] += 1
            if not r:
                rows["wait"] += 1
                continue
            done = True
            rows["staked"] += st
            rows["returned"] += st + (pf or 0)
            day_staked += st
            day_profit += (pf or 0)
            rows["hit" if r.startswith("적중") else "push" if r in ("적특", "취소") else "miss"] += 1
        if done:
            cum += day_profit
            days.append({"date": rec["date_key"], "staked": day_staked, "profit": day_profit, "cum": cum})
    rows["profit"] = rows["returned"] - rows["staked"]
    rows["roi"] = round(rows["profit"] / rows["staked"] * 100, 1) if rows["staked"] else None
    json.dump({"updated_at": now.strftime("%Y-%m-%d %H:%M KST"), "summary": rows, "days": days},
              open(os.path.join(DOCS, "pnl.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def main():
    now = datetime.now(KST)
    if os.environ.get("GRADE_ONLY") == "1":
        grade(now)
        print("채점만 실행")
        return
    if not KEY:
        print("PINNWIRE_KEY 없음 — 가치 픽 건너뜀")
        return
    if os.environ.get("AS_OF") or (os.environ.get("TARGET_DATE") and os.environ["TARGET_DATE"] < now.strftime("%Y-%m-%d")):
        print("과거 날짜 — 가치 픽 건너뜀")
        grade(now)
        return
    start, cands, n_pin, matched = build(now)
    picks = cands[:TOP_N]
    bets, plan = plan_bets(picks)
    # 계산 결과 안 쓰인 경기는 빼고 번호 다시 매김
    used = sorted({i for b in bets for i in b["legs"]})
    picks = [picks[i] for i in used]
    for b in bets:
        b["legs"] = [used.index(i) for i in b["legs"]]
    for p in picks:
        try:
            attach_espn(p)
        except Exception:  # noqa: BLE001
            pass
    date_key = start.strftime("%Y-%m-%d")
    label = f"{start:%m월 %d일} ({'월화수목금토일'[start.weekday()]}) 경기"
    out = {"date": label, "date_key": date_key, "generated_at": now.strftime("%Y-%m-%d %H:%M KST"),
           "pinnacle_events": n_pin, "matched": matched, "edge": EDGE * 100, "cap": CAP,
           "picks": picks, "bets": bets, "plan": plan, "all": cands}
    json.dump(out, open(os.path.join(DOCS, "value.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    save_history(date_key, label, picks, bets, plan)
    grade(now)
    print(f"가치 픽 {label}: 피나클 {n_pin}경기, 매칭 {matched}, 후보 {len(cands)}, 픽 {len(picks)}")


if __name__ == "__main__":
    main()
