"""
exporting.py - picture export: the current video frame and its pitch diagram
side by side in one PNG, with a title strip, for team review.

(CSV export lives in storage.py; .mp4 clip export in video.write_clip.)
"""

from __future__ import annotations

from PIL import Image

from pitch import PilPainter, render_pitch_image
from storage import Diagram

HEADER_H = 64
MAX_HEIGHT = 1080  # 4K frames are scaled down to keep the PNG a sensible size


ARROW_YELLOW, ARROW_CYAN, RING_RED = "#ffd60a", "#00e5ff", "#ff5c5c"


def draw_annotations(img: Image.Image, annotations) -> None:
    """Draw the on-video drawings onto a Pillow image (in place)."""
    if not annotations:
        return
    p = PilPainter(img)
    w, h = img.size
    k = h / 720.0  # line widths are designed for a 720p picture
    for a in annotations:
        x1, y1, x2, y2 = a.x1 * w, a.y1 * h, a.x2 * w, a.y2 * h
        if a.kind == "ring":
            p.circle(x1, y1, 26 * k, outline=RING_RED, width=max(3, 4 * k))
        elif a.kind == "dashed":
            p.line([(x1, y1), (x2, y2)], ARROW_CYAN, max(3, 4 * k), dash=True, arrow=True)
        else:
            p.line([(x1, y1), (x2, y2)], ARROW_YELLOW, max(3, 4 * k), arrow=True)


def compose_review_png(frame_rgb, diagram: Diagram | None, spot_positions: dict,
                       title: str, subtitle: str = "", half: bool = False,
                       annotations=None) -> Image.Image:
    """frame_rgb: numpy RGB array (full resolution). Returns a Pillow image."""
    frame = Image.fromarray(frame_rgb)
    if frame.height > MAX_HEIGHT:
        w = int(frame.width * MAX_HEIGHT / frame.height)
        frame = frame.resize((w, MAX_HEIGHT), Image.LANCZOS)
    draw_annotations(frame, annotations)
    h = frame.height
    pitch = render_pitch_image(diagram, spot_positions, h, half)
    gap = 12
    out = Image.new("RGB", (frame.width + gap + pitch.width, h + HEADER_H), "#111111")
    out.paste(frame, (0, HEADER_H))
    out.paste(pitch, (frame.width + gap, HEADER_H))
    p = PilPainter(out)
    p.text(16, 22, title, "#ffffff", size=26, bold=True, anchor="w")
    if subtitle:
        p.text(16, 50, subtitle, "#ffd60a", size=18, anchor="w")
    p.text(out.width - 16, 22, "SOVEREIGN", "#4da3ff", size=24, bold=True, anchor="e")
    return out
