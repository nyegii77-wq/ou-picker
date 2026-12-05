import urllib.request, json, os, re
UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36"
out = {}
for u in ("https://www.livescore.co.kr/robots.txt", "https://www.livescore.co.kr/", "https://www.livescore.co.kr/sports/score_board/soccer_score.php"):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=20) as f:
            t = f.read().decode("utf-8", "replace")
        out[u] = {"status": f.status, "len": len(t), "head": t[:1500],
                  "links": sorted(set(re.findall(r'(?:href|src)="([^"]+\.(?:php|json|js)[^"]*)"', t)))[:80],
                  "odds_words": [w for w in ("배당", "해외흐름", "odds", "bet365", "pinnacle", "피나클") if w in t]}
    except Exception as e:  # noqa: BLE001
        out[u] = {"err": repr(e)[:200]}
os.makedirs("docs/debug", exist_ok=True)
json.dump(out, open("docs/debug/ls_probe.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False)[:3000])
