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


def compose_review_png(frame_rgb, diagram: Diagram | None, spot_positions: dict,
                       title: str, subtitle: str = "", half: bool = False) -> Image.Image:
    """frame_rgb: numpy RGB array (full resolution). Returns a Pillow image."""
    frame = Image.fromarray(frame_rgb)
    if frame.height > MAX_HEIGHT:
        w = int(frame.width * MAX_HEIGHT / frame.height)
        frame = frame.resize((w, MAX_HEIGHT), Image.LANCZOS)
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
