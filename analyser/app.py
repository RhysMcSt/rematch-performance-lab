"""
app.py - Sovereign Match Analyser (Stage 1). Run with:  python app.py [clip.mp4]

This file builds the main window and wires the pieces together:
  player.py   video picture, timeline and transport buttons
  video.py    frame-accurate reading with OpenCV
  tagging.py  play form, plays list, bookmarks list
  storage.py  data model, settings, saving

The App object owns the current clip's Analysis (all plays, bookmarks and
diagrams). Panels never change it directly: they call back into App methods,
which change the data, mark it "dirty" (unsaved) and refresh what is on screen.
"""

from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from player import PlayerPanel, play_colour
from storage import (APP_NAME, VIDEO_EXTENSIONS, Analysis, Bookmark, Play, VideoInfo,
                     format_time, load_settings)
from tagging import BookmarksList, PlaysList, PlayForm, ask_label
from video import VideoError, VideoSource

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
        root.geometry("1500x900")
        root.minsize(1000, 650)

        self.status = ttk.Label(root, text="Ready", anchor="w", relief="sunken")
        self.status.pack(fill="x", side="bottom")

        # Left: the video. Right: the side panel (pitch on top, tabs below).
        self.split = ttk.PanedWindow(root, orient="horizontal")
        self.split.pack(fill="both", expand=True)
        self.player = PlayerPanel(self.split, on_frame_change=self.on_frame_change)
        self.split.add(self.player, weight=3)
        self.side = ttk.PanedWindow(self.split, orient="vertical")
        self.split.add(self.side, weight=2)

        self.tabs = ttk.Notebook(self.side)
        self.side.add(self.tabs, weight=1)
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
        self.tabs.add(self.form, text="Play")
        self.tabs.add(self.plays_list, text="Plays")
        self.tabs.add(self.bookmarks_list, text="Key moments")

        self._build_menu()
        self._bind_keys()

        if video_path:
            root.after(50, lambda: self.open_video(video_path))

    # --- menu & keys -------------------------------------------------------

    def _build_menu(self):
        m = tk.Menu(self.root)
        f = tk.Menu(m, tearoff=0)
        f.add_command(label="Open video…", accelerator="Ctrl+O", command=self.ask_open_video)
        f.add_separator()
        f.add_command(label="Quit", command=self.root.destroy)
        m.add_cascade(label="File", menu=f)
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
        }
        for n in range(1, 10):  # 1..9 pick the missile spot in Settings order
            keys[f"<Key-{n}>"] = lambda n=n: self.quick_spot(n)
        for seq, fn in keys.items():
            r.bind_all(seq, self._guard(fn))
        r.bind_all("<Control-o>", lambda e: self.ask_open_video())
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
        self.set_status(f"Opening {path.name}…")
        self.root.update_idletasks()
        try:
            source = VideoSource(str(path), cache_mb=int(self.settings.get("cache_mb", 300)))
        except VideoError as e:
            messagebox.showerror(APP_NAME, str(e))
            self.set_status("Could not open video")
            return
        self.video_path = path
        self.analysis = Analysis(VideoInfo(path.name, source.fps, source.frame_count,
                                           source.width, source.height))
        self.dirty = False
        self.root.title(f"{APP_NAME} — {path.name}")
        self.form.clear()
        self.refresh_all()
        self.player.load(source)
        self.focus_main()
        msg = f"Opened {path.name}: {source.frame_count} frames at {source.fps:.2f} fps"
        if not source.seek_ok:
            msg += "  —  this file has no seek index, so jumping backwards is slower"
        self.set_status(msg)

    @property
    def fps(self) -> float:
        return self.player.source.fps if self.player.source else 0.0

    def mark_dirty(self):
        self.dirty = True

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

    def export_play_clip(self, play_id):
        messagebox.showinfo(APP_NAME, "Clip export arrives in a later step.", parent=self.root)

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


def main():
    root = tk.Tk()
    App(root, sys.argv[1] if len(sys.argv) > 1 else None)
    root.mainloop()


if __name__ == "__main__":
    main()
