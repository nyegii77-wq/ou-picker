#!/usr/bin/env python3
"""라이브스코어 네트워크 구조 확인 (Playwright): XHR/fetch/WebSocket 요청과 응답 샘플 저장"""
import json, os, time
from playwright.sync_api import sync_playwright

PAGES = ["https://www.livescore.co.kr/", "https://livescore.co.kr/mobile/new_homepage.php",
         "https://livescore.co.kr/mobile/sports/score_board/premium.php"]
out = {"pages": {}}
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(user_agent="Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36",
                        locale="ko-KR", timezone_id="Asia/Seoul")
    for url in PAGES:
        rec = {"requests": [], "ws": [], "responses": []}
        pg = ctx.new_page()

        def on_req(r, rec=rec):
            if r.resource_type in ("xhr", "fetch", "websocket", "script", "eventsource"):
                rec["requests"].append({"t": r.resource_type, "m": r.method, "u": r.url[:300], "post": (r.post_data or "")[:300]})

        def on_resp(r, rec=rec):
            if r.request.resource_type in ("xhr", "fetch"):
                try:
                    body = r.text()
                except Exception:  # noqa: BLE001
                    body = ""
                rec["responses"].append({"u": r.url[:300], "status": r.status, "len": len(body), "head": body[:1500]})

        def on_ws(ws, rec=rec):
            item = {"u": ws.url[:300], "recv": [], "sent": []}
            rec["ws"].append(item)
            ws.on("framereceived", lambda f, item=item: len(item["recv"]) < 40 and item["recv"].append(str(f)[:1500]))
            ws.on("framesent", lambda f, item=item: len(item["sent"]) < 40 and item["sent"].append(str(f)[:600]))

        pg.on("request", on_req)
        pg.on("response", on_resp)
        pg.on("websocket", on_ws)
        try:
            pg.goto(url, wait_until="domcontentloaded", timeout=60000)
            time.sleep(25)
            rec["final_url"] = pg.url
            rec["title"] = pg.title()
            rec["text"] = pg.inner_text("body")[:3000]
        except Exception as e:  # noqa: BLE001
            rec["err"] = repr(e)[:300]
        out["pages"][url] = rec
        pg.close()
    b.close()
os.makedirs("docs/debug", exist_ok=True)
json.dump(out, open("docs/debug/ls_net.json", "w"), ensure_ascii=False, indent=1)
for u, r in out["pages"].items():
    print(u, len(r["requests"]), len(r["ws"]), len(r["responses"]), r.get("err"))
