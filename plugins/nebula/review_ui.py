"""Phone-first card stack over the nebula review queue.

One candidate per screen: the matched span, one line of context, the rule that
caught it and how long the record has left. Swipe right means safe, swipe left
means redact; either way the record leaves the queue, and undo puts the last one
back. This is the reader step 1 was built for. It never touches masking: by the
time a candidate is queued the value is already replaced by a token.

Stdlib only, no build step, bound to loopback so nothing is exposed. The queue
follows ``NEBULA_REVIEW_DIR`` / ``HERMES_HOME`` like the rest of the plugin;
``NEBULA_REVIEW_PORT`` moves the port (default 8765). Serve it, then open
``http://127.0.0.1:8765/`` from the phone through whatever tunnel is already
running; this module never opens a public port itself.
"""

from __future__ import annotations

import html
import json
import math
import os
import time
from collections import deque
from http import server as http_server
from urllib.parse import urlparse

from . import review_queue

MAX_UNDO = 10
MAX_BODY = 65536
UNDO_WINDOW_SECONDS = 600
SOCKET_TIMEOUT_SECONDS = 30
ENV_PORT = "NEBULA_REVIEW_PORT"
DEFAULT_PORT = 8765
VERDICTS = ("safe", "redact")

_UNDO: deque = deque(maxlen=MAX_UNDO)

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>nebula review</title>
<style>
:root{--bg:#0d1117;--card:#161b22;--line:#30363d;--fg:#e6edf3;--dim:#8b949e;--ok:#3fb950;--no:#f85149}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{margin:0;height:100%}
body{background:var(--bg);color:var(--fg);font:16px/1.45 -apple-system,system-ui,sans-serif;
display:flex;flex-direction:column;overflow:hidden}
header{padding:10px 14px;border-bottom:1px solid var(--line);font-size:13px;color:var(--dim);
display:flex;justify-content:space-between;align-items:center}
header b{color:var(--fg);font-weight:600}
main{flex:1;position:relative;display:flex;align-items:center;justify-content:center;padding:14px}
.card{width:100%;max-width:520px;background:var(--card);border:1px solid var(--line);border-radius:18px;
padding:18px;touch-action:pan-y;will-change:transform;transition:transform .18s ease,opacity .18s ease}
.card h2{margin:0 0 4px;font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--dim);font-weight:600}
.span{font:600 20px/1.35 ui-monospace,SFMono-Regular,Menlo,monospace;word-break:break-all;
margin:6px 0 14px;padding:12px;background:#0b0f14;border:1px solid var(--line);border-radius:12px}
.ctx{color:var(--fg);opacity:.9;font-size:15px;word-break:break-word}
.meta{margin-top:14px;display:flex;flex-wrap:wrap;gap:8px;font-size:12px;color:var(--dim)}
.tag{border:1px solid var(--line);border-radius:999px;padding:3px 9px}
.guess{color:var(--fg)}
.badge{position:absolute;top:18px;font-weight:700;font-size:14px;letter-spacing:.1em;opacity:0;
border:2px solid;border-radius:10px;padding:6px 10px;transition:opacity .1s}
.badge.yes{color:var(--ok);border-color:var(--ok);left:22px}
.badge.no{color:var(--no);border-color:var(--no);right:22px}
footer{display:flex;gap:10px;padding:12px 14px calc(12px + env(safe-area-inset-bottom));border-top:1px solid var(--line)}
button{flex:1;padding:14px;border-radius:14px;border:1px solid var(--line);background:#21262d;color:var(--fg);
font-size:15px;font-weight:600}
button.redact{border-color:#5c2b2b;background:#2a1416;color:#ffb3ae}
button.safe{border-color:#234f2c;background:#0f2415;color:#a5e8b0}
button:disabled{opacity:.4}
.empty{margin:auto;text-align:center;color:var(--dim);font-size:15px;line-height:1.6}
</style></head><body>
<header><b id="title">nebula review</b><span id="count"></span></header>
<main id="main">
  <div class="badge yes" id="badge-yes">SAFE</div>
  <div class="badge no" id="badge-no">REDACT</div>
  <div class="card" id="card" hidden>
    <h2 id="rule">rule</h2>
    <div class="span" id="span"></div>
    <div class="ctx" id="ctx"></div>
    <div class="meta">
      <span class="tag" id="kind"></span>
      <span class="tag" id="field"></span>
      <span class="tag" id="ttl"></span>
      <span class="tag guess" id="guess"></span>
    </div>
  </div>
  <div class="empty" id="empty" hidden>Queue is empty.<br>New candidates show up here as they are masked.</div>
</main>
<footer>
  <button class="redact" id="left">&#8592; redact</button>
  <button id="undo" disabled>undo</button>
  <button class="safe" id="right">safe &#8594;</button>
</footer>
<script>
const GUESS={email:'looks like an email',phone:'looks like a phone',long_number:'long number',
path:'file path',pii_label:'labelled field',field_name:'field name',field_key:'json field key',field_key_number:'numeric field value',structural_key:'structural key',obfuscated_label:'obfuscated label',span_cap:'too many spans',auth_header:'auth header',sentence_assign:'sentence assignment',head_cap:'too many field heads',url_cap:'too many urls',
auth_scheme:'bearer/basic',cookie_header:'cookie header',cli_user_password:'cli -u/-p',
cli_flag:'cli flag value',connection_string:'connection string',token_shape:'token shape',
telegram_token:'telegram token',discord_token:'discord token',pem_private_key:'private key',
native_prefix:'host prefix',secret_blob:'secret blob',url_userinfo:'url userinfo',oversize_text:'oversize text',at_flood:'too many @/bearer markers'};
const el=id=>document.getElementById(id);
const txt=s=>String(s==null?'':s).replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&amp;/g,'&');
let cards=[],idx=0,busy=false,canUndo=false;
function show(){
  const c=cards[idx];
  if(!c){el('card').hidden=true;el('empty').hidden=false;el('empty').textContent='Queue is empty.\nNew candidates show up here as they are masked.';el('count').textContent='';el('left').disabled=el('right').disabled=true;return;}
  el('card').hidden=false;el('empty').hidden=true;
  el('empty').textContent='Queue is empty.\nNew candidates show up here as they are masked.';
  el('rule').textContent=txt(c.rule)||'candidate';
  el('span').textContent=txt(c.span);
  el('ctx').textContent=txt(c.context)||'(no context line)';
  el('kind').textContent=txt(c.kind)||'?';
  el('field').textContent=c.field?('field: '+txt(c.field)):'no field name';
  el('ttl').textContent=c.ttl_seconds?(c.expires_in_minutes>0?('expires in '+(c.expires_in_minutes>=120?Math.round(c.expires_in_minutes/60)+'h':c.expires_in_minutes+'m')):'expired'):'no expiry';
  el('guess').textContent='guess: '+(GUESS[c.rule]||c.rule||'unknown');
  el('count').textContent=(idx+1)+' / '+cards.length;
  el('left').disabled=el('right').disabled=false;
  el('undo').disabled=!canUndo;
  el('card').style.transform='';
  el('badge-yes').style.opacity=0;el('badge-no').style.opacity=0;
}
async function load(){
  try{
    const r=await fetch('/api/cards',{cache:'no-store'});
    if(!r.ok)throw new Error('load failed');
    const d=await r.json();
    cards=d.cards||[];canUndo=!!d.can_undo;idx=0;show();
  }catch(e){
    cards=[];canUndo=false;
    el('card').hidden=true;el('empty').hidden=false;
    el('empty').textContent='Could not load the queue. Check that the server is running, then reload.';
    el('left').disabled=el('right').disabled=true;el('undo').disabled=true;el('count').textContent='';
  }
}
async function send(verdict){
  const c=cards[idx];
  if(!c||busy)return;
  busy=true;
  try{
    const r=await fetch('/api/verdict',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({id:c.id,verdict:verdict})});
    if(!r.ok)throw new Error('verdict failed');
    idx++;canUndo=true;show();
    el('undo').disabled=false;
  }catch(e){el('ctx').textContent='Could not save that verdict. Try again.';}
  busy=false;
}
async function undo(){
  if(busy)return;busy=true;
  try{
    await fetch('/api/undo',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
    await load();
  }catch(e){}
  busy=false;
}
el('left').onclick=()=>send('redact');
el('right').onclick=()=>send('safe');
el('undo').onclick=undo;
let x0=null,dx=0;
const card=el('card');
card.addEventListener('pointerdown',e=>{if(busy)return;x0=e.clientX;dx=0;card.style.transition='none';card.setPointerCapture(e.pointerId);});
card.addEventListener('pointermove',e=>{
  if(x0===null)return;dx=e.clientX-x0;
  card.style.transform='translateX('+dx+'px) rotate('+(dx/22)+'deg)';
  el('badge-yes').style.opacity=dx>40?Math.min(1,dx/90):0;
  el('badge-no').style.opacity=dx<-40?Math.min(1,-dx/90):0;
});
function end(){
  if(x0===null)return;
  const moved=dx;x0=null;dx=0;
  card.style.transition='transform .18s ease,opacity .18s ease';
  if(moved>90){send('safe');}
  else if(moved<-90){send('redact');}
  else{card.style.transform='';el('badge-yes').style.opacity=0;el('badge-no').style.opacity=0;}
}
card.addEventListener('pointerup',end);
card.addEventListener('pointercancel',end);
document.addEventListener('keydown',e=>{
  if(e.key==='ArrowRight')send('safe');
  if(e.key==='ArrowLeft')send('redact');
  if(e.key==='u')undo();
});
load();
</script></body></html>
"""


def wire(value: str) -> str:
    """Text for the card API, HTML-escaped so a queued span can never open a tag.

    A candidate is whatever the guard caught, so it can contain markup. The page
    puts it in the DOM with textContent and decodes these entities for display,
    which keeps the value readable and the response unreadable as HTML.
    """
    return html.escape(str(value), quote=False)


def json_body(payload: dict) -> str:
    """JSON for the wire with the characters that can open a tag escaped.

    ``json.dumps`` leaves ``<``, ``>`` and ``&`` as they are, and a queued span can
    contain them. Escaping them keeps the payload valid JSON for ``JSON.parse``
    while making it impossible for a response to be read as markup.
    """
    return (json.dumps(payload, ensure_ascii=False)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def _card(row: dict) -> dict:
    ttl = review_queue.ttl_seconds()
    age = review_queue._age(row)  # pylint: disable=protected-access
    if not math.isfinite(age):  # an unparsable stamp is expired, never Infinity on the wire
        age = float(ttl)
    left = max(0.0, ttl - age) if ttl else 0.0
    return {
        "id": wire(row.get("id", "")),
        "rule": wire(row.get("rule", "")),
        "kind": wire(row.get("kind", "")),
        "span": wire(row.get("span", "")),
        "context": wire(row.get("context", "")),
        "field": wire(row.get("field", "")),
        "ts": wire(row.get("ts", "")),
        "age_hours": round(age / 3600, 1),
        "ttl_seconds": ttl,
        # Rounded up: a record with 40 minutes left must not read as expired.
        "expires_in_minutes": int(-(-left // 60)) if ttl else 0,
        "expires_in_hours": round(left / 3600, 1) if ttl else 0,
    }


def cards() -> list[dict]:
    """Cards for the reader, oldest first; expired records are dropped on the way."""
    review_queue.purge_expired()
    return [_card(row) for row in review_queue.records()]


def verdict(record_id: str, value: str) -> bool:
    """Take one verdict: the record leaves the queue, and undo can still bring it back."""
    try:
        if value not in VERDICTS or not record_id:
            return False
        row = next((item for item in review_queue.records() if item.get("id") == record_id), None)
        if row is None:
            return False
        if review_queue.purge(record_id) != 1:
            return False
        kept = dict(row)
        kept["verdict"] = value
        kept["undone_at"] = time.time()
        _UNDO.append(kept)
        return True
    except Exception:  # a broken store must not take the page down
        return False


def _undo_eligible(row: dict) -> bool:
    """A row may come back only while it is inside the undo window and the TTL."""
    try:
        if time.time() - float(row.get("undone_at", 0)) > UNDO_WINDOW_SECONDS:
            return False
        ttl = review_queue.ttl_seconds()
        return not ttl or review_queue._age(row) <= ttl  # pylint: disable=protected-access
    except (TypeError, ValueError):
        return False


def undo() -> bool:
    """Put the last verdict's record back, if it is still eligible to come back."""
    try:
        while _UNDO:
            row = _UNDO[-1]
            if not _undo_eligible(row):
                _UNDO.pop()
                continue
            if review_queue.restore(row):
                _UNDO.pop()
                return True
            return False  # a failed restore keeps the row, so undo can be retried
        return False
    except Exception:
        return False


def _undo_depth() -> int:
    return len(_UNDO)


ALLOWED_HOSTS = ("127.0.0.1", "localhost", "[::1]")


def host_allowed(value: str) -> bool:
    """Only a loopback Host is served, so a rebound name cannot read the queue.

    This is not authentication: any process on the machine can still connect, which
    is the documented trust model for a single-user local tool.
    """
    name = (value or "").rsplit(":", 1)[0] if not (value or "").startswith("[") else value.split("]")[0] + "]"
    return name in ALLOWED_HOSTS


class _Handler(http_server.BaseHTTPRequestHandler):
    server_version = "nebula-review/2.0"
    timeout = SOCKET_TIMEOUT_SECONDS

    def log_message(self, *args):  # quiet: this runs on someone's laptop
        return

    def _send(self, code: int, body: str, ctype: str = "application/json") -> None:
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        # A queued span is whatever the guard caught, so it can contain markup. The page
        # renders it with textContent and the API answers JSON; these headers keep a
        # mis-sniffing browser from ever treating either as HTML.
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802 - http.server naming
        if not host_allowed(self.headers.get("Host", "")):
            self._send(403, json_body({"error": "host not allowed"}))
            return
        path = urlparse(self.path).path
        if path == "/":
            self._send(200, PAGE, "text/html")
        elif path == "/api/cards":
            self._send(200, json_body({"cards": cards(), "can_undo": _undo_depth()}))
        else:
            self._send(404, json_body({"error": "not found"}))

    def do_POST(self) -> None:  # noqa: N802 - http.server naming
        if not host_allowed(self.headers.get("Host", "")):
            self._send(403, json_body({"error": "host not allowed"}))
            return
        path = urlparse(self.path).path
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            length = -1
        if not 0 <= length <= MAX_BODY:
            # A negative or huge length would block the single-threaded server.
            self._send(400, json_body({"error": "bad payload"}))
            return
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(payload, dict):
                raise ValueError("payload")
        except (ValueError, TypeError):
            self._send(400, json_body({"error": "bad payload"}))
            return
        if path == "/api/verdict":
            ok = verdict(str(payload.get("id", "")), str(payload.get("verdict", "")))
            self._send(200 if ok else 409, json_body({"ok": ok, "remaining": len(cards())}))
        elif path == "/api/undo":
            ok = undo()
            self._send(200 if ok else 409, json_body({"ok": ok, "remaining": len(cards())}))
        else:
            self._send(404, json_body({"error": "not found"}))


def make_server(host: str = "127.0.0.1", port: int | None = None) -> http_server.HTTPServer:
    """A loopback-only server for the card stack; tests pass port 0."""
    if port is None:
        try:
            port = int(os.environ.get(ENV_PORT, DEFAULT_PORT))
        except (TypeError, ValueError):
            port = DEFAULT_PORT
        if not 0 <= port <= 65535:
            port = DEFAULT_PORT
    return http_server.HTTPServer((host, port), _Handler)


def main() -> int:
    """Serve the card stack until interrupted."""
    server = make_server()
    host, port = server.server_address[0], server.server_address[1]
    print(f"nebula review: http://{host}:{port}/  (queue: {review_queue.queue_path()})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
