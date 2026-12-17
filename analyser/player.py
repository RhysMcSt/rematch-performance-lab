"""
player.py - the video panel: picture, timeline (scrub bar) and transport buttons.

The panel does not know about plays or pitch diagrams. It shows frames and
tells the app "the current frame is now N" through the on_frame_change
callback. The app draws its markers on the timeline with Timeline.set_marks().
"""

from __future__ import annotations

import time
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk

from storage import format_time
from video import VideoSource

SPEEDS = (0.25, 0.5, 1.0)

# Colours used for play types on the timeline (and in the plays list).
PLAY_COLOURS = {
    "Tiki-taka": "#2ecc71",
    "Missile": "#ff8c1a",
    "Counter": "#a66bff",
    "Other": "#9aa0a6",
}
EXTRA_COLOURS = ["#1abc9c", "#e84393", "#f1c40f", "#00a8ff", "#c0392b"]


def play_colour(play_type: str) -> str:
    if play_type in PLAY_COLOURS:
        return PLAY_COLOURS[play_type]
    if not play_type:
        return "#777777"
    return EXTRA_COLOURS[sum(map(ord, play_type)) % len(EXTRA_COLOURS)]


class Timeline(tk.Canvas):
    """A scrub bar that also shows plays, bookmarks, diagrams and in/out points.

    Rows from top to bottom:  bookmarks (yellow) | track + playhead |
    plays (coloured by type) | diagrams (blue dots) and pending in/out (cyan).
    """

    PAD = 12
    HEIGHT = 58

    def __init__(self, master, on_seek, **kw):
        super().__init__(master, height=self.HEIGHT, bg="#1e1e1e", highlightthickness=0,
                         takefocus=0, **kw)
        self.on_seek = on_seek
        self.total = 1
        self.current = 0
        self.plays: list[tuple[int, int, str, str]] = []   # (start, end, colour, label)
        self.bookmarks: list[tuple[int, str]] = []         # (frame, label)
        self.diagrams: list[int] = []
        self.in_out: tuple[int | None, int | None] = (None, None)
        self._hover_text = ""
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<ButtonPress-1>", self._on_mouse)
        self.bind("<B1-Motion>", self._on_mouse)
        self.bind("<Motion>", self._on_hover)
        self.bind("<Leave>", lambda e: self._set_hover(""))

    # frame <-> x pixel
    def _x(self, frame: int) -> float:
        w = max(self.winfo_width() - 2 * self.PAD, 1)
        return self.PAD + w * frame / max(self.total - 1, 1)

    def _frame_at(self, x: float) -> int:
        w = max(self.winfo_width() - 2 * self.PAD, 1)
        f = round((x - self.PAD) / w * max(self.total - 1, 1))
        return max(0, min(self.total - 1, f))

    def set_total(self, total: int):
        self.total = max(1, total)
        self.redraw()

    def set_current(self, frame: int):
        self.current = frame
        self._draw_playhead()

    def set_marks(self, plays=None, bookmarks=None, diagrams=None, in_out=None):
        if plays is not None:
            self.plays = plays
        if bookmarks is not None:
            self.bookmarks = bookmarks
        if diagrams is not None:
            self.diagrams = diagrams
        if in_out is not None:
            self.in_out = in_out
        self.redraw()

    def redraw(self):
        self.delete("all")
        w = self.winfo_width()
        # track
        self.create_rectangle(self.PAD, 21, w - self.PAD, 29, fill="#444", outline="")
        # plays
        for s, e, colour, _label in self.plays:
            x0, x1 = self._x(s), max(self._x(e), self._x(s) + 2)
            self.create_rectangle(x0, 33, x1, 42, fill=colour, outline="")
        # bookmarks: little downward triangles
        for f, _label in self.bookmarks:
            x = self._x(f)
            self.create_polygon(x - 5, 5, x + 5, 5, x, 16, fill="#ffd60a", outline="")
        # diagrams: small blue dots
        for f in self.diagrams:
            x = self._x(f)
            self.create_oval(x - 3, 46, x + 3, 52, fill="#4da3ff", outline="")
        # pending in / out points
        i, o = self.in_out
        if i is not None and o is not None:
            a, b = sorted((i, o))
            self.create_rectangle(self._x(a), 33, self._x(b), 42, outline="#00e5ff", width=2)
        for f, txt in ((i, "I"), (o, "O")):
            if f is not None:
                x = self._x(f)
                self.create_line(x, 18, x, 44, fill="#00e5ff", width=2)
                self.create_text(x, 51, text=txt, fill="#00e5ff", font=("TkDefaultFont", 8, "bold"))
        self._draw_playhead()
        if self._hover_text:
            self._draw_hover()

    def _draw_playhead(self):
        self.delete("playhead")
        x = self._x(self.current)
        self.create_rectangle(self.PAD, 21, x, 29, fill="#d64541", outline="", tags="playhead")
        self.create_line(x, 2, x, self.HEIGHT - 2, fill="#ff5c5c", width=2, tags="playhead")
        self.create_oval(x - 6, 19, x + 6, 31, fill="#ff5c5c", outline="white", tags="playhead")

    def _on_mouse(self, event):
        self.on_seek(self._frame_at(event.x))

    def _on_hover(self, event):
        text = ""
        for f, label in self.bookmarks:
            if abs(self._x(f) - event.x) <= 5 and event.y < 20:
                text = f"{label}  ({format_time(f / self._fps())})" if self._fps() else label
        if not text:
            for s, e, _c, label in self.plays:
                if self._x(s) - 2 <= event.x <= self._x(e) + 2 and 31 <= event.y <= 44:
                    text = label
        self._set_hover(text, event.x)

    def _fps(self):
        return getattr(self, "fps", 0)

    def _set_hover(self, text, x=0):
        self._hover_text, self._hover_x = text, x
        self.delete("hover")
        if text:
            self._draw_hover()

    def _draw_hover(self):
        w = self.winfo_width()
        x = min(max(self._hover_x, 60), w - 60)
        t = self.create_text(x, 51, text=self._hover_text, fill="white", tags="hover",
                             font=("TkDefaultFont", 9))
        bx = self.bbox(t)
        if bx:
            r = self.create_rectangle(bx[0] - 4, bx[1] - 1, bx[2] + 4, bx[3] + 1,
                                      fill="#000", outline="#888", tags="hover")
            self.tag_lower(r, t)


class PlayerPanel(ttk.Frame):
    """Video picture + info line + timeline + transport controls."""

    def __init__(self, master, on_frame_change=None):
        super().__init__(master)
        self.on_frame_change = on_frame_change or (lambda f: None)
        self.source: VideoSource | None = None
        self.current = 0
        self.playing = False
        self.speed = tk.DoubleVar(value=1.0)
        self._photo = None           # keep a reference or Tk shows nothing
        self._pending_seek = None
        self._play_after = None
        self._resize_after = None
        self.overlay_text = ""

        # --- picture ---
        self.canvas = tk.Canvas(self, bg="black", highlightthickness=0, takefocus=1)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._on_resize)
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Button-3>", self._right_click)
        # The app fills these in: what to draw, and what to do with new drawings.
        self.annotations_for = lambda frame: []
        self.on_annotate = lambda kind, x1, y1, x2, y2: None
        self.on_annotation_delete = lambda ann_id: None
        self.on_annotations_clear = lambda: None
        self.draw_mode = tk.BooleanVar(value=False)
        self._img_box = (0, 0, 1, 1)  # where the picture sits on the canvas: x, y, w, h
        self._ann_drag = None
        self._image_item = self.canvas.create_image(0, 0, anchor="center")
        self._overlay_item = self.canvas.create_text(
            10, 10, anchor="nw", fill="#ffd60a", font=("TkDefaultFont", 12, "bold"))
        self._empty_item = self.canvas.create_text(
            0, 0, text="Open a clip:  File > Open video…  (Ctrl+O)",
            fill="#aaaaaa", font=("TkDefaultFont", 14))

        # --- info line ---
        info_row = ttk.Frame(self)
        info_row.pack(fill="x", padx=6, pady=(4, 0))
        self.info = ttk.Label(info_row, text="No clip loaded", anchor="w",
                              font=("TkFixedFont", 11))
        self.info.pack(side="left")
        self.extra_bar = ttk.Frame(info_row)   # draw-on-video controls live on this row
        self.extra_bar.pack(side="right")

        # --- timeline ---
        self.timeline = Timeline(self, on_seek=self.request_seek)
        self.timeline.pack(fill="x", padx=4, pady=4)

        # --- buttons ---
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=4, pady=(0, 4))

        def btn(text, cmd, tip_width=None):
            b = ttk.Button(bar, text=text, command=cmd, takefocus=0, width=tip_width)
            b.pack(side="left", padx=1)
            return b

        btn("⏮ Home", lambda: self.goto(0))
        btn("−10", lambda: self.step(-10), 4)
        btn("−1", lambda: self.step(-1), 3)
        self.play_btn = btn("▶ Play", self.toggle_play, 8)
        btn("+1", lambda: self.step(1), 3)
        btn("+10", lambda: self.step(10), 4)
        btn("End ⏭", lambda: self.goto(10**9))
        ttk.Label(bar, text="   Speed:").pack(side="left")
        for s in SPEEDS:
            ttk.Radiobutton(bar, text=f"{s:g}x", value=s, variable=self.speed,
                            command=self._speed_changed, takefocus=0).pack(side="left")
        ttk.Checkbutton(self.extra_bar, text="✏ Draw on video (D)", variable=self.draw_mode,
                        command=self._draw_mode_changed, takefocus=0).pack(side="left", padx=4)
        ttk.Button(self.extra_bar, text="Clear drawings", takefocus=0,
                   command=lambda: self.on_annotations_clear()).pack(side="left")

    # --- loading -----------------------------------------------------------

    def load(self, source: VideoSource, start_frame: int = 0):
        self.pause()
        if self.source is not None:
            self.source.close()
        self.source = source
        self.timeline.fps = source.fps
        self.timeline.set_total(source.frame_count)
        self.canvas.itemconfigure(self._empty_item, state="hidden")
        self.goto(start_frame, force=True)

    def unload(self):
        self.pause()
        if self.source is not None:
            self.source.close()
        self.source = None

    # --- navigation --------------------------------------------------------

    def goto(self, frame: int, force: bool = False):
        """Show a frame. Everything that moves the playhead ends up here."""
        if self.source is None:
            return
        frame = self.source.clamp(frame)
        if frame == self.current and not force and self._photo is not None:
            return
        self.current = frame
        self._show(frame)
        # the source may have discovered the clip is shorter than its header said
        if self.timeline.total != self.source.frame_count:
            self.timeline.set_total(self.source.frame_count)
            self.current = self.source.clamp(self.current)
        self.timeline.set_current(self.current)
        self._update_info()
        self.on_frame_change(self.current)

    def step(self, n: int):
        self.pause()
        self.goto(self.current + n)

    def request_seek(self, frame: int):
        """Used while dragging the timeline: only the latest position is drawn,
        so a fast drag never queues up dozens of slow seeks."""
        self.pause()
        self._pending_seek = frame
        self.timeline.set_current(frame)
        if not getattr(self, "_seek_scheduled", False):
            self._seek_scheduled = True
            self.after_idle(self._do_pending_seek)

    def _do_pending_seek(self):
        self._seek_scheduled = False
        if self._pending_seek is not None:
            f, self._pending_seek = self._pending_seek, None
            self.goto(f)

    # --- playback ----------------------------------------------------------

    def toggle_play(self):
        if self.playing:
            self.pause()
        else:
            self.play()

    def play(self):
        if self.source is None or self.playing:
            return
        if self.current >= self.source.frame_count - 1:
            self.goto(0)
        self.playing = True
        self.play_btn.configure(text="⏸ Pause")
        self._reset_clock()
        self._tick()

    def pause(self):
        self.playing = False
        if self._play_after is not None:
            self.after_cancel(self._play_after)
            self._play_after = None
        if hasattr(self, "play_btn"):
            self.play_btn.configure(text="▶ Play")

    def _reset_clock(self):
        self._clock_start = time.perf_counter()
        self._clock_frame = self.current

    def _speed_changed(self):
        if self.playing:
            self._reset_clock()
        self._update_info()

    def _tick(self):
        """Called repeatedly while playing. Works out which frame *should* be on
        screen from the real clock, so if drawing is slow we skip frames instead
        of drifting into slow motion."""
        if not self.playing or self.source is None:
            return
        elapsed = time.perf_counter() - self._clock_start
        target = self._clock_frame + int(elapsed * self.source.fps * self.speed.get())
        last = self.source.frame_count - 1
        if target >= last:
            self.goto(last)
            self.pause()
            return
        if target != self.current:
            self.goto(target)
        frame_ms = 1000.0 / (self.source.fps * self.speed.get())
        self._play_after = self.after(max(1, int(frame_ms / 2)), self._tick)

    # --- drawing -----------------------------------------------------------

    def _show(self, frame: int):
        rgb = self.source.get_frame(frame)
        cw, ch = max(self.canvas.winfo_width(), 2), max(self.canvas.winfo_height(), 2)
        h, w = rgb.shape[:2]
        scale = min(cw / w, ch / h)
        size = (max(1, int(w * scale)), max(1, int(h * scale)))
        img = Image.fromarray(rgb)
        if size != (w, h):
            img = img.resize(size, Image.BILINEAR)
        self._photo = ImageTk.PhotoImage(img)
        self.canvas.itemconfigure(self._image_item, image=self._photo)
        self.canvas.coords(self._image_item, cw / 2, ch / 2)
        self._img_box = ((cw - size[0]) / 2, (ch - size[1]) / 2, size[0], size[1])
        self.canvas.itemconfigure(self._overlay_item, text=self.overlay_text)
        self.redraw_annotations()
        self.canvas.tag_raise(self._overlay_item)

    # --- drawings on the video (review arrows) ---------------------------------

    ARROW = "#ffd60a"   # solid arrow
    DASHED = "#00e5ff"  # dashed arrow
    RING = "#ff5c5c"    # circle highlight

    def _to_canvas(self, nx, ny):
        x0, y0, w, h = self._img_box
        return x0 + nx * w, y0 + ny * h

    def _to_norm(self, x, y):
        x0, y0, w, h = self._img_box
        return (min(max((x - x0) / max(w, 1), 0.0), 1.0), min(max((y - y0) / max(h, 1), 0.0), 1.0))

    def _draw_shape(self, kind, x1, y1, x2, y2, tag="ann"):
        c = self.canvas
        if kind == "ring":
            r = 26
            c.create_oval(x1 - r, y1 - r, x1 + r, y1 + r, outline=self.RING, width=4, tags=tag)
        else:
            c.create_line(x1, y1, x2, y2, fill=self.DASHED if kind == "dashed" else self.ARROW,
                          width=4, arrow="last", arrowshape=(18, 22, 8), capstyle="round",
                          dash=(10, 7) if kind == "dashed" else (), tags=tag)

    def redraw_annotations(self):
        self.canvas.delete("ann")
        if self.source is None:
            return
        for a in self.annotations_for(self.current):
            (x1, y1), (x2, y2) = self._to_canvas(a.x1, a.y1), self._to_canvas(a.x2, a.y2)
            self._draw_shape(a.kind, x1, y1, x2, y2)
        self.canvas.tag_raise(self._overlay_item)

    def set_draw_mode(self, on: bool):
        self.draw_mode.set(on)
        self._draw_mode_changed()

    def _draw_mode_changed(self):
        self.canvas.configure(cursor="crosshair" if self.draw_mode.get() else "")
        if self.draw_mode.get():
            self.pause()
        self.canvas.focus_set()

    def _press(self, e):
        self.canvas.focus_set()
        if self.source is None or not self.draw_mode.get():
            return
        self.pause()
        # Ctrl (or Alt / Option) held = dashed arrow; plain drag = solid arrow
        dashed = bool(e.state & 0x4 or e.state & 0x8 or e.state & 0x20000)
        self._ann_drag = {"x0": e.x, "y0": e.y, "kind": "dashed" if dashed else "arrow"}

    def _motion(self, e):
        d = self._ann_drag
        if d is None:
            return
        self.canvas.delete("ann_live")
        if abs(e.x - d["x0"]) + abs(e.y - d["y0"]) >= 6:
            self._draw_shape(d["kind"], d["x0"], d["y0"], e.x, e.y, tag="ann_live")

    def _release(self, e):
        d, self._ann_drag = self._ann_drag, None
        if d is None:
            return
        self.canvas.delete("ann_live")
        nx0, ny0 = self._to_norm(d["x0"], d["y0"])
        if abs(e.x - d["x0"]) + abs(e.y - d["y0"]) < 6:      # a click, not a drag: ring
            self.on_annotate("ring", nx0, ny0, nx0, ny0)
        else:
            nx1, ny1 = self._to_norm(e.x, e.y)
            self.on_annotate(d["kind"], nx0, ny0, nx1, ny1)

    def _right_click(self, e):
        """Right-click a drawing to delete it."""
        for a in reversed(self.annotations_for(self.current)):
            (x1, y1), (x2, y2) = self._to_canvas(a.x1, a.y1), self._to_canvas(a.x2, a.y2)
            if a.kind == "ring":
                hit = ((e.x - x1) ** 2 + (e.y - y1) ** 2) ** 0.5 <= 32
            else:
                hit = _dist_to_segment(e.x, e.y, x1, y1, x2, y2) <= 10
            if hit:
                self.on_annotation_delete(a.id)
                return

    def set_overlay(self, text: str):
        self.overlay_text = text
        self.canvas.itemconfigure(self._overlay_item, text=text)

    def _on_resize(self, _event):
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.canvas.coords(self._empty_item, cw / 2, ch / 2)
        if self._resize_after is not None:
            self.after_cancel(self._resize_after)
        self._resize_after = self.after(60, self._redraw_after_resize)

    def _redraw_after_resize(self):
        self._resize_after = None
        if self.source is not None:
            self._show(self.current)

    def _update_info(self):
        s = self.source
        if s is None:
            self.info.configure(text="No clip loaded")
            return
        t = format_time(s.time_of(self.current))
        total = format_time(s.duration)
        self.info.configure(
            text=f"Frame {self.current} / {s.frame_count - 1}   "
                 f"{t} / {total}   {s.fps:.0f} fps"
                 + ("" if s.seek_ok else "   (slow-seek file)"))


def _dist_to_segment(px, py, x1, y1, x2, y2) -> float:
    dx, dy = x2 - x1, y2 - y1
    if dx == dy == 0:
        return ((px - x1) ** 2 + (py - y1) ** 2) ** 0.5
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
    return ((px - (x1 + t * dx)) ** 2 + (py - (y1 + t * dy)) ** 2) ** 0.5
