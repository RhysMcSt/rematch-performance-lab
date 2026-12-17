"""
tagging.py - the side panels for tagging: the play form, the list of plays and
the list of bookmarks (key moments), plus the little "label this bookmark" box.

These widgets only hold and show data. The App decides what happens when you
press Save, Delete, click a row, etc. (it passes in callback functions).
"""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk

from player import play_colour
from storage import MISSILE, Analysis, Play, format_time

NONE_CHOICE = "—"


class ScrollFrame(ttk.Frame):
    """A frame with a vertical scrollbar (the play form can be taller than the
    space it gets). Put widgets inside ``self.inner``."""

    def __init__(self, master):
        super().__init__(master)
        # small requested height: the frame takes whatever space it is given
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0, height=120)
        bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self.inner.bind("<Configure>",
                        lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self._win = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.canvas.bind("<Configure>",
                         lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.canvas.configure(yscrollcommand=bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        # mouse wheel only while the pointer is over this frame
        self.bind("<Enter>", lambda e: self._wheel(True))
        self.bind("<Leave>", lambda e: self._wheel(False))

    def _wheel(self, on):
        if on:
            self.bind_all("<MouseWheel>", self._on_wheel)
            self.bind_all("<Button-4>", lambda e: self.canvas.yview_scroll(-2, "units"))
            self.bind_all("<Button-5>", lambda e: self.canvas.yview_scroll(2, "units"))
        else:
            for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                self.unbind_all(seq)

    def _on_wheel(self, e):
        step = -e.delta if sys.platform == "darwin" else -e.delta // 120
        self.canvas.yview_scroll(int(step) * 2, "units")


class PlayForm(ttk.Frame):
    """The form for one play. Holds a *draft*: either a new play being tagged
    (editing_id is None) or an existing play being edited."""

    def __init__(self, master, settings: dict, fps_getter, on_save, on_clear, on_delete,
                 on_change=None, focus_main=None):
        super().__init__(master)
        self.settings = settings
        self.fps = fps_getter            # function returning the clip's fps
        self.on_save, self.on_clear, self.on_delete = on_save, on_clear, on_delete
        self.on_change = on_change or (lambda: None)   # in/out changed -> redraw timeline
        self.focus_main = focus_main or (lambda: None)
        self.editing_id: str | None = None

        self.start: int | None = None
        self.end: int | None = None
        self.type_var = tk.StringVar()
        self.spot_var = tk.StringVar()
        self.trigger_var = tk.StringVar()
        self.passes_var = tk.StringVar(value="0")
        self.outcome_var = tk.StringVar()
        self.finisher_var = tk.StringVar()
        self.pressure_var = tk.BooleanVar()
        self.player_vars: dict[str, tk.BooleanVar] = {}

        self.title = ttk.Label(self, text="New play", font=("TkDefaultFont", 11, "bold"))
        self.title.pack(fill="x", padx=6, pady=(6, 2))
        self.hint = ttk.Label(self, foreground="#666", wraplength=330, justify="left",
                              text="Press I at the first frame and O at the last frame of "
                                   "a play. T = tiki-taka, M = missile, 1/2/3 = spot.")
        self.hint.pack(fill="x", padx=6)

        scroll = ScrollFrame(self)
        scroll.pack(fill="both", expand=True, padx=2, pady=2)
        f = scroll.inner
        f.columnconfigure(1, weight=1)
        row = 0

        def label(text):
            nonlocal row
            ttk.Label(f, text=text).grid(row=row, column=0, sticky="nw", padx=4, pady=3)

        # start / end
        label("Start (I)")
        self.start_lbl = ttk.Label(f, text="—", font=("TkFixedFont", 10))
        self.start_lbl.grid(row=row, column=1, sticky="w")
        row += 1
        label("End (O)")
        self.end_lbl = ttk.Label(f, text="—", font=("TkFixedFont", 10))
        self.end_lbl.grid(row=row, column=1, sticky="w")
        row += 1

        label("Play type")
        self.type_cb = ttk.Combobox(f, textvariable=self.type_var, state="readonly")
        self.type_cb.grid(row=row, column=1, sticky="ew", padx=4)
        self.type_cb.bind("<<ComboboxSelected>>", lambda e: self._type_changed(True))
        row += 1

        label("Missile spot")
        self.spot_cb = ttk.Combobox(f, textvariable=self.spot_var, state="disabled")
        self.spot_cb.grid(row=row, column=1, sticky="ew", padx=4)
        self.spot_cb.bind("<<ComboboxSelected>>", lambda e: self.focus_main())
        row += 1

        label("Trigger / cue")
        self.trigger_cb = ttk.Combobox(f, textvariable=self.trigger_var)
        self.trigger_cb.grid(row=row, column=1, sticky="ew", padx=4)
        row += 1

        label("Players involved")
        self.players_box = ttk.Frame(f)
        self.players_box.grid(row=row, column=1, sticky="ew", padx=4)
        row += 1

        label("Passes")
        self.passes_sb = ttk.Spinbox(f, from_=0, to=99, textvariable=self.passes_var, width=6)
        self.passes_sb.grid(row=row, column=1, sticky="w", padx=4)
        row += 1

        label("Outcome")
        self.outcome_cb = ttk.Combobox(f, textvariable=self.outcome_var, state="readonly")
        self.outcome_cb.grid(row=row, column=1, sticky="ew", padx=4)
        self.outcome_cb.bind("<<ComboboxSelected>>", lambda e: self.focus_main())
        row += 1

        label("Finished by")
        self.finisher_cb = ttk.Combobox(f, textvariable=self.finisher_var, state="readonly")
        self.finisher_cb.grid(row=row, column=1, sticky="ew", padx=4)
        self.finisher_cb.bind("<<ComboboxSelected>>", lambda e: self._finisher_changed())
        row += 1

        label("Under pressure?")
        ttk.Checkbutton(f, variable=self.pressure_var, text="Yes", takefocus=0).grid(
            row=row, column=1, sticky="w", padx=4)
        row += 1

        label("Notes")
        self.notes = tk.Text(f, height=4, width=30, wrap="word", font=("TkDefaultFont", 10))
        self.notes.grid(row=row, column=1, sticky="ew", padx=4, pady=3)
        row += 1

        btns = ttk.Frame(self)
        btns.pack(fill="x", padx=4, pady=4)
        self.save_btn = ttk.Button(btns, text="Save play", command=self._save, takefocus=0)
        self.save_btn.pack(side="left")
        ttk.Button(btns, text="Clear", command=self.on_clear, takefocus=0).pack(side="left", padx=4)
        self.delete_btn = ttk.Button(btns, text="Delete", takefocus=0,
                                     command=lambda: self.on_delete(self.editing_id))
        self.delete_btn.pack(side="right")

        # Enter in a one-line field saves; Esc gives the keyboard back to the video.
        for w in (self.trigger_cb, self.passes_sb):
            w.bind("<Return>", lambda e: self._save())
        self.refresh_settings()
        self.clear()

    # --- settings & roster -------------------------------------------------

    def refresh_settings(self, triggers: list[str] | None = None):
        s = self.settings
        self.type_cb.configure(values=s["play_types"])
        self.spot_cb.configure(values=s["missile_spots"])
        self.finisher_cb.configure(values=[NONE_CHOICE] + s["roster"])
        # an old play may use an outcome that has since been removed: keep it selectable
        self.outcome_cb.configure(values=[NONE_CHOICE] + s["outcomes"])
        if triggers is not None:
            self.trigger_cb.configure(values=triggers)
        # player tick boxes: keep ticks for names that still exist
        old = {n: v.get() for n, v in self.player_vars.items()}
        for w in self.players_box.winfo_children():
            w.destroy()
        self.player_vars = {}
        for i, name in enumerate(s["roster"]):
            v = tk.BooleanVar(value=old.get(name, False))
            self.player_vars[name] = v
            ttk.Checkbutton(self.players_box, text=name, variable=v, takefocus=0).grid(
                row=i // 3, column=i % 3, sticky="w", padx=(0, 6))

    # --- draft handling ----------------------------------------------------

    def clear(self):
        """Empty form, ready for a new play."""
        self.editing_id = None
        self.start = self.end = None
        self.type_var.set("")
        self.spot_var.set("")
        self.trigger_var.set("")
        self.passes_var.set("0")
        self.outcome_var.set(NONE_CHOICE)
        self.finisher_var.set(NONE_CHOICE)
        self.pressure_var.set(False)
        self.notes.delete("1.0", "end")
        for v in self.player_vars.values():
            v.set(False)
        self._refresh()

    def load_play(self, play: Play):
        """Fill the form from an existing play (for editing)."""
        self.clear()
        self.editing_id = play.id
        self.start, self.end = play.start_frame, play.end_frame
        self.type_var.set(play.play_type)
        self.spot_var.set(play.missile_spot)
        self.trigger_var.set(play.trigger)
        self.passes_var.set(str(play.passes))
        if play.outcome and play.outcome not in self.settings["outcomes"]:
            self.outcome_cb.configure(values=[NONE_CHOICE] + self.settings["outcomes"] + [play.outcome])
        self.outcome_var.set(play.outcome or NONE_CHOICE)
        self.finisher_var.set(play.finisher or NONE_CHOICE)
        self.pressure_var.set(play.under_pressure)
        self.notes.insert("1.0", play.notes)
        for name in play.players:
            if name not in self.player_vars:  # player since removed from the roster
                self.player_vars[name] = tk.BooleanVar()
                ttk.Checkbutton(self.players_box, text=name + " (old)",
                                variable=self.player_vars[name], takefocus=0).grid(
                    row=99, column=len(self.player_vars) % 3, sticky="w")
            self.player_vars[name].set(True)
        self._refresh()

    def set_in(self, frame: int):
        self.start = frame
        self._refresh()

    def set_out(self, frame: int):
        self.end = frame
        self._refresh()

    def set_type(self, play_type: str):
        self.type_var.set(play_type)
        self._type_changed(False)

    def set_spot(self, spot: str):
        self.type_var.set(MISSILE)
        self.spot_var.set(spot)
        self._type_changed(False)

    def has_range(self) -> bool:
        return self.start is not None and self.end is not None

    def _type_changed(self, from_mouse: bool):
        is_missile = self.type_var.get() == MISSILE
        self.spot_cb.configure(state="readonly" if is_missile else "disabled")
        if not is_missile:
            self.spot_var.set("")
        if from_mouse:
            self.focus_main()

    def _finisher_changed(self):
        # whoever finished the play was obviously involved in it
        name = self.finisher_var.get()
        if name in self.player_vars:
            self.player_vars[name].set(True)
        self.focus_main()

    def _refresh(self):
        fps = self.fps() or 0

        def fmt(f):
            if f is None:
                return "—   (press I / O)"
            return f"frame {f}   {format_time(f / fps) if fps else ''}"

        self.start_lbl.configure(text=fmt(self.start))
        self.end_lbl.configure(text=fmt(self.end))
        self.title.configure(text="Edit play" if self.editing_id else "New play")
        self.delete_btn.configure(state="normal" if self.editing_id else "disabled")
        self.save_btn.configure(state="normal" if self.has_range() else "disabled")
        self._type_changed(False)
        self.on_change()

    def collect(self) -> dict:
        """Read the form into a dict of Play fields. Raises ValueError if invalid."""
        if not self.has_range():
            raise ValueError("Set a start (I) and an end (O) first.")
        if not self.type_var.get():
            raise ValueError("Choose a play type (T = tiki-taka, M = missile).")
        try:
            passes = int(self.passes_var.get() or 0)
        except ValueError:
            raise ValueError("Passes must be a whole number.") from None
        if passes < 0:
            raise ValueError("Passes cannot be negative.")
        start, end = sorted((self.start, self.end))
        outcome = self.outcome_var.get()
        finisher = self.finisher_var.get()
        return {
            "start_frame": start,
            "end_frame": end,
            "play_type": self.type_var.get(),
            "missile_spot": self.spot_var.get() if self.type_var.get() == MISSILE else "",
            "trigger": self.trigger_var.get().strip(),
            "players": [n for n, v in self.player_vars.items() if v.get()],
            "passes": passes,
            "outcome": "" if outcome == NONE_CHOICE else outcome,
            "finisher": "" if finisher == NONE_CHOICE else finisher,
            "under_pressure": bool(self.pressure_var.get()),
            "notes": self.notes.get("1.0", "end").strip(),
        }

    def _save(self):
        self.on_save()
        return "break"


class PlaysList(ttk.Frame):
    """Table of every play in the clip. Click a row to jump to it and edit it."""

    COLUMNS = (("n", "#", 32), ("type", "Type", 80), ("spot", "Spot", 50),
               ("start", "Start", 88), ("end", "End", 88), ("outcome", "Outcome", 100),
               ("finisher", "Finisher", 70))

    def __init__(self, master, on_select, on_delete, on_export_clip):
        super().__init__(master)
        self.on_select = on_select
        self._refreshing = False
        self.tree = ttk.Treeview(self, columns=[c[0] for c in self.COLUMNS], show="headings",
                                 selectmode="browse")
        for key, text, width in self.COLUMNS:
            self.tree.heading(key, text=text)
            self.tree.column(key, width=width, stretch=key in ("outcome",), anchor="w")
        sb = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        btns = ttk.Frame(self)
        btns.pack(side="bottom", fill="x", pady=3)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        ttk.Button(btns, text="Delete play", takefocus=0,
                   command=lambda: on_delete(self.selected_id())).pack(side="left", padx=3)
        ttk.Button(btns, text="Export play as .mp4…", takefocus=0,
                   command=lambda: on_export_clip(self.selected_id())).pack(side="left")
        self.count_lbl = ttk.Label(btns, text="")
        self.count_lbl.pack(side="right", padx=4)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Delete>", lambda e: on_delete(self.selected_id()))

    def selected_id(self) -> str | None:
        sel = self.tree.selection()
        return sel[0] if sel else None

    def refresh(self, analysis: Analysis | None, select_id: str | None = None):
        self._refreshing = True
        try:
            self.tree.delete(*self.tree.get_children())
            if analysis is None:
                self.count_lbl.configure(text="")
                return
            fps = analysis.fps
            for n, p in enumerate(analysis.sorted_plays(), start=1):
                tag = "t_" + p.play_type.replace(" ", "_")
                self.tree.tag_configure(tag, foreground=_darker(play_colour(p.play_type)))
                self.tree.insert("", "end", iid=p.id, tags=(tag,), values=(
                    n, p.play_type, p.missile_spot, format_time(p.start_frame / fps),
                    format_time(p.end_frame / fps), p.outcome, p.finisher))
            self.count_lbl.configure(text=f"{len(analysis.plays)} plays")
            if select_id and self.tree.exists(select_id):
                self.tree.selection_set(select_id)
                self.tree.see(select_id)
        finally:
            self._refreshing = False

    def _on_select(self, _e):
        if not self._refreshing and self.selected_id():
            self.on_select(self.selected_id())


class BookmarksList(ttk.Frame):
    """Table of key moments. Click to jump; rename or delete with the buttons."""

    def __init__(self, master, on_select, on_rename, on_delete):
        super().__init__(master)
        self.on_select = on_select
        self._refreshing = False
        self.tree = ttk.Treeview(self, columns=("time", "frame", "label"), show="headings",
                                 selectmode="browse")
        for key, text, width in (("time", "Time", 80), ("frame", "Frame", 60),
                                 ("label", "Label", 180)):
            self.tree.heading(key, text=text)
            self.tree.column(key, width=width, stretch=key == "label", anchor="w")
        sb = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        btns = ttk.Frame(self)
        btns.pack(side="bottom", fill="x", pady=3)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        ttk.Button(btns, text="Rename…", takefocus=0,
                   command=lambda: on_rename(self.selected_id())).pack(side="left", padx=3)
        ttk.Button(btns, text="Delete", takefocus=0,
                   command=lambda: on_delete(self.selected_id())).pack(side="left")
        ttk.Label(btns, text="K = add bookmark at current frame", foreground="#666").pack(
            side="right", padx=4)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Delete>", lambda e: on_delete(self.selected_id()))

    def selected_id(self):
        sel = self.tree.selection()
        return sel[0] if sel else None

    def refresh(self, analysis: Analysis | None):
        self._refreshing = True
        try:
            self.tree.delete(*self.tree.get_children())
            if analysis is None:
                return
            for b in analysis.sorted_bookmarks():
                self.tree.insert("", "end", iid=b.id, values=(
                    format_time(b.frame / analysis.fps), b.frame, b.label))
        finally:
            self._refreshing = False

    def _on_select(self, _e):
        if not self._refreshing and self.selected_id():
            self.on_select(self.selected_id())


def ask_label(parent, title: str, suggestions: list[str], initial: str = "") -> str | None:
    """Small modal box with an editable drop-down. Returns the text or None."""
    top = tk.Toplevel(parent)
    top.title(title)
    top.transient(parent)
    top.resizable(False, False)
    result: dict[str, str | None] = {"value": None}
    var = tk.StringVar(value=initial)
    ttk.Label(top, text="Label:").pack(anchor="w", padx=10, pady=(10, 2))
    cb = ttk.Combobox(top, textvariable=var, values=suggestions, width=32)
    cb.pack(padx=10, fill="x")
    ttk.Label(top, text="Pick from the list or type your own. Enter = OK, Esc = cancel.",
              foreground="#666").pack(padx=10, pady=4)
    btns = ttk.Frame(top)
    btns.pack(pady=(0, 10))

    def ok(_e=None):
        result["value"] = var.get().strip()
        top.destroy()
        return "break"

    def cancel(_e=None):
        top.destroy()
        return "break"

    ttk.Button(btns, text="OK", command=ok).pack(side="left", padx=4)
    ttk.Button(btns, text="Cancel", command=cancel).pack(side="left")
    top.bind("<Return>", ok)
    top.bind("<KP_Enter>", ok)
    top.bind("<Escape>", cancel)
    top.update_idletasks()
    x = parent.winfo_rootx() + parent.winfo_width() // 2 - top.winfo_width() // 2
    y = parent.winfo_rooty() + parent.winfo_height() // 3
    top.geometry(f"+{max(x, 0)}+{max(y, 0)}")
    cb.focus_set()
    cb.icursor("end")
    cb.selection_range(0, "end")
    try:
        top.grab_set()
    except tk.TclError:
        pass
    parent.wait_window(top)
    return result["value"]


def _darker(hex_colour: str) -> str:
    """Darken a colour so it is readable as text on a white list."""
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % (int(r * 0.7), int(g * 0.7), int(b * 0.7))
