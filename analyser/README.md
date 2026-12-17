# Sovereign Match Analyser (Stage 1)

A desktop tool for breaking down Rematch clips frame by frame. You tag plays,
mark key moments and draw positions on a pitch diagram, and it builds stats on
Sovereign's two main strategies: **tiki-taka** and **missile** (Dot / D / Inner).

Everything is manual and offline. There is no tracking, no AI and no account.

![The analyser with a tagged missile play and a pitch diagram](docs/screenshot.png)

---

## Install (one time)

You need **Python 3.11 or newer**.

**Windows**
1. Install Python from <https://www.python.org/downloads/>. In the installer, tick
   **"Add python.exe to PATH"**. Tkinter is included by default.
2. Open a terminal (PowerShell) in this `analyser` folder and run:
   ```
   py -m pip install -r requirements.txt
   ```

**macOS**
1. Install Python from python.org (it includes Tkinter). If you use Homebrew
   Python instead, also run `brew install python-tk`.
2. In Terminal, in this folder: `python3 -m pip install -r requirements.txt`

**Linux**: `sudo apt install python3-tk`, then `python3 -m pip install -r requirements.txt`.

Requirements: `opencv-python`, `Pillow` and (optional, for charts) `matplotlib`.

## Start it without the command window (Windows)

1. Double-click **`SovereignAnalyser.pyw`**. It opens the app with no black window.
2. For a desktop icon, run this **once** from the `analyser` folder:
   ```
   py make_desktop_shortcut.py
   ```
   A "Sovereign Analyser" shortcut appears on your desktop. If you move the
   `analyser` folder later, run that command again.

If the app doesn't start, the error is shown in a message box and saved to
`analyser_error.log`.

## Run

```
python app.py                 # Windows: py app.py
python app.py "D:\Clips\scrim 1.mp4"    # open a clip straight away
```

The app reopens the last clip you used, at the frame you left it on.

No PS5 clip to hand? Make a test clip (every frame shows its own number):
```
python tests/make_test_clip.py test_clip.mp4
```

---

## How to use it

1. **File > Open video…** (Ctrl+O) and pick a PS5 `.mp4` or `.webm`.
2. Step through with the arrow keys. At the first frame of a play press **I**.
   At the last frame press **O**.
3. Press **M** then **1** (Missile at Dot), or **T** (tiki-taka). The **Play** tab
   opens. Fill in the outcome, who finished it, players involved, trigger and so on,
   then click **Save play**.
4. On any frame, click the pitch to place markers (see below).
5. **Stats > Stats for a folder of clips** (Ctrl+T) shows the numbers for every
   analysed clip in the clip's folder and its sub-folders.

Work is saved next to the video as `<clipname>.analysis.json`. It saves
automatically every 30 seconds, when you switch clips and when you close the
app. Ctrl+S saves straight away. A `*` in the title bar means unsaved changes.

### Keyboard shortcuts

| Key | Action |
|---|---|
| Right / Left | forward / back 1 frame |
| Shift + Right / Left | 10 frames |
| Space | play / pause |
| Home / End | start / end of clip |
| I / O | play start (in) / end (out) |
| T / M | tag as tiki-taka / missile |
| 1 / 2 / 3 | missile spot Dot / D / Inner (order set in Settings) |
| K | key moment (bookmark) at this frame |
| Ctrl+S / Ctrl+E / Ctrl+T | save / export PNG / stats |
| Esc | leave a text box, so the shortcuts work again |

Shortcuts are ignored while you type in a text box. That stops "i" in your
notes from setting an in point. Press **Esc** or click the video to get them back.

Playback speed (0.25x / 0.5x / 1x) is under the video. Drag the timeline to
scrub. On the timeline you'll see:
- yellow triangles for key moments (hover to see the label)
- coloured bars for plays (orange missile, green tiki-taka, purple counter)
- blue dots for frames with a diagram
- cyan brackets for the I/O points you are marking

### Plays list and key moments

- **Plays** tab: click a play to jump to its start and load it into the form.
  Change anything, or press I/O to move its ends, then **Save play**. You can
  **Delete play** there, or **Export play as .mp4** to make a short clip (video only,
  no sound).
- **Key moments** tab: click to jump. Rename or delete with the buttons.

### Pitch diagram

| Mouse | Action |
|---|---|
| Click | place a marker of the selected type: *Our player* (blue, roster initials), *Opponent* (red, numbered) or *Ball* (white) |
| Drag a marker | move it |
| Right-click | delete a marker or arrow |
| Double-click | rename a marker |
| Shift + drag | pass arrow (solid) |
| Ctrl + drag (or Alt / Option) | run arrow (dashed) |

- *Our player* uses the next roster player who isn't on the pitch yet. Pick a
  name in the drop-down to place a specific player. If they're already placed,
  this moves them.
- In *Ball* mode, clicking a player puts the ball at their feet.
- Arrows started on a marker take that team's colour.
- Diagrams are saved **per frame**. On a frame without one, the previous diagram
  shows faded. **Copy from previous** turns it into a real diagram, so you only
  move what changed. **◀ / ▶** jump between frames that have diagrams.
- **Attacking half** zooms in on the box we attack. It helps most when the pitch
  panel is tall (drag the divider down).
- **Export PNG…** (Ctrl+E) saves the full-resolution frame and the diagram side
  by side, with the clip name, time and play, ready to drop into the team chat.

### Drawing on the video (for review)

Press **D** (or tick **Draw on video**) and the video turns into a drawing board:

| Mouse | Action |
|---|---|
| Drag | solid yellow arrow |
| Ctrl (or Alt) + drag | dashed blue arrow |
| Click | red circle |
| Right-click a drawing | delete it |

A drawing is saved on the frame you drew it on and stays visible for the next 45 frames
(about 3/4 of a second), because the camera moves on. Change this with
`"annotation_hold_frames"` in `settings.json`. **Clear drawings** removes whatever is
showing. Drawings are included in the exported PNG when you export a frame they are
visible on. Press **D** again to go back to normal.

### Tagging rules

**Help > Tagging rules** shows the team's definitions (when a play starts, what counts as
a pass, how to word triggers). You can edit it there and press Save. It's stored in
`tagging_rules.md` next to `app.py`.

### Settings

**File > Settings** edits the roster (default Rhys, Jenson, Gstebbs, Figure, JC),
play types, outcomes, missile spots and key-moment labels. They're stored in
`settings.json` next to `app.py`. The order of the missile spots sets the
1/2/3… keys. "Tiki-taka" and "Missile" always stay in the play types because the
stats rely on them.

**Outcomes:** one per line. Put `[shot]` after the ones that count as a shot (for
example `Hit post [shot]`). The stats use that for "ended in a shot". `Goal` is always
kept and always counts as a shot. The starting list is only a guess, so change it to
match the game. If you remove an outcome, plays already tagged with it keep it, and the
stats still show it as its own column.

To draw a new missile spot on the pitch, add it under `"spot_positions"` in
`settings.json`. Positions run 0 to 1 (x from our goal line to theirs, y from
the top touchline to the bottom), e.g. `"Far post": [[0.97, 0.62]]`.

### Export

- **File > Export plays.csv (this clip / whole folder)**: one row per play, with
  every field as a column, plus clip name, start/end time (`mm:ss.mmm`), start/end
  seconds and frames. It's UTF-8 with a byte-order mark, so Excel opens it
  correctly. Players are joined with `; `.
- The Stats window also has an **Export plays.csv** button for its folder.

### Stats

Reads every `*.analysis.json` in the chosen folder and its sub-folders:
- **Missile**: attempts, shots, goals and conversion % per spot, plus a total
- **Tiki-taka**: number of sequences, average passes, % ending in a shot / goal
- **Outcomes** by play type
- **Players**: plays involved, finishes, shots, goals, missile goals
- **Triggers**: most common cues (ignoring capitals and extra spaces), with goals
- **Charts** (if matplotlib is installed)

A "shot" is any outcome you flagged `[shot]` in Settings (plus Goal).

---

## Files

| File | What it does |
|---|---|
| `app.py` | main window: wires everything together, shortcuts, menus, saving |
| `player.py` | video panel, timeline, playback |
| `video.py` | frame-accurate reading with OpenCV, frame cache, .mp4 clip export |
| `tagging.py` | play form, plays list, key-moments list |
| `tagging_rules.md` | the team's tagging definitions (editable in the app) |
| `pitch.py` | pitch drawing (screen and PNG) and the clickable pitch panel |
| `exporting.py` | frame + diagram PNG |
| `stats.py` | stats maths (`compute_stats`) and the stats window |
| `storage.py` | data model, JSON load/save, settings, CSV |
| `settings_dialog.py` | the settings window |
| `tests/` | automated tests and the test-clip generator |

### Data format (for Stage 2)

`clip.analysis.json` is plain JSON:

```jsonc
{
  "schema_version": 1,
  "video": {"filename": "clip.mp4", "fps": 60.0, "frame_count": 3600, "width": 1920, "height": 1080},
  "plays": [{"id": "…", "start_frame": 119, "end_frame": 159, "start_time_s": 1.983,
             "play_type": "Missile", "missile_spot": "Dot", "trigger": "High ball from CDM",
             "players": ["Rhys", "Jenson"], "passes": 1, "outcome": "Goal",
             "finisher": "Rhys", "under_pressure": false, "notes": ""}],
  "bookmarks": [{"id": "…", "frame": 140, "time_s": 2.333, "label": "first touch"}],
  "diagrams": [{"frame": 140, "time_s": 2.333,
                "markers": [{"kind": "ours", "label": "R", "player": "Rhys", "x": 0.62, "y": 0.30, "source": "manual"}],
                "arrows":  [{"kind": "pass", "x1": 0.6, "y1": 0.3, "x2": 0.86, "y2": 0.5, "team": "ours"}]}]
}
```

Frames are the source of truth. Times are written alongside so the file is
readable on its own. Pitch positions are normalised 0–1, so a Stage 2 tracker
can write markers in the same shape with `"source": "tracker"`. Keys the app
doesn't know about are kept when it saves.

---

## Tests

```
python -m unittest discover tests
```

The video tests make clips where every frame carries its number as a binary
code. They check that stepping, jumping, stepping backwards and the end of the
clip all land on exactly the right frame, for H.264 `.mp4` (with B-frames and
2-second keyframes, like PS5), VP9 `.webm`, and a `.webm` with no seek index.
The webm tests need `ffmpeg` on your PATH and are skipped without it.

## Troubleshooting

- **"slow-seek file"** in the info bar: the video has no seek index (some webm
  files are like this). It stays frame-accurate, but jumping backwards re-reads
  from the start. To fix the file without re-encoding:
  `ffmpeg -i clip.webm -c copy fixed.webm`.
- **Shortcuts do nothing**: a text box has the keyboard. Press Esc.
- **Lots of RAM in use**: lower `"cache_mb"` in `settings.json` (default 300).
- **Exported .mp4 won't play in QuickTime**: it uses the `mp4v` codec. VLC and
  Windows' player handle it, and so does uploading to Discord or YouTube.
