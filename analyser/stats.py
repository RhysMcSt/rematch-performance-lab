"""
stats.py - reads every *.analysis.json in a folder and builds the numbers.

compute_stats() is plain Python with no GUI, so you can call it from a script
or a notebook too:

    from storage import load_folder
    from stats import compute_stats
    analyses, errors = load_folder("D:/Rematch clips")
    print(compute_stats(analyses)["missile"])

StatsWindow shows the same numbers as tables (and bar charts if matplotlib is
installed).
"""

from __future__ import annotations

import tkinter as tk
from collections import Counter, defaultdict
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from storage import (DEFAULT_OUTCOMES, GOAL, MISSILE, TIKI_TAKA, Analysis, export_csv,
                     load_folder, shot_set)

NO_OUTCOME = "(no outcome)"
NO_SPOT = "(no spot)"


def pct(part: int, whole: int) -> float | None:
    return 100.0 * part / whole if whole else None


def fmt_pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.0f}%"


def compute_stats(analyses: list[Analysis], settings: dict | None = None) -> dict:
    settings = settings or {}
    SHOT_OUTCOMES = shot_set(settings)
    plays = [p for a in analyses for p in a.plays]

    # --- Missile: attempts / shots / goals per spot ---
    spot_order = list(settings.get("missile_spots", ["Dot", "D", "Inner"]))
    by_spot: dict[str, list] = defaultdict(list)
    for p in plays:
        if p.play_type == MISSILE:
            by_spot[p.missile_spot or NO_SPOT].append(p)
    spots = spot_order + sorted(s for s in by_spot if s not in spot_order)
    missile = []
    for spot in spots:
        ps = by_spot.get(spot, [])
        if not ps and spot not in spot_order:
            continue
        goals = sum(p.outcome == GOAL for p in ps)
        shots = sum(p.outcome in SHOT_OUTCOMES for p in ps)
        missile.append({"spot": spot, "attempts": len(ps), "shots": shots, "goals": goals,
                        "conversion": pct(goals, len(ps)),
                        "under_pressure": sum(p.under_pressure for p in ps)})
    all_m = [p for p in plays if p.play_type == MISSILE]
    m_goals = sum(p.outcome == GOAL for p in all_m)
    missile_total = {"spot": "All spots", "attempts": len(all_m),
                     "shots": sum(p.outcome in SHOT_OUTCOMES for p in all_m),
                     "goals": m_goals, "conversion": pct(m_goals, len(all_m)),
                     "under_pressure": sum(p.under_pressure for p in all_m)}

    # --- Tiki-taka ---
    tt = [p for p in plays if p.play_type == TIKI_TAKA]
    tt_shots = sum(p.outcome in SHOT_OUTCOMES for p in tt)
    tt_goals = sum(p.outcome == GOAL for p in tt)
    tiki = {"sequences": len(tt),
            "avg_passes": (sum(p.passes for p in tt) / len(tt)) if tt else None,
            "max_passes": max((p.passes for p in tt), default=0),
            "shots": tt_shots, "goals": tt_goals,
            "shot_pct": pct(tt_shots, len(tt)), "goal_pct": pct(tt_goals, len(tt))}

    # --- Outcomes by play type ---
    type_order = list(settings.get("play_types", [])) or []
    types = type_order + sorted({p.play_type for p in plays} - set(type_order))
    configured = list(settings.get("outcomes") or DEFAULT_OUTCOMES)
    # outcomes that appear in old files but are no longer in Settings still get a column
    extra = sorted({p.outcome for p in plays if p.outcome and p.outcome not in configured})
    outcome_cols = configured + extra + [NO_OUTCOME]
    table = {t: Counter() for t in types}
    for p in plays:
        table.setdefault(p.play_type, Counter())[p.outcome or NO_OUTCOME] += 1
    outcomes = {"types": [t for t in types if sum(table[t].values())] or types,
                "columns": outcome_cols, "table": table}

    # --- Per player ---
    roster = list(settings.get("roster", []))
    names = roster + sorted({n for p in plays for n in p.players + [p.finisher]
                             if n and n not in roster})
    players = []
    for n in names:
        involved = [p for p in plays if n in p.players or p.finisher == n]
        finished = [p for p in plays if p.finisher == n]
        players.append({"player": n, "involved": len(involved), "finishes": len(finished),
                        "shots": sum(p.outcome in SHOT_OUTCOMES for p in finished),
                        "goals": sum(p.outcome == GOAL for p in finished),
                        "missile_goals": sum(p.outcome == GOAL and p.play_type == MISSILE
                                             for p in finished)})

    # --- Triggers (grouped ignoring case and extra spaces) ---
    groups: dict[str, list] = defaultdict(list)
    for p in plays:
        if p.trigger.strip():
            groups[" ".join(p.trigger.lower().split())].append(p)
    triggers = []
    for ps in groups.values():
        label = Counter(p.trigger.strip() for p in ps).most_common(1)[0][0]
        goals = sum(p.outcome == GOAL for p in ps)
        triggers.append({"trigger": label, "count": len(ps), "goals": goals,
                         "conversion": pct(goals, len(ps)),
                         "types": ", ".join(sorted({p.play_type for p in ps}))})
    triggers.sort(key=lambda r: (-r["count"], -r["goals"], r["trigger"].lower()))

    return {"clips": len(analyses), "plays": len(plays), "missile": missile,
            "missile_total": missile_total, "tiki": tiki, "outcomes": outcomes,
            "players": players, "triggers": triggers}


# =============================================================================
# Window
# =============================================================================

# Light-mode categorical palette, fixed order (validated for colour-blind
# separation between neighbours). Used for chart series only.
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
NEUTRAL = "#b8b8b8"
TEXT, TEXT_2, GRID = "#191919", "#666666", "#e6e6e6"


def _table(parent, columns, rows, widths=None):
    """A simple read-only table (ttk.Treeview)."""
    frame = ttk.Frame(parent)
    tree = ttk.Treeview(frame, columns=[c for c in columns], show="headings",
                        height=min(max(len(rows), 3), 18))
    for i, c in enumerate(columns):
        tree.heading(c, text=c)
        tree.column(c, width=(widths or {}).get(c, 110), anchor="w" if i == 0 else "e",
                    stretch=i == 0)
    for r in rows:
        tags = ("total",) if r and str(r[0]).startswith("All ") else ()
        tree.insert("", "end", values=r, tags=tags)
    tree.tag_configure("total", font=("TkDefaultFont", 10, "bold"))
    sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    tree.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    return frame


class StatsWindow:
    def __init__(self, parent, folder: str | Path, settings: dict, before_load=None):
        self.settings = settings
        self.folder = Path(folder) if folder else None
        self.before_load = before_load or (lambda: None)  # e.g. save the open clip first
        top = self.top = tk.Toplevel(parent)
        top.title("Stats — Sovereign")
        top.geometry("980x680")

        head = ttk.Frame(top, padding=8)
        head.pack(fill="x")
        self.folder_lbl = ttk.Label(head, text="", font=("TkDefaultFont", 10, "bold"))
        self.folder_lbl.pack(side="left")
        ttk.Button(head, text="Export plays.csv…", command=self.export).pack(side="right")
        ttk.Button(head, text="Refresh", command=self.load).pack(side="right", padx=4)
        ttk.Button(head, text="Choose folder…", command=self.choose).pack(side="right")
        self.summary = ttk.Label(top, padding=(8, 0), foreground=TEXT_2)
        self.summary.pack(fill="x")
        self.tabs = ttk.Notebook(top)
        self.tabs.pack(fill="both", expand=True, padx=8, pady=8)
        self.load()

    def choose(self):
        d = filedialog.askdirectory(title="Folder with clips / analysis files",
                                    initialdir=str(self.folder or Path.home()), parent=self.top)
        if d:
            self.folder = Path(d)
            self.load()

    def export(self):
        if not self.folder:
            return
        analyses, _ = load_folder(self.folder)
        out = filedialog.asksaveasfilename(
            title="Export plays.csv", initialdir=str(self.folder), initialfile="plays.csv",
            defaultextension=".csv", filetypes=[("CSV", "*.csv")], parent=self.top)
        if out:
            n = export_csv(analyses, out, self.settings)
            messagebox.showinfo("Export", f"Wrote {n} plays from {len(analyses)} clips to\n{out}",
                                parent=self.top)

    def load(self):
        self.before_load()
        for t in self.tabs.tabs():
            self.tabs.forget(t)
        if not self.folder:
            self.folder_lbl.configure(text="Choose a folder of clips")
            return
        analyses, errors = load_folder(self.folder)
        self.stats = s = compute_stats(analyses, self.settings)
        self.folder_lbl.configure(text=str(self.folder))
        note = f"{s['clips']} clips, {s['plays']} plays (includes sub-folders)"
        if errors:
            note += f"   ·   {len(errors)} file(s) could not be read: " + "; ".join(errors[:3])
        self.summary.configure(text=note)

        # Missile
        rows = [(r["spot"], r["attempts"], r["shots"], r["goals"], fmt_pct(r["conversion"]),
                 r["under_pressure"]) for r in s["missile"] + [s["missile_total"]]]
        self._tab("Missile", _table(self.tabs, ["Spot", "Attempts", "Shots", "Goals",
                                                "Conversion", "Under pressure"], rows))
        # Tiki-taka
        t = s["tiki"]
        rows = [("Sequences", t["sequences"]),
                ("Average passes per sequence", "—" if t["avg_passes"] is None
                 else f"{t['avg_passes']:.1f}"),
                ("Most passes in one sequence", t["max_passes"]),
                ("Ended in a shot", f"{t['shots']}  ({fmt_pct(t['shot_pct'])})"),
                ("Ended in a goal", f"{t['goals']}  ({fmt_pct(t['goal_pct'])})")]
        self._tab("Tiki-taka", _table(self.tabs, ["Measure", "Value"], rows,
                                      {"Measure": 260, "Value": 160}))
        # Outcomes by play type
        o = s["outcomes"]
        cols = ["Play type"] + o["columns"] + ["Total"]
        rows = []
        for typ in o["types"]:
            c = o["table"].get(typ, Counter())
            rows.append([typ] + [c.get(k, 0) for k in o["columns"]] + [sum(c.values())])
        self._tab("Outcomes", _table(self.tabs, cols, rows,
                                     {c: 84 for c in cols} | {"Play type": 110}))
        # Players
        rows = [(r["player"], r["involved"], r["finishes"], r["shots"], r["goals"],
                 r["missile_goals"]) for r in s["players"]]
        self._tab("Players", _table(self.tabs, ["Player", "Plays involved", "Finishes",
                                                "Shots", "Goals", "Missile goals"], rows))
        # Triggers
        rows = [(r["trigger"], r["count"], r["goals"], fmt_pct(r["conversion"]), r["types"])
                for r in s["triggers"]]
        self._tab("Triggers", _table(self.tabs, ["Trigger / cue", "Times", "Goals",
                                                 "Conversion", "Play types"], rows,
                                     {"Trigger / cue": 300, "Play types": 160}))
        self._charts()

    def _tab(self, name, widget):
        self.tabs.add(widget, text=name)

    # --- charts (optional) --------------------------------------------------

    def _charts(self):
        try:
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib.figure import Figure
        except ImportError:
            msg = ttk.Label(self.tabs, padding=20, text="Install matplotlib for charts:\n"
                            "    pip install matplotlib")
            self._tab("Charts", msg)
            return
        s = self.stats
        fig = Figure(figsize=(9, 5.4), dpi=100, facecolor="white")
        ax1, ax2 = fig.add_subplot(1, 2, 1), fig.add_subplot(1, 2, 2)

        # 1. Missile attempts vs goals per spot (grouped bars, one axis)
        rows = [r for r in s["missile"] if r["attempts"] or r["spot"] != NO_SPOT]
        x = range(len(rows))
        w = 0.38
        att = ax1.bar([i - w / 2 for i in x], [r["attempts"] for r in rows], w,
                      color=SERIES[0], label="Attempts", edgecolor="white", linewidth=2)
        gls = ax1.bar([i + w / 2 for i in x], [r["goals"] for r in rows], w,
                      color=SERIES[1], label="Goals", edgecolor="white", linewidth=2)
        ax1.bar_label(att, padding=2, color=TEXT_2, fontsize=9)
        ax1.bar_label(gls, labels=[f"{r['goals']} ({fmt_pct(r['conversion'])})" for r in rows],
                      padding=2, color=TEXT, fontsize=9)
        ax1.set_xticks(list(x), [r["spot"] for r in rows])
        ax1.set_title("Missile: attempts and goals by spot", loc="left", color=TEXT, fontsize=11)
        ax1.legend(frameon=False, fontsize=9, loc="upper right")
        _style(ax1, ymax=max([r["attempts"] for r in rows] + [1]))

        # 2. Outcomes by play type (stacked horizontal bars, outcomes in fixed order)
        o = s["outcomes"]
        types = [t for t in o["types"] if sum(o["table"].get(t, Counter()).values())]
        left = [0] * len(types)
        # The palette has 8 colours: show the 7 most common outcomes and fold the
        # rest into "Other outcomes" (the Outcomes table tab still shows everything).
        totals = {k: sum(o["table"][t].get(k, 0) for t in types) for k in o["columns"]}
        named = [k for k in o["columns"] if k != NO_OUTCOME]
        keep = set(sorted(named, key=lambda k: -totals[k])[:7])
        series = [(k, [o["table"][t].get(k, 0) for t in types]) for k in o["columns"] if k in keep]
        rest = [sum(o["table"][t].get(k, 0) for k in o["columns"] if k not in keep)
                for t in types]
        if any(rest):
            series.append(("Other outcomes", rest))
        for (k, vals), colour in zip(series, SERIES + [NEUTRAL]):
            if k in ("Other outcomes", NO_OUTCOME):
                colour = NEUTRAL
            if not any(vals):
                continue
            ax2.barh(types, vals, left=left, color=colour, label=k, edgecolor="white",
                     linewidth=2, height=0.6)
            left = [a + b for a, b in zip(left, vals)]
        for i, total in enumerate(left):
            ax2.text(total + 0.1, i, str(total), va="center", color=TEXT_2, fontsize=9)
        ax2.set_ylim(max(3.5, len(types) - 0.5), -0.5)  # top-down; bars stay slim if few types
        ax2.set_title("Outcomes by play type", loc="left", color=TEXT, fontsize=11)
        if types:
            ax2.legend(frameon=False, fontsize=8, loc="lower center", ncol=3,
                       bbox_to_anchor=(0.5, -0.32))
        _style(ax2, horizontal=True, ymax=max(left + [1]))
        fig.tight_layout()

        frame = ttk.Frame(self.tabs)
        canvas = FigureCanvasTkAgg(fig, master=frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True)
        self._tab("Charts", frame)
        self.figure = fig


def _style(ax, horizontal=False, ymax=1):
    """Quiet axes: light grid on the value axis only, no box."""
    from matplotlib.ticker import MaxNLocator
    for side in ("top", "right", "left" if not horizontal else "bottom"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom" if not horizontal else "left"].set_color("#bbbbbb")
    ax.tick_params(colors=TEXT_2, labelsize=9, length=0)
    axis = ax.xaxis if horizontal else ax.yaxis
    axis.set_major_locator(MaxNLocator(integer=True))
    ax.grid(axis="x" if horizontal else "y", color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    if horizontal:
        ax.set_xlim(0, ymax * 1.15)
    else:
        ax.set_ylim(0, ymax * 1.2)
