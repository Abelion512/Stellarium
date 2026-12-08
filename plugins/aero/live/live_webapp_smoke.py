"""Live WebApp smoke for the aero transcript directive.

Requires a reachable WebApp at http://127.0.0.1:9120 and a Chromium-family
browser with CDP on 127.0.0.1:9222, already logged into the WebApp.

Usage:
    python3 plugins/aero/live/live_webapp_smoke.py --title "E2E smoke"

Exit 0 only when the card was observed as rendered native text, not raw
directive syntax. No credentials are read or printed.
"""

import argparse
import asyncio
import json
import urllib.request


WEBAPP = "http://127.0.0.1:9120/"
VERSION_URL = "http://127.0.0.1:9222/json/version"


class Cdp:
    # `eval` here sends Runtime.evaluate to our own CDP target; it is not JS
    # eval() of untrusted input. All injected values are JSON/regex escaped.
    def __init__(self, ws, session_id=None):
        self.ws = ws
        self.session_id = session_id
        self.n = 0

    async def send(self, method, params=None):
        self.n += 1
        mid = self.n
        msg = {"id": mid, "method": method, "params": params or {}}
        if self.session_id:
            msg["sessionId"] = self.session_id
        await self.ws.send(json.dumps(msg))
        while True:
            data = json.loads(await self.ws.recv())
            if data.get("id") == mid:
                return data

    async def eval(self, expression):
        result = await self.send(
            "Runtime.evaluate", {"expression": expression, "returnByValue": True}
        )
        return result.get("result", {}).get("result", {}).get("value")


def build_status_directive(title: str) -> str:
    if (not isinstance(title, str) or not 0 < len(title) <= 80
            or any(char in title for char in ('"', '{', '}', '\n', '\r'))):
        raise ValueError('invalid smoke title')
    return ('::ui{version="1" id="e2e-live" kind="status" title="'
            + title + '" items="Load:ok|Register:ok"}')


def build_map_directive(title: str) -> str:
    # Same title validation as the status directive; the returned string is intentionally unused.
    build_status_directive(title)
    return ('::ui{version="1" id="e2e-live-map" kind="map" title="' + title
            + '" places="Monas;-6.1754;106.8272;Landmark|Kota Tua;-6.1352;106.8133;Old town"}')


async def smoke(title: str, timeout: float, kind: str = "status") -> dict:
    import websockets
    with urllib.request.urlopen(VERSION_URL, timeout=5) as response:
        endpoint = json.load(response)["webSocketDebuggerUrl"]

    async with websockets.connect(
        endpoint,
        max_size=64 * 1024 * 1024,
        additional_headers={"Origin": "devtools://devtools"},
    ) as ws:
        browser = Cdp(ws)
        created = await browser.send("Target.createTarget", {"url": WEBAPP})
        target_id = created["result"]["targetId"]
        try:
            attached = await browser.send(
                "Target.attachToTarget", {"targetId": target_id, "flatten": True}
            )
            page = Cdp(ws, attached["result"]["sessionId"])
            await page.send("Page.enable")
            await page.send("Runtime.enable")
            await page.send("Page.reload", {"ignoreCache": True})
            await asyncio.sleep(4)
            await page.eval(
                "(()=>{const b=[...document.querySelectorAll('button,[role=button]')]"
                ".find(x=>(x.innerText||'').trim().startsWith('New session'));"
                "if(b)b.click();return true})()"
            )
            await asyncio.sleep(2)
            ready = await page.eval(
                "(()=>{const e=document.querySelector('[role=textbox]');"
                "if(!e)return false;e.focus();document.execCommand('selectAll',false,null);"
                "document.execCommand('delete',false,null);return true})()"
            )
            if not ready:
                return {"ok": False, "reason": "composer not found"}

            directive = build_map_directive(title) if kind == "map" else build_status_directive(title)
            marks = ("Monas", "Kota Tua") if kind == "map" else ("Load", "Register")
            await page.send("Input.insertText", {"text": "Balas persis satu baris: " + directive})
            await page.send(
                "Input.dispatchKeyEvent",
                {"code": "Enter", "key": "Enter", "type": "keyDown", "windowsVirtualKeyCode": 13},
            )

            deadline = asyncio.get_event_loop().time() + timeout
            while asyncio.get_event_loop().time() < deadline:
                await asyncio.sleep(3)
                observed = await page.eval(
                    "(()=>{const t=document.body.innerText||'';"
                    f"const needle={json.dumps(title)};const marks={json.dumps(list(marks))};"
                    "const hits=[...t.matchAll(new RegExp(needle.replace(/[.*+?^${}()|[\\]\\\\]/g,'\\\\$&'),'g'))].map(m=>m.index);"
                    "if(hits.length<2)return JSON.stringify({hits:hits.length});"
                    "const seg=t.slice(hits[1]);"
                    "return JSON.stringify({hits:hits.length,load:seg.includes(marks[0]),"
                    "register:seg.includes(marks[1]),raw:seg.includes('::ui{'),"
                    "tiles:document.querySelectorAll('img[src*=\"tile.openstreetmap.org\"]').length})})()"
                )
                state = json.loads(observed)
                if state.get("hits", 0) >= 2:
                    # A map must also render real tile images, so plain prose naming both places cannot pass.
                    if kind == "map" and not state.get("tiles"):
                        # Tiles render only in the "Peta statis" fallback; the
                        # default view is the Google embed. Open the fallback first.
                        await page.eval(
                            "(()=>{const b=[...document.querySelectorAll('button')]"
                            ".find(b=>(b.textContent||'').includes('Peta statis'));"
                            "if(b)b.click();return !!b})()"
                        )
                        continue
                    if state.get("load") and state.get("register") and not state.get("raw"):
                        return {"ok": True, "title": title, "observed": state}
            tail = await page.eval("(()=>(document.body.innerText||'').slice(-800))()")
            return {"ok": False, "reason": "timeout", "title": title, "tail": tail}
        finally:
            await browser.send("Target.closeTarget", {"targetId": target_id})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--title", default="E2E live")
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--kind", choices=["status", "map"], default="status")
    args = parser.parse_args()
    result = asyncio.run(smoke(args.title, args.timeout, args.kind))
    print(json.dumps(result, sort_keys=True))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
