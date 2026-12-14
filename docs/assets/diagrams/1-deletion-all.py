"""Render the deletion PR overview diagram (1-deletion-all.png)."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/DejaVuSans.ttf",
    "/System/Library/Fonts/" + "Supplemental/Arial.ttf",
    r"C:\Windows\Fonts\arial.ttf",
]
_BOLD_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/Library/Fonts/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/" + "Supplemental/Arial Bold.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
]


def _font(candidates, size):
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


W, H = 1280, 760
img = Image.new("RGB", (W, H), "white")
d = ImageDraw.Draw(img)
title = _font(_BOLD_CANDIDATES, 34)
head = _font(_BOLD_CANDIDATES, 25)
body = _font(_FONT_CANDIDATES, 21)
small = _font(_FONT_CANDIDATES, 19)

d.text((48, 28), "Deletions PR: stacked on workflow-first (#94)", font=title, fill="#111827")

boxes = [
    ("workflow-first  (PR-A; merge #94 first)", ["150 files changed on this branch (net about -6,500 lines), plus this diagram update"], "#e5e7eb"),
    ("1  refactor(nebula)  41 files  +372 / -3,989", ["dead pii_middleware + credentials chain removed", "review queue/UI removed; tests retargeted to Guard"], "#dbeafe"),
    ("2  refactor(aero)  24 files  +220 / -414", ["stale evidence docs, live/ smoke, PNGs removed", "photo verification merged into VERIFICATION.md"], "#dcfce7"),
    ("3  refactor(ci)  82 files  +170 / -2,991", ["site, auto-fix, scaffold systems removed", "stale docs folded into survivors; gates kept"], "#fef3c7"),
]
y = 96
for idx, (name, lines, fill) in enumerate(boxes):
    d.rounded_rectangle([48, y, W - 48, y + 128], radius=18, fill=fill, outline="#374151", width=2)
    d.text((76, y + 18), name, font=head, fill="#111827")
    for i, line in enumerate(lines):
        d.text((76, y + 58 + i * 30), line, font=small, fill="#374151")
    if idx < len(boxes) - 1:
        d.line([W // 2, y + 128, W // 2, y + 156], fill="#374151", width=3)
        d.polygon([(W // 2 - 9, y + 150), (W // 2 + 9, y + 150), (W // 2, y + 166)], fill="#374151")
    y += 156

d.text((48, H - 34), "Guard masking logic and aero bundle kept; merge_gate source list updated.", font=body, fill="#111827")
img.save(Path(__file__).with_name("1-deletion-all.png"))
print("wrote 1-deletion-all.png")
