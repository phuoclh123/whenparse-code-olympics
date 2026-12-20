#!/usr/bin/env python3
"""Render demo.mp4 (~15s) from REAL whenparse output (no mocked text).

Run: python3 scripts/make_video.py   (needs Pillow + ffmpeg; parser needs neither)
Every line shown is captured from an actual subprocess run.
"""
import subprocess, sys, textwrap
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
NOW = ["--now", "2026-12-20T23:35:00Z"]
COMMANDS = [
    ["python3", "whenparse.py", "next friday 5pm Asia/Ho_Chi_Minh", *NOW, "--explain"],
    ["python3", "whenparse.py", "--audit", "examples/deadlines.txt", *NOW],
    ["python3", "-m", "unittest", "discover", "-s", "tests"],
]
W, H, LH, PAD = 1280, 720, 26, 36
FONT = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 19)
BOLD = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 19)
TITLE = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 30)
BG, FG, GREEN, RED, DIM = (13,17,23), (230,237,243), (63,185,80), (248,81,73), (139,148,158)

lines = []
for cmd in COMMANDS:
    lines.append(("$ " + " ".join(f'"{a}"' if " " in a else a for a in cmd), FG, True))
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    for raw in (p.stdout + p.stderr).strip().splitlines():
        for part in textwrap.wrap(raw, 92) or [""]:
            colour = RED if part.startswith(("error:", "REFUSED")) else (
                DIM if part.startswith("  -") else GREEN)
            lines.append((part, colour, False))
    lines.append((f"[exit {p.returncode}]", DIM, False))
    lines.append(("", FG, False))
lines = lines[:-1]

def frame(n):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((PAD, 24), "whenparse - deadlines that refuse to guess", font=TITLE, fill=FG)
    visible = lines[max(0, n - 22):n]
    for i, (text, colour, bold) in enumerate(visible):
        d.text((PAD, 84 + i * LH), text[:96], font=BOLD if bold else FONT, fill=colour)
    return img

tmp = ROOT / ".video_frames"
tmp.mkdir(exist_ok=True)
idx = 0
def emit(img, seconds):
    global idx
    for _ in range(max(1, round(seconds * 10))):
        img.save(tmp / f"f{idx:05d}.png"); idx += 1

emit(frame(0), 0.8)
for i, (_, _, bold) in enumerate(lines, 1):
    emit(frame(i), 0.55 if bold else 0.34)
emit(frame(len(lines)), 2.5)
subprocess.run(["ffmpeg", "-y", "-framerate", "10", "-i", str(tmp / "f%05d.png"),
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                str(ROOT / "demo.mp4")], check=True, capture_output=True)
for f in tmp.glob("*.png"): f.unlink()
tmp.rmdir()
print(f"demo.mp4: {idx/10:.1f}s, {len(lines)} real output lines")
