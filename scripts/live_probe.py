import json, urllib.request, os
UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36"
out = {}
for name, url in [("sofa_live_bk", "https://api.sofascore.com/api/v1/sport/basketball/events/live"),
                  ("sofa_www", "https://www.sofascore.com/api/v1/sport/basketball/events/live")]:
    try:
        r = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", "Referer": "https://www.sofascore.com/"})
        with urllib.request.urlopen(r, timeout=20) as f:
            d = json.loads(f.read().decode())
        ev = d.get("events") or []
        out[name] = {"n": len(ev), "sample": [{"t": (e.get("tournament") or {}).get("name"), "h": e["homeTeam"]["name"], "a": e["awayTeam"]["name"],
                                              "hs": (e.get("homeScore") or {}).get("current"), "as": (e.get("awayScore") or {}).get("current"),
                                              "st": (e.get("status") or {}).get("description"), "start": e.get("startTimestamp")} for e in ev[:40]]}
    except Exception as e:
        out[name] = {"err": repr(e)[:200]}
os.makedirs("docs/debug", exist_ok=True)
json.dump(out, open("docs/debug/live_probe.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False)[:3000])
