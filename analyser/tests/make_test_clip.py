"""
Make a synthetic test clip, so the app can be tried without a PS5 recording.

Every frame shows its own frame number, written as text and as a row of
black/white blocks (a binary code). The automated tests read the blocks back
to prove that seeking lands on exactly the right frame.

    python tests/make_test_clip.py                 # -> test_clip.mp4 (needs nothing extra)
    python tests/make_test_clip.py out.webm        # webm needs ffmpeg on PATH
    python tests/make_test_clip.py out.mp4 --ffmpeg --seconds 20 --fps 60

With --ffmpeg (or any .webm), frames are piped to ffmpeg and encoded with
keyframes every 2 seconds (and B-frames for H.264), like a real PS5 clip.
That is the hard case for frame-accurate seeking.
"""

import argparse
import shutil
import subprocess
import sys

import cv2
import numpy as np

BITS = 16
BLOCK = 40  # pixel size of each code block


def draw_frame(i: int, w: int, h: int, fps: float) -> np.ndarray:
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = (40, 120, 40)  # green "pitch"
    # a dot that moves so playback looks like something is happening
    t = i / fps
    cx = int(w / 2 + (w / 3) * np.sin(t))
    cy = int(h / 2 + (h / 4) * np.cos(t * 1.3))
    cv2.circle(img, (cx, cy), 18, (255, 255, 255), -1)
    cv2.putText(img, f"frame {i}", (40, h - 60), cv2.FONT_HERSHEY_SIMPLEX, 2.0,
                (255, 255, 255), 4, cv2.LINE_AA)
    cv2.putText(img, f"{t:7.3f}s", (40, h - 140), cv2.FONT_HERSHEY_SIMPLEX, 1.4,
                (230, 230, 230), 3, cv2.LINE_AA)
    # binary code of the frame number along the top
    for b in range(BITS):
        on = (i >> b) & 1
        x0 = 20 + b * BLOCK
        img[20:20 + BLOCK, x0:x0 + BLOCK] = 255 if on else 0
    return img


def read_code(frame_bgr: np.ndarray) -> int:
    """Read the frame number back out of the blocks (used by the tests).

    Works on any resized copy of the frame as long as it was scaled
    proportionally from the original width given by ``frame_bgr.shape``.
    """
    h, w = frame_bgr.shape[:2]
    scale = w / CODE_SOURCE_WIDTH
    gray = frame_bgr if frame_bgr.ndim == 2 else frame_bgr.mean(axis=2)
    value = 0
    for b in range(BITS):
        cx = int((20 + b * BLOCK + BLOCK / 2) * scale)
        cy = int((20 + BLOCK / 2) * scale)
        if gray[cy, cx] > 127:
            value |= 1 << b
    return value


CODE_SOURCE_WIDTH = 1280  # the width clips are generated at (see main)


def write_with_opencv(path, n, w, h, fps):
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    if not writer.isOpened():
        sys.exit("OpenCV could not create the video file")
    for i in range(n):
        writer.write(draw_frame(i, w, h, fps))
    writer.release()


def write_with_ffmpeg(path, n, w, h, fps):
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not found on PATH (needed for .webm / --ffmpeg)")
    gop = str(int(fps * 2))
    if path.lower().endswith(".webm"):
        codec = ["-c:v", "libvpx-vp9", "-b:v", "2M", "-g", gop, "-deadline", "realtime",
                 "-cpu-used", "8"]
    else:
        codec = ["-c:v", "libx264", "-preset", "veryfast", "-g", gop, "-bf", "2",
                 "-pix_fmt", "yuv420p"]
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
           "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", *codec, path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for i in range(n):
        proc.stdin.write(draw_frame(i, w, h, fps).tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        sys.exit("ffmpeg failed")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("out", nargs="?", default="test_clip.mp4")
    ap.add_argument("--seconds", type=float, default=10)
    ap.add_argument("--fps", type=float, default=60)
    ap.add_argument("--ffmpeg", action="store_true", help="encode with ffmpeg (H.264 / VP9)")
    args = ap.parse_args()
    w, h = CODE_SOURCE_WIDTH, 720
    n = int(args.seconds * args.fps)
    if args.ffmpeg or args.out.lower().endswith(".webm"):
        write_with_ffmpeg(args.out, n, w, h, args.fps)
    else:
        write_with_opencv(args.out, n, w, h, args.fps)
    print(f"wrote {args.out}: {n} frames, {w}x{h} @ {args.fps} fps")


if __name__ == "__main__":
    main()
