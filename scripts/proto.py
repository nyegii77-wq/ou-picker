#!/usr/bin/env python3
"""
[실험] 프로토 가치 픽: 베트맨 프로토 승부식 배당 vs 피나클 공정 확률

  - 베트맨 프로토 승부식(G101) 발매 중인 회차의 경기·배당을 가져옴
  - 같은 종목·같은 시작 시간의 피나클 경기와 짝지음 (팀명이 한글이라 시간 + 배당 모양으로 매칭)
  - 피나클에서 같은 마켓·같은 기준점의 배당으로 마진을 뺀 공정 확률 계산
  - 기대값 = 공정확률 × 프로토 배당 − 1 ≥ 2%, 배당 2.0 미만, 한 경기 1개, 하루 상위 3경기
  - 픽만 기록 (금액·베팅 구성 없음)
  - 새벽 경기 구매 마감(23:00) 30분 전인 22:30(KST)에 하루 한 번 뽑고 다시 뽑지 않음
  - 채점은 베트맨 공식 결과(gameResult)로 함
수익을 보장하지 않는 실험.
"""
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))
from value import novig  # noqa: E402

KST = timezone(timedelta(hours=9))
KEY = os.environ.get("PINNWIRE_KEY", "")
EDGE = float(os.environ.get("PROTO_EDGE", "0.02"))
EV_MAX = 0.15          # 이보다 크면 잘못 짝지은 경기일 가능성이 커서 제외
CAP = float(os.environ.get("PROTO_CAP", "2.0"))   # 배당 2.0 이상은 제외
TOP_N = 3
DOCS = os.path.join(os.path.dirname(__file__), "..", "docs")
HIST = os.path.join(DOCS, "history_proto")
BASE = "https://www.betman.co.kr"
UA = ("Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36")
SPORT = {"SC": (1, "축구"), "BK": (3, "농구"), "VL": (10, "배구"), "BS": (6, "야구"), "IH": (4, "하키"), "HK": (4, "하키")}
# 리그 힌트 (같은 시간에 여러 경기가 있을 때 후보 좁히기)
LEAGUE_HINT = {
    "잉글랜드 프리미어리그": ["England - Premier League"], "스페인 라리가": ["Spain - La Liga"],
    "이탈리아 세리에A": ["Italy - Serie A"], "독일 분데스리가": ["Germany - Bundesliga"], "프랑스 리그1": ["France - Ligue 1"],
    "K리그1": ["Korea Republic - K League 1"], "K리그2": ["Korea Republic - K League 2"], "NBA": ["NBA"],
    "AFC 챔피언스리그 엘리트": ["AFC - Champions League"], "AFC 챔피언스리그2": ["AFC - Champions League 2"],
    "UEFA 챔피언스리그": ["UEFA - Champions League"], "UEFA 유로파리그": ["UEFA - Europa League"],
    "이탈리아 FA컵": ["Italy - Cup", "Coppa Italia"], "네덜란드 FA컵": ["Netherlands - Cup", "KNVB"],
    "FIBA 남자농구 월드컵예선": ["FIBA - World Cup"], "WKBL": ["WKBL", "Korea"], "KBL": ["KBL", "Korea"],
    "KOVO 남자": ["Korea"], "KOVO 여자": ["Korea"], "일본 J리그": ["Japan - J League", "Japan - J1"],
}
RES_SLOT = {"0": "win", "1": "draw", "2": "lose"}


def http_json(url, body=None, tries=6):
    for i in range(tries):
        try:
            if body is None:
                r = urllib.request.Request(url, headers={"User-Agent": "ou-picker/1.0"})
            else:
                r = urllib.request.Request(url, data=json.dumps(body).encode(), headers={
                    "User-Agent": UA, "Referer": BASE + "/main/mainPage/gamebuy/buyableGameList.do",
                    "Content-Type": "application/json; charset=UTF-8", "X-Requested-With": "XMLHttpRequest"})
            with urllib.request.urlopen(r, timeout=40) as f:
                return json.loads(f.read().decode("utf-8", "replace"))
        except Exception as e:  # noqa: BLE001  (베트맨은 해외 접속을 가끔 끊음 → 재시도)
            if i == tries - 1:
                raise
            print("재시도", i + 1, repr(e)[:80])
            time.sleep(4 * (i + 1))


def proto_rounds():
    d = http_json(BASE + "/buyPsblGame/inqCacheBuyAbleGameInfoList.do", {"_sbmInfo": {"debugMode": "false"}})
    return [g["gmTs"] for g in d.get("protoGames") or [] if g.get("gmId") == "G101"]


def proto_rows(gmts, tries=6):
    d = http_json(BASE + "/buyPsblGame/gameInfoInq.do",
                  {"gmId": "G101", "gmTs": gmts, "gameYear": "", "_sbmInfo": {"debugMode": "false"}}, tries=tries)
    cs = d.get("compSchedules") or {}
    keys = cs.get("keys") or []
    rows = [dict(zip(keys, r)) for r in cs.get("datas") or []]
    for r in rows:
        r["gmTs"] = gmts
    return rows


def pin_events(sport_id):
    d = http_json(f"https://pinnwire.com/kit/v1/prematch/fixtures?sport_id={sport_id}&key={KEY}")
    out = []
    for e in d.get("events") or []:
        try:
            e["_ts"] = datetime.fromisoformat(e["starts"].replace("Z", "+00:00")).timestamp()
        except (KeyError, ValueError):
            continue
        out.append(e)
    return out


def lk(dct, x):
    """기준점 키 찾기 ('2.5', '-7.5', '0' 등)"""
    if not dct:
        return None
    for k in (f"{x:g}", str(x), f"{x:.1f}"):
        if k in dct:
            return dct[k]
    for v in dct.values():
        p = v.get("hdp", v.get("points"))
        if p is not None and abs(float(p) - x) < 1e-6:
            return v
    return None


def fair_for(row, p0):
    """프로토 한 줄 → {slot: 공정확률} (피나클에 같은 마켓이 없으면 None)"""
    bt = row["betTypNm"]
    ml, sp, tt = p0.get("money_line") or {}, p0.get("spreads") or {}, p0.get("totals") or {}
    if bt in ("승무패", "일반 승무패"):
        if all(ml.get(k) for k in ("home", "draw", "away")):
            f = novig(ml["home"], ml["draw"], ml["away"])
            return {"win": f[0], "draw": f[1], "lose": f[2]}
        return None
    if bt == "일반 승패":
        if ml.get("home") and ml.get("away") and not ml.get("draw"):
            f = novig(ml["home"], ml["away"])
            return {"win": f[0], "lose": f[1]}
        return None
    if bt in ("일반 소수핸디캡", "일반 세트핸디캡"):
        h = float(row["winHandi"])
        if abs(h * 2) % 2 != 1:      # .5 라인만 (무승부·적특 없는 것)
            return None
        s = lk(sp, h)
        if s and s.get("home") and s.get("away"):
            f = novig(s["home"], s["away"])
            return {"win": f[0], "lose": f[1]}
        return None
    if bt == "일반 정수핸디캡":       # 축구 3-way 핸디캡: 홈 h 적용 후 승/무/패
        h = float(row["winHandi"])
        a, b = lk(sp, h - 0.5), lk(sp, h + 0.5)
        if not (a and b and a.get("home") and a.get("away") and b.get("home") and b.get("away")):
            return None
        pw = novig(a["home"], a["away"])[0]          # 마진 + h > 0
        pl = novig(b["home"], b["away"])[1]          # 마진 + h < 0
        pd = 1 - pw - pl
        if pd <= 0.02:
            return None
        return {"win": pw, "draw": pd, "lose": pl}
    if bt == "일반 언더오버":
        L = float(row["winHandi"])
        if abs(L * 2) % 2 != 1:
            return None
        t = lk(tt, L)
        if t and t.get("over") and t.get("under"):
            f = novig(t["under"], t["over"])
            return {"win": f[0], "lose": f[1]}          # 프로토: win 칸 = 언더
        return None
    return None


def proto_probs(row):
    o = [row.get("winAllot") or 0, row.get("drawAllot") or 0, row.get("loseAllot") or 0]
    o = [x for x in o if x > 1]
    return novig(*o) if len(o) >= 2 else None


def match_games(games, events):
    """한 경기(여러 마켓 줄) → 피나클 경기. 시간 + 리그 힌트 + 배당 모양이 가장 비슷한 것"""
    out = {}
    for gk, rows in games.items():
        ts = rows[0]["gameDate"] / 1000
        cand = [e for e in events if abs(e["_ts"] - ts) <= 10 * 60]
        hint = LEAGUE_HINT.get(rows[0].get("leagueName") or "")
        if hint and cand:
            c2 = [e for e in cand if any(h.lower() in (e.get("league_name") or "").lower() for h in hint)]
            if c2:
                cand = c2
        scored = []
        for e in cand:
            p0 = (e.get("periods") or {}).get("num_0") or {}
            ds = []
            for r in rows:
                pp, fr = proto_probs(r), fair_for(r, p0)
                if not pp or not fr:
                    continue
                fv = [fr.get(s) for s in ("win", "draw", "lose") if s in fr]
                if len(fv) != len(pp):
                    continue
                ds.append(max(abs(a - b) for a, b in zip(pp, fv)))
            if ds:
                scored.append((sum(ds) / len(ds), len(ds), e))
        if not scored:
            continue
        scored.sort(key=lambda x: x[0])
        best = scored[0]
        if best[0] > 0.07:
            continue
        if len(scored) > 1 and scored[1][0] - best[0] < 0.04:
            continue                      # 비슷한 후보가 둘 이상 → 헷갈리면 버림
        out[gk] = best[2]
    return out


def pick_label(row, slot):
    bt, h = row["betTypNm"], row.get("winHandi") or 0
    if bt in ("승무패", "일반 승무패", "일반 승패"):
        return "승무패" if row.get("drawAllot") else "승패", {"win": "홈승", "draw": "무승부", "lose": "원정승"}[slot]
    if bt in ("일반 소수핸디캡", "일반 세트핸디캡"):
        return "핸디캡", f"홈 {h:+g}" if slot == "win" else f"원정 {-h:+g}"
    if bt == "일반 정수핸디캡":
        return "핸디캡", {"win": f"핸디 홈승 ({h:+g})", "draw": f"핸디 무 ({h:+g})", "lose": f"핸디 원정승 ({h:+g})"}[slot]
    return "언더오버", f"언더 {h:g}" if slot == "win" else f"오버 {h:g}"


def build(now):
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if now.hour >= 18:
        start += timedelta(days=1)
    if os.environ.get("TARGET_DATE"):
        start = datetime.strptime(os.environ["TARGET_DATE"], "%Y-%m-%d").replace(tzinfo=KST)
    end = start + timedelta(days=1)
    rows = []
    for g in proto_rounds():
        rows += proto_rows(g)
    rows = [r for r in rows if r.get("protoStatus") == "2" and r.get("buyReject") == "0" and r.get("gameReject") == "0"
            and start.timestamp() <= r["gameDate"] / 1000 < end.timestamp()
            and (r.get("endDate") or r["gameDate"]) / 1000 > now.timestamp() + 10 * 60]   # 구매 마감 10분 전까지만
    games = {}
    for r in rows:
        games.setdefault((r["itemCode"], r["homeName"], r["awayName"], r["gameDate"]), []).append(r)
    cands, matched, n_pin = [], 0, 0
    for code, (sid, sname) in SPORT.items():
        sub = {k: v for k, v in games.items() if k[0] == code}
        if not sub:
            continue
        try:
            evs = pin_events(sid)
        except Exception as e:  # noqa: BLE001
            print("피나클 실패", sid, repr(e)[:100])
            continue
        n_pin += len(evs)
        mm = match_games(sub, evs)
        matched += len(mm)
        for gk, e in mm.items():
            p0 = (e.get("periods") or {}).get("num_0") or {}
            opts = []
            for r in sub[gk]:
                if r["betTypNm"] != "일반 언더오버":      # 프로토 기준점 오버/언더만
                    continue
                fr = fair_for(r, p0)
                if not fr:
                    continue
                for slot, pf in fr.items():
                    o = r.get({"win": "winAllot", "draw": "drawAllot", "lose": "loseAllot"}[slot]) or 0
                    if o < 1.70 or o >= CAP:
                        continue
                    ev = pf * o - 1
                    if ev <= EV_MAX:
                        opts.append((ev, r, slot, pf, o))
            if not opts:
                continue
            # 경기당 1개: 적중 확률 가장 높은 쪽
            ev, r, slot, pf, o = max(opts, key=lambda x: (x[3], x[0], -x[4]))
            mkt, lab = pick_label(r, slot)
            k = datetime.fromtimestamp(r["gameDate"] / 1000, KST)
            dl = datetime.fromtimestamp((r.get("endDate") or r["gameDate"]) / 1000, KST)
            cands.append({
                "sport": sname, "league": r.get("leagueName") or "", "kickoff": k.strftime("%m/%d %H:%M"),
                "kickoff_unix": int(r["gameDate"] / 1000), "deadline": dl.strftime("%m/%d %H:%M"),
                "deadline_unix": int(dl.timestamp()), "home": r["homeName"], "away": r["awayName"],
                "pin_home": e.get("home"), "pin_away": e.get("away"), "pin_league": e.get("league_name"),
                "mkt": mkt, "pick": lab, "slot": slot, "best_odds": round(o, 2), "fair_odds": round(1 / pf, 2),
                "ev": round(ev * 100, 1), "gmTs": r["gmTs"], "matchSeq": r["matchSeq"], "sgl": r.get("sgl") == "1",
            })
    # 적중 확률 높은 순 (동률: 기대값↑ → 배당↓)
    cands.sort(key=lambda c: (-1 / c["fair_odds"], -c["ev"], c["best_odds"]))
    return start, cands, len(games), n_pin, matched


ESPN_SPORT = {"축구": "soccer", "농구": "basketball", "하키": "hockey", "야구": "baseball"}


def attach_espn(picks):
    """실시간 스코어용: 피나클 영문 팀명 + 시작시간으로 ESPN 경기 찾기 (ESPN에 없는 리그는 그냥 둠)"""
    from update import LEAGUES, SITE, get_json, _sim
    cache = {}
    for p in picks:
        sp = ESPN_SPORT.get(p["sport"])
        if not sp or not p.get("pin_home"):
            continue
        k = datetime.fromtimestamp(p["kickoff_unix"], timezone.utc)
        day = k.strftime("%Y%m%d")
        best, bs = None, 0
        for sport, code, ko, sport_ko in LEAGUES:
            if sport != sp:
                continue
            key = (code, day)
            if key not in cache:
                try:
                    cache[key] = (get_json(f"{SITE}/{sport}/{code}/scoreboard?dates={day}&limit=300{"&groups=50" if "college-basketball" in code else "&groups=80" if code == "college-football" else ""}", f"pl_{code}_{day}") or {}).get("events") or []
                except Exception:  # noqa: BLE001
                    cache[key] = []
            for ev in cache[key]:
                try:
                    ts = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).timestamp()
                except (KeyError, ValueError):
                    continue
                if abs(ts - p["kickoff_unix"]) > 3 * 3600:
                    continue
                comp = (ev.get("competitions") or [{}])[0] or {}
                cs = {c.get("homeAway"): c for c in comp.get("competitors") or [] if isinstance(c, dict)}
                if "home" not in cs or "away" not in cs:
                    continue
                nm = lambda c: [c.get("team", {}).get(x) or "" for x in ("displayName", "shortDisplayName", "location", "name")]  # noqa: E731
                sc = min(max(_sim(p["pin_home"], n) for n in nm(cs["home"])), max(_sim(p["pin_away"], n) for n in nm(cs["away"])))
                if sc > bs:
                    best, bs = (str(ev.get("id")), sport, code), sc
        if best and bs >= 0.75:
            p["event_id"], p["sport_code"], p["league_code"] = best


def save_history(date_key, rec):
    os.makedirs(HIST, exist_ok=True)
    path = os.path.join(HIST, f"{date_key}.json")
    if os.path.exists(path):
        old = json.load(open(path, encoding="utf-8"))
        if any(p.get("result") for p in old.get("picks", [])):
            return
    json.dump(rec, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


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
            if p.get("result") or now.timestamp() < p["kickoff_unix"] + 100 * 60:
                continue
            if p["gmTs"] not in cache:
                try:
                    cache[p["gmTs"]] = proto_rows(p["gmTs"])
                except Exception as e:  # noqa: BLE001
                    print("베트맨 결과 조회 실패", repr(e)[:80])
                    cache[p["gmTs"]] = []
            rows = cache[p["gmTs"]]
            r = next((x for x in rows if x.get("matchSeq") == p["matchSeq"]), None)
            if not r or r.get("gameResult") is None:
                continue
            gr = str(r["gameResult"])
            # 경기 스코어: 같은 경기의 승무패/승패 줄
            base = next((x for x in rows if x["homeName"] == r["homeName"] and x["awayName"] == r["awayName"]
                         and x["gameDate"] == r["gameDate"] and x["betTypNm"] in ("승무패", "일반 승무패", "일반 승패")
                         and x.get("mchScore")), None)
            if base:
                p["score"] = base["mchScore"].replace(":", "-")
            if gr not in RES_SLOT:               # 4 = 취소/적특 처리
                p["result"], p["pnl"] = "취소", 0.0
            else:
                win = RES_SLOT[gr] == p["slot"]
                p["pnl"] = round(p["best_odds"] - 1, 4) if win else -1.0
                p["result"] = "적중" if win else "미적중"
            changed = True
        if changed:
            json.dump(rec, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        index.append(rec)
    json.dump(index, open(os.path.join(HIST, "index.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # 오늘 화면용 파일에도 결과 반영
    vp = os.path.join(DOCS, "proto.json")
    if os.path.exists(vp):
        v = json.load(open(vp, encoding="utf-8"))
        src = next((r for r in index if r.get("date_key") == v.get("date_key")), None)
        if src and src.get("picks") != v.get("picks"):
            v["picks"] = src.get("picks", [])
            json.dump(v, open(vp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def notify(label, picks):
    topic = os.environ.get("NTFY_TOPIC", "")
    if not topic or os.environ.get("SKIP_NOTIFY") == "1":
        return
    lines = [f"{i}) {p['kickoff'].split(' ')[-1]} {p['home']} vs {p['away']} {p['pick']} @{p['best_odds']:.2f} (마감 {p['deadline'].split(' ')[-1]})"
             for i, p in enumerate(picks, 1)] or ["조건에 맞는 경기 없음"]
    body = {"topic": topic, "title": f"🎯 {label} 프로토 픽", "message": "\n".join(lines),
            "click": "https://nyegii77-wq.github.io/ou-picker/", "tags": ["dart"], "priority": 4}
    try:
        r = urllib.request.Request("https://ntfy.sh/", data=json.dumps(body).encode("utf-8"),
                                   headers={"Content-Type": "application/json"})
        urllib.request.urlopen(r, timeout=30).read()
    except Exception as e:  # noqa: BLE001
        print("알림 실패", repr(e)[:80])


def main():
    now = datetime.now(KST)
    if os.environ.get("GRADE_ONLY") == "1":
        grade(now)
        return
    if not KEY or os.environ.get("AS_OF") or (os.environ.get("TARGET_DATE") and os.environ["TARGET_DATE"] < now.strftime("%Y-%m-%d")):
        print("프로토 가치 픽 건너뜀")
        grade(now)
        return
    start0 = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1 if now.hour >= 18 else 0)
    if os.path.exists(os.path.join(HIST, f"{start0:%Y-%m-%d}.json")) and os.environ.get("FORCE_PROTO") != "1":
        print("오늘 프로토 픽은 이미 뽑음 (마감 지난 경기가 빠지지 않게 다시 뽑지 않음)")
        grade(now)
        return
    try:
        start, cands, n_games, n_pin, matched = build(now)
    except Exception as e:  # noqa: BLE001  (베트맨 접속 실패해도 다른 픽은 계속)
        print("프로토 실패", repr(e)[:200])
        grade(now)
        return
    picks = cands          # 프로토 오버/언더 전 경기 (확률 높은 순, 앞의 3개가 TOP1~3)
    date_key = start.strftime("%Y-%m-%d")
    label = f"{start:%m월 %d일} ({'월화수목금토일'[start.weekday()]}) 경기"
    try:
        attach_espn(picks)
    except Exception as e:  # noqa: BLE001
        print("ESPN 연결 실패", repr(e)[:100])
    rec = {"date_key": date_key, "date": label, "picks": picks}
    out = dict(rec, generated_at=now.strftime("%Y-%m-%d %H:%M KST"), proto_games=n_games, pinnacle_events=n_pin,
               matched=matched, edge=EDGE * 100, cap=CAP, all=cands)
    json.dump(out, open(os.path.join(DOCS, "proto.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    save_history(date_key, rec)
    notify(label, picks[:TOP_N])
    grade(now)
    print(f"프로토 {label}: 프로토 {n_games}경기, 매칭 {matched}, 후보 {len(cands)}, 픽 {len(picks)}")


if __name__ == "__main__":
    main()
