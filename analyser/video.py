"""
video.py - reads frames from a clip with OpenCV, accurate to the frame.

No GUI code here. The player asks for "frame 1234" and gets a picture back.

How it stays fast:
* Reading the NEXT frame is cheap, so stepping forward or playing just reads on.
* Jumping a short way forward "grabs" (decodes without converting) the frames
  in between instead of seeking.
* Jumping elsewhere seeks. A seek has to decode from the previous keyframe,
  which is slow, so...
* ...every frame we decode is kept in a small cache (LRU: least recently used
  frames are thrown away first). When you step BACKWARDS we seek a little
  further back than needed and decode forwards, filling the cache, so the
  next few back-steps are instant.

Some files (e.g. webm with no index) cannot seek at all. We detect that when
the clip opens and fall back to re-opening the file and reading forward,
which is slower but still exact.
"""

from __future__ import annotations

import os
from collections import OrderedDict

# Silence FFmpeg's console chatter (must be set before cv2 is imported).
os.environ.setdefault("OPENCV_FFMPEG_LOGLEVEL", "-8")
os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

FORWARD_GRAB_LIMIT = 90   # read forward instead of seeking if target is this close ahead
BACKFILL = 30             # frames decoded ahead of time when stepping backwards
BACKFILL_SEQUENTIAL = 150  # bigger chunks when the file cannot seek (seeks are expensive)


class VideoError(Exception):
    pass


class VideoSource:
    def __init__(self, path: str, cache_mb: int = 300, display_max_width: int = 1280):
        self.path = str(path)
        self._cap = cv2.VideoCapture(self.path)
        if not self._cap.isOpened():
            raise VideoError(f"Could not open video: {path}")

        self.fps = float(self._cap.get(cv2.CAP_PROP_FPS) or 0)
        if not (1 <= self.fps <= 1000):
            self.fps = 60.0  # PS5 default; only used if the file does not say
        self.width = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.height = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

        # Frames are cached at "display" size (not full 4K) to save memory.
        self.display_width = min(self.width, display_max_width) or display_max_width
        self.display_height = int(round(self.height * self.display_width / max(self.width, 1)))
        frame_bytes = max(self.display_width * self.display_height * 3, 1)
        self.cache_frames = max(16, int(cache_mb * 1024 * 1024 / frame_bytes))
        self._cache: OrderedDict[int, np.ndarray] = OrderedDict()

        self._next = 0  # index of the frame the next cap.read() will return
        self.seek_ok = True

        count = int(self._cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if not (0 < count < 50_000_000):
            # No usable frame count in the file header (seen with some webm):
            # count by reading through once. Such files usually cannot seek.
            count = self._count_frames()
        self.frame_count = count
        if self.frame_count <= 0:
            raise VideoError("The video has no readable frames.")
        self._check_seeking()

    # --- public API -------------------------------------------------------

    @property
    def duration(self) -> float:
        return self.frame_count / self.fps

    def time_of(self, frame: int) -> float:
        return frame / self.fps

    def clamp(self, frame: int) -> int:
        return max(0, min(int(frame), self.frame_count - 1))

    def get_frame(self, index: int) -> np.ndarray:
        """RGB frame at display size (cached). Use this for showing on screen."""
        index = self.clamp(index)
        if index in self._cache:
            self._cache.move_to_end(index)
            return self._cache[index]
        self._decode(index)
        index = self.clamp(index)  # frame_count may have shrunk (see _read_next)
        if index not in self._cache:
            raise VideoError(f"Could not read frame {index}")
        return self._cache[index]

    def get_full_frame(self, index: int) -> np.ndarray:
        """BGR frame at FULL resolution (not cached). Use for PNG export."""
        index = self.clamp(index)
        frame = self._decode(index)
        if frame is None:
            raise VideoError(f"Could not read frame {index}")
        return frame

    def close(self):
        if self._cap is not None:
            self._cap.release()
            self._cap = None
        self._cache.clear()

    # --- internals --------------------------------------------------------

    def _count_frames(self) -> int:
        n = 0
        while self._cap.grab():
            n += 1
        self._reopen()
        return n

    def _reopen(self):
        self._cap.release()
        self._cap = cv2.VideoCapture(self.path)
        self._next = 0

    def _check_seeking(self):
        """Try one real seek. If the decoder does not move, use sequential mode.

        On files without an index OpenCV accepts the seek but silently stays
        at frame 0, so we check where it says it is afterwards.
        """
        target = self.frame_count // 2
        if target < 2:
            return
        self._cap.set(cv2.CAP_PROP_POS_FRAMES, target)
        pos = self._cap.get(cv2.CAP_PROP_POS_FRAMES)
        if abs(pos - target) > 0.5 or not self._cap.grab():
            self.seek_ok = False
        self._reopen()

    def _seek(self, index: int):
        if self.seek_ok:
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, index)
            if abs(self._cap.get(cv2.CAP_PROP_POS_FRAMES) - index) <= 0.5:
                self._next = index
                return
            self.seek_ok = False  # the seek did not take: fall back for good
            self._reopen()
        if index < self._next:
            self._reopen()
        while self._next < index and self._cap.grab():
            self._next += 1

    def _store(self, index: int, bgr: np.ndarray):
        if bgr.shape[1] != self.display_width:
            small = cv2.resize(bgr, (self.display_width, self.display_height),
                               interpolation=cv2.INTER_AREA)
        else:
            small = bgr
        self._cache[index] = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        self._cache.move_to_end(index)
        while len(self._cache) > self.cache_frames:
            self._cache.popitem(last=False)

    def _read_next(self):
        """Read the frame at self._next. Returns BGR, or None if nothing came back."""
        ok, frame = self._cap.read()
        if not ok or frame is None:
            return None
        idx = self._next
        self._next += 1
        self._store(idx, frame)
        return frame

    def _decode(self, index: int, _depth: int = 0):
        """Position the decoder and read `index`, caching frames on the way."""
        seeked = False
        if index == self._next:
            pass
        elif self._next < index <= self._next + FORWARD_GRAB_LIMIT:
            while self._next < index:
                if not self._cap.grab():
                    break
                self._next += 1
        else:
            seeked = True
            behind = self._next - index
            window = BACKFILL if self.seek_ok else BACKFILL_SEQUENTIAL
            if 0 < behind <= FORWARD_GRAB_LIMIT + 1:
                # Stepping backwards: start earlier so the next steps are cached.
                start = max(0, index - window)
                while start < index and start in self._cache:
                    start += 1  # don't redo frames we already have
                self._seek(start)
                while self._next < index:
                    if self._read_next() is None:
                        break
            else:
                self._seek(index)

        frame = self._read_next() if self._next == index else None
        if frame is None and seeked and self.seek_ok:
            # The seek misbehaved (odd file): retry once, reading forward from the start.
            self.seek_ok = False
            self._reopen()
            self._seek(index)
            frame = self._read_next() if self._next == index else None
            if frame is None:
                # Still nothing: the seek was fine, we just asked past the real end.
                self.seek_ok = True
        if frame is None:
            # Nothing there: the header over-estimated the length, so the real
            # end of the clip is earlier. Shrink and return the last real frame.
            real_end = min(self._next, index)
            if 0 < real_end < self.frame_count and _depth < 3:
                self.frame_count = real_end
                return self._decode(real_end - 1, _depth + 1)
        return frame


def write_clip(src_path: str, out_path: str, start: int, end: int,
               progress=None, cancel=None) -> int:
    """Copy frames start..end (inclusive) into a new .mp4 using OpenCV.

    Uses its own VideoCapture so it can run in a background thread without
    disturbing the player. No audio (OpenCV only handles pictures).
    Returns the number of frames written.
    """
    src = VideoSource(src_path, cache_mb=16)
    try:
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(out_path, fourcc, src.fps, (src.width, src.height))
        if not writer.isOpened():
            raise VideoError(f"Could not create {out_path}")
        written = 0
        total = max(1, end - start + 1)
        try:
            for i in range(start, end + 1):
                if cancel and cancel():
                    break
                frame = src.get_full_frame(i)
                writer.write(frame)
                written += 1
                if progress and written % 10 == 0:
                    progress(written / total)
        finally:
            writer.release()
        return written
    finally:
        src.close()
