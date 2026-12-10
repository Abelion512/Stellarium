from PIL import Image, ImageDraw
import math
import os

from _font import BOLD, REG, font

# Regenerates docs/assets/diagrams/review-queue-flow.png.
# Needs Pillow >= 10.1 (pip install 'pillow>=10.1'). Run from anywhere:
# python3 docs/flows/review-queue-flow.py

out = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "diagrams", "review-queue-flow.png"))
W, H = 1520, 740
im = Image.new("RGB", (W, H), "#0f1420")
d = ImageDraw.Draw(im)
t = font(BOLD, 34); b = font(BOLD, 21); s = font(REG, 18)
G = "#9fb0cc"
d.text((40, 24), "How it works: the nebula review queue", font=t, fill="#ffffff")
d.text((40, 72), "Every masked candidate is written once to a bounded local file. Nothing reads it yet: there is no UI and no verdict path in this revision.", font=s, fill=G)


def box(x, y, w, h, title, lines, border="#3b82f6"):
    d.rounded_rectangle([x, y, x + w, y + h], 14, outline=border, width=3, fill="#161d2e")
    d.text((x + 18, y + 14), title, font=b, fill="#ffffff")
    for i, ln in enumerate(lines):
        d.text((x + 18, y + 50 + i * 26), ln, font=s, fill=G)


def arrow(x1, y1, x2, y2):
    d.line([x1, y1, x2, y2], fill="#64748b", width=3)
    ang = math.atan2(y2 - y1, x2 - x1)
    L = 12
    for da in (math.radians(150), math.radians(-150)):
        d.line([x2, y2, x2 + L * math.cos(ang + da), y2 + L * math.sin(ang + da)], fill="#64748b", width=3)


box(50, 180, 400, 200, "1. spans() keeps the rule", [
    "A match now carries (start, end,",
    "kind, rule): email, phone,",
    "path, field_name, token_shape,",
    "cli_flag, auth_header, ...",
    "The rule used to be thrown away.",
], "#3b82f6")

box(520, 180, 400, 200, "2. text() records first", [
    "record(): kind, rule, span,",
    "one line of context with the",
    "other candidates on that line",
    "replaced by [HG], the field",
    "name, and the session nonce.",
], "#a855f7")

box(990, 110, 480, 190, "3a. queue.jsonl, 0600 in 0700", [
    "200 records / 512 KiB hard caps.",
    "Dedupe by rule + sha256(value).",
    "At a cap the candidate is dropped,",
    "never written over an older one.",
], "#22c55e")

box(990, 330, 480, 190, "3b. masking is unchanged", [
    "The value still becomes a <HG:...>",
    "token in process memory. The queue",
    "never decides whether a request",
    "goes out; a write failure drops the",
    "record and masking proceeds.",
], "#38bdf8")

box(50, 470, 400, 190, "4. purge", [
    "purge(id) drops one record,",
    "the verdict hook for step 2.",
    "purge_session(nonce) runs from",
    "on_session_end, so nothing is left",
    "to review once the map is gone.",
], "#ef4444")

box(520, 470, 400, 190, "step 2, not in this PR", [
    "A card stack reads the queue:",
    "span, one context line, the rule",
    "as the system's guess, swipe and",
    "undo. No reader exists yet, so a",
    "record changes no decision today.",
], "#64748b")

arrow(450, 280, 520, 280)
arrow(920, 280, 990, 205)
arrow(920, 280, 990, 425)
arrow(280, 380, 280, 470)
arrow(450, 565, 520, 565)

d.text((50, 690), "Boundary: the queue is the only place this plugin writes sensitive text to disk. It is not a restore map, no token resolves from it, and the guard never reads it back.",
       font=s, fill="#e2e8f0")

os.makedirs(os.path.dirname(out), exist_ok=True)
im.save(out)
print(out)
