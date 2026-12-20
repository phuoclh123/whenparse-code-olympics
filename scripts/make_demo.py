#!/usr/bin/env python3
"""Render demo.gif from REAL whenparse output (no mocked terminal text).

Run: python3 scripts/make_demo.py   (needs Pillow; the parser does not)
Every line shown is captured from an actual subprocess run, so the demo
cannot drift from the program's behaviour.
"""
import subprocess, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
NOW = ["--now", "2026-12-20T23:35:00Z"]
COMMANDS = [
    ["python3", "whenparse.py", "next friday 5pm Asia/Ho_Chi_Minh", *NOW, "--explain"],
    ["python3", "whenparse.py", "31/12/2026", *NOW],
    ["python3", "whenparse.py", "2026-11-01 01:30 America/New_York", *NOW],
    ["python3", "whenparse.py", "2026-11-01 01:30 America/New_York", *NOW, "--fold", "later"],
    ["python3", "-m", "unittest", "discover", "-s", "tests"],
]
W, LH, PAD = 980, 21, 18
FONT = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 15)
BOLD = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 15)
BG, FG, GREEN, RED, DIM = (13,17,23), (230,237,243), (63,185,80), (248,81,73), (139,148,158)

lines = []  # (text, colour, bold)
for cmd in COMMANDS:
    shown = "$ " + " ".join(f'"{a}"' if " " in a else a for a in cmd)
    lines.append((shown, FG, True))
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    import textwrap
    for raw in (p.stdout + p.stderr).strip().splitlines():
        raw = "\n  ".join(textwrap.wrap(raw, 104)) if len(raw) > 104 else raw
        colour = RED if raw.startswith("error:") else (DIM if raw.startswith("  -") else GREEN)
        lines.extend((part, colour, False) for part in raw.split(chr(10)))
    lines.append(("", FG, False))
lines = lines[:-1]

def frame(n):
    img = Image.new("RGB", (W, PAD*2 + LH*len(lines)), BG)
    d = ImageDraw.Draw(img)
    for i, (text, colour, bold) in enumerate(lines[:n]):
        d.text((PAD, PAD + i*LH), text[:108], font=BOLD if bold else FONT, fill=colour)
    return img

frames, durations = [], []
for i, (text, _, bold) in enumerate(lines, 1):
    frames.append(frame(i)); durations.append(650 if bold else 420)
frames.append(frame(len(lines))); durations.append(3200)
frames[0].save(ROOT/"demo.gif", save_all=True, append_images=frames[1:],
               duration=durations, loop=0, optimize=True)
print(f"demo.gif: {len(frames)} frames, {len(lines)} real output lines")
