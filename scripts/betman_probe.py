#!/usr/bin/env python3
"""베트맨 프로토 / 피나클 데이터 구조 확인용 (2차). 키는 출력하지 않음."""
import collections
import json
import os
import urllib.request

UA = ("Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36")
BASE = "https://www.betman.co.kr"
KEY = os.environ.get("PINNWIRE_KEY", "")
out = {}


def post(path, body):
    h = {"User-Agent": UA, "Referer": BASE + "/main/mainPage/gamebuy/buyableGameList.do",
         "Content-Type": "application/json; charset=UTF-8", "X-Requested-With": "XMLHttpRequest"}
    import time
    for i in range(6):
        try:
            r = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers=h)
            with urllib.request.urlopen(r, timeout=30) as f:
                return json.loads(f.read().decode("utf-8", "replace"))
        except Exception as e:  # noqa: BLE001
            print("retry", i, repr(e)[:80])
            time.sleep(5 * (i + 1))
    raise SystemExit("betman unreachable")


def rows_of(gmts):
    d = post("/buyPsblGame/gameInfoInq.do", {"gmId": "G101", "gmTs": gmts, "gameYear": "", "_sbmInfo": {"debugMode": "false"}})
    cs = d.get("compSchedules") or {}
    keys = cs.get("keys") or []
    return [dict(zip(keys, r)) for r in cs.get("datas") or []]


lst = post("/buyPsblGame/inqCacheBuyAbleGameInfoList.do", {"_sbmInfo": {"debugMode": "false"}})
rounds = [g["gmTs"] for g in lst.get("protoGames") or [] if g.get("gmId") == "G101"]
out["rounds"] = rounds
if rounds:
    rows = rows_of(rounds[0])
    out["n"] = len(rows)
    out["types"] = collections.Counter(f"{r['itemCode']}|{r['betTypNm']}|{r['betNm']}" for r in rows).most_common()
    out["leagues"] = collections.Counter(f"{r['itemCode']}|{r['leagueName']}" for r in rows).most_common()
    seen, samp = set(), []
    for r in rows:
        k = (r["itemCode"], r["betTypNm"])
        if k in seen:
            continue
        seen.add(k)
        samp.append(r)
    out["samples"] = samp
    # 이전 회차 (결과 형식 확인)
    try:
        prev = rows_of(rounds[0] - 1)
        out["prev_n"] = len(prev)
        out["prev_done"] = [r for r in prev if r.get("gameResult") or r.get("mchScore")][:12]
    except Exception as e:  # noqa: BLE001
        out["prev_err"] = repr(e)[:200]

if KEY:
    for sid in (1, 3, 4, 6, 10):
        try:
            u = f"https://pinnwire.com/kit/v1/prematch/fixtures?sport_id={sid}&key={KEY}"
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "ou-picker/1.0"}), timeout=40) as f:
                d = json.loads(f.read().decode())
            ev = d.get("events") or []
            e0 = dict(ev[0]) if ev else {}
            out[f"pin_{sid}"] = {"n": len(ev), "top_keys": list(d.keys()), "event_keys": list(e0.keys()),
                                 "sample": json.dumps(e0, ensure_ascii=False)[:2500]}
        except Exception as e:  # noqa: BLE001
            out[f"pin_{sid}"] = {"err": repr(e)[:200]}

os.makedirs("docs/debug", exist_ok=True)
s = json.dumps(out, ensure_ascii=False, indent=1)
assert not KEY or KEY not in s
open("docs/debug/betman_probe.json", "w").write(s[:400000])
print(s[:3000])
