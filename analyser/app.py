"""
app.py - Sovereign Match Analyser (Stage 1). Run with:  python app.py [clip.mp4]

This file builds the main window and wires the pieces together:
  player.py   video picture, timeline and transport buttons
  video.py    frame-accurate reading with OpenCV
  storage.py  data model, settings, saving
"""

from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from player import PlayerPanel
from storage import APP_NAME, VIDEO_EXTENSIONS, load_settings
from video import VideoError, VideoSource

# Widgets where the keyboard is used for typing: global shortcuts are ignored
# while one of these has focus (press Esc to leave the field).
TEXT_WIDGETS = (tk.Entry, tk.Text, tk.Spinbox, ttk.Entry, ttk.Spinbox, ttk.Combobox)


class App:
    def __init__(self, root: tk.Tk, video_path: str | None = None):
        self.root = root
        self.settings = load_settings()
        self.video_path: Path | None = None

        root.title(APP_NAME)
        root.geometry("1400x860")
        root.minsize(900, 600)

        self.player = PlayerPanel(root, on_frame_change=self.on_frame_change)
        self.player.pack(fill="both", expand=True)
        self.status = ttk.Label(root, text="Ready", anchor="w", relief="sunken")
        self.status.pack(fill="x", side="bottom")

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
        }
        for seq, fn in keys.items():
            r.bind_all(seq, self._guard(fn))
        r.bind_all("<Control-o>", lambda e: self.ask_open_video())
        r.bind_all("<Escape>", lambda e: self.player.canvas.focus_set())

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
        self.root.title(f"{APP_NAME} — {path.name}")
        self.player.load(source)
        self.player.canvas.focus_set()
        msg = f"Opened {path.name}: {source.frame_count} frames at {source.fps:.2f} fps"
        if not source.seek_ok:
            msg += "  —  this file has no seek index, so jumping backwards is slower"
        self.set_status(msg)

    def on_frame_change(self, frame: int):
        pass

    def set_status(self, text: str):
        self.status.configure(text=text)


def main():
    root = tk.Tk()
    App(root, sys.argv[1] if len(sys.argv) > 1 else None)
    root.mainloop()


if __name__ == "__main__":
    main()
