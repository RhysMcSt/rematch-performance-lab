"""
Tests for video.py: every frame we ask for must be exactly that frame.

Run from the analyser folder:   python -m unittest discover tests
The .webm / ffmpeg cases are skipped if ffmpeg is not installed.
"""

import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import make_test_clip as mk  # noqa: E402
from video import VideoSource, write_clip  # noqa: E402

N_FRAMES = 300
FPS = 60
HAVE_FFMPEG = shutil.which("ffmpeg") is not None


def make(path, ffmpeg=False):
    w, h = mk.CODE_SOURCE_WIDTH, 720
    if ffmpeg or path.endswith(".webm"):
        mk.write_with_ffmpeg(path, N_FRAMES, w, h, FPS)
    else:
        mk.write_with_opencv(path, N_FRAMES, w, h, FPS)


class VideoAccuracyMixin:
    path = None

    def code(self, src, i):
        return mk.read_code(src.get_frame(i))

    def test_metadata(self):
        src = VideoSource(self.path)
        self.assertEqual(src.frame_count, N_FRAMES)
        self.assertAlmostEqual(src.fps, FPS, places=2)
        src.close()

    def test_step_forward_and_back(self):
        src = VideoSource(self.path)
        for i in range(0, 80):
            self.assertEqual(self.code(src, i), i)
        for i in range(200, 100, -1):  # stepping backwards (uses backfill)
            self.assertEqual(self.code(src, i), i)
        src.close()

    def test_random_jumps(self):
        src = VideoSource(self.path)
        rng = random.Random(42)
        targets = [0, N_FRAMES - 1, 119, 120, 121, 1, N_FRAMES - 2] + \
            [rng.randrange(N_FRAMES) for _ in range(60)]
        for t in targets:
            self.assertEqual(self.code(src, t), t, f"jump to {t}")
        src.close()

    def test_tiny_cache_still_correct(self):
        src = VideoSource(self.path, cache_mb=1)
        for t in [250, 249, 10, 248, 11, 12, 299, 0]:
            self.assertEqual(self.code(src, t), t)
        src.close()

    def test_full_frame_and_clamp(self):
        src = VideoSource(self.path)
        f = src.get_full_frame(77)
        self.assertEqual(f.shape[1], src.width)
        self.assertEqual(mk.read_code(f), 77)
        self.assertEqual(self.code(src, 10_000), N_FRAMES - 1)  # past the end -> last
        self.assertEqual(self.code(src, -5), 0)
        src.close()


class TestOpenCVMp4(VideoAccuracyMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.path = os.path.join(cls.tmp, "clip.mp4")
        make(cls.path)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_write_clip(self):
        out = os.path.join(self.tmp, "cut.mp4")
        n = write_clip(self.path, out, 100, 159)
        self.assertEqual(n, 60)
        cut = VideoSource(out)
        self.assertEqual(cut.frame_count, 60)
        self.assertEqual(mk.read_code(cut.get_frame(0)), 100)
        self.assertEqual(mk.read_code(cut.get_frame(59)), 159)
        cut.close()


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class TestH264WithBFrames(VideoAccuracyMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.path = os.path.join(cls.tmp, "clip_h264.mp4")
        make(cls.path, ffmpeg=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class TestWebmVP9(VideoAccuracyMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.path = os.path.join(cls.tmp, "clip.webm")
        make(cls.path)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class TestUnseekableWebm(VideoAccuracyMixin, unittest.TestCase):
    """A 'live' webm has no index or duration: OpenCV cannot seek in it."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        normal = os.path.join(cls.tmp, "normal.webm")
        make(normal)
        cls.path = os.path.join(cls.tmp, "live.webm")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", normal, "-c", "copy",
                        "-live", "1", "-f", "webm", cls.path], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_detected_as_unseekable(self):
        src = VideoSource(self.path)
        self.assertFalse(src.seek_ok)
        src.close()


if __name__ == "__main__":
    unittest.main()
