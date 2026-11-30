#!/usr/bin/env python3
"""베트맨 프로토 배당 접근 가능 여부 확인용 (1회성)."""
import json
import os
import urllib.request

UA = ("Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36")
BASE = "https://www.betman.co.kr"
out = {}


def req(path, body=None):
    data = None
    h = {"User-Agent": UA, "Referer": BASE + "/main/mainPage/gamebuy/buyableGameList.do"}
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json; charset=UTF-8"
        h["X-Requested-With"] = "XMLHttpRequest"
    r = urllib.request.Request(BASE + path, data=data, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=30) as f:
            raw = f.read().decode("utf-8", "replace")
            return {"status": f.status, "len": len(raw), "head": raw[:3000]}, raw
    except Exception as e:
        return {"error": repr(e)[:300]}, ""


out["robots"], _ = req("/robots.txt")
out["list"], raw = req("/buyPsblGame/inqCacheBuyAbleGameInfoList.do", {"_sbmInfo": {"debugMode": "false"}})
games = []
try:
    d = json.loads(raw)
    out["list_keys"] = list(d.keys())
    for k, v in d.items():
        if isinstance(v, list):
            for g in v:
                if isinstance(g, dict) and g.get("gmId"):
                    games.append({x: g.get(x) for x in ("gmId", "gmTs", "gameMaster", "gmNm", "saleStartDate", "saleEndDate") if x in g})
                    games[-1]["_keys"] = list(g.keys())[:40]
except Exception as e:
    out["list_parse"] = repr(e)
out["games"] = games[:30]

proto = [g for g in games if g.get("gmId") == "G101"]
if proto:
    g = proto[0]
    info, raw2 = req("/buyPsblGame/gameInfoInq.do",
                     {"gmId": "G101", "gmTs": g["gmTs"], "gameYear": "", "_sbmInfo": {"debugMode": "false"}})
    out["info"] = info
    try:
        d2 = json.loads(raw2)
        out["info_keys"] = list(d2.keys())
        cs = d2.get("compSchedules") or {}
        out["comp_keys"] = cs.get("keys")
        out["comp_rows"] = (cs.get("datas") or [])[:8]
        out["comp_n"] = len(cs.get("datas") or [])
    except Exception as e:
        out["info_parse"] = repr(e)

os.makedirs("docs/debug", exist_ok=True)
s = json.dumps(out, ensure_ascii=False, indent=1)
open("docs/debug/betman_probe.json", "w").write(s[:200000])
print(s[:6000])
