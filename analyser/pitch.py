"""
pitch.py - the top-down pitch diagram.

Three parts:
1. Painters: tiny drawing back-ends with the same methods (line, circle, ...).
   TkPainter draws on the screen; PilPainter draws into a PNG image. The pitch
   is drawn by ONE function using whichever painter it is given, so the
   exported PNG looks exactly like the screen.
2. draw_pitch() / draw_diagram(): the pitch lines, missile spots, markers, arrows.
3. PitchPanel: the Tk widget you click on, with its toolbar.

Pitch maths is done in metres on a standard 105 x 68 m pitch (Rematch's pitch
has the same markings; only the proportions matter). Stored positions are
normalised 0..1 - see storage.py.
"""

from __future__ import annotations

import math
import sys
import tkinter as tk
from tkinter import simpledialog, ttk

from PIL import Image, ImageDraw, ImageFont

from storage import Arrow, Diagram, Marker, initials_for

# --- Pitch dimensions (metres) ----------------------------------------------
LENGTH, WIDTH = 105.0, 68.0
BOX_DEPTH, BOX_WIDTH = 16.5, 40.32
GOAL_AREA_DEPTH, GOAL_AREA_WIDTH = 5.5, 18.32
SPOT_DIST = 11.0
CIRCLE_R = 9.15
GOAL_WIDTH, GOAL_DEPTH = 7.32, 2.0
MARGIN = 4.0  # grass drawn around the pitch, in metres

# --- Colours ----------------------------------------------------------------
GRASS_OUT = "#1f5a2a"
GRASS_A, GRASS_B = "#2f7d3a", "#2a7235"
LINE = "#e8f5e9"
SPOT_COLOUR = "#ffb347"
TEAM_FILL = {"ours": "#1f6feb", "opp": "#e5484d", "ball": "#ffffff"}
TEAM_TEXT = {"ours": "#ffffff", "opp": "#ffffff", "ball": "#000000"}
ARROW_COLOUR = {"ours": "#9ccbff", "opp": "#ffb0b0", "pass": "#ffffff", "run": "#ffe066"}
GHOST = "#9fbfa3"


# =============================================================================
# 1. Painters
# =============================================================================

class TkPainter:
    """Draws on a tk.Canvas. Every item gets `tag` so it can be cleared."""

    def __init__(self, canvas: tk.Canvas, tag: str = "pitch"):
        self.c, self.tag = canvas, tag

    def rect(self, x0, y0, x1, y1, fill=None, outline=None, width=1):
        self.c.create_rectangle(x0, y0, x1, y1, fill=fill or "", outline=outline or "",
                                width=width, tags=self.tag)

    def line(self, pts, fill, width=1, dash=False, arrow=False):
        kw = {}
        if dash:
            kw["dash"] = (8, 6)
        if arrow:
            kw["arrow"] = "last"
            kw["arrowshape"] = (4 * width + 4, 4 * width + 6, 2 * width + 2)
        self.c.create_line(*[v for p in pts for v in p], fill=fill, width=width,
                           capstyle="round", tags=self.tag, **kw)

    def circle(self, cx, cy, r, fill=None, outline=None, width=1):
        self.c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=fill or "",
                           outline=outline or "", width=width, tags=self.tag)

    def arc(self, cx, cy, r, start, extent, outline, width=1):
        """Angles in degrees, counter-clockwise from 3 o'clock."""
        self.c.create_arc(cx - r, cy - r, cx + r, cy + r, start=start, extent=extent,
                          style="arc", outline=outline, width=width, tags=self.tag)

    def text(self, x, y, s, fill, size=10, bold=False, anchor="center"):
        self.c.create_text(x, y, text=s, fill=fill, anchor=anchor, tags=self.tag,
                           font=("Helvetica", -int(size), "bold" if bold else "normal"))


_FONT_CACHE: dict = {}


def _font(size: int, bold: bool):
    """Find a TrueType font that exists on Windows, macOS or Linux."""
    key = (size, bold)
    if key not in _FONT_CACHE:
        names = (["arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"] if bold else
                 ["arial.ttf", "Arial.ttf", "DejaVuSans.ttf"])
        font = None
        for n in names + ["/System/Library/Fonts/Supplemental/" + names[1],
                          "/usr/share/fonts/truetype/dejavu/" + names[2]]:
            try:
                font = ImageFont.truetype(n, size)
                break
            except OSError:
                continue
        if font is None:
            try:
                font = ImageFont.load_default(size=size)
            except TypeError:  # very old Pillow
                font = ImageFont.load_default()
        _FONT_CACHE[key] = font
    return _FONT_CACHE[key]


class PilPainter:
    """Draws into a Pillow image (for PNG export)."""

    ANCHORS = {"center": "mm", "nw": "la", "w": "lm", "n": "ma", "s": "md", "e": "rm",
               "ne": "ra", "sw": "ld"}

    def __init__(self, image: Image.Image):
        self.d = ImageDraw.Draw(image)

    def rect(self, x0, y0, x1, y1, fill=None, outline=None, width=1):
        self.d.rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)],
                         fill=fill, outline=outline, width=int(round(width)) if outline else 0)

    def line(self, pts, fill, width=1, dash=False, arrow=False):
        w = max(1, int(round(width)))
        (x0, y0), (x1, y1) = pts[0], pts[-1]
        length = math.hypot(x1 - x0, y1 - y0)
        if length < 1:
            return
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        head = 4 * width + 6 if arrow else 0
        ex, ey = x1 - ux * head * 0.8, y1 - uy * head * 0.8  # stop the shaft under the head
        if dash:
            on, off = 8 * w / 2 + 6, 6 * w / 2 + 4
            pos = 0.0
            shaft = max(length - head * 0.8, 0)
            while pos < shaft:
                a, b = pos, min(pos + on, shaft)
                self.d.line([(x0 + ux * a, y0 + uy * a), (x0 + ux * b, y0 + uy * b)], fill=fill, width=w)
                pos += on + off
        else:
            self.d.line([(x0, y0), (ex, ey)], fill=fill, width=w)
        if arrow:
            px, py = -uy, ux
            hw = 2 * width + 2
            self.d.polygon([(x1, y1), (x1 - ux * head + px * hw, y1 - uy * head + py * hw),
                            (x1 - ux * head - px * hw, y1 - uy * head - py * hw)], fill=fill)

    def circle(self, cx, cy, r, fill=None, outline=None, width=1):
        self.d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill, outline=outline,
                       width=int(round(width)) if outline else 0)

    def arc(self, cx, cy, r, start, extent, outline, width=1):
        # Pillow measures angles clockwise, Tk counter-clockwise: flip them.
        self.d.arc([cx - r, cy - r, cx + r, cy + r], start=-(start + extent), end=-start,
                   fill=outline, width=max(1, int(round(width))))

    def text(self, x, y, s, fill, size=10, bold=False, anchor="center"):
        self.d.text((x, y), s, fill=fill, font=_font(int(size), bold),
                    anchor=self.ANCHORS.get(anchor, "mm"))


# =============================================================================
# 2. Drawing
# =============================================================================

def view_region(half: bool):
    """The part of the pitch to show, in metres: (left, top, right, bottom)."""
    if half:  # attacking half only: everything a missile needs, drawn bigger
        return (LENGTH / 2 - MARGIN, -MARGIN, LENGTH + MARGIN, WIDTH + MARGIN)
    return (-MARGIN, -MARGIN, LENGTH + MARGIN, WIDTH + MARGIN)


class View:
    """Converts between normalised pitch coordinates and pixels for a canvas
    of a given size (keeps the pitch's real proportions). `half` zooms in on
    the attacking half; the stored positions are the same either way."""

    def __init__(self, width: float, height: float, half: bool = False):
        x0, y0, x1, y1 = view_region(half)
        self.scale = min(width / (x1 - x0), height / (y1 - y0))
        if half:  # keep the goal we attack at the right edge; spare room shows more pitch
            self.ox = width - x1 * self.scale
        else:
            self.ox = (width - (x1 - x0) * self.scale) / 2 - x0 * self.scale
        self.oy = (height - (y1 - y0) * self.scale) / 2 - y0 * self.scale
        self.width, self.height = width, height

    def m(self, mx: float, my: float):
        """metres -> pixels"""
        return self.ox + mx * self.scale, self.oy + my * self.scale

    def px(self, nx: float, ny: float):
        """normalised -> pixels"""
        return self.m(nx * LENGTH, ny * WIDTH)

    def norm(self, x: float, y: float):
        """pixels -> normalised (clamped to just outside the pitch)"""
        nx = (x - self.ox) / self.scale / LENGTH
        ny = (y - self.oy) / self.scale / WIDTH
        lim = MARGIN / LENGTH
        return (min(max(nx, -lim), 1 + lim), min(max(ny, -MARGIN / WIDTH), 1 + MARGIN / WIDTH))

    @property
    def marker_r(self) -> float:
        return max(9.0, min(22.0, self.scale * 1.7))


def draw_pitch(p, v: View, spot_positions: dict | None = None):
    s = v.scale
    lw = max(1.5, s * 0.25)
    p.rect(0, 0, v.width, v.height, fill=GRASS_OUT)
    # mowing stripes
    stripes = 12
    for i in range(stripes):
        x0, _ = v.m(LENGTH * i / stripes, 0)
        x1, _ = v.m(LENGTH * (i + 1) / stripes, 0)
        _, y0 = v.m(0, 0)
        _, y1 = v.m(0, WIDTH)
        p.rect(x0, y0, x1, y1, fill=GRASS_A if i % 2 == 0 else GRASS_B)

    def box(mx0, my0, mx1, my1):
        (x0, y0), (x1, y1) = v.m(mx0, my0), v.m(mx1, my1)
        p.rect(x0, y0, x1, y1, outline=LINE, width=lw)

    box(0, 0, LENGTH, WIDTH)
    p.line([v.m(LENGTH / 2, 0), v.m(LENGTH / 2, WIDTH)], LINE, lw)
    cx, cy = v.m(LENGTH / 2, WIDTH / 2)
    p.circle(cx, cy, CIRCLE_R * s, outline=LINE, width=lw)
    p.circle(cx, cy, max(2, s * 0.4), fill=LINE)

    # the D is the part of a 9.15 m circle round the spot that is outside the box
    d_half = math.degrees(math.acos((BOX_DEPTH - SPOT_DIST) / CIRCLE_R))
    for side in (0, 1):  # 0 = left end, 1 = right end
        def X(d):  # distance from this end's goal line -> metres from the left
            return d if side == 0 else LENGTH - d
        top_b, bot_b = (WIDTH - BOX_WIDTH) / 2, (WIDTH + BOX_WIDTH) / 2
        top_g, bot_g = (WIDTH - GOAL_AREA_WIDTH) / 2, (WIDTH + GOAL_AREA_WIDTH) / 2
        box(min(X(0), X(BOX_DEPTH)), top_b, max(X(0), X(BOX_DEPTH)), bot_b)
        box(min(X(0), X(GOAL_AREA_DEPTH)), top_g, max(X(0), X(GOAL_AREA_DEPTH)), bot_g)
        gx0, gx1 = sorted((X(0), X(-GOAL_DEPTH)))
        (x0, y0), (x1, y1) = v.m(gx0, (WIDTH - GOAL_WIDTH) / 2), v.m(gx1, (WIDTH + GOAL_WIDTH) / 2)
        p.rect(x0, y0, x1, y1, fill="#d9d9d9", outline=LINE, width=lw)
        sx, sy = v.m(X(SPOT_DIST), WIDTH / 2)
        p.circle(sx, sy, max(2, s * 0.4), fill=LINE)
        start = -d_half if side == 0 else 180 - d_half
        p.arc(sx, sy, CIRCLE_R * s, start, 2 * d_half, LINE, lw)

    # attacking direction
    tx, ty = v.m(LENGTH * 0.75, -MARGIN / 2)
    p.text(tx, ty, "we attack →", "#cfe8d2", size=max(10, s * 1.6), bold=True)

    # missile spots (rings + names)
    for name, points in (spot_positions or {}).items():
        for (nx, ny) in points:
            x, y = v.px(nx, ny)
            r = max(6, s * 1.2)
            p.circle(x, y, r, outline=SPOT_COLOUR, width=max(2, lw))
        nx, ny = points[0]
        x, y = v.px(nx, ny)
        p.text(x, y - max(14, s * 2.4), name, SPOT_COLOUR, size=max(12, s * 1.7), bold=True)


def draw_diagram(p, v: View, diagram: Diagram, ghost: bool = False):
    """Arrows first (underneath), then players, then the ball on top."""
    r = v.marker_r
    aw = max(2.5, r / 4.5)
    for a in diagram.arrows:
        colour = GHOST if ghost else ARROW_COLOUR.get(a.team) or ARROW_COLOUR[a.kind]
        p.line([v.px(a.x1, a.y1), v.px(a.x2, a.y2)], colour, aw, dash=a.kind == "run", arrow=True)
    order = {"opp": 0, "ours": 1, "ball": 2}
    for m in sorted(diagram.markers, key=lambda m: order.get(m.kind, 3)):
        x, y = v.px(m.x, m.y)
        if m.kind == "ball":
            br = r * 0.6
            if ghost:
                p.circle(x, y, br, outline=GHOST, width=2)
            else:
                p.circle(x, y, br, fill="#ffffff", outline="#000000", width=2)
            continue
        if ghost:
            p.circle(x, y, r, outline=GHOST, width=2)
            p.text(x, y, m.label, GHOST, size=r * 0.95, bold=True)
        else:
            p.circle(x, y, r, fill=TEAM_FILL[m.kind], outline="#ffffff", width=2)
            p.text(x, y, m.label, TEAM_TEXT[m.kind], size=r * (0.95 if len(m.label) < 3 else 0.75),
                   bold=True)


def render_pitch_image(diagram: Diagram | None, spot_positions: dict, height: int,
                       half: bool = False) -> Image.Image:
    """The pitch + diagram as a Pillow image, for the PNG export."""
    x0, y0, x1, y1 = view_region(half)
    width = int(height * (x1 - x0) / (y1 - y0))
    img = Image.new("RGB", (width, height), GRASS_OUT)
    painter, view = PilPainter(img), View(width, height, half)
    draw_pitch(painter, view, spot_positions)
    if diagram is not None:
        draw_diagram(painter, view, diagram)
    return img


# =============================================================================
# 3. The panel
# =============================================================================

class PitchPanel(ttk.Frame):
    """Pitch canvas + toolbar. Talks to the App through these callbacks:
        get_analysis() -> Analysis or None
        get_frame()    -> current frame number
        on_changed()   -> a diagram was edited (mark unsaved, redraw timeline)
        goto(frame)    -> jump the video to a frame
        on_export()    -> export frame + diagram as PNG
    """

    def __init__(self, master, settings, get_analysis, get_frame, on_changed, goto,
                 on_export, focus_main):
        super().__init__(master)
        self.settings = settings
        self.get_analysis, self.get_frame = get_analysis, get_frame
        self.on_changed, self.goto, self.on_export = on_changed, goto, on_export
        self.focus_main = focus_main
        self.kind = tk.StringVar(value="ours")
        self.player_choice = tk.StringVar(value=self.AUTO)
        self._drag = None
        self._drawn_key = None
        self._just_created = None

        # --- toolbar ---
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=4, pady=(4, 0))
        ttk.Label(bar, text="Place:").pack(side="left")
        for value, text in (("ours", "Our player"), ("opp", "Opponent"), ("ball", "Ball")):
            ttk.Radiobutton(bar, text=text, value=value, variable=self.kind,
                            takefocus=0).pack(side="left", padx=2)
        self.player_cb = ttk.Combobox(bar, textvariable=self.player_choice, width=14,
                                      state="readonly")
        self.player_cb.pack(side="left", padx=6)
        self.player_cb.bind("<<ComboboxSelected>>", lambda e: (self.kind.set("ours"),
                                                                self.focus_main()))
        self.half = tk.BooleanVar(value=bool(settings.get("pitch_half_view", False)))
        ttk.Checkbutton(bar, text="Attacking half", variable=self.half, takefocus=0,
                        command=self._half_toggled).pack(side="right")
        bar2 = ttk.Frame(self)
        bar2.pack(fill="x", padx=4, pady=2)
        ttk.Button(bar2, text="Copy from previous", takefocus=0,
                   command=self.copy_previous).pack(side="left")
        ttk.Button(bar2, text="Clear", takefocus=0, command=self.clear).pack(side="left", padx=3)
        ttk.Button(bar2, text="◀ Prev diagram", takefocus=0,
                   command=lambda: self._jump(-1)).pack(side="left")
        ttk.Button(bar2, text="Next diagram ▶", takefocus=0,
                   command=lambda: self._jump(1)).pack(side="left", padx=3)
        ttk.Button(bar2, text="Export PNG…", takefocus=0,
                   command=self.on_export).pack(side="right")

        self.canvas = tk.Canvas(self, bg=GRASS_OUT, highlightthickness=0, height=300)
        self.canvas.pack(fill="both", expand=True, padx=4, pady=2)
        self.info = ttk.Label(self, text="", anchor="w")
        self.info.pack(fill="x", padx=6)
        ttk.Label(self, foreground="#666", anchor="w", wraplength=520, justify="left",
                  text="Click = place · drag = move · right-click = delete · double-click = "
                       "rename · Shift+drag = pass (solid) · Ctrl/Alt+drag = run (dashed)").pack(
            fill="x", padx=6, pady=(0, 4))

        c = self.canvas
        c.bind("<Configure>", lambda e: self.redraw(force=True))
        c.bind("<ButtonPress-1>", self._press)
        c.bind("<Shift-ButtonPress-1>", lambda e: self._start_arrow(e, "pass"))
        for mod in ("Control", "Alt", "Option"):
            try:
                c.bind(f"<{mod}-ButtonPress-1>", lambda e: self._start_arrow(e, "run"))
            except tk.TclError:  # "Option" only exists on macOS
                pass
        c.bind("<B1-Motion>", self._motion)
        c.bind("<ButtonRelease-1>", self._release)
        c.bind("<Double-Button-1>", self._rename)
        c.bind("<Button-3>", self._delete)
        if sys.platform == "darwin":
            c.bind("<Button-2>", self._delete)  # right-click on a Mac
        self.refresh_settings()

    AUTO = "Auto (next free)"

    def _half_toggled(self):
        self.settings["pitch_half_view"] = self.half.get()
        self.redraw(force=True)

    def refresh_settings(self):
        self.player_cb.configure(values=[self.AUTO] + self.settings["roster"])
        if self.player_choice.get() not in [self.AUTO] + self.settings["roster"]:
            self.player_choice.set(self.AUTO)
        self.redraw(force=True)

    # --- which diagram is on screen ---------------------------------------

    def current_diagram(self, create: bool = False) -> Diagram | None:
        a = self.get_analysis()
        if a is None:
            return None
        frame = self.get_frame()
        d = a.diagrams.get(frame)
        if d is None and create:
            d = a.diagrams[frame] = Diagram(frame)
        return d

    def _changed(self):
        """After an edit: drop empty diagrams, redraw, tell the app."""
        a = self.get_analysis()
        frame = self.get_frame()
        d = a.diagrams.get(frame)
        if d is not None and d.is_empty():
            del a.diagrams[frame]
        self.redraw(force=True)
        self.on_changed()

    def show_frame(self, _frame: int):
        self.redraw()

    def redraw(self, force: bool = False):
        """Draw the pitch and the diagram for the current frame. While the
        video plays this is called every frame, so it only really redraws
        when something visible changed."""
        a = self.get_analysis()
        frame = self.get_frame()
        d = a.diagrams.get(frame) if a else None
        prev = a.previous_diagram(frame) if (a and d is None) else None
        key = (id(a), id(d), id(prev), self.canvas.winfo_width(), self.canvas.winfo_height())
        if key == self._drawn_key and not force and self._drag is None:
            return
        self._drawn_key = key
        c = self.canvas
        c.delete("all")
        v = self.view = View(max(c.winfo_width(), 50), max(c.winfo_height(), 50), self.half.get())
        painter = TkPainter(c)
        draw_pitch(painter, v, self.settings.get("spot_positions", {}))
        if d is not None:
            draw_diagram(painter, v, d)
            self.info.configure(text=f"Diagram on this frame ({frame}): "
                                     f"{len(d.markers)} markers, {len(d.arrows)} arrows")
        elif prev is not None:
            draw_diagram(painter, v, prev, ghost=True)
            self.info.configure(text=f"No diagram on frame {frame}. Faded = frame {prev.frame}. "
                                     "Click to start one, or 'Copy from previous'.")
        else:
            self.info.configure(text="No diagram on this frame. Click the pitch to start one."
                                if a else "Open a clip to draw diagrams.")
        if self._drag and self._drag["type"] == "new_arrow":
            dr = self._drag
            colour = ARROW_COLOUR.get(dr["team"]) or ARROW_COLOUR[dr["kind"]]
            painter.line([(dr["x0"], dr["y0"]), (dr["x"], dr["y"])], colour,
                         max(2.5, v.marker_r / 4.5), dash=dr["kind"] == "run", arrow=True)

    # --- hit testing --------------------------------------------------------

    def _marker_at(self, x, y) -> Marker | None:
        d = self.current_diagram()
        if d is None:
            return None
        r = self.view.marker_r + 3
        best, best_dist = None, r
        for m in d.markers:  # balls are drawn on top, so prefer them
            mx, my = self.view.px(m.x, m.y)
            dist = math.hypot(mx - x, my - y) - (2 if m.kind == "ball" else 0)
            if dist <= best_dist:
                best, best_dist = m, dist
        return best

    def _arrow_at(self, x, y) -> Arrow | None:
        d = self.current_diagram()
        if d is None:
            return None
        for a in reversed(d.arrows):
            (x1, y1), (x2, y2) = self.view.px(a.x1, a.y1), self.view.px(a.x2, a.y2)
            if _dist_to_segment(x, y, x1, y1, x2, y2) <= 6:
                return a
        return None

    # --- mouse --------------------------------------------------------------

    def _press(self, e):
        if self.get_analysis() is None:
            return
        self._just_created = None
        m = self._marker_at(e.x, e.y)
        ball_mode = self.kind.get() == "ball"
        # In Ball mode a click on a player or arrow puts the ball there
        # (clicking the ball itself still drags it).
        if m is not None and (not ball_mode or m.kind == "ball"):
            self._drag = {"type": "marker", "id": m.id, "moved": False}
            return
        a = None if ball_mode else self._arrow_at(e.x, e.y)
        if a is not None:
            self._drag = {"type": "arrow", "id": a.id, "x": e.x, "y": e.y, "moved": False,
                          "orig": (a.x1, a.y1, a.x2, a.y2)}
            return
        m = self._place(e.x, e.y)
        self._just_created = m.id
        self._drag = {"type": "marker", "id": m.id, "moved": True}
        self._changed()

    def _place(self, x, y) -> Marker:
        """Put a new marker of the chosen kind where you clicked."""
        d = self.current_diagram(create=True)
        nx, ny = self.view.norm(x, y)
        kind = self.kind.get()
        if kind == "ball":
            ball = next((m for m in d.markers if m.kind == "ball"), None)
            if ball:  # only one ball: move it
                ball.x, ball.y = nx, ny
                return ball
            m = Marker("ball", nx, ny)
        elif kind == "ours":
            roster = self.settings["roster"]
            labels = initials_for(roster)
            used = {m.player for m in d.markers if m.kind == "ours"}
            choice = self.player_choice.get()
            if choice != self.AUTO:
                existing = next((m for m in d.markers if m.kind == "ours" and m.player == choice), None)
                if existing:  # that player is already on: move them
                    existing.x, existing.y = nx, ny
                    return existing
                name = choice
            else:
                name = next((n for n in roster if n not in used), "")
            m = Marker("ours", nx, ny, labels.get(name, "?"), name)
        else:
            used = {m.label for m in d.markers if m.kind == "opp"}
            n = 1
            while str(n) in used:
                n += 1
            m = Marker("opp", nx, ny, str(n))
        d.markers.append(m)
        return m

    def _start_arrow(self, e, kind):
        if self.get_analysis() is None:
            return
        on = self._marker_at(e.x, e.y)
        team = on.kind if on is not None and on.kind in ("ours", "opp") else ""
        x0, y0 = (self.view.px(on.x, on.y) if on is not None else (e.x, e.y))
        self._drag = {"type": "new_arrow", "kind": kind, "team": team,
                      "x0": x0, "y0": y0, "x": e.x, "y": e.y}

    def _motion(self, e):
        dr = self._drag
        if dr is None:
            return
        d = self.current_diagram()
        if dr["type"] == "marker" and d is not None:
            m = next((m for m in d.markers if m.id == dr["id"]), None)
            if m:
                m.x, m.y = self.view.norm(e.x, e.y)
                dr["moved"] = True
        elif dr["type"] == "arrow" and d is not None:
            a = next((a for a in d.arrows if a.id == dr["id"]), None)
            if a:
                dx = (e.x - dr["x"]) / self.view.scale / LENGTH
                dy = (e.y - dr["y"]) / self.view.scale / WIDTH
                x1, y1, x2, y2 = dr["orig"]
                a.x1, a.y1, a.x2, a.y2 = x1 + dx, y1 + dy, x2 + dx, y2 + dy
                dr["moved"] = True
        elif dr["type"] == "new_arrow":
            dr["x"], dr["y"] = e.x, e.y
        self.redraw(force=True)

    def _release(self, e):
        dr, self._drag = self._drag, None
        if dr is None:
            return
        if dr["type"] == "new_arrow":
            if math.hypot(e.x - dr["x0"], e.y - dr["y0"]) >= 10:
                d = self.current_diagram(create=True)
                x1, y1 = self.view.norm(dr["x0"], dr["y0"])
                x2, y2 = self.view.norm(e.x, e.y)
                d.arrows.append(Arrow(dr["kind"], x1, y1, x2, y2, dr["team"]))
                self._changed()
            else:
                self.redraw(force=True)
        elif dr.get("moved"):
            self._changed()

    def _delete(self, e):
        d = self.current_diagram()
        if d is None:
            return
        m = self._marker_at(e.x, e.y)
        if m is not None:
            d.markers.remove(m)
            self._changed()
            return
        a = self._arrow_at(e.x, e.y)
        if a is not None:
            d.arrows.remove(a)
            self._changed()

    def _rename(self, e):
        m = self._marker_at(e.x, e.y)
        if m is None or m.kind == "ball" or m.id == self._just_created:
            return
        self._drag = None
        label = simpledialog.askstring("Marker label", "Label for this marker:",
                                       initialvalue=m.label, parent=self)
        self.focus_main()
        if label:
            m.label = label.strip()[:3]
            self._changed()

    # --- buttons ------------------------------------------------------------

    def copy_previous(self):
        a = self.get_analysis()
        if a is None:
            return
        frame = self.get_frame()
        prev = a.previous_diagram(frame)
        if prev is None:
            self.info.configure(text="There is no earlier diagram to copy.")
            return
        if frame in a.diagrams and not a.diagrams[frame].is_empty():
            from tkinter import messagebox
            if not messagebox.askyesno("Copy diagram", "Replace the diagram on this frame with "
                                       f"a copy of frame {prev.frame}?", parent=self):
                return
        a.diagrams[frame] = prev.copy_to(frame)
        self._changed()

    def clear(self):
        a = self.get_analysis()
        if a is not None and a.diagrams.pop(self.get_frame(), None) is not None:
            self._changed()

    def _jump(self, direction):
        a = self.get_analysis()
        if a is None:
            return
        frame = self.get_frame()
        d = a.previous_diagram(frame) if direction < 0 else a.next_diagram(frame)
        if d is not None:
            self.goto(d.frame)


def _dist_to_segment(px, py, x1, y1, x2, y2) -> float:
    dx, dy = x2 - x1, y2 - y1
    if dx == dy == 0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))
