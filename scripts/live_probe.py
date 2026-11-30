import json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import proto
out = {}
d = json.load(open(os.path.join(os.path.dirname(__file__), "..", "docs", "proto.json")))
for p in d["picks"]:
    rows = proto.proto_rows(p["gmTs"])
    out[p["home"]] = [{k: r.get(k) for k in ("betTypNm", "mchScore", "gameResult", "protoStatus", "matchSeq", "live", "endDate")}
                      for r in rows if r["homeName"] == p["home"]]
    out["_keys"] = list(rows[0].keys())
os.makedirs("docs/debug", exist_ok=True)
json.dump(out, open("docs/debug/live_probe.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False)[:3000])
