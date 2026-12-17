"""
settings_dialog.py - edit the roster, play types, missile spots and bookmark
labels. Each list is a text box with one item per line. Saved to settings.json.

The order of missile spots matters: the first spot is key 1, the second key 2...
"""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from storage import MISSILE, TIKI_TAKA, outcomes_from_text, outcomes_to_text

FIELDS = [
    ("roster", "Roster (our players)",
     "One name per line. Used for the tick boxes, 'finished by' and pitch markers."),
    ("play_types", "Play types",
     f"'{TIKI_TAKA}' and '{MISSILE}' are always kept: the stats rely on them."),
    ("outcomes", "Outcomes",
     "Add [shot] after outcomes that count as a shot. 'Goal' always stays."),
    ("missile_spots", "Missile spots",
     "Order = shortcut keys: 1st line is key 1, 2nd is key 2, and so on."),
    ("bookmark_labels", "Key-moment labels",
     "Suggestions offered when you press K (you can always type your own)."),
]


class SettingsDialog:
    """Modal window. After it closes, .result is the new values (or None)."""

    def __init__(self, parent, settings: dict):
        self.result = None
        top = self.top = tk.Toplevel(parent)
        top.title("Settings")
        top.transient(parent)
        self.boxes: dict[str, tk.Text] = {}

        grid = ttk.Frame(top, padding=10)
        grid.pack(fill="both", expand=True)
        for col, (key, title, hint) in enumerate(FIELDS):
            grid.columnconfigure(col, weight=1)
            ttk.Label(grid, text=title, font=("TkDefaultFont", 10, "bold")).grid(
                row=0, column=col, sticky="w", padx=6)
            box = tk.Text(grid, width=28 if key == "outcomes" else 20, height=14, wrap="none", undo=True)
            box.insert("1.0", outcomes_to_text(settings) if key == "outcomes"
                       else "\n".join(settings.get(key, [])))
            box.grid(row=1, column=col, sticky="nsew", padx=6, pady=4)
            ttk.Label(grid, text=hint, wraplength=180, foreground="#666", justify="left").grid(
                row=2, column=col, sticky="nw", padx=6)
            self.boxes[key] = box
        grid.rowconfigure(1, weight=1)

        btns = ttk.Frame(top, padding=(10, 0, 10, 10))
        btns.pack(fill="x")
        ttk.Button(btns, text="Save", command=self._ok).pack(side="right")
        ttk.Button(btns, text="Cancel", command=top.destroy).pack(side="right", padx=6)
        top.bind("<Escape>", lambda e: top.destroy())
        try:
            top.grab_set()
        except tk.TclError:
            pass
        self.boxes["roster"].focus_set()
        parent.wait_window(top)

    def _ok(self):
        values = {}
        for key, box in self.boxes.items():
            if key == "outcomes":
                values["outcomes"], values["shot_outcomes"] = outcomes_from_text(
                    box.get("1.0", "end"))
                continue
            lines = [ln.strip() for ln in box.get("1.0", "end").splitlines()]
            values[key] = [ln for ln in lines if ln]
        if not values["roster"]:
            messagebox.showwarning("Settings", "The roster needs at least one player.",
                                   parent=self.top)
            return
        self.result = values
        self.top.destroy()
