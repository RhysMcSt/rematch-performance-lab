"""
storage.py - the data model and everything to do with saving / loading.

Nothing in this file touches the GUI, so it can be reused later (Stage 2
tracking, notebooks, scripts) and tested on its own.

The main ideas:

* A *play* is a tagged passage of play between a start frame and an end frame.
* A *bookmark* is a single labelled frame ("runner starts", "first touch").
* A *diagram* is a top-down pitch drawing attached to one frame: markers
  (players + ball) and arrows (passes + runs).
* An *Analysis* holds all of those for one video clip and is saved as
  ``<clipname>.analysis.json`` next to the video.
* *Settings* (roster, play types, missile spots ...) live in ``settings.json``
  next to app.py.

Pitch coordinates are stored NORMALISED: x and y both run 0..1.
  x = 0 is the left goal line, x = 1 the right goal line (we attack right).
  y = 0 is the top touchline, y = 1 the bottom touchline.
That keeps the data independent of window size. A Stage 2 tracker can write
positions in exactly the same format (it would set ``source`` to "tracker").
"""

from __future__ import annotations

import csv
import json
import os
import tempfile
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

SCHEMA_VERSION = 1
APP_NAME = "Sovereign Match Analyser"

# --- Fixed vocabularies -----------------------------------------------------
# Play types and missile spots are editable in Settings, but these two type
# names are what the Stats view looks for, so Settings always keeps them.
TIKI_TAKA = "Tiki-taka"
MISSILE = "Missile"

# Outcomes are editable in Settings. Each one can be flagged as a "shot": the
# stats use that for "% ending in a shot". "Goal" always exists and is always a
# shot: conversion % depends on it. These defaults are only a starting point.
GOAL = "Goal"
DEFAULT_OUTCOMES = [
    "Goal",
    "Shot saved",
    "Shot blocked",
    "Shot off target",
    "Hit post / bar",
    "Intercepted",
    "Tackled",
    "Lost possession",
    "Out of play",
    "Second ball / rebound",
]
DEFAULT_SHOT_OUTCOMES = ["Goal", "Shot saved", "Shot blocked", "Shot off target", "Hit post / bar"]

VIDEO_EXTENSIONS = (".mp4", ".webm", ".mov", ".mkv", ".m4v")
ANALYSIS_SUFFIX = ".analysis.json"

# Where on the pitch each missile spot is drawn (normalised coordinates, on the
# box we attack, i.e. the right-hand one). A spot can have several points
# (Inner = both front corners of the goal area). Spots added later in Settings
# simply have no drawn position unless you add one to settings.json.
DEFAULT_SPOT_POSITIONS = {
    "Dot": [[1 - 11.0 / 105, 0.5]],                       # penalty spot, 11 m out
    "D": [[1 - 18.3 / 105, 0.5]],                         # inside the D, just outside the box
    "Inner": [[1 - 5.5 / 105, 0.5 - 9.16 / 68],           # front corners of the goal area
              [1 - 5.5 / 105, 0.5 + 9.16 / 68]],
}

DEFAULT_SETTINGS = {
    "roster": ["Rhys", "Jenson", "Gstebbs", "Figure", "JC"],
    "play_types": ["Tiki-taka", "Missile", "Counter", "Other"],
    "outcomes": DEFAULT_OUTCOMES,
    "shot_outcomes": DEFAULT_SHOT_OUTCOMES,
    "missile_spots": ["Dot", "D", "Inner"],
    "bookmark_labels": ["runner starts", "pass played", "first touch", "shot", "goal"],
    "spot_positions": DEFAULT_SPOT_POSITIONS,
    "autosave_seconds": 30,
    "annotation_hold_frames": 45,  # how long a drawing on the video stays visible
    "cache_mb": 300,           # memory used to cache decoded frames
    "reopen_last_clip": True,  # open the last clip automatically on start-up
    "last_video": "",
}


def new_id() -> str:
    """Short unique id for plays, markers, etc."""
    return uuid.uuid4().hex[:12]


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def format_time(seconds: float) -> str:
    """Seconds -> 'mm:ss.mmm' (e.g. 83.5 -> '01:23.500')."""
    if seconds is None or seconds < 0:
        seconds = 0.0
    total_ms = int(round(seconds * 1000))
    minutes, rem = divmod(total_ms, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{minutes:02d}:{secs:02d}.{ms:03d}"


def initials_for(roster: list[str]) -> dict[str, str]:
    """Short labels for the pitch markers, unique within the roster.

    "Rhys" -> "R", "JC" -> "JC" (names that are already capitals stay as they
    are). If two players would clash, both get two letters ("Ja", "Jo").
    """
    def base(name: str) -> str:
        caps = [c for c in name if c.isupper()]
        if len(caps) >= 2 and name.isupper():
            return name[:3]
        return name[:1].upper() if name else "?"

    labels = {n: base(n) for n in roster}
    counts: dict[str, int] = {}
    for lab in labels.values():
        counts[lab] = counts.get(lab, 0) + 1
    for n, lab in list(labels.items()):
        if counts[lab] > 1:
            labels[n] = n[:2].capitalize()
    return labels


# --- Data classes -----------------------------------------------------------
# Each class has to_dict()/from_dict() so the JSON stays plain and readable.
# from_dict() ignores keys it does not know, and fills in defaults for keys
# that are missing, so older/newer files still load.

def _pick(cls, data: dict) -> dict:
    names = cls.__dataclass_fields__.keys()
    return {k: v for k, v in data.items() if k in names}


@dataclass
class Play:
    start_frame: int
    end_frame: int
    play_type: str = ""
    missile_spot: str = ""          # only used when play_type == "Missile"
    trigger: str = ""               # free text cue, e.g. "high ball from CDM"
    players: list[str] = field(default_factory=list)
    passes: int = 0
    outcome: str = ""
    finisher: str = ""
    under_pressure: bool = False
    notes: str = ""
    id: str = field(default_factory=new_id)
    created: str = field(default_factory=now_iso)

    def to_dict(self, fps: float) -> dict:
        d = asdict(self)
        # Times are derived from frames but also written out so the JSON is
        # readable on its own (and by other tools) without knowing the fps.
        d["start_time_s"] = round(self.start_frame / fps, 3) if fps else None
        d["end_time_s"] = round(self.end_frame / fps, 3) if fps else None
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "Play":
        p = cls(**_pick(cls, data))
        p.start_frame, p.end_frame = int(p.start_frame), int(p.end_frame)
        p.passes = int(p.passes or 0)
        p.under_pressure = bool(p.under_pressure)
        p.players = list(p.players or [])
        return p


@dataclass
class Bookmark:
    frame: int
    label: str = ""
    id: str = field(default_factory=new_id)

    def to_dict(self, fps: float) -> dict:
        d = asdict(self)
        d["time_s"] = round(self.frame / fps, 3) if fps else None
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "Bookmark":
        b = cls(**_pick(cls, data))
        b.frame = int(b.frame)
        return b


@dataclass
class Marker:
    """A dot on the pitch. kind is 'ours', 'opp' or 'ball'."""
    kind: str
    x: float
    y: float
    label: str = ""
    player: str = ""        # full roster name for our players
    source: str = "manual"  # Stage 2: "tracker"
    id: str = field(default_factory=new_id)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["x"], d["y"] = round(self.x, 4), round(self.y, 4)
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "Marker":
        m = cls(**_pick(cls, data))
        m.x, m.y = float(m.x), float(m.y)
        return m


@dataclass
class Arrow:
    """kind is 'pass' (drawn solid) or 'run' (drawn dashed)."""
    kind: str
    x1: float
    y1: float
    x2: float
    y2: float
    team: str = ""  # 'ours' / 'opp' if the arrow was started on a marker
    source: str = "manual"
    id: str = field(default_factory=new_id)

    def to_dict(self) -> dict:
        d = asdict(self)
        for k in ("x1", "y1", "x2", "y2"):
            d[k] = round(d[k], 4)
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "Arrow":
        a = cls(**_pick(cls, data))
        a.x1, a.y1, a.x2, a.y2 = map(float, (a.x1, a.y1, a.x2, a.y2))
        return a


@dataclass
class Diagram:
    frame: int
    markers: list[Marker] = field(default_factory=list)
    arrows: list[Arrow] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not self.markers and not self.arrows

    def copy_to(self, frame: int) -> "Diagram":
        """A fresh copy (new ids) placed on another frame."""
        return Diagram(
            frame=frame,
            markers=[Marker(**{**asdict(m), "id": new_id()}) for m in self.markers],
            arrows=[Arrow(**{**asdict(a), "id": new_id()}) for a in self.arrows],
        )

    def to_dict(self, fps: float) -> dict:
        return {
            "frame": self.frame,
            "time_s": round(self.frame / fps, 3) if fps else None,
            "markers": [m.to_dict() for m in self.markers],
            "arrows": [a.to_dict() for a in self.arrows],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Diagram":
        return cls(
            frame=int(data["frame"]),
            markers=[Marker.from_dict(m) for m in data.get("markers", [])],
            arrows=[Arrow.from_dict(a) for a in data.get("arrows", [])],
        )


@dataclass
class Annotation:
    """A drawing ON the video picture, for review. Positions are 0..1 of the
    video frame (x across, y down), so they stay put when the window resizes.
    kind: 'arrow' (solid), 'dashed' (dashed arrow) or 'ring' (circle at x1,y1).
    It is shown from `frame` for `hold` frames (the picture moves on, so a
    drawing only makes sense for a moment)."""
    kind: str
    frame: int
    x1: float
    y1: float
    x2: float = 0.0
    y2: float = 0.0
    hold: int = 45
    id: str = field(default_factory=new_id)

    def visible_at(self, frame: int) -> bool:
        return self.frame <= frame < self.frame + max(1, self.hold)

    def to_dict(self) -> dict:
        d = asdict(self)
        for k in ("x1", "y1", "x2", "y2"):
            d[k] = round(d[k], 4)
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "Annotation":
        a = cls(**_pick(cls, data))
        a.frame, a.hold = int(a.frame), int(a.hold)
        a.x1, a.y1, a.x2, a.y2 = map(float, (a.x1, a.y1, a.x2, a.y2))
        return a


@dataclass
class VideoInfo:
    filename: str = ""
    fps: float = 0.0
    frame_count: int = 0
    width: int = 0
    height: int = 0

    @property
    def duration_s(self) -> float:
        return self.frame_count / self.fps if self.fps else 0.0


class Analysis:
    """Everything tagged for one clip. Saved as <clip>.analysis.json."""

    def __init__(self, video: VideoInfo | None = None):
        self.video = video or VideoInfo()
        self.plays: list[Play] = []
        self.bookmarks: list[Bookmark] = []
        self.diagrams: dict[int, Diagram] = {}  # frame number -> diagram
        self.annotations: list[Annotation] = []  # drawings on the video picture
        self.created = now_iso()
        self.last_frame = 0          # where you were when you closed the clip
        self.extra: dict = {}        # unknown top-level keys, kept on save
        self.path: Path | None = None  # where this analysis lives on disk

    # --- helpers used by the GUI ---
    @property
    def fps(self) -> float:
        return self.video.fps

    def sorted_plays(self) -> list[Play]:
        return sorted(self.plays, key=lambda p: (p.start_frame, p.end_frame))

    def sorted_bookmarks(self) -> list[Bookmark]:
        return sorted(self.bookmarks, key=lambda b: b.frame)

    def play_number(self, play: Play) -> int:
        """1-based position of a play in time order (used for '#2' labels)."""
        return self.sorted_plays().index(play) + 1

    def plays_at(self, frame: int) -> list[Play]:
        return [p for p in self.sorted_plays() if p.start_frame <= frame <= p.end_frame]

    def previous_diagram(self, frame: int) -> Diagram | None:
        earlier = [f for f in self.diagrams if f < frame]
        return self.diagrams[max(earlier)] if earlier else None

    def next_diagram(self, frame: int) -> Diagram | None:
        later = [f for f in self.diagrams if f > frame]
        return self.diagrams[min(later)] if later else None

    # --- JSON ---
    def to_dict(self) -> dict:
        fps = self.video.fps
        d = dict(self.extra)
        d.update({
            "schema_version": SCHEMA_VERSION,
            "app": APP_NAME,
            "created": self.created,
            "modified": now_iso(),
            "coordinate_system": "normalised pitch: x 0=left goal line .. 1=right goal line "
                                 "(we attack right), y 0=top touchline .. 1=bottom",
            "video": {
                "filename": self.video.filename,
                "fps": self.video.fps,
                "frame_count": self.video.frame_count,
                "width": self.video.width,
                "height": self.video.height,
                "duration_s": round(self.video.duration_s, 3),
            },
            "plays": [p.to_dict(fps) for p in self.sorted_plays()],
            "bookmarks": [b.to_dict(fps) for b in self.sorted_bookmarks()],
            "diagrams": [self.diagrams[f].to_dict(fps) for f in sorted(self.diagrams)],
            "annotations": [x.to_dict() for x in sorted(self.annotations, key=lambda x: x.frame)],
            "ui": {"last_frame": self.last_frame},
        })
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "Analysis":
        a = cls()
        v = data.get("video", {})
        a.video = VideoInfo(
            filename=v.get("filename", ""),
            fps=float(v.get("fps", 0) or 0),
            frame_count=int(v.get("frame_count", 0) or 0),
            width=int(v.get("width", 0) or 0),
            height=int(v.get("height", 0) or 0),
        )
        a.plays = [Play.from_dict(p) for p in data.get("plays", [])]
        a.bookmarks = [Bookmark.from_dict(b) for b in data.get("bookmarks", [])]
        for dd in data.get("diagrams", []):
            diag = Diagram.from_dict(dd)
            a.diagrams[diag.frame] = diag
        a.annotations = [Annotation.from_dict(x) for x in data.get("annotations", [])]
        a.created = data.get("created", a.created)
        a.last_frame = int(data.get("ui", {}).get("last_frame", 0) or 0)
        known = {"schema_version", "app", "created", "modified", "coordinate_system",
                 "video", "plays", "bookmarks", "diagrams", "annotations", "ui"}
        a.extra = {k: v for k, v in data.items() if k not in known}
        return a


# --- Files ------------------------------------------------------------------

def analysis_path_for(video_path: str | os.PathLike) -> Path:
    """clip.mp4 -> clip.analysis.json in the same folder."""
    p = Path(video_path)
    return p.with_name(p.stem + ANALYSIS_SUFFIX)


def write_json_atomic(path: Path, data: dict) -> None:
    """Write to a temp file then rename, so a crash never leaves half a file."""
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def save_analysis(analysis: Analysis, path: Path | None = None) -> Path:
    path = Path(path or analysis.path)
    write_json_atomic(path, analysis.to_dict())
    analysis.path = path
    return path


def load_analysis(path: str | os.PathLike) -> Analysis:
    with open(path, "r", encoding="utf-8") as f:
        a = Analysis.from_dict(json.load(f))
    a.path = Path(path)
    return a


def find_analysis_files(folder: str | os.PathLike) -> list[Path]:
    """Every *.analysis.json in a folder and its sub-folders."""
    return sorted(Path(folder).rglob("*" + ANALYSIS_SUFFIX))


def load_folder(folder: str | os.PathLike) -> tuple[list[Analysis], list[str]]:
    """Load every analysis in a folder. Returns (analyses, error messages)."""
    analyses, errors = [], []
    for p in find_analysis_files(folder):
        try:
            analyses.append(load_analysis(p))
        except Exception as e:  # a broken file should not stop the others
            errors.append(f"{p.name}: {e}")
    return analyses, errors


# --- Settings ---------------------------------------------------------------

# settings.json lives next to app.py (set SOVEREIGN_SETTINGS to use another file).
SETTINGS_PATH = Path(os.environ.get("SOVEREIGN_SETTINGS") or Path(__file__).with_name("settings.json"))


def load_settings(path: Path = SETTINGS_PATH) -> dict:
    """Read settings.json, filling in anything missing from the defaults."""
    settings = json.loads(json.dumps(DEFAULT_SETTINGS))  # deep copy
    if Path(path).exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                settings.update(json.load(f))
        except (OSError, ValueError):
            pass  # unreadable settings: fall back to defaults
    return normalise_settings(settings)


def normalise_settings(settings: dict) -> dict:
    """Tidy lists (strip blanks/duplicates) and keep the types Stats needs."""
    for key in ("roster", "play_types", "missile_spots", "bookmark_labels", "outcomes"):
        seen, clean = set(), []
        for item in settings.get(key, []):
            item = str(item).strip()
            if item and item.lower() not in seen:
                seen.add(item.lower())
                clean.append(item)
        settings[key] = clean
    for required in (MISSILE, TIKI_TAKA):
        if required not in settings["play_types"]:
            settings["play_types"].insert(0, required)
    if GOAL not in settings["outcomes"]:
        settings["outcomes"].insert(0, GOAL)
    # shots: only names that are real outcomes, and Goal is always one
    shots = {str(x).strip().lower() for x in settings.get("shot_outcomes", [])} | {GOAL.lower()}
    settings["shot_outcomes"] = [o for o in settings["outcomes"] if o.lower() in shots]
    return settings


def shot_set(settings: dict | None = None) -> set[str]:
    """The outcome names that count as a shot."""
    if not settings:
        return set(DEFAULT_SHOT_OUTCOMES)
    return set(settings.get("shot_outcomes") or DEFAULT_SHOT_OUTCOMES) | {GOAL}


def outcomes_to_text(settings: dict) -> str:
    """Settings box text: one outcome per line, ' [shot]' marks the shots."""
    shots = shot_set(settings)
    return "\n".join(o + (" [shot]" if o in shots else "") for o in settings["outcomes"])


def outcomes_from_text(text: str) -> tuple[list[str], list[str]]:
    """Inverse of outcomes_to_text -> (outcomes, shot outcomes)."""
    outcomes, shots = [], []
    for line in text.splitlines():
        line = line.strip()
        is_shot = line.lower().endswith("[shot]")
        if is_shot:
            line = line[:-6].strip()
        if line:
            outcomes.append(line)
            if is_shot:
                shots.append(line)
    return outcomes, shots


def save_settings(settings: dict, path: Path = SETTINGS_PATH) -> None:
    write_json_atomic(Path(path), normalise_settings(settings))


# --- CSV export -------------------------------------------------------------

CSV_COLUMNS = [
    "clip", "play_number", "play_type", "missile_spot",
    "start_time", "end_time", "start_seconds", "end_seconds", "duration_seconds",
    "start_frame", "end_frame", "fps",
    "trigger", "players", "num_players", "passes", "outcome", "ended_in_shot",
    "goal", "finisher", "under_pressure", "notes", "video_file", "play_id",
]


def play_rows(analysis: Analysis, settings: dict | None = None) -> list[dict]:
    """One flat dict per play, ready for csv.DictWriter."""
    fps = analysis.fps or 0
    shots = shot_set(settings)
    clip = Path(analysis.video.filename).stem or (
        analysis.path.name.replace(ANALYSIS_SUFFIX, "") if analysis.path else "")
    rows = []
    for n, p in enumerate(analysis.sorted_plays(), start=1):
        s = p.start_frame / fps if fps else 0
        e = p.end_frame / fps if fps else 0
        rows.append({
            "clip": clip,
            "play_number": n,
            "play_type": p.play_type,
            "missile_spot": p.missile_spot if p.play_type == MISSILE else "",
            "start_time": format_time(s),
            "end_time": format_time(e),
            "start_seconds": f"{s:.3f}",
            "end_seconds": f"{e:.3f}",
            "duration_seconds": f"{e - s:.3f}",
            "start_frame": p.start_frame,
            "end_frame": p.end_frame,
            "fps": f"{fps:.3f}",
            "trigger": p.trigger,
            "players": "; ".join(p.players),
            "num_players": len(p.players),
            "passes": p.passes,
            "outcome": p.outcome,
            "ended_in_shot": "Yes" if p.outcome in shots else "No",
            "goal": "Yes" if p.outcome == GOAL else "No",
            "finisher": p.finisher,
            "under_pressure": "Yes" if p.under_pressure else "No",
            "notes": p.notes,
            "video_file": analysis.video.filename,
            "play_id": p.id,
        })
    return rows


def export_csv(analyses: list[Analysis], out_path: str | os.PathLike,
               settings: dict | None = None) -> int:
    """Write plays.csv. Returns the number of rows written.

    utf-8-sig adds a byte-order mark so Excel reads accents/emoji correctly;
    newline='' stops blank lines appearing between rows on Windows.
    """
    count = 0
    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for a in analyses:
            for row in play_rows(a, settings):
                writer.writerow(row)
                count += 1
    return count
