"""
app.py - Sovereign Match Analyser (Stage 1). Run with:  python app.py [clip.mp4]

This file builds the main window and wires the pieces together:
  player.py   video picture, timeline and transport buttons
  video.py    frame-accurate reading with OpenCV
  tagging.py  play form, plays list, bookmarks list
  pitch.py    top-down pitch diagram
  exporting.py  frame + diagram PNG
  stats.py    stats window across a folder of clips
  storage.py  data model, settings, saving, CSV

The App object owns the current clip's Analysis (all plays, bookmarks and
diagrams). Panels never change it directly: they call back into App methods,
which change the data, mark it "dirty" (unsaved) and refresh what is on screen.
"""

from __future__ import annotations

import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from exporting import compose_review_png
from pitch import PitchPanel
from player import PlayerPanel, play_colour
from storage import (APP_NAME, VIDEO_EXTENSIONS, Analysis, Annotation, Bookmark, Play, VideoInfo,
                     analysis_path_for, export_csv, format_time, load_analysis,
                     load_folder, load_settings,
                     normalise_settings, save_analysis, save_settings)
from tagging import BookmarksList, PlaysList, PlayForm, ask_label
from video import VideoError, VideoSource, write_clip

# Widgets where the keyboard is used for typing: global shortcuts are ignored
# while one of these has focus (press Esc to leave the field).
TEXT_WIDGETS = (tk.Entry, tk.Text, tk.Spinbox, ttk.Entry, ttk.Spinbox, ttk.Combobox)


class App:
    def __init__(self, root: tk.Tk, video_path: str | None = None):
        self.root = root
        self.settings = load_settings()
        self.video_path: Path | None = None
        self.analysis: Analysis | None = None
        self.dirty = False  # True when there are unsaved changes

        root.title(APP_NAME)
        # Fit the screen: a fixed 1500x900 window would hang off a small laptop display.
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = min(1500, sw - 40), min(900, sh - 110)
        root.geometry(f"{w}x{h}+10+10")
        root.minsize(min(1000, w), min(650, h))

        self.status = ttk.Label(root, text="Ready", anchor="w", relief="sunken")
        self.status.pack(fill="x", side="bottom")

        # Left: the video. Right: the side panel (pitch on top, tabs below).
        self.split = ttk.PanedWindow(root, orient="horizontal")
        self.split.pack(fill="both", expand=True)
        self.player = PlayerPanel(self.split, on_frame_change=self.on_frame_change)
        self.player.annotations_for = self.annotations_at
        self.player.on_annotate = self.add_annotation
        self.player.on_annotation_delete = self.delete_annotation
        self.player.on_annotations_clear = self.clear_annotations
        self.split.add(self.player, weight=3)
        self.side = ttk.PanedWindow(self.split, orient="vertical")
        self.split.add(self.side, weight=2)

        self.pitch = PitchPanel(self.side, self.settings, get_analysis=lambda: self.analysis,
                                get_frame=lambda: self.player.current,
                                on_changed=self.diagram_changed, goto=self.player.goto,
                                on_export=self.export_png, focus_main=self.focus_main)
        self.side.add(self.pitch, weight=3)
        self.tabs = ttk.Notebook(self.side)
        self.side.add(self.tabs, weight=2)
        self.form = PlayForm(self.tabs, self.settings, fps_getter=lambda: self.fps,
                             on_save=self.save_play, on_clear=self.clear_draft,
                             on_delete=self.delete_play, on_change=self.refresh_marks,
                             focus_main=self.focus_main)
        self.plays_list = PlaysList(self.tabs, on_select=self.select_play,
                                    on_delete=self.delete_play,
                                    on_export_clip=self.export_play_clip)
        self.bookmarks_list = BookmarksList(self.tabs, on_select=self.select_bookmark,
                                            on_rename=self.rename_bookmark,
                                            on_delete=self.delete_bookmark)
        # start with the pitch taking ~55% of the side panel's height
        def initial_layout():
            self.side.sashpos(0, int(self.side.winfo_height() * 0.55))
            # give the right-hand panel enough room for the pitch toolbar
            self.split.sashpos(0, min(self.split.winfo_width() - 600,
                                      int(self.split.winfo_width() * 0.6)))
        root.after(150, initial_layout)
        self.tabs.add(self.form, text="Play")
        self.tabs.add(self.plays_list, text="Plays")
        self.tabs.add(self.bookmarks_list, text="Key moments")

        self._build_menu()
        self._bind_keys()
        root.protocol("WM_DELETE_WINDOW", self.quit)

        # Open the clip given on the command line, or the last one used.
        last = self.settings.get("last_video", "")
        if not video_path and self.settings.get("reopen_last_clip") and last and Path(last).exists():
            video_path = last
        if video_path:
            root.after(50, lambda: self.open_video(video_path))
        self._schedule_autosave()

    # --- menu & keys -------------------------------------------------------

    def _build_menu(self):
        m = tk.Menu(self.root)
        f = tk.Menu(m, tearoff=0)
        f.add_command(label="Open video…", accelerator="Ctrl+O", command=self.ask_open_video)
        f.add_command(label="Save analysis", accelerator="Ctrl+S", command=self.save)
        f.add_separator()
        f.add_command(label="Export plays.csv (this clip)…", command=self.export_csv_clip)
        f.add_command(label="Export plays.csv (whole folder)…", command=self.export_csv_folder)
        f.add_command(label="Export frame + diagram as PNG…", accelerator="Ctrl+E",
                      command=self.export_png)
        f.add_command(label="Export selected play as .mp4…",
                      command=lambda: self.export_play_clip(self.plays_list.selected_id()
                                                            or self.form.editing_id))
        f.add_separator()
        f.add_command(label="Settings (roster, play types, spots)…", command=self.open_settings)
        f.add_separator()
        f.add_command(label="Quit", command=self.quit)
        m.add_cascade(label="File", menu=f)
        st = tk.Menu(m, tearoff=0)
        st.add_command(label="Stats for a folder of clips…", accelerator="Ctrl+T",
                       command=self.open_stats)
        m.add_cascade(label="Stats", menu=st)
        h = tk.Menu(m, tearoff=0)
        h.add_command(label="Tagging rules (our definitions)…", command=self.show_rules)
        h.add_command(label="Keyboard shortcuts", command=self.show_help)
        m.add_cascade(label="Help", menu=h)
        self.root.config(menu=m)

    def _bind_keys(self):
        r = self.root
        keys = {
            "<Right>": lambda: self.player.step(1),
            "<Left>": lambda: self.player.step(-1),
            "<Shift-Right>": lambda: self.player.step(10),
            "<Shift-Left>": lambda: self.player.step(-10),
            "<space>": self.player.toggle_play,
            "<Home>": lambda: self.player.goto(0),
            "<End>": lambda: self.player.goto(10**9),
            # tagging
            "<i>": self.set_in, "<I>": self.set_in,
            "<o>": self.set_out, "<O>": self.set_out,
            "<t>": lambda: self.quick_type("Tiki-taka"), "<T>": lambda: self.quick_type("Tiki-taka"),
            "<m>": lambda: self.quick_type("Missile"), "<M>": lambda: self.quick_type("Missile"),
            "<k>": self.add_bookmark, "<K>": self.add_bookmark,
            "<d>": self.toggle_draw, "<D>": self.toggle_draw,
        }
        for n in range(1, 10):  # 1..9 pick the missile spot in Settings order
            keys[f"<Key-{n}>"] = lambda n=n: self.quick_spot(n)
        for seq, fn in keys.items():
            r.bind_all(seq, self._guard(fn))
        r.bind_all("<Control-o>", lambda e: self.ask_open_video())
        r.bind_all("<Control-s>", lambda e: self.save())
        r.bind_all("<Control-e>", lambda e: self.export_png())
        r.bind_all("<Control-t>", lambda e: self.open_stats())
        if sys.platform == "darwin":
            r.bind_all("<Command-o>", lambda e: self.ask_open_video())
            r.bind_all("<Command-s>", lambda e: self.save())
        r.bind_all("<Escape>", lambda e: self.focus_main())

    def focus_main(self):
        """Give the keyboard back to the video so shortcuts work again."""
        self.player.canvas.focus_set()

    def _guard(self, fn):
        """Wrap a shortcut so it does nothing while you are typing in a field."""
        def handler(event):
            if isinstance(event.widget, TEXT_WIDGETS) or isinstance(
                    self.root.focus_get(), TEXT_WIDGETS):
                return None
            fn()
            return "break"
        return handler

    # --- video -------------------------------------------------------------

    def ask_open_video(self):
        types = [("Video", " ".join("*" + e for e in VIDEO_EXTENSIONS)), ("All files", "*.*")]
        path = filedialog.askopenfilename(title="Open clip", filetypes=types)
        if path:
            self.open_video(path)

    def open_video(self, path):
        path = Path(path)
        if self.analysis is not None:
            self.save()  # don't lose work on the clip we are leaving
        self.set_status(f"Opening {path.name}…")
        self.root.update_idletasks()
        try:
            source = VideoSource(str(path), cache_mb=int(self.settings.get("cache_mb", 300)))
        except VideoError as e:
            messagebox.showerror(APP_NAME, str(e))
            self.set_status("Could not open video")
            return
        self.video_path = path
        info = VideoInfo(path.name, source.fps, source.frame_count, source.width, source.height)
        apath = analysis_path_for(path)
        loaded = ""
        self.analysis = None
        if apath.exists():
            try:
                self.analysis = load_analysis(apath)
                loaded = (f" — loaded {len(self.analysis.plays)} plays, "
                          f"{len(self.analysis.bookmarks)} key moments, "
                          f"{len(self.analysis.diagrams)} diagrams")
            except Exception as e:
                # Keep the unreadable file (renamed) rather than overwrite it.
                broken = apath.with_suffix(".broken.json")
                apath.replace(broken)
                messagebox.showwarning(APP_NAME, f"Could not read {apath.name} ({e}).\n"
                                       f"It was renamed to {broken.name}; starting a fresh analysis.")
        if self.analysis is None:
            self.analysis = Analysis()
        self.analysis.video = info       # always trust the real video for fps/length
        self.analysis.path = apath
        self.dirty = False
        self.settings["last_video"] = str(path)
        self._save_settings_quietly()
        self.root.title(f"{APP_NAME} — {path.name}")
        self.form.clear()
        self.player.load(source, start_frame=self.analysis.last_frame)
        self.refresh_all()
        self.focus_main()
        msg = f"Opened {path.name}: {source.frame_count} frames at {source.fps:.2f} fps{loaded}"
        if not source.seek_ok:
            msg += "  —  this file has no seek index, so jumping backwards is slower"
        self.set_status(msg)

    @property
    def fps(self) -> float:
        return self.player.source.fps if self.player.source else 0.0

    def mark_dirty(self):
        self.dirty = True
        self.root.title(f"{APP_NAME} — {self.video_path.name} *")

    # --- saving ------------------------------------------------------------

    def save(self, quiet: bool = False) -> bool:
        """Write <clip>.analysis.json next to the video. Returns True if OK."""
        if self.analysis is None:
            return True
        self.analysis.last_frame = self.player.current
        try:
            save_analysis(self.analysis)
        except OSError as e:
            self.set_status(f"Could NOT save {self.analysis.path}: {e}")
            if not quiet:
                messagebox.showerror(APP_NAME, f"Could not save the analysis:\n{e}")
            return False
        self.dirty = False
        self.root.title(f"{APP_NAME} — {self.video_path.name}")
        if not quiet:
            self.set_status(f"Saved {self.analysis.path.name}")
        return True

    def _schedule_autosave(self):
        ms = int(self.settings.get("autosave_seconds", 30)) * 1000
        self.root.after(max(ms, 5000), self._autosave)

    def _autosave(self):
        if self.dirty and self.save(quiet=True):
            self.set_status(f"Autosaved {self.analysis.path.name}")
        self._schedule_autosave()

    def _save_settings_quietly(self):
        try:
            save_settings(self.settings)
        except OSError:
            pass

    def quit(self):
        """Window closed: save everything, then exit."""
        self.player.pause()
        if self.analysis is not None and not self.save(quiet=True):
            if not messagebox.askyesno(APP_NAME, "The analysis could not be saved. Quit anyway?"):
                return
        self._save_settings_quietly()
        self.player.unload()
        self.root.destroy()

    # --- settings & help ---------------------------------------------------

    def open_settings(self):
        from settings_dialog import SettingsDialog
        result = SettingsDialog(self.root, self.settings).result
        self.focus_main()
        if result is None:
            return
        self.settings.update(result)
        normalise_settings(self.settings)
        save_settings(self.settings)
        self.form.settings = self.settings
        self.pitch.settings = self.settings
        self.pitch.refresh_settings()
        self.refresh_all()
        self.set_status("Settings saved")

    def show_rules(self):
        """Show / edit the team's tagging rules (tagging_rules.md next to app.py)."""
        path = Path(__file__).with_name("tagging_rules.md")
        top = tk.Toplevel(self.root)
        top.title("Tagging rules")
        top.geometry("640x460")
        text = tk.Text(top, wrap="word", font=("TkDefaultFont", 11), padx=8, pady=8, undo=True)
        text.pack(fill="both", expand=True)
        try:
            text.insert("1.0", path.read_text(encoding="utf-8"))
        except OSError:
            text.insert("1.0", "# Sovereign tagging rules\n")

        def save():
            try:
                path.write_text(text.get("1.0", "end").rstrip() + "\n", encoding="utf-8")
                note.configure(text="Saved")
            except OSError as e:
                note.configure(text=f"Could not save: {e}")

        bar = ttk.Frame(top)
        bar.pack(fill="x", padx=8, pady=6)
        ttk.Button(bar, text="Save", command=save).pack(side="left")
        ttk.Button(bar, text="Close", command=top.destroy).pack(side="left", padx=6)
        note = ttk.Label(bar, text="You can edit this text.", foreground="#666")
        note.pack(side="left")
        top.bind("<Escape>", lambda e: top.destroy())

    def show_help(self):
        messagebox.showinfo(APP_NAME, HELP_TEXT, parent=self.root)

    # --- refreshing the screen ---------------------------------------------

    def refresh_all(self):
        self.plays_list.refresh(self.analysis, select_id=self.form.editing_id)
        self.bookmarks_list.refresh(self.analysis)
        triggers = sorted({p.trigger for p in self.analysis.plays if p.trigger}) \
            if self.analysis else []
        self.form.refresh_settings(triggers)
        self.refresh_marks()
        self.on_frame_change(self.player.current)

    def refresh_marks(self):
        """Redraw everything on the timeline (plays, bookmarks, diagrams, I/O)."""
        a = self.analysis
        if a is None:
            return
        plays = []
        for n, p in enumerate(a.sorted_plays(), start=1):
            plays.append((p.start_frame, p.end_frame, play_colour(p.play_type),
                          self.describe_play(p, n)))
        self.player.timeline.set_marks(
            plays=plays,
            bookmarks=[(b.frame, b.label) for b in a.sorted_bookmarks()],
            diagrams=sorted(a.diagrams),
            in_out=(self.form.start, self.form.end))

    @staticmethod
    def describe_play(p: Play, n: int) -> str:
        text = f"#{n} {p.play_type}"
        if p.missile_spot:
            text += f" ({p.missile_spot})"
        if p.outcome:
            text += f" → {p.outcome}"
        return text

    def on_frame_change(self, frame: int):
        """Called by the player whenever the frame changes."""
        a = self.analysis
        if a is None:
            return
        lines = [self.describe_play(p, a.play_number(p)) for p in a.plays_at(frame)]
        lines += ["★ " + b.label for b in a.bookmarks if b.frame == frame]
        self.player.set_overlay("\n".join(lines))
        self.pitch.show_frame(frame)

    def diagram_changed(self):
        self.mark_dirty()
        self.refresh_marks()

    # --- tagging -----------------------------------------------------------

    def set_in(self):
        if self.analysis is None:
            return
        self.form.set_in(self.player.current)
        self._maybe_open_form()

    def set_out(self):
        if self.analysis is None:
            return
        self.form.set_out(self.player.current)
        self._maybe_open_form()

    def _maybe_open_form(self):
        f = self.form
        if f.has_range():
            self.tabs.select(self.form)
            self.set_status(f"Play marked: frames {min(f.start, f.end)}–{max(f.start, f.end)}. "
                            "Fill in the form and press Save play.")
        else:
            self.set_status("In point set — now find the end and press O." if f.start is not None
                            else "Out point set — now find the start and press I.")

    def quick_type(self, play_type: str):
        if self.analysis is None:
            return
        self.form.set_type(play_type)
        self.tabs.select(self.form)

    def quick_spot(self, n: int):
        spots = self.settings["missile_spots"]
        if self.analysis is None or n > len(spots):
            return
        self.form.set_spot(spots[n - 1])
        self.tabs.select(self.form)
        self.set_status(f"Missile spot: {spots[n - 1]}")

    def save_play(self):
        if self.analysis is None:
            return
        try:
            data = self.form.collect()
        except ValueError as e:
            messagebox.showwarning(APP_NAME, str(e), parent=self.root)
            return
        if self.form.editing_id:
            play = self.find_play(self.form.editing_id)
            for k, v in data.items():
                setattr(play, k, v)
            msg = "Play updated"
        else:
            play = Play(**data)
            self.analysis.plays.append(play)
            msg = "Play saved"
        self.mark_dirty()
        n = self.analysis.play_number(play)
        self.form.clear()
        self.refresh_all()
        self.focus_main()
        self.set_status(f"{msg}: {self.describe_play(play, n)}")

    def clear_draft(self):
        self.form.clear()
        self.plays_list.tree.selection_remove(self.plays_list.tree.selection())
        self.focus_main()

    def find_play(self, play_id) -> Play | None:
        return next((p for p in self.analysis.plays if p.id == play_id), None) \
            if self.analysis else None

    def select_play(self, play_id):
        play = self.find_play(play_id)
        if play is None:
            return
        self.form.load_play(play)
        self.player.goto(play.start_frame)
        self.set_status(f"Editing {self.describe_play(play, self.analysis.play_number(play))}"
                        " — change the form and press Save play, or I/O to move its ends.")

    def delete_play(self, play_id):
        play = self.find_play(play_id)
        if play is None:
            return
        n = self.analysis.play_number(play)
        if not messagebox.askyesno(APP_NAME, f"Delete {self.describe_play(play, n)}?",
                                   parent=self.root):
            return
        self.analysis.plays.remove(play)
        if self.form.editing_id == play_id:
            self.form.clear()
        self.mark_dirty()
        self.refresh_all()
        self.set_status("Play deleted")

    # --- stats & CSV ---------------------------------------------------------

    def open_stats(self):
        from stats import StatsWindow
        folder = self.video_path.parent if self.video_path else None
        if folder is None:
            d = filedialog.askdirectory(title="Folder with clips / analysis files")
            if not d:
                return
            folder = d
        # save first so the stats include what you just tagged
        StatsWindow(self.root, folder, self.settings, before_load=lambda: self.save(quiet=True))

    def export_csv_clip(self):
        if self.analysis is None:
            return
        self.save(quiet=True)
        out = filedialog.asksaveasfilename(
            title="Export plays.csv", initialdir=str(self.video_path.parent),
            initialfile=f"{self.video_path.stem}_plays.csv", defaultextension=".csv",
            filetypes=[("CSV", "*.csv")])
        if out:
            n = export_csv([self.analysis], out, self.settings)
            self.set_status(f"Wrote {n} plays to {Path(out).name}")

    def export_csv_folder(self):
        self.save(quiet=True)
        start = str(self.video_path.parent) if self.video_path else None
        folder = filedialog.askdirectory(title="Folder of clips (sub-folders included)",
                                         initialdir=start)
        if not folder:
            return
        analyses, errors = load_folder(folder)
        out = filedialog.asksaveasfilename(
            title="Export plays.csv", initialdir=folder, initialfile="plays.csv",
            defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if out:
            n = export_csv(analyses, out, self.settings)
            msg = f"Wrote {n} plays from {len(analyses)} clips to {Path(out).name}"
            if errors:
                msg += f" ({len(errors)} unreadable file(s) skipped)"
            self.set_status(msg)

    # --- exports -------------------------------------------------------------

    def export_png(self):
        """Current frame (full resolution) + its diagram, side by side."""
        if self.analysis is None or self.player.source is None:
            return
        self.player.pause()
        frame = self.player.current
        a = self.analysis
        diagram = a.diagrams.get(frame)
        sub = [self.describe_play(p, a.play_number(p)) for p in a.plays_at(frame)]
        sub += ["★ " + b.label for b in a.bookmarks if b.frame == frame]
        if diagram is None:
            sub.append("(no diagram on this frame)")
        default = f"{self.video_path.stem}_f{frame:05d}.png"
        out = filedialog.asksaveasfilename(
            title="Export frame + diagram", initialdir=str(self.video_path.parent),
            initialfile=default, defaultextension=".png", filetypes=[("PNG image", "*.png")])
        self.focus_main()
        if not out:
            return
        import cv2
        rgb = cv2.cvtColor(self.player.source.get_full_frame(frame), cv2.COLOR_BGR2RGB)
        img = compose_review_png(
            rgb, diagram, self.settings.get("spot_positions", {}),
            title=f"{self.video_path.stem}  ·  frame {frame}  ·  {format_time(frame / self.fps)}",
            subtitle="   ".join(sub), half=self.pitch.half.get(),
            annotations=self.annotations_at(frame))
        img.save(out)
        self.set_status(f"Exported {Path(out).name}")

    def export_play_clip(self, play_id):
        """Write a play's frames to their own .mp4 (in a background thread)."""
        play = self.find_play(play_id)
        if play is None:
            messagebox.showinfo(APP_NAME, "Select a play in the Plays list first.", parent=self.root)
            return
        n = self.analysis.play_number(play)
        name = f"{self.video_path.stem}_play{n:02d}_{play.play_type}".replace(" ", "_")
        out = filedialog.asksaveasfilename(
            title="Export play as .mp4", initialdir=str(self.video_path.parent),
            initialfile=name + ".mp4", defaultextension=".mp4", filetypes=[("MP4 video", "*.mp4")])
        self.focus_main()
        if not out:
            return
        state = {"progress": 0.0, "done": False, "error": None, "frames": 0}

        def work():  # runs in the background: no Tk calls in here
            try:
                state["frames"] = write_clip(str(self.video_path), out, play.start_frame,
                                             play.end_frame,
                                             progress=lambda f: state.update(progress=f))
            except Exception as e:
                state["error"] = e
            state["done"] = True

        def poll():  # runs on the Tk thread, checks how the worker is doing
            if not state["done"]:
                self.set_status(f"Exporting {Path(out).name}… {state['progress'] * 100:.0f}%")
                self.root.after(200, poll)
            elif state["error"]:
                messagebox.showerror(APP_NAME, f"Clip export failed: {state['error']}")
            else:
                self.set_status(f"Exported {Path(out).name} ({state['frames']} frames, no audio)")

        threading.Thread(target=work, daemon=True).start()
        poll()

    # --- drawings on the video (review arrows) -------------------------------

    def annotations_at(self, frame: int):
        return [a for a in self.analysis.annotations if a.visible_at(frame)] \
            if self.analysis else []

    def toggle_draw(self):
        if self.analysis is None:
            return
        on = not self.player.draw_mode.get()
        self.player.set_draw_mode(on)
        self.set_status("Draw mode ON: drag = arrow, Ctrl+drag = dashed arrow, click = circle, "
                        "right-click = delete. Press D to stop." if on else "Draw mode off")

    def add_annotation(self, kind, x1, y1, x2, y2):
        if self.analysis is None:
            return
        hold = int(self.settings.get("annotation_hold_frames", 45))
        self.analysis.annotations.append(
            Annotation(kind, self.player.current, x1, y1, x2, y2, hold))
        self.mark_dirty()
        self.player.redraw_annotations()

    def delete_annotation(self, ann_id):
        a = self.analysis
        before = len(a.annotations)
        a.annotations = [x for x in a.annotations if x.id != ann_id]
        if len(a.annotations) != before:
            self.mark_dirty()
            self.player.redraw_annotations()

    def clear_annotations(self):
        """Remove every drawing visible on the current frame."""
        if self.analysis is None:
            return
        shown = {x.id for x in self.annotations_at(self.player.current)}
        if shown:
            self.analysis.annotations = [x for x in self.analysis.annotations if x.id not in shown]
            self.mark_dirty()
            self.player.redraw_annotations()

    # --- bookmarks ---------------------------------------------------------

    def add_bookmark(self):
        if self.analysis is None:
            return
        self.player.pause()
        frame = self.player.current
        label = ask_label(self.root, f"Key moment at {format_time(frame / self.fps)}",
                          self.settings["bookmark_labels"])
        self.focus_main()
        if label is None:
            return
        self.analysis.bookmarks.append(Bookmark(frame=frame, label=label))
        self.mark_dirty()
        self.refresh_all()
        self.set_status(f"Key moment added at frame {frame}: {label}")

    def find_bookmark(self, bid) -> Bookmark | None:
        return next((b for b in self.analysis.bookmarks if b.id == bid), None) \
            if self.analysis else None

    def select_bookmark(self, bid):
        b = self.find_bookmark(bid)
        if b:
            self.player.goto(b.frame)

    def rename_bookmark(self, bid):
        b = self.find_bookmark(bid)
        if b is None:
            return
        label = ask_label(self.root, "Rename key moment", self.settings["bookmark_labels"], b.label)
        self.focus_main()
        if label is not None:
            b.label = label
            self.mark_dirty()
            self.refresh_all()

    def delete_bookmark(self, bid):
        b = self.find_bookmark(bid)
        if b is None:
            return
        self.analysis.bookmarks.remove(b)
        self.mark_dirty()
        self.refresh_all()

    def set_status(self, text: str):
        self.status.configure(text=text)


HELP_TEXT = """Video
  Right / Left        forward / back 1 frame
  Shift + Right/Left  10 frames
  Space               play / pause
  Home / End          start / end of clip
  Click/drag the timeline to scrub

Tagging
  I / O               start (in) / end (out) of a play
  T / M               tiki-taka / missile
  1 / 2 / 3           missile spot (Dot / D / Inner, order from Settings)
  K                   key moment (bookmark) at this frame
  D                   draw-on-video mode: drag = arrow, Ctrl+drag = dashed
                      arrow, click = circle, right-click = delete a drawing

Pitch (see the pitch panel)
  Click               place marker  ·  drag = move  ·  right-click = delete
  Shift + drag        pass arrow (solid)
  Ctrl/Alt + drag     run arrow (dashed)

General
  Ctrl+S              save now (it also autosaves every 30 s and on close)
  Esc                 leave a text box so shortcuts work again
"""


def main():
    root = tk.Tk()
    App(root, sys.argv[1] if len(sys.argv) > 1 else None)
    root.mainloop()


if __name__ == "__main__":
    main()
