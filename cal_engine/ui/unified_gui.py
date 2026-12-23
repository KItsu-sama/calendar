# cal_engine/ui/unified_gui.py
"""The calendar window: Google Calendar-inspired interface for events, timetables, and groups.

Design notes
- Clean Material/Google Calendar aesthetic: crisp white grid, subtle hairline rules,
  Google Blue accents, solid event blocks, and a Material Dark theme (Ctrl+D).
- Everything is edited in place: drag on the grid to block out time, click a block
  to edit it, drag the corner fill handle on timetable slots to copy across days/periods.
- Every change is validated and written to both files atomically via CoordinatedStore.
  Ctrl+Z undoes any change without confirmation dialogs.
"""
from __future__ import annotations

import calendar as month_calendar
import copy
import json
import re
import shutil
import tkinter as tk
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont
from typing import Any, Callable

from ..core.domain import (
    FixedActivity,
    FlexibleActivity,
    OccurrenceAction,
    Priority,
    RecurrenceRule,
    RecurrenceType,
    SchedulingPolicy,
    TimeInterval,
)
from ..core.operations import conflicts_in_schedule, create_exception
from ..core.storage import CalendarState
from ..core.resolver import ScheduleResolver
from ..core.transactional_persistence import CoordinatedStore
from ..groups.group_schedule import (
    CONFIG_VERSION,
    apply_timetables,
    export_to_calendar,
    generated_rule_id,
    is_generated_rule_id,
    load_config,
    lookup_generated_block,
    validate_config,
)
from ..scheduling.change_log import log_change
from ..scheduling.review import export_commands
from .commands import HELP as COMMAND_HELP
from .commands import run_command

# ── Google Calendar Light Palette ──────────────────────────────────────────
LIGHT_PALETTE = {
    "PAPER": "#FFFFFF",          # main grid background
    "PANEL": "#F8F9FA",          # sidebar & inspector background
    "HEADER": "#FFFFFF",         # top app bar
    "WHITE": "#FFFFFF",
    "SURFACE_HOVER": "#F1F3F4",
    "ACCENT": "#1A73E8",         # Google Blue
    "ACCENT_HOVER": "#1557B0",
    "ACCENT_SOFT": "#E8F0FE",    # selected mini-cal week / active pill
    "INK": "#3C4043",            # primary Google dark gray text
    "INK_SOFT": "#5F6368",       # secondary text
    "INK_FAINT": "#70757A",      # hour labels & muted text
    "RULE": "#DADCE0",           # hairline grid lines
    "RULE_STRONG": "#DADCE0",    # section dividers
    "CONTROL_EDGE": "#00FFFF",   # cyan input & button borders (high contrast)
    "NOW_LINE": "#EA4335",       # Google Red "now" indicator
    "TODAY_TINT": "#F8FAFD",     # subtle tint on today's column
    "BREAK_FILL": "#F1F3F4",
    "FREE_FILL": "#E6F4EA",      # soft Google Green tint
    "ERROR": "#D93025",
    "WARN": "#E37400",
    # priority -> (solid_event_fill, strong_accent_edge, text_on_solid)
    "PRIORITY": {
        "CRITICAL": ("#D93025", "#A50E0E", "#FFFFFF"),  # Tomato
        "HIGH": ("#F29900", "#E37400", "#FFFFFF"),      # Tangerine
        "NORMAL": ("#1A73E8", "#174EA6", "#FFFFFF"),    # Blueberry / Google Blue
        "LOW": ("#1E8E3E", "#137333", "#FFFFFF"),       # Sage
    },
}

# ── Google Calendar Material Dark Palette ──────────────────────────────────
DARK_PALETTE = {
    "PAPER": "#202124",
    "PANEL": "#292A2D",
    "HEADER": "#202124",
    "WHITE": "#303134",
    "SURFACE_HOVER": "#3C4043",
    "ACCENT": "#8AB4F8",
    "CONTROL_EDGE": "#00FFFF",   # cyan input & button borders (high contrast)
    "ACCENT_HOVER": "#AECBFA",
    "ACCENT_SOFT": "#394457",
    "INK": "#E8EAED",
    "INK_SOFT": "#9AA0A6",
    "INK_FAINT": "#80868B",
    "RULE": "#3C4043",
    "RULE_STRONG": "#5F6368",
    "CONTROL_EDGE": "#5F6368",
    "NOW_LINE": "#F28B82",
    "TODAY_TINT": "#28292D",
    "BREAK_FILL": "#35363A",
    "FREE_FILL": "#26382C",
    "ERROR": "#F28B82",
    "WARN": "#FDD663",
    "PRIORITY": {
        "CRITICAL": ("#F28B82", "#EE675C", "#202124"),
        "HIGH": ("#FDD663", "#FCC934", "#202124"),
        "NORMAL": ("#8AB4F8", "#669DF6", "#202124"),
        "LOW": ("#81C995", "#5BB974", "#202124"),
    },
}

PRIORITY_LABELS = [("CRITICAL", "Critical"), ("HIGH", "High"), ("NORMAL", "Normal"), ("LOW", "Low")]
PRIORITY_LABEL = dict(PRIORITY_LABELS)
DARK_MODE = False


def _get_palette() -> dict[str, Any]:
    return DARK_PALETTE if DARK_MODE else LIGHT_PALETTE


DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
DAY_SHORT = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
DAY_LONG = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
SNAP = 15


# ── Small helpers ──────────────────────────────────────────────────────────
def _minutes(value: str) -> int:
    hour, minute = map(int, value.split(":"))
    return hour * 60 + minute


def _clock(value: int) -> str:
    return f"{value // 60:02d}:{value % 60:02d}"


def parse_time(text: str) -> int:
    """Accept 9, 930, 9:30, 09:30, 9.30 and return minutes after midnight."""
    raw = text.strip().replace(".", ":").replace("h", ":")
    try:
        if ":" in raw:
            hour_s, minute_s = raw.split(":", 1)
            hour, minute = int(hour_s), int(minute_s or 0)
        elif raw.isdigit():
            hour, minute = (int(raw), 0) if len(raw) <= 2 else (int(raw[:-2]), int(raw[-2:]))
        else:
            raise ValueError
    except ValueError:
        raise ValueError(f"“{text}” isn’t a time. Use a form like 9:30 or 13:00.") from None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"“{text}” isn’t a valid time of day.")
    return hour * 60 + minute


def parse_date(text: str) -> date:
    raw = text.strip()
    try:
        return date.fromisoformat(raw)
    except ValueError:
        pass
    parts = raw.replace("-", "/").replace(".", "/").split("/")
    try:
        if len(parts) == 3:
            day, month, year = (int(p) for p in parts)
            return date(year, month, day)
    except ValueError:
        pass
    raise ValueError(f"“{text}” isn’t a date. Use 2026-10-28 or 28/10/2026.")


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def clean_id(text: str, what: str) -> str:
    value = text.strip()
    if not value:
        raise ValueError(f"Give the {what} an ID.")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_\-]*", value) or "__" in value:
        raise ValueError(f"A {what} ID uses letters, digits, “-” and single “_” only (no spaces).")
    return value


def unique_id(base: str, taken: set[str]) -> str:
    n, candidate = 1, f"{base}_1"
    while candidate in taken:
        n += 1
        candidate = f"{base}_{n}"
    return candidate


def allocate_id(base: str, taken: set[str]) -> str:
    if base not in taken:
        return base
    n, candidate = 2, f"{base}_2"
    while candidate in taken:
        n += 1
        candidate = f"{base}_{n}"
    return candidate


def slug_id(text: str) -> str:
    value = re.sub(r"[^A-Za-z0-9]+", "_", text.strip()).strip("_").casefold()
    return value or "event"


def slot_layout(timetable: dict[str, Any]) -> list[dict[str, Any]]:
    """The ordered slots and breaks that make up one day of a timetable."""
    breaks = sorted(timetable.get("breaks", []), key=lambda b: _minutes(b["start_time"]))
    cursor = _minutes(timetable["start_time"])
    finish = _minutes(timetable["end_time"])
    length = max(1, int(timetable.get("period_minutes", 45)))
    period, out = 1, []
    for _ in range(500):
        if cursor >= finish:
            break
        brk = next((b for b in breaks if _minutes(b["start_time"]) == cursor), None)
        if brk:
            end = min(_minutes(brk["end_time"]), finish)
            out.append({"kind": "break", "start": cursor, "end": end, "name": brk.get("name", "Break")})
            cursor = max(end, cursor + 1)
            continue
        upcoming = [_minutes(b["start_time"]) for b in breaks if _minutes(b["start_time"]) > cursor]
        end = min(cursor + length, min(upcoming, default=finish), finish)
        if end <= cursor:
            break
        out.append({"kind": "slot", "period": period, "start": cursor, "end": end})
        cursor, period = end, period + 1
    return out


def empty_config() -> dict[str, Any]:
    return {"version": CONFIG_VERSION, "groups": [], "timetables": []}


def _school_template() -> dict[str, Any]:
    return {
        "groups": [{"id": "school", "name": "School", "description": "Weekday school timetable"}],
        "timetables": [{
            "id": "school_week", "name": "School week", "description": "", "place_tag": "",
            "days": ["MON", "TUE", "WED", "THU", "FRI"],
            "start_time": "06:30", "end_time": "11:15", "period_minutes": 45,
            "breaks": [{
                "id": "recess", "name": "Giải lao", "start_time": "08:30",
                "end_time": "09:00", "priority": "HIGH", "override_policy": "never",
            }],
            "activities": [],
        }],
    }


@dataclass
class Block:
    kind: str  # custom | slot | ghost | break
    start: datetime
    end: datetime
    name: str
    priority: str = "NORMAL"
    rule: Any = None
    tt: dict | None = None
    act: dict | None = None
    period: int = 0

    @property
    def key(self) -> tuple:
        return (self.kind, self.start.isoformat(), self.name)

    @property
    def start_min(self) -> int:
        return self.start.hour * 60 + self.start.minute

    @property
    def end_min(self) -> int:
        return 1440 if self.end.date() > self.start.date() else self.end.hour * 60 + self.end.minute


class Chips(tk.Frame):
    """Google-style color-coded priority chips."""

    def __init__(self, master, options, variable, font, use_default=False):
        pal = _get_palette()
        super().__init__(master, bg=pal["PANEL"])
        self.variable = variable
        self.use_default = use_default
        self.chips: dict[str, tk.Label] = {}
        for value, label in options:
            chip = tk.Label(
                self, text=label, font=font, padx=8, pady=4, cursor="hand2",
                takefocus=True, highlightthickness=1,
            )
            chip.pack(side="left", padx=(0, 4))
            chip.bind("<Button-1>", lambda _e, v=value: variable.set(v))
            chip.bind("<space>", lambda _e, v=value: variable.set(v))
            chip.bind("<Return>", lambda _e, v=value: variable.set(v))
            self.chips[value] = chip
        variable.trace_add("write", lambda *_: self.restyle())
        self.restyle()

    def restyle(self):
        pal = _get_palette()
        self.configure(bg=pal["PANEL"])
        current = self.variable.get()
        for value, chip in self.chips.items():
            if value == "":
                fill, edge, fg_on = pal["WHITE"], pal["INK_SOFT"], pal["WHITE"]
            else:
                fill, edge, fg_on = pal["PRIORITY"].get(value, pal["PRIORITY"]["NORMAL"])
            if value == current:
                chip.configure(bg=edge if value == "" else fill, fg=fg_on,
                               highlightbackground=pal["INK"], highlightcolor=pal["INK"])
            else:
                chip.configure(bg=pal["WHITE"], fg=pal["INK"],
                               highlightbackground=pal["CONTROL_EDGE"], highlightcolor=pal["ACCENT"])


class ScrollFrame(tk.Frame):
    """A vertically scrolling container. Put children in ``.body``."""

    def __init__(self, master, bg=None):
        bg = bg or _get_palette()["PANEL"]
        super().__init__(master, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.body = tk.Frame(self.canvas, bg=bg)
        self._window = self.canvas.create_window(0, 0, anchor="nw", window=self.body)
        self.bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._window, width=e.width))
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind_all(sequence, self._wheel, add="+")

    def set_bg(self, bg: str):
        self.configure(bg=bg)
        self.canvas.configure(bg=bg)
        self.body.configure(bg=bg)

    def _over_me(self, event) -> bool:
        widget = self.winfo_containing(event.x_root, event.y_root)
        while widget is not None:
            if widget is self:
                return True
            widget = widget.master
        return False

    def _wheel(self, event):
        if not self._over_me(event) or self.canvas.yview() == (0.0, 1.0):
            return
        step = -1 if (event.num == 4 or getattr(event, "delta", 0) > 0) else 1
        self.canvas.yview_scroll(step * 2, "units")

    def to_top(self):
        self.canvas.yview_moveto(0)


# ── Application ────────────────────────────────────────────────────────────
class UnifiedCalendarGUI:
    def __init__(
        self,
        root: tk.Tk,
        calendar_path: str | Path | None = None,
        config_path: str | Path | None = None,
        focus: str | None = None,
    ):
        self.root = root
        root.title("Calendar")
        root.geometry("1380x860")
        root.minsize(1100, 660)
        self.k = max(1.0, root.winfo_fpixels("1i") / 96.0)

        self.calendar_path = Path(calendar_path) if calendar_path else Path("data/calendar.json")
        self.config_path = Path(config_path) if config_path else Path("data/groups_schedules.json")
        self.state = CalendarState()
        self.config: dict[str, Any] = empty_config()

        self.view = tk.StringVar(value="Week")
        self.show_free = tk.BooleanVar(value=True)
        self.show_free_time = tk.BooleanVar(value=False)
        self.cmd_var = tk.StringVar()
        self.status_var = tk.StringVar(value="")
        self.title_var = tk.StringVar()
        self.anchor = date.today()
        self.mini_month = self.anchor.replace(day=1)

        self.blocks: list[Block] = []
        self.hits: list[tuple] = []
        self.mini_hits: list[tuple] = []
        self.sel_key: tuple | None = None
        self.draft: tuple[date, date, int, int] | None = None
        self.edit_rule_id: str | None = None
        self.slot_ctx: dict[str, Any] | None = None
        self.sl_groups: list[str] = []
        self._group_choice: dict[str, str] = {}
        self.tt_id: str | None = None
        self.group_sel: str | None = None
        self.hour_range = (6, 22)
        self._undo: list[tuple] = []
        self._press: tuple[int, int] | None = None
        self._dragged = False
        self._redraw_job = None
        self._break_rows: list[dict[str, Any]] = []
        self.fill_ctx: dict[str, Any] | None = None
        self.edit_source: date | None = None
        self.handle: tuple | None = None
        self._fill_drag: dict[str, Any] | None = None
        self._fill_preview: tuple | None = None
        self._press_ghost: Block | None = None
        self._cmd_history: list[str] = []
        self._cmd_pos = 0
        self._conflicts: list[dict] = []
        self._member_refs: list[tuple[str, str]] = []
        self._chip_widgets: list[Chips] = []

        self._make_fonts()
        self._make_styles()
        self._build()
        self._bind_keys()
        self.view.trace_add("write", lambda *_: self._on_view_change())
        self.show_free.trace_add("write", lambda *_: self._redraw())
        self.show_free_time.trace_add("write", lambda *_: self._redraw())
        self._load_data()
        if focus == "timetables" and self.config["timetables"]:
            self._open_timetable(self.config["timetables"][0]["id"], focus=False)
        self._tick()

    # ── setup ──────────────────────────────────────────────────────────────
    def S(self, value: float) -> int:
        return int(round(value * self.k))

    def _make_fonts(self):
        families = set(tkfont.families(self.root))

        def pick(*names):
            return next((n for n in names if n in families), tkfont.nametofont("TkDefaultFont").actual("family"))

        ui = pick("Segoe UI", "Roboto", "Noto Sans", "Helvetica Neue", "DejaVu Sans")
        head = pick("Segoe UI", "Roboto", "Noto Sans", "DejaVu Sans")
        self.f_ui = tkfont.Font(family=ui, size=10)
        self.f_small = tkfont.Font(family=ui, size=9)
        self.f_bold = tkfont.Font(family=ui, size=10, weight="bold")
        self.f_block = tkfont.Font(family=ui, size=9, weight="bold")
        self.f_hour = tkfont.Font(family=ui, size=8)
        self.f_title = tkfont.Font(family=head, size=16)
        self.f_head = tkfont.Font(family=head, size=12, weight="bold")
        self.f_num = tkfont.Font(family=head, size=15)
        self.f_create = tkfont.Font(family=head, size=10, weight="bold")
        self.root.option_add("*TCombobox*Listbox.font", self.f_ui)

    def _make_styles(self):
        pal = _get_palette()
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", background=pal["PANEL"], foreground=pal["INK"], font=self.f_ui,
                        bordercolor=pal["CONTROL_EDGE"], focuscolor=pal["ACCENT"])
        style.configure("TFrame", background=pal["PANEL"])
        style.configure("TLabel", background=pal["PANEL"], foreground=pal["INK"])
        style.configure("TEntry", fieldbackground=pal["WHITE"], foreground=pal["INK"], padding=6,
                        bordercolor=pal["CONTROL_EDGE"], lightcolor=pal["WHITE"], darkcolor=pal["WHITE"])
        style.map("TEntry", bordercolor=[("focus", pal["ACCENT"])])
        style.configure("TCombobox", fieldbackground=pal["WHITE"], background=pal["WHITE"], foreground=pal["INK"],
                        padding=6, arrowcolor=pal["INK_SOFT"], bordercolor=pal["CONTROL_EDGE"],
                        lightcolor=pal["WHITE"], darkcolor=pal["WHITE"])
        style.map("TCombobox", bordercolor=[("focus", pal["ACCENT"])], fieldbackground=[("readonly", pal["WHITE"])],
                  selectbackground=[("readonly", pal["WHITE"])], selectforeground=[("readonly", pal["INK"])])
        style.configure("TButton", padding=(12, 6), width=0, background=pal["WHITE"], foreground=pal["INK"],
                        bordercolor=pal["CONTROL_EDGE"], relief="flat")
        style.map("TButton", background=[("active", pal["SURFACE_HOVER"])], bordercolor=[("focus", pal["ACCENT"])])
        style.configure("Accent.TButton", background=pal["ACCENT"], foreground="#202124" if DARK_MODE else "#FFFFFF",
                        bordercolor=pal["ACCENT"])
        style.map("Accent.TButton", background=[("active", pal["ACCENT_HOVER"])])
        style.configure("Danger.TButton", background=pal["WHITE"], foreground=pal["ERROR"], bordercolor=pal["ERROR"])
        style.map("Danger.TButton", background=[("active", pal["SURFACE_HOVER"])])
        style.configure("Quiet.TButton", background=pal["PANEL"], bordercolor=pal["PANEL"], foreground=pal["INK_SOFT"])
        style.map("Quiet.TButton", background=[("active", pal["SURFACE_HOVER"])], foreground=[("active", pal["INK"])],
                  bordercolor=[("focus", pal["ACCENT"])])
        style.configure("Nav.TButton", padding=(10, 5), background=pal["HEADER"], foreground=pal["INK"],
                        bordercolor=pal["CONTROL_EDGE"])
        style.map("Nav.TButton", background=[("active", pal["SURFACE_HOVER"])])
        style.configure("Seg.Toolbutton", padding=(14, 5), width=0, background=pal["HEADER"], foreground=pal["INK_SOFT"],
                        bordercolor=pal["CONTROL_EDGE"])
        style.map("Seg.Toolbutton", background=[("selected", pal["ACCENT_SOFT"]), ("active", pal["SURFACE_HOVER"])],
                  foreground=[("selected", pal["ACCENT"])])
        style.configure("Day.Toolbutton", padding=(4, 4), width=0, background=pal["WHITE"], foreground=pal["INK_SOFT"],
                        bordercolor=pal["CONTROL_EDGE"])
        style.map("Day.Toolbutton", background=[("selected", pal["ACCENT"]), ("active", pal["SURFACE_HOVER"])],
                  foreground=[("selected", "#202124" if DARK_MODE else "#FFFFFF")])
        style.configure("TCheckbutton", background=pal["PANEL"], foreground=pal["INK"])
        style.map("TCheckbutton", background=[("active", pal["PANEL"])])
        style.configure("Vertical.TScrollbar", background=pal["RULE_STRONG"], troughcolor=pal["PAPER"],
                        bordercolor=pal["PAPER"], arrowcolor=pal["INK_SOFT"])

    def _recolor_tree(self, widget, old_panels, old_papers, old_whites):
        pal = _get_palette()
        try:
            cls = widget.winfo_class()
            if cls in ("Frame", "Labelframe"):
                bg = widget.cget("bg")
                if bg in old_panels:
                    widget.configure(bg=pal["PANEL"])
                elif bg in old_papers:
                    widget.configure(bg=pal["PAPER"])
                elif bg in old_whites:
                    widget.configure(bg=pal["WHITE"])
                else:
                    widget.configure(bg=pal["RULE"])
            elif cls == "Label":
                bg = widget.cget("bg")
                widget.configure(bg=pal["WHITE"] if bg in old_whites else pal["PANEL"])
                fg = widget.cget("fg")
                if fg in (LIGHT_PALETTE["INK"], DARK_PALETTE["INK"]):
                    widget.configure(fg=pal["INK"])
                elif fg in (LIGHT_PALETTE["INK_SOFT"], DARK_PALETTE["INK_SOFT"]):
                    widget.configure(fg=pal["INK_SOFT"])
                elif fg in (LIGHT_PALETTE["INK_FAINT"], DARK_PALETTE["INK_FAINT"]):
                    widget.configure(fg=pal["INK_FAINT"])
            elif cls == "Listbox":
                widget.configure(bg=pal["WHITE"], fg=pal["INK"], highlightbackground=pal["CONTROL_EDGE"],
                                 highlightcolor=pal["ACCENT"], selectbackground=pal["ACCENT"],
                                 selectforeground="#202124" if DARK_MODE else "#FFFFFF")
            elif cls == "Canvas":
                if widget not in (self.head, self.body):
                    widget.configure(bg=pal["PANEL"])
        except tk.TclError:
            pass
        for child in widget.winfo_children():
            self._recolor_tree(child, old_panels, old_papers, old_whites)

    def _toggle_dark_mode(self):
        global DARK_MODE
        DARK_MODE = not DARK_MODE
        pal = _get_palette()
        self._make_styles()
        self.root.configure(bg=pal["PANEL"])
        self.side.set_bg(pal["PANEL"])
        self.inspector.set_bg(pal["PANEL"])
        self.head.configure(bg=pal["PAPER"], highlightbackground=pal["PAPER"])
        self.body.configure(bg=pal["PAPER"], highlightbackground=pal["PAPER"], highlightcolor=pal["ACCENT"])
        old_panels = {LIGHT_PALETTE["PANEL"], DARK_PALETTE["PANEL"], LIGHT_PALETTE["HEADER"], DARK_PALETTE["HEADER"]}
        old_papers = {LIGHT_PALETTE["PAPER"], DARK_PALETTE["PAPER"]}
        old_whites = {LIGHT_PALETTE["WHITE"], DARK_PALETTE["WHITE"]}
        self._recolor_tree(self.root, old_panels, old_papers, old_whites)
        self._paint_create_btn()
        self._draw_legend()
        for chip in self._chip_widgets:
            chip.restyle()
        self._refresh_sidebar()
        self._redraw()

    # ── layout ─────────────────────────────────────────────────────────────
    def _build(self):
        pal = _get_palette()
        root = self.root
        root.configure(bg=pal["PANEL"])
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=1)

        # Google Calendar Top App Bar
        bar = tk.Frame(root, bg=pal["HEADER"], padx=self.S(16), pady=self.S(10))
        bar.grid(row=0, column=0, sticky="ew")

        # App emblem + title
        badge = tk.Canvas(bar, width=self.S(28), height=self.S(28), bg=pal["HEADER"], highlightthickness=0)
        badge.pack(side="left", padx=(0, self.S(10)))
        badge.create_rectangle(2, 2, self.S(26), self.S(26), fill="#1A73E8", outline="")
        badge.create_rectangle(2, 2, self.S(26), self.S(8), fill="#1557B0", outline="")
        badge.create_text(self.S(14), self.S(17), text=str(date.today().day), fill="#FFFFFF", font=self.f_small)

        tk.Label(bar, text="Calendar", font=self.f_title, bg=pal["HEADER"], fg=pal["INK"]).pack(side="left", padx=(0, self.S(24)))
        ttk.Button(bar, text="Today", style="Nav.TButton", command=self._today).pack(side="left")
        ttk.Button(bar, text="‹", style="Nav.TButton", width=2, command=lambda: self._step(-1)).pack(side="left", padx=(self.S(12), 2))
        ttk.Button(bar, text="›", style="Nav.TButton", width=2, command=lambda: self._step(1)).pack(side="left", padx=(2, self.S(14)))
        tk.Label(bar, textvariable=self.title_var, font=self.f_title, bg=pal["HEADER"], fg=pal["INK"]).pack(side="left")

        files = ttk.Menubutton(bar, text="⚙  Menu")
        menu = tk.Menu(files, tearoff=False, font=self.f_ui)
        menu.add_command(label="Open calendar…", command=self._browse_calendar)
        menu.add_command(label="Open timetables and groups…", command=self._browse_config)
        menu.add_command(label="Reload from disk", command=self._load_data)
        menu.add_separator()
        menu.add_command(label="Show calendar as commands…", command=self._show_commands)
        menu.add_command(label="Export timetables to another calendar…", command=self._export_calendar_as)
        menu.add_separator()
        menu.add_command(label="Toggle Dark Mode    Ctrl+D", command=self._toggle_dark_mode)
        menu.add_command(label="Undo last change    Ctrl+Z", command=self._undo_last)
        files["menu"] = menu
        files.pack(side="right")

        seg = tk.Frame(bar, bg=pal["HEADER"])
        seg.pack(side="right", padx=self.S(12))
        for label in ("Week", "Month"):
            ttk.Radiobutton(seg, text=label, value=label, variable=self.view, style="Seg.Toolbutton").pack(side="left")

        self.conflicts_btn = ttk.Button(bar, text="Conflicts", command=self._show_conflicts)
        self.conflicts_btn.pack(side="right")

        tk.Frame(root, bg=pal["RULE"], height=1).grid(row=1, column=0, sticky="ew")

        # Three columns: Left Drawer | Main Calendar Grid | Right Inspector
        main = tk.Frame(root, bg=pal["PANEL"])
        main.grid(row=2, column=0, sticky="nsew")
        main.rowconfigure(0, weight=1)
        main.columnconfigure(2, weight=1)

        self.side = ScrollFrame(main, pal["PANEL"])
        self.side.configure(width=self.S(256))
        self.side.grid(row=0, column=0, sticky="ns")
        self.side.pack_propagate(False)
        tk.Frame(main, bg=pal["RULE"], width=1).grid(row=0, column=1, sticky="ns")

        center = tk.Frame(main, bg=pal["PAPER"])
        center.grid(row=0, column=2, sticky="nsew")
        tk.Frame(main, bg=pal["RULE"], width=1).grid(row=0, column=3, sticky="ns")

        self.inspector = ScrollFrame(main, pal["PANEL"])
        self.inspector.configure(width=self.S(348))
        self.inspector.grid(row=0, column=4, sticky="ns")
        self.inspector.pack_propagate(False)

        self._build_sidebar(self.side.body)
        self._build_grid(center)
        self._build_inspector()

        # Bottom Command & Status Strip
        tk.Frame(root, bg=pal["RULE"], height=1).grid(row=3, column=0, sticky="ew")
        cmd = tk.Frame(root, bg=pal["PANEL"], padx=self.S(14), pady=self.S(6))
        cmd.grid(row=4, column=0, sticky="ew")
        tk.Label(cmd, text="Quick Command", font=self.f_small, bg=pal["PANEL"], fg=pal["INK_SOFT"]).pack(side="left", padx=(0, 8))
        self.cmd_entry = ttk.Entry(cmd, textvariable=self.cmd_var, font=self.f_ui)
        self.cmd_entry.pack(side="left", fill="x", expand=True)
        ttk.Button(cmd, text="Run", style="Accent.TButton", command=self._run_command).pack(side="left", padx=(8, 0))
        ttk.Button(cmd, text="?", style="Quiet.TButton", command=self._show_command_help).pack(side="left", padx=(4, 0))
        self.cmd_entry.bind("<Return>", lambda _e: self._run_command())
        self.cmd_entry.bind("<Up>", lambda _e: self._history(-1))
        self.cmd_entry.bind("<Down>", lambda _e: self._history(1))
        self.cmd_entry.bind("<FocusIn>", lambda _e: self.status_var.set(
            "Type a command (? for examples). Days like “wed” mean the next one from the date you’re viewing."))

        tk.Frame(root, bg=pal["RULE"], height=1).grid(row=5, column=0, sticky="ew")
        foot = tk.Frame(root, bg=pal["PANEL"], padx=self.S(14), pady=self.S(5))
        foot.grid(row=6, column=0, sticky="ew")
        tk.Label(foot, textvariable=self.status_var, font=self.f_small, bg=pal["PANEL"], fg=pal["INK_SOFT"]).pack(side="left")
        self.files_var = tk.StringVar()
        tk.Label(foot, textvariable=self.files_var, font=self.f_small, bg=pal["PANEL"], fg=pal["INK_FAINT"]).pack(side="right")

    def _paint_create_btn(self):
        pal = _get_palette()
        c = self.create_canvas
        c.delete("all")
        c.configure(bg=pal["PANEL"])
        w, h = self.S(136), self.S(44)
        r = h // 2
        # Pill shape
        c.create_oval(2, 2, h - 2, h - 2, fill=pal["WHITE"], outline=pal["CONTROL_EDGE"])
        c.create_oval(w - h + 2, 2, w - 2, h - 2, fill=pal["WHITE"], outline=pal["CONTROL_EDGE"])
        c.create_rectangle(r, 2, w - r, h - 2, fill=pal["WHITE"], outline="")
        c.create_line(r, 2, w - r, 2, fill=pal["CONTROL_EDGE"])
        c.create_line(r, h - 2, w - r, h - 2, fill=pal["CONTROL_EDGE"])
        # Google 4-color "+" icon
        cx, cy, arm = self.S(24), h // 2, self.S(8)
        c.create_line(cx, cy - arm, cx, cy, fill="#EA4335", width=3)
        c.create_line(cx, cy, cx, cy + arm, fill="#34A853", width=3)
        c.create_line(cx - arm, cy, cx, cy, fill="#FBBC05", width=3)
        c.create_line(cx, cy, cx + arm, cy, fill="#4285F4", width=3)
        c.create_text(self.S(44), cy, text="Create", anchor="w", font=self.f_create, fill=pal["INK"])

    def _build_sidebar(self, side):
        pal = _get_palette()
        pad = self.S(14)

        # Google Calendar "+ Create" floating pill button
        self.create_canvas = tk.Canvas(side, width=self.S(136), height=self.S(44), bg=pal["PANEL"],
                                       highlightthickness=0, cursor="hand2")
        self.create_canvas.pack(padx=pad, pady=(pad, self.S(10)), anchor="w")
        self._paint_create_btn()
        self.create_canvas.bind("<Button-1>", lambda _e: self._new_event())

        # Mini Month Navigator
        self.mini = tk.Canvas(side, bg=pal["PANEL"], highlightthickness=0, width=self.S(216), height=self.S(198))
        self.mini.pack(padx=pad, pady=(4, 6), anchor="w")
        self.mini.bind("<Button-1>", self._mini_click)

        tk.Frame(side, bg=pal["RULE"], height=1).pack(fill="x", padx=pad, pady=8)
        head = tk.Frame(side, bg=pal["PANEL"])
        head.pack(fill="x", padx=pad)
        tk.Label(head, text="My Timetables", font=self.f_bold, bg=pal["PANEL"], fg=pal["INK"]).pack(side="left")
        add = ttk.Menubutton(head, text="+", style="Quiet.TButton")
        add_menu = tk.Menu(add, tearoff=False, font=self.f_ui)
        add_menu.add_command(label="School template", command=self._add_school_template)
        add_menu.add_command(label="Blank timetable", command=self._add_blank_timetable)
        add["menu"] = add_menu
        add.pack(side="right")

        self.tt_rows = tk.Frame(side, bg=pal["PANEL"])
        self.tt_rows.pack(fill="x", padx=pad, pady=(4, 0))
        ttk.Checkbutton(side, text="Show empty timetable slots", variable=self.show_free).pack(
            anchor="w", padx=pad, pady=(8, 0))
        ttk.Checkbutton(side, text="Highlight free time gaps", variable=self.show_free_time).pack(
            anchor="w", padx=pad, pady=(4, 0))

        tk.Frame(side, bg=pal["RULE"], height=1).pack(fill="x", padx=pad, pady=12)
        head = tk.Frame(side, bg=pal["PANEL"])
        head.pack(fill="x", padx=pad)
        tk.Label(head, text="Groups", font=self.f_bold, bg=pal["PANEL"], fg=pal["INK"]).pack(side="left")
        ttk.Button(head, text="+", style="Quiet.TButton", command=self._add_group).pack(side="right")
        self.group_rows = tk.Frame(side, bg=pal["PANEL"])
        self.group_rows.pack(fill="x", padx=pad, pady=(4, 0))

        tk.Frame(side, bg=pal["RULE"], height=1).pack(fill="x", padx=pad, pady=12)
        self.legend_canvas = tk.Canvas(side, bg=pal["PANEL"], highlightthickness=0, width=self.S(216), height=self.S(168))
        self.legend_canvas.pack(padx=pad, pady=(0, pad), anchor="w")
        self._draw_legend()

    def _draw_legend(self):
        pal = _get_palette()
        legend = self.legend_canvas
        legend.delete("all")
        legend.configure(bg=pal["PANEL"])
        y = self.S(4)
        for value, label in PRIORITY_LABELS:
            fill, edge, _ = pal["PRIORITY"][value]
            legend.create_oval(2, y + 1, self.S(14), y + self.S(13), fill=fill, outline="")
            legend.create_text(self.S(24), y + self.S(7), text=label, anchor="w", font=self.f_small, fill=pal["INK_SOFT"])
            y += self.S(21)
        legend.create_rectangle(2, y + 1, self.S(14), y + self.S(13), fill=pal["BREAK_FILL"], outline=pal["RULE"])
        legend.create_text(self.S(24), y + self.S(7), text="Break", anchor="w", font=self.f_small, fill=pal["INK_SOFT"])
        y += self.S(21)
        legend.create_rectangle(2, y + 1, self.S(14), y + self.S(13), fill=pal["PAPER"], outline=pal["CONTROL_EDGE"], dash=(2, 2))
        legend.create_text(self.S(24), y + self.S(7), text="Empty timetable slot", anchor="w", font=self.f_small, fill=pal["INK_SOFT"])
        y += self.S(21)
        legend.create_rectangle(2, y + 1, self.S(14), y + self.S(13), fill=pal["FREE_FILL"], outline="")
        legend.create_text(self.S(24), y + self.S(7), text="Free time", anchor="w", font=self.f_small, fill=pal["INK_SOFT"])

    def _build_grid(self, parent):
        pal = _get_palette()
        parent.rowconfigure(1, weight=1)
        parent.columnconfigure(0, weight=1)
        self.head = tk.Canvas(parent, bg=pal["PAPER"], highlightthickness=2, highlightbackground=pal["PAPER"], height=self.S(74))
        self.head.grid(row=0, column=0, sticky="ew")
        self.body = tk.Canvas(parent, bg=pal["PAPER"], highlightthickness=2, highlightbackground=pal["PAPER"],
                              highlightcolor=pal["ACCENT"], takefocus=True)
        self.body.grid(row=1, column=0, sticky="nsew")
        sb = ttk.Scrollbar(parent, orient="vertical", command=self.body.yview)
        sb.grid(row=1, column=1, sticky="ns")
        tk.Frame(parent, bg=pal["PAPER"], width=sb.winfo_reqwidth()).grid(row=0, column=1)
        self.body.configure(yscrollcommand=sb.set)
        tk.Frame(parent, bg=pal["RULE"], height=1).grid(row=0, column=0, sticky="sew")
        self.body.bind("<Configure>", lambda _e: self._schedule_redraw())
        self.body.bind("<ButtonPress-1>", self._on_press)
        self.body.bind("<B1-Motion>", self._on_drag)
        self.body.bind("<ButtonRelease-1>", self._on_release)
        self.body.bind("<Double-Button-1>", self._on_double)
        self.body.bind("<MouseWheel>", lambda e: self.body.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        self.body.bind("<Button-4>", lambda _e: self.body.yview_scroll(-1, "units"))
        self.body.bind("<Button-5>", lambda _e: self.body.yview_scroll(1, "units"))
        self.body.bind("<FocusIn>", lambda _e: self._grid_focus_in())
        for key, step in (("<Up>", ("move", -1)), ("<Down>", ("move", 1)), ("<Left>", ("hop", -1)), ("<Right>", ("hop", 1))):
            self.body.bind(key, lambda e, s=step: self._grid_key(s))
        for key in ("<Return>", "<space>"):
            self.body.bind(key, lambda _e: self._grid_activate())

    # ── inspector panels ───────────────────────────────────────────────────
    def _label(self, parent, text):
        pal = _get_palette()
        return tk.Label(parent, text=text, font=self.f_small, bg=pal["PANEL"], fg=pal["INK_SOFT"], anchor="w")

    def _field(self, parent, label, var, values=None, side=None, submit=None):
        pal = _get_palette()
        box = tk.Frame(parent, bg=pal["PANEL"])
        self._label(box, label).pack(anchor="w")
        if values:
            widget = ttk.Combobox(box, textvariable=var, values=values, state="readonly", font=self.f_ui)
        else:
            widget = ttk.Entry(box, textvariable=var, font=self.f_ui)
            if submit:
                widget.bind("<Return>", lambda _e: submit())
        widget.pack(fill="x", pady=(2, 0))
        if side:
            box.pack(side="left", fill="x", expand=True, padx=(0, 8) if side == "first" else 0)
        else:
            box.pack(fill="x", pady=(0, 10))
        return widget

    def _pair(self, parent):
        row = tk.Frame(parent, bg=_get_palette()["PANEL"])
        row.pack(fill="x", pady=(0, 10))
        return row

    def _message(self, parent, var, color):
        label = tk.Label(parent, textvariable=var, font=self.f_small, bg=_get_palette()["PANEL"], fg=color, anchor="w",
                         wraplength=self.S(276), justify="left")
        label.pack(fill="x", pady=(0, 6))
        return label

    def _build_inspector(self):
        pal = _get_palette()
        pad = self.S(16)
        wrap = self.S(280)
        host = self.inspector.body
        self.panels: dict[str, tk.Frame] = {}
        for name in ("empty", "event", "fill", "slot", "timetable", "group"):
            self.panels[name] = tk.Frame(host, bg=pal["PANEL"], padx=pad, pady=pad)

        # empty
        p = self.panels["empty"]
        tk.Label(p, text="Event & Slot Details", font=self.f_head, bg=pal["PANEL"], fg=pal["INK"], anchor="w").pack(fill="x")
        tk.Label(
            p, justify="left", anchor="w", wraplength=wrap, font=self.f_ui, bg=pal["PANEL"], fg=pal["INK_SOFT"],
            text=("Click + Create or drag across the calendar grid to schedule an event.\n\n"
                  "Click any existing event, timetable slot, or break to edit it in place.\n\n"
                  "Shortcuts\n"
                  "N  New event      T  Jump to Today\n"
                  "W / M  Switch Week / Month view\n"
                  "Ctrl+D  Toggle Dark Mode\n"
                  "Ctrl+Z  Undo last change\n"
                  "Tab + Arrows  Navigate grid by keyboard"),
        ).pack(fill="x", pady=(10, 0))

        # event
        p = self.panels["event"]
        self.ev_title = tk.StringVar(value="New event")
        self.ev_name, self.ev_date = tk.StringVar(), tk.StringVar()
        self.ev_start, self.ev_end = tk.StringVar(), tk.StringVar()
        self.ev_repeat, self.ev_priority = tk.StringVar(value="Once"), tk.StringVar(value="NORMAL")
        self.ev_until, self.ev_reuse_var = tk.StringVar(), tk.StringVar()
        self.ev_days = {d: tk.BooleanVar() for d in DAYS}
        self.ev_hint, self.ev_warn, self.ev_error = tk.StringVar(), tk.StringVar(), tk.StringVar()
        tk.Label(p, textvariable=self.ev_title, font=self.f_head, bg=pal["PANEL"], fg=pal["INK"], anchor="w").pack(fill="x", pady=(0, 10))
        self.ev_reuse = self._field(p, "Reuse an existing activity", self.ev_reuse_var, values=["–"])
        self.ev_reuse.bind("<<ComboboxSelected>>", lambda _e: self._reuse_event())
        self.ev_name_entry = self._field(p, "Title", self.ev_name, submit=lambda: self._save_event())
        self._field(p, "Date", self.ev_date, submit=lambda: self._save_event())
        row = self._pair(p)
        self._field(row, "Starts", self.ev_start, side="first", submit=lambda: self._save_event())
        self._field(row, "Ends", self.ev_end, side="last", submit=lambda: self._save_event())
        self._field(p, "Repeats", self.ev_repeat, values=["Once", "Every week", "Every day"])
        self.ev_repeat_box = tk.Frame(p, bg=pal["PANEL"])
        self.ev_repeat_box.pack(fill="x")
        self.ev_days_frame = tk.Frame(self.ev_repeat_box, bg=pal["PANEL"])
        self._label(self.ev_days_frame, "Repeat on").pack(anchor="w")
        days = tk.Frame(self.ev_days_frame, bg=pal["PANEL"])
        days.pack(fill="x", pady=(3, 0))
        for i, d in enumerate(DAYS):
            ttk.Checkbutton(days, text=DAY_SHORT[i][:2], variable=self.ev_days[d], style="Day.Toolbutton").pack(
                side="left", padx=(0, 3))
        self.ev_until_frame = tk.Frame(self.ev_repeat_box, bg=pal["PANEL"])
        self._field(self.ev_until_frame, "Repeat until (optional)", self.ev_until, submit=lambda: self._save_event())
        self._message(p, self.ev_hint, pal["INK_SOFT"])
        self._label(p, "Color / Priority").pack(anchor="w")
        c1 = Chips(p, PRIORITY_LABELS, self.ev_priority, self.f_small)
        c1.pack(anchor="w", pady=(3, 14))
        self._chip_widgets.append(c1)

        self.ev_msgs = tk.Frame(p, bg=pal["PANEL"])
        self._message(self.ev_msgs, self.ev_warn, pal["WARN"])
        self._message(self.ev_msgs, self.ev_error, pal["ERROR"])
        self.ev_fill_box = tk.Frame(p, bg=pal["PANEL"])
        self.ev_fill_box.pack(fill="x")
        self.ev_fill_btn = ttk.Button(self.ev_fill_box, text="Fill timetable slots instead", style="Quiet.TButton",
                                      command=self._event_to_fill)
        btns = tk.Frame(p, bg=pal["PANEL"])
        btns.pack(fill="x", pady=(2, 0))
        ttk.Button(btns, text="Save", style="Accent.TButton", command=self._save_event).pack(side="left")
        self.ev_delete = ttk.Button(btns, text="Delete", command=self._delete_event)
        self.ev_delete.pack(side="left", padx=6)
        ttk.Button(btns, text="Cancel", style="Quiet.TButton", command=self._close_panel).pack(side="right")

        # single occurrence override
        self.ev_occ_box = tk.Frame(p, bg=pal["PANEL"])
        self.ev_occ_box.pack(fill="x")
        self.ev_occ_frame = tk.Frame(self.ev_occ_box, bg=pal["PANEL"])
        tk.Frame(self.ev_occ_frame, bg=pal["RULE"], height=1).pack(fill="x", pady=(14, 10))
        self.ev_occ_title, self.ev_occ_msg = tk.StringVar(), tk.StringVar()
        self.ev_occ_date, self.ev_occ_start, self.ev_occ_end = tk.StringVar(), tk.StringVar(), tk.StringVar()
        tk.Label(self.ev_occ_frame, textvariable=self.ev_occ_title, font=self.f_bold, bg=pal["PANEL"], fg=pal["INK"], anchor="w").pack(
            fill="x", pady=(0, 2))
        tk.Label(self.ev_occ_frame, text="Edit only this single occurrence without changing the series.", font=self.f_small,
                 bg=pal["PANEL"], fg=pal["INK_SOFT"], anchor="w", wraplength=wrap, justify="left").pack(fill="x", pady=(0, 8))
        self._field(self.ev_occ_frame, "Move to date", self.ev_occ_date, submit=lambda: self._occurrence("apply"))
        row = self._pair(self.ev_occ_frame)
        self._field(row, "Starts", self.ev_occ_start, side="first", submit=lambda: self._occurrence("apply"))
        self._field(row, "Ends", self.ev_occ_end, side="last", submit=lambda: self._occurrence("apply"))
        self._message(self.ev_occ_frame, self.ev_occ_msg, pal["ERROR"])
        occ_btns = tk.Frame(self.ev_occ_frame, bg=pal["PANEL"])
        occ_btns.pack(fill="x")
        ttk.Button(occ_btns, text="Update this day", command=lambda: self._occurrence("apply")).pack(side="left")
        ttk.Button(occ_btns, text="Cancel this day", style="Danger.TButton",
                   command=lambda: self._occurrence("cancel")).pack(side="left", padx=6)
        for var in (self.ev_warn, self.ev_error):
            var.trace_add("write", lambda *_: self._sync_event_messages())
        self.ev_repeat.trace_add("write", lambda *_: (self._sync_repeat_fields(), self._update_hint()))
        self.ev_date.trace_add("write", lambda *_: self._update_hint())
        for var in self.ev_days.values():
            var.trace_add("write", lambda *_: self._update_hint())

        # fill timetable slots
        p = self.panels["fill"]
        self.fl_summary, self.fl_error = tk.StringVar(), tk.StringVar()
        self.fl_name, self.fl_priority = tk.StringVar(), tk.StringVar(value="")
        self.fl_reuse_var, self.fl_group_var = tk.StringVar(), tk.StringVar(value="No group")
        self._fill_group_choice: dict[str, str] = {"No group": ""}
        tk.Label(p, text="Fill timetable slots", font=self.f_head, bg=pal["PANEL"], fg=pal["INK"], anchor="w").pack(fill="x")
        tk.Label(p, textvariable=self.fl_summary, font=self.f_small, bg=pal["PANEL"], fg=pal["INK_SOFT"], anchor="w",
                 wraplength=wrap, justify="left").pack(fill="x", pady=(2, 12))
        self.fl_reuse = self._field(p, "Reuse an existing activity", self.fl_reuse_var, values=["–"])
        self.fl_reuse.bind("<<ComboboxSelected>>", lambda _e: self._reuse_fill())
        self.fl_name_entry = self._field(p, "Subject", self.fl_name, submit=lambda: self._save_fill())
        self._label(p, "Color / Priority").pack(anchor="w")
        c2 = Chips(p, [("", "Default")] + PRIORITY_LABELS, self.fl_priority, self.f_small, use_default=True)
        c2.pack(anchor="w", pady=(3, 14))
        self._chip_widgets.append(c2)
        self.fl_group = self._field(p, "Group (optional)", self.fl_group_var, values=["No group"])
        self._message(p, self.fl_error, pal["ERROR"])
        btns = tk.Frame(p, bg=pal["PANEL"])
        btns.pack(fill="x")
        ttk.Button(btns, text="Fill slots", style="Accent.TButton", command=self._save_fill).pack(side="left")
        ttk.Button(btns, text="Cancel", style="Quiet.TButton", command=self._close_panel).pack(side="right")
        ttk.Button(p, text="Create standalone event instead", style="Quiet.TButton", command=self._fill_to_event).pack(
            anchor="w", pady=(10, 0))

        # timetable slot
        p = self.panels["slot"]
        self.sl_title, self.sl_sub = tk.StringVar(), tk.StringVar()
        self.sl_name, self.sl_start, self.sl_end = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.sl_priority = tk.StringVar(value="")
        self.sl_warn, self.sl_error = tk.StringVar(), tk.StringVar()
        tk.Label(p, textvariable=self.sl_title, font=self.f_head, bg=pal["PANEL"], fg=pal["INK"], anchor="w",
                 wraplength=wrap, justify="left").pack(fill="x")
        tk.Label(p, textvariable=self.sl_sub, font=self.f_small, bg=pal["PANEL"], fg=pal["INK_SOFT"], anchor="w").pack(fill="x", pady=(0, 12))
        self.sl_name_entry = self._field(p, "Subject", self.sl_name, submit=lambda: self._save_slot())
        row = self._pair(p)
        self._field(row, "Starts", self.sl_start, side="first", submit=lambda: self._save_slot())
        self._field(row, "Ends", self.sl_end, side="last", submit=lambda: self._save_slot())
        self._label(p, "Color / Priority").pack(anchor="w")
        c3 = Chips(p, [("", "Default")] + PRIORITY_LABELS, self.sl_priority, self.f_small, use_default=True)
        c3.pack(anchor="w", pady=(3, 14))
        self._chip_widgets.append(c3)

        self._label(p, "Groups").pack(anchor="w", pady=(0, 3))
        self.sl_groups_box = tk.Frame(p, bg=pal["PANEL"])
        self.sl_groups_box.pack(fill="x")
        add_row = tk.Frame(p, bg=pal["PANEL"])
        add_row.pack(fill="x", pady=(4, 10))
        self.sl_group_var = tk.StringVar()
        self.sl_group_combo = ttk.Combobox(add_row, textvariable=self.sl_group_var, state="readonly", font=self.f_small)
        self.sl_group_combo.pack(side="left", fill="x", expand=True)
        ttk.Button(add_row, text="Add", style="Quiet.TButton", command=self._slot_add_group).pack(
            side="left", padx=(6, 0))

        self._label(p, "Copy subject to other days (same slot)").pack(anchor="w")
        self.sl_copy_days = {d: tk.BooleanVar() for d in DAYS}
        copy_row = tk.Frame(p, bg=pal["PANEL"])
        copy_row.pack(fill="x", pady=(3, 4))
        for i, d in enumerate(DAYS):
            ttk.Checkbutton(copy_row, text=DAY_SHORT[i][:2], variable=self.sl_copy_days[d], style="Day.Toolbutton").pack(
                side="left", padx=(0, 3))
        ttk.Button(p, text="Copy to selected days", style="Quiet.TButton", command=self._copy_slot_to_days).pack(
            anchor="w", pady=(0, 10))
        self._message(p, self.sl_warn, pal["WARN"])
        self._message(p, self.sl_error, pal["ERROR"])
        btns = tk.Frame(p, bg=pal["PANEL"])
        btns.pack(fill="x")
        ttk.Button(btns, text="Save slot", style="Accent.TButton", command=self._save_slot).pack(side="left")
        self.sl_clear = ttk.Button(btns, text="Clear", command=self._clear_slot)
        self.sl_clear.pack(side="left", padx=6)
        ttk.Button(btns, text="Cancel", style="Quiet.TButton", command=self._close_panel).pack(side="right")
        ttk.Button(p, text="Edit timetable rules", style="Quiet.TButton", command=self._open_timetable_from_slot).pack(
            anchor="w", pady=(10, 0))

        # timetable rules
        p = self.panels["timetable"]
        self.tt_title = tk.StringVar(value="Timetable")
        self.tt_name, self.tt_id_var = tk.StringVar(), tk.StringVar()
        self.tt_desc, self.tt_place = tk.StringVar(), tk.StringVar()
        self.tt_start, self.tt_end, self.tt_period = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.tt_days = {d: tk.BooleanVar() for d in DAYS}
        self.tt_warn, self.tt_error = tk.StringVar(), tk.StringVar()
        tk.Label(p, textvariable=self.tt_title, font=self.f_head, bg=pal["PANEL"], fg=pal["INK"], anchor="w").pack(fill="x", pady=(0, 10))
        self.tt_name_entry = self._field(p, "Name", self.tt_name, submit=lambda: self._save_timetable())
        self._field(p, "ID", self.tt_id_var, submit=lambda: self._save_timetable())
        self._field(p, "Description", self.tt_desc, submit=lambda: self._save_timetable())
        self._field(p, "Place tag", self.tt_place, submit=lambda: self._save_timetable())
        self._label(p, "Active days").pack(anchor="w")
        days = tk.Frame(p, bg=pal["PANEL"])
        days.pack(fill="x", pady=(3, 10))
        for i, d in enumerate(DAYS):
            ttk.Checkbutton(days, text=DAY_SHORT[i][:2], variable=self.tt_days[d], style="Day.Toolbutton").pack(
                side="left", padx=(0, 3))
        row = self._pair(p)
        self._field(row, "Day starts", self.tt_start, side="first", submit=lambda: self._save_timetable())
        self._field(row, "Day ends", self.tt_end, side="last", submit=lambda: self._save_timetable())
        self._field(p, "Slot length (minutes)", self.tt_period, submit=lambda: self._save_timetable())
        head = tk.Frame(p, bg=pal["PANEL"])
        head.pack(fill="x", pady=(4, 4))
        tk.Label(head, text="Breaks", font=self.f_bold, bg=pal["PANEL"], fg=pal["INK"]).pack(side="left")
        ttk.Button(head, text="+ Add break", style="Quiet.TButton", command=lambda: self._add_break_row()).pack(side="right")
        self.tt_breaks_box = tk.Frame(p, bg=pal["PANEL"])
        self.tt_breaks_box.pack(fill="x")
        self._message(p, self.tt_warn, pal["WARN"])
        self._message(p, self.tt_error, pal["ERROR"])
        btns = tk.Frame(p, bg=pal["PANEL"])
        btns.pack(fill="x")
        ttk.Button(btns, text="Save", style="Accent.TButton", command=self._save_timetable).pack(side="left")
        ttk.Button(btns, text="Delete", style="Danger.TButton", command=self._delete_timetable).pack(side="left", padx=6)
        ttk.Button(btns, text="Cancel", style="Quiet.TButton", command=self._close_panel).pack(side="right")

        # group
        p = self.panels["group"]
        self.gp_name, self.gp_id_var, self.gp_desc = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.gp_error = tk.StringVar()
        tk.Label(p, text="Group", font=self.f_head, bg=pal["PANEL"], fg=pal["INK"], anchor="w").pack(fill="x", pady=(0, 4))
        tk.Label(p, text="Groups label related timetable slots without altering scheduling rules.",
                 font=self.f_small, bg=pal["PANEL"], fg=pal["INK_SOFT"], anchor="w", wraplength=wrap, justify="left").pack(
            fill="x", pady=(0, 10))
        self.gp_name_entry = self._field(p, "Name", self.gp_name, submit=lambda: self._save_group())
        self._field(p, "ID", self.gp_id_var, submit=lambda: self._save_group())
        self._field(p, "Description", self.gp_desc, submit=lambda: self._save_group())
        self.gp_members_lbl = self._label(p, "Members")
        self.gp_members_lbl.pack(anchor="w")
        box = tk.Frame(p, bg=pal["PANEL"])
        box.pack(fill="x", pady=(2, 4))
        self.gp_members = tk.Listbox(box, height=7, exportselection=False, font=self.f_small, activestyle="dotbox",
                                     bg=pal["WHITE"], fg=pal["INK"], relief="flat", highlightthickness=1,
                                     highlightbackground=pal["CONTROL_EDGE"], highlightcolor=pal["ACCENT"],
                                     selectbackground=pal["ACCENT"],
                                     selectforeground="#202124" if DARK_MODE else "#FFFFFF")
        self.gp_members.pack(side="left", fill="x", expand=True)
        self.gp_members.bind("<Double-Button-1>", lambda _e: self._jump_to_member())
        self.gp_members.bind("<Return>", lambda _e: self._jump_to_member())
        tk.Label(p, text="Double-click or press Enter on a member to highlight it on the grid.", font=self.f_small,
                 bg=pal["PANEL"], fg=pal["INK_FAINT"], anchor="w", wraplength=wrap, justify="left").pack(fill="x", pady=(0, 10))
        self._message(p, self.gp_error, pal["ERROR"])
        btns = tk.Frame(p, bg=pal["PANEL"])
        btns.pack(fill="x")
        ttk.Button(btns, text="Save", style="Accent.TButton", command=self._save_group).pack(side="left")
        ttk.Button(btns, text="Delete", style="Danger.TButton", command=self._delete_group).pack(side="left", padx=6)
        ttk.Button(btns, text="Cancel", style="Quiet.TButton", command=self._close_panel).pack(side="right")

        self._show_panel("empty")

    def _show_panel(self, name: str):
        for panel in self.panels.values():
            panel.pack_forget()
        self.panels[name].pack(fill="both", expand=True)
        self.inspector.to_top()

    def _close_panel(self):
        self.sel_key = None
        self.draft = None
        self.edit_rule_id = None
        self.slot_ctx = None
        self.tt_id = None
        self.group_sel = None
        self._show_panel("empty")
        self._refresh_sidebar()
        self._redraw()

    def _sync_event_messages(self):
        self.ev_msgs.pack_forget()
        if self.ev_warn.get() or self.ev_error.get():
            self.ev_msgs.pack(fill="x", before=self.ev_fill_box)

    def _sync_repeat_fields(self):
        for frame in (self.ev_days_frame, self.ev_until_frame):
            frame.pack_forget()
        repeat = self.ev_repeat.get()
        if repeat == "Every week":
            self.ev_days_frame.pack(fill="x", pady=(0, 10))
        if repeat != "Once":
            self.ev_until_frame.pack(fill="x", pady=(0, 2))

    def _update_hint(self):
        try:
            day = parse_date(self.ev_date.get())
        except ValueError:
            self.ev_hint.set("")
            return
        repeat = self.ev_repeat.get()
        picked = [DAY_LONG[i] for i, d in enumerate(DAYS) if self.ev_days[d].get()]
        draft = self.draft
        multi = bool(draft and draft[0] != draft[1] and not self.edit_rule_id)
        text = {
            "Once": (f"One event on each of {(draft[1] - draft[0]).days + 1} days, {DAY_SHORT[draft[0].weekday()]} to "
                     f"{DAY_SHORT[draft[1].weekday()]}." if multi
                     else f"Only on {DAY_LONG[day.weekday()]}, {day.day} {month_calendar.month_abbr[day.month]}."),
            "Every week": ("Every " + (", ".join(picked[:-1]) + " and " + picked[-1] if len(picked) > 1 else picked[0]) + "." if picked else "Pick at least one day."),
            "Every day": "Every day.",
        }.get(repeat, "")
        if repeat != "Once" and not self.edit_rule_id:
            text += f" Starting {day.day} {month_calendar.month_abbr[day.month]}."
            if self.ev_fill_btn.winfo_ismapped():
                text += " For a recurring class slot, fill the timetable instead."
        self.ev_hint.set(text)

    # ── keys ───────────────────────────────────────────────────────────────
    def _bind_keys(self):
        r = self.root
        r.bind("<Control-z>", lambda _e: self._undo_last())
        r.bind("<Control-d>", lambda _e: self._toggle_dark_mode())
        r.bind("<Control-n>", lambda _e: self._new_event())
        r.bind("<Escape>", self._escape)
        r.bind("<Control-k>", lambda _e: (self.cmd_entry.focus_set(), "break")[1])
        for key, fn in [("<Left>", lambda: self._step(-1)), ("<Right>", lambda: self._step(1)),
                        ("<Prior>", lambda: self._step(-1)), ("<Next>", lambda: self._step(1)),
                        ("t", self._today), ("n", self._new_event), ("slash", self.cmd_entry.focus_set),
                        ("w", lambda: self.view.set("Week")), ("m", lambda: self.view.set("Month")),
                        ("<Delete>", self._delete_selected)]:
            r.bind(key, lambda e, f=fn: None if self._typing(e) else f())

    def _typing(self, event) -> bool:
        return event.widget.winfo_class() in ("Entry", "TEntry", "TCombobox", "Text", "Listbox")

    def _escape(self, _event=None):
        self._close_panel()
        self.body.focus_set()

    # ── data ───────────────────────────────────────────────────────────────
    def _read_config(self) -> tuple[dict[str, Any], bool]:
        if not self.config_path.exists():
            return empty_config(), False
        config = load_config(self.config_path)
        try:
            upgraded = json.loads(self.config_path.read_text(encoding="utf-8")).get("version") == 1
        except (OSError, ValueError, AttributeError):
            upgraded = False
        if upgraded:
            backup = self.config_path.with_name(f"{self.config_path.stem}.v1-backup{self.config_path.suffix}")
            if not backup.exists():
                shutil.copy2(self.config_path, backup)
        return config, upgraded

    @staticmethod
    def _reconcile(state: CalendarState, config: dict[str, Any]) -> CalendarState:
        if not config["timetables"]:
            return state
        candidate = state.copy()
        apply_timetables(config, candidate)
        return candidate

    def _load_data(self):
        try:
            state = CalendarState.load(self.calendar_path) if self.calendar_path.exists() else CalendarState()
            config, upgraded = self._read_config()
            reconciled = self._reconcile(state, config)
        except Exception as exc:
            self.status_var.set(f"Couldn’t load: {exc}")
            return
        stale = reconciled.to_dict() != state.to_dict()
        self.state, self.config = reconciled, config
        self._undo.clear()
        self.root.title(f"Calendar — {self.calendar_path.name}")
        self.files_var.set(f"{self.calendar_path.name}  ·  {self.config_path.name}")
        message = f"Loaded {self.calendar_path.name} and {self.config_path.name}"
        if upgraded:
            message += f"  ·  upgraded from v1 (backup: {self.config_path.stem}.v1-backup{self.config_path.suffix})"
        elif stale:
            message += "  ·  timetable entries refreshed; saved on your next change"
        self.status_var.set(message)
        self._close_panel()

    def _browse_calendar(self):
        name = filedialog.askopenfilename(title="Open calendar", filetypes=[("Calendar JSON", "*.json"), ("All files", "*.*")])
        if name:
            self.calendar_path = Path(name)
            self._load_data()

    def _browse_config(self):
        name = filedialog.askopenfilename(title="Open timetables and groups", filetypes=[("JSON", "*.json"), ("All files", "*.*")])
        if name:
            self.config_path = Path(name)
            self._load_data()

    def _export_calendar_as(self):
        name = filedialog.asksaveasfilename(
            title="Export timetables into a calendar file", defaultextension=".json",
            filetypes=[("Calendar JSON", "*.json"), ("All files", "*.*")],
            initialfile=self.calendar_path.name)
        if not name:
            return
        try:
            count = export_to_calendar(self.config, name)
        except Exception as exc:
            messagebox.showerror("Export failed", str(exc))
            return
        self.status_var.set(f"Exported {count} timetable rules into {Path(name).name}.")

    def _text_window(self, title: str, intro: str, text: str):
        pal = _get_palette()
        win = tk.Toplevel(self.root)
        win.title(title)
        win.geometry(f"{self.S(820)}x{self.S(520)}")
        win.configure(bg=pal["PANEL"])
        win.transient(self.root)
        tk.Label(win, text=intro, font=self.f_small, bg=pal["PANEL"], fg=pal["INK_SOFT"], anchor="w", justify="left",
                 wraplength=self.S(780)).pack(fill="x", padx=self.S(14), pady=(self.S(12), 6))
        frame = tk.Frame(win, bg=pal["PANEL"])
        frame.pack(fill="both", expand=True, padx=self.S(14))
        box = tk.Text(frame, wrap="none", font=tkfont.nametofont("TkFixedFont"), bg=pal["WHITE"], fg=pal["INK"],
                      relief="flat", highlightthickness=1, highlightbackground=pal["CONTROL_EDGE"],
                      highlightcolor=pal["ACCENT"], padx=8, pady=6)
        bar = ttk.Scrollbar(frame, orient="vertical", command=box.yview)
        box.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        box.pack(side="left", fill="both", expand=True)
        box.insert("1.0", text)
        box.configure(state="disabled")

        def copy_all():
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.status_var.set("Copied to the clipboard.")

        def save_as():
            name = filedialog.asksaveasfilename(parent=win, title="Save", defaultextension=".txt",
                                                filetypes=[("Text", "*.txt"), ("PowerShell", "*.ps1"), ("All files", "*.*")])
            if name:
                Path(name).write_text(text, encoding="utf-8")
                self.status_var.set(f"Saved {Path(name).name}.")

        row = tk.Frame(win, bg=pal["PANEL"])
        row.pack(fill="x", padx=self.S(14), pady=self.S(10))
        ttk.Button(row, text="Copy all", style="Accent.TButton", command=copy_all).pack(side="left")
        ttk.Button(row, text="Save as…", command=save_as).pack(side="left", padx=6)
        ttk.Button(row, text="Close", style="Quiet.TButton", command=win.destroy).pack(side="right")
        win.bind("<Escape>", lambda _e: win.destroy())
        box.focus_set()
        return win

    def _show_commands(self):
        try:
            script = export_commands(self.calendar_path)
        except Exception as exc:
            messagebox.showerror("Calendar as commands", f"Couldn’t read {self.calendar_path.name}:\n{exc}")
            return
        self._text_window("Calendar as commands",
                          "Run these to rebuild the calendar. Timetable slots live in the timetable configuration file.",
                          script)

    # ── command bar ────────────────────────────────────────────────────────
    def _show_command_help(self):
        self._text_window("Commands", "These run exactly as they do on the command line. Days like “wed” mean the "
                                      "next one from the date you are viewing.", COMMAND_HELP)

    def _history(self, step: int):
        if not self._cmd_history:
            return "break"
        self._cmd_pos = max(0, min(len(self._cmd_history), self._cmd_pos + step))
        self.cmd_var.set(self._cmd_history[self._cmd_pos] if self._cmd_pos < len(self._cmd_history) else "")
        self.cmd_entry.icursor(tk.END)
        return "break"

    def _run_command(self):
        text = self.cmd_var.get().strip()
        if not text:
            return
        if not self._cmd_history or self._cmd_history[-1] != text:
            self._cmd_history.append(text)
        self._cmd_pos = len(self._cmd_history)
        result = run_command(text, self.state, self.anchor)
        first = (result.text.splitlines() or [""])[0]
        if result.changed:
            new = result.state
            if new is None:
                return

            def mutate(_config, state):
                state.document = new.document

            try:
                self._commit(mutate, f"Command: {text}", timetables=False)
            except Exception as exc:
                self.status_var.set(f"That command was valid but couldn’t be saved: {exc}")
                return
            note = ""
            try:
                log_change(result.action, activities=[result.activity_id], details=f"gui command: {text}",
                           log_path=self.calendar_path.with_name("cal_changes.jsonl"))
            except OSError:
                note = "  (the change log couldn’t be written)"
            self.cmd_var.set("")
            self._close_panel()
            start, end = self._range()
            if result.focus and not start <= result.focus <= end:
                self._set_anchor(result.focus)
            self._saved(first)
            self.status_var.set(self.status_var.get() + note)
            if len(result.text.splitlines()) > 1:
                self._text_window("Command result", text, result.text)
        elif result.ok:
            if "\n" in result.text or len(result.text) > 90:
                self._text_window("Command result", text, result.text)
            self.status_var.set(first[:140])
        else:
            self.status_var.set(first)
            if "\n" in result.text:
                self._text_window("Command result", text, result.text)

    # ── conflicts ──────────────────────────────────────────────────────────
    def _show_conflicts(self):
        pal = _get_palette()
        found = self._conflicts
        win = tk.Toplevel(self.root)
        win.title("Conflicts")
        win.geometry(f"{self.S(640)}x{self.S(380)}")
        win.configure(bg=pal["PANEL"])
        win.transient(self.root)
        scope = "this month" if self.view.get() == "Month" else "this week"
        tk.Label(win, text=(f"{len(found)} overlap{'s' if len(found) != 1 else ''} {scope}. Double-click one to show it."
                            if found else f"No conflicts {scope}."),
                 font=self.f_ui, bg=pal["PANEL"], fg=pal["INK"], anchor="w").pack(fill="x", padx=self.S(14), pady=(self.S(12), 6))
        frame = tk.Frame(win, bg=pal["PANEL"])
        frame.pack(fill="both", expand=True, padx=self.S(14))
        box = tk.Listbox(frame, font=self.f_ui, bg=pal["WHITE"], fg=pal["INK"], relief="flat", highlightthickness=1,
                         highlightbackground=pal["CONTROL_EDGE"], highlightcolor=pal["ACCENT"],
                         selectbackground=pal["ACCENT"],
                         selectforeground="#202124" if DARK_MODE else "#FFFFFF", activestyle="dotbox")
        bar = ttk.Scrollbar(frame, orient="vertical", command=box.yview)
        box.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        box.pack(side="left", fill="both", expand=True)
        for item in found:
            when = datetime.fromisoformat(item["overlap_start"])
            until = datetime.fromisoformat(item["overlap_end"])
            box.insert(tk.END, f"{when:%a %d %b  %H:%M}–{until:%H:%M}   {item['left']['name']}  ×  {item['right']['name']}")

        def jump(_event=None):
            picked = box.curselection()
            if picked:
                self._set_anchor(datetime.fromisoformat(found[picked[0]]["overlap_start"]).date())

        box.bind("<Double-Button-1>", jump)
        box.bind("<Return>", jump)
        row = tk.Frame(win, bg=pal["PANEL"])
        row.pack(fill="x", padx=self.S(14), pady=self.S(10))
        ttk.Button(row, text="Show on grid", style="Accent.TButton", command=jump).pack(side="left")
        ttk.Button(row, text="Close", style="Quiet.TButton", command=win.destroy).pack(side="right")
        win.bind("<Escape>", lambda _e: win.destroy())
        box.focus_set()
        if found:
            box.selection_set(0)

    # ── saving ─────────────────────────────────────────────────────────────
    def _workspace(self) -> Path:
        import os

        paths = [self.calendar_path.resolve().parent, self.config_path.resolve().parent]
        try:
            return Path(os.path.commonpath([str(p) for p in paths]))
        except ValueError:
            return paths[1]

    def _write(self, config: dict[str, Any] | None, state: CalendarState | None, what: str) -> None:
        store = CoordinatedStore(self._workspace())
        store.begin(description=what)
        try:
            if state is not None:
                target = self.calendar_path.resolve()
                target.parent.mkdir(parents=True, exist_ok=True)
                store.stage(target, json.dumps(state.to_dict(), indent=2) + "\n", as_json=False)
            if config is not None:
                target = self.config_path.resolve()
                target.parent.mkdir(parents=True, exist_ok=True)
                store.stage(target, json.dumps(config, ensure_ascii=False, indent=2) + "\n", as_json=False)
            store.commit()
        except BaseException:
            if store.is_active():
                store.rollback()
            raise

    def _commit(self, mutate: Callable[[dict, CalendarState], Any], what: str, *, timetables: bool = True) -> Any:
        config, state = copy.deepcopy(self.config), self.state.copy()
        result = mutate(config, state)
        if timetables:
            validate_config(config)
            apply_timetables(config, state)
        state.validate()
        self._write(config if timetables else None, state, what)
        self._undo.append((self.state, self.config))
        del self._undo[:-30]
        self.state, self.config = state, config
        self._refresh_sidebar()
        return result

    def _saved(self, what: str):
        self.status_var.set(f"{what}  ·  Saved {datetime.now():%H:%M}  ·  Ctrl+Z to undo")

    def _undo_last(self):
        if not self._undo:
            self.status_var.set("Nothing to undo.")
            return
        state, config = self._undo[-1]
        try:
            self._write(config, state, "undo")
        except Exception as exc:
            self.status_var.set(f"Couldn’t save the undo: {exc}")
            return
        self._undo.pop()
        self.state, self.config = state, config
        self._close_panel()
        self.status_var.set(f"Undone  ·  Saved {datetime.now():%H:%M}")

    # ── navigation ─────────────────────────────────────────────────────────
    def _range(self) -> tuple[date, date]:
        if self.view.get() == "Month":
            start = self.anchor.replace(day=1)
            return start, self.anchor.replace(day=month_calendar.monthrange(self.anchor.year, self.anchor.month)[1])
        start = week_start(self.anchor)
        return start, start + timedelta(days=6)

    def _set_anchor(self, day: date):
        self.anchor = day
        self.mini_month = day.replace(day=1)
        self._redraw()

    def _step(self, direction: int):
        if self.view.get() == "Month":
            month = self.anchor.month - 1 + direction
            year, month = self.anchor.year + month // 12, month % 12 + 1
            last = month_calendar.monthrange(year, month)[1]
            self._set_anchor(date(year, month, min(self.anchor.day, last)))
        else:
            self._set_anchor(self.anchor + timedelta(days=7 * direction))

    def _today(self):
        self._set_anchor(date.today())

    def _on_view_change(self):
        self.hits.clear()
        self._redraw()
        if self.root.focus_get() is self.body:
            self._grid_focus_in()

    def _title_text(self) -> str:
        start, end = self._range()
        abbr = month_calendar.month_abbr
        if self.view.get() == "Month":
            return f"{month_calendar.month_name[start.month]} {start.year}"
        if start.year != end.year:
            return f"{abbr[start.month]} {start.year} – {abbr[end.month]} {end.year}"
        if start.month != end.month:
            return f"{abbr[start.month]} – {abbr[end.month]} {end.year}"
        return f"{month_calendar.month_name[end.month]} {end.year}"

    # ── lookups ────────────────────────────────────────────────────────────
    def _group(self, group_id: str, config: dict | None = None) -> dict | None:
        return next((g for g in (config or self.config)["groups"] if g["id"] == group_id), None)

    def _tt(self, tid: str | None, config: dict | None = None) -> dict | None:
        return next((t for t in (config or self.config)["timetables"] if t["id"] == tid), None)

    def _group_name(self, group_id: str) -> str:
        group = self._group(group_id)
        return group["name"] if group else group_id

    def _parse_generated(self, rule_id: str, config: dict | None = None, weekday: str | None = None):
        return lookup_generated_block(rule_id, config or self.config, weekday)

    # ── block collection ───────────────────────────────────────────────────
    def _collect(self, start: date, end: date) -> list[Block]:
        blocks: list[Block] = []
        rules = {r.id: r for r in self.state.activities}
        for item in ScheduleResolver(self.state.document).build_actual_schedule(start, end):
            rule = rules.get(item.activity_id) if item.activity_id else None
            if rule is None:
                rule = next((r for r in self.state.activities if r.name == item.name), None)
            parsed = self._parse_generated(rule.id, weekday=DAYS[item.start.weekday()]) if rule else None
            if parsed:
                tt, act, brk = parsed
                if brk is not None:
                    continue
                if act is not None:
                    priority = (
                        rule.priority.value
                        if isinstance(rule, (FixedActivity, FlexibleActivity))
                        else "NORMAL"
                    )
                    blocks.append(Block("slot", item.start, item.end, act["name"],
                                        act.get("priority") or priority, rule, tt, act,
                                        int(act.get("period") or 0)))
                    continue
            priority = (
                rule.priority.value
                if isinstance(rule, (FixedActivity, FlexibleActivity))
                else "NORMAL"
            )
            blocks.append(Block("custom", item.start, item.end, item.name,
                                priority, rule))

        day = start
        while day <= end:
            code = DAYS[day.weekday()]
            midnight = datetime.combine(day, datetime.min.time())
            for tt in self.config["timetables"]:
                if code not in tt.get("days", []):
                    continue
                try:
                    layout = slot_layout(tt)
                except (KeyError, ValueError):
                    continue
                for entry in layout:
                    s, e = midnight + timedelta(minutes=entry["start"]), midnight + timedelta(minutes=entry["end"])
                    if entry["kind"] == "break":
                        blocks.append(Block("break", s, e, entry["name"], "NORMAL", tt=tt))
                    elif self.show_free.get():
                        taken = any(a.get("day") == code and int(a.get("period", 0)) == entry["period"]
                                    for a in tt.get("activities", []))
                        if not taken:
                            blocks.append(Block("ghost", s, e, "Free slot", "NORMAL", tt=tt, period=entry["period"]))
            day += timedelta(days=1)
        return blocks

    def _overlap_note(self, day: date, s: int, e: int, ignore_rule_id: str | None) -> str:
        names = []
        for b in self._collect(day, day):
            if b.kind not in ("custom", "slot") or b.start.date() != day:
                continue
            if ignore_rule_id and b.rule is not None and b.rule.id == ignore_rule_id:
                continue
            if b.start_min < e and s < b.end_min:
                names.append(f"{b.name} {_clock(b.start_min)}–{_clock(b.end_min)}")
        if not names:
            return ""
        more = f" and {len(names) - 3} more" if len(names) > 3 else ""
        return "Overlaps " + "; ".join(names[:3]) + more + "."

    # ── drawing ────────────────────────────────────────────────────────────
    def _schedule_redraw(self):
        if self._redraw_job:
            self.root.after_cancel(self._redraw_job)
        self._redraw_job = self.root.after(30, self._redraw)

    def _canvas_width(self, canvas: tk.Canvas) -> int:
        return max(canvas.winfo_width() - 2 * int(float(canvas.cget("highlightthickness"))), 400)

    def _redraw(self):
        self._redraw_job = None
        self.title_var.set(self._title_text())
        start, end = self._range()
        if self.view.get() == "Month":
            first = week_start(start)
            last = week_start(end) + timedelta(days=6)
            self.blocks = self._collect(first, last)
        else:
            self.blocks = self._collect(start, end)
        try:
            self._conflicts = conflicts_in_schedule(self.state, start, end)
        except Exception:
            self._conflicts = []
        count = len(self._conflicts)
        self.conflicts_btn.configure(text=f"Conflicts ({count})" if count else "Conflicts")
        self._repaint()
        self._draw_mini()

    def _repaint(self):
        self.hits = []
        self.handle = None
        if self.view.get() == "Month":
            self.head.configure(height=self.S(34))
            self._draw_month()
        else:
            self.head.configure(height=self.S(74))
            self._draw_week()

    def _fit(self, text: str, font: tkfont.Font, width: int) -> str:
        if width <= 0:
            return ""
        if font.measure(text) <= width:
            return text
        while text and font.measure(text + "…") > width:
            text = text[:-1]
        return text + "…" if text else ""

    def _lanes(self, blocks: list[Block]) -> list[tuple[Block, int, int]]:
        blocks = sorted(blocks, key=lambda b: (b.start, -(b.end - b.start).total_seconds()))
        out: list[tuple[Block, int, int]] = []
        cluster: list[tuple[Block, int]] = []
        lane_ends: list[datetime] = []
        cluster_end = None
        for block in blocks:
            if cluster_end is not None and block.start >= cluster_end:
                out += [(b, lane, len(lane_ends)) for b, lane in cluster]
                cluster, lane_ends, cluster_end = [], [], None
            for i, lane_end in enumerate(lane_ends):
                if block.start >= lane_end:
                    lane, lane_ends[i] = i, block.end
                    break
            else:
                lane = len(lane_ends)
                lane_ends.append(block.end)
            cluster.append((block, lane))
            cluster_end = max(cluster_end or block.end, block.end)
        out += [(b, lane, len(lane_ends)) for b, lane in cluster]
        return out

    def _draw_week(self):
        pal = _get_palette()
        S = self.S
        c, h = self.body, self.head
        c.delete("all")
        h.delete("all")
        width = self._canvas_width(c)
        gutter = S(60)
        colw = (width - gutter) / 7
        start, _ = self._range()
        today = date.today()
        dates = [start + timedelta(days=i) for i in range(7)]

        lo = min([6] + [b.start_min // 60 for b in self.blocks])
        hi = max([22] + [(b.end_min + 59) // 60 for b in self.blocks])
        self.hour_range = (max(0, lo), min(24, hi))
        hour_h = S(52)
        top_pad = S(12)
        total = (self.hour_range[1] - self.hour_range[0]) * hour_h

        def y_of(minute: float) -> float:
            return top_pad + (minute - self.hour_range[0] * 60) / 60 * hour_h

        c.configure(scrollregion=(0, 0, width, total + top_pad * 2))

        # Day columns & vertical rules
        for i, d in enumerate(dates):
            x0 = gutter + i * colw
            if d == today:
                c.create_rectangle(x0, 0, x0 + colw, total + top_pad * 2, fill=pal["TODAY_TINT"], outline="")
            c.create_line(x0, 0, x0, total + top_pad * 2, fill=pal["RULE"])

        # Horizontal hour lines (Google Calendar clean hairline style)
        for hour in range(self.hour_range[0], self.hour_range[1] + 1):
            y = y_of(hour * 60)
            c.create_line(gutter, y, width, y, fill=pal["RULE"])
            if hour < self.hour_range[1]:
                c.create_line(gutter, y + hour_h / 2, width, y + hour_h / 2, fill=pal["RULE"], dash=(1, 4))
            c.create_text(gutter - S(10), y, text=f"{hour:02d}:00", anchor="e", font=self.f_hour, fill=pal["INK_FAINT"])

        # Google Calendar Centered Day Header with Blue Circle for Today
        for i, d in enumerate(dates):
            x0 = gutter + i * colw
            cx = x0 + colw / 2
            h.create_text(cx, S(16), text=DAY_SHORT[i], anchor="center", font=self.f_hour,
                          fill=pal["ACCENT"] if d == today else pal["INK_SOFT"])
            r = S(18)
            cy = S(46)
            if d == today:
                h.create_oval(cx - r, cy - r, cx + r, cy + r, fill=pal["ACCENT"], outline="")
            h.create_text(cx, cy, text=str(d.day), font=self.f_num,
                          fill=("#202124" if DARK_MODE else "#FFFFFF") if d == today else pal["INK"])
            h.create_line(x0, S(54), x0, S(74), fill=pal["RULE"])

        if self.show_free_time.get():
            self._draw_free_time(c, dates, gutter, colw, y_of)

        # Blocks
        by_day: dict[date, list[Block]] = {d: [] for d in dates}
        for b in self.blocks:
            if b.start.date() in by_day:
                by_day[b.start.date()].append(b)
        pad = S(3)
        for i, d in enumerate(dates):
            x0 = gutter + i * colw
            day_blocks = by_day[d]
            for b in [b for b in day_blocks if b.kind in ("break", "ghost")]:
                self._draw_block(c, b, x0 + pad, y_of(b.start_min), x0 + colw - pad, y_of(b.end_min))
            lanes = self._lanes([b for b in day_blocks if b.kind in ("custom", "slot")])
            for b, lane, count in lanes:
                inner = colw - 2 * pad
                bx0 = x0 + pad + inner * lane / count
                bx1 = x0 + pad + inner * (lane + 1) / count - (S(2) if count > 1 else 0)
                self._draw_block(c, b, bx0, y_of(b.start_min), bx1, max(y_of(b.end_min), y_of(b.start_min) + S(20)))

        # Dragged time selection
        if self.draft:
            first, last, a, z = self.draft
            if first in by_day and last in by_day:
                i0, i1 = dates.index(first), dates.index(last)
                x0, x1 = gutter + i0 * colw, gutter + (i1 + 1) * colw
                c.create_rectangle(x0 + pad, y_of(a), x1 - pad, y_of(z), fill=pal["ACCENT_SOFT"],
                                   outline=pal["ACCENT"], width=2)
                label = f"{_clock(a)}–{_clock(z)}"
                if i1 > i0:
                    label = f"{DAY_SHORT[i0]}–{DAY_SHORT[i1]}  {label}"
                c.create_text(x0 + S(10), y_of(a) + S(4), anchor="nw", font=self.f_block, fill=pal["ACCENT"], text=label)

        # Fill handle preview
        if self._fill_preview:
            d0, d1, p0, p1, fill_tt = self._fill_preview
            slots = {e["period"]: e for e in self._layout_slots(fill_tt)}
            if p0 in slots and p1 in slots:
                c.create_rectangle(gutter + d0 * colw + pad, y_of(slots[p0]["start"]),
                                   gutter + (d1 + 1) * colw - pad, y_of(slots[p1]["end"]),
                                   outline=pal["ACCENT"], width=2, dash=(5, 3))

        # Google Calendar "Now" Indicator (current day column only, red dot + red line)
        if today in by_day:
            now = datetime.now()
            minute = now.hour * 60 + now.minute
            if self.hour_range[0] * 60 <= minute <= self.hour_range[1] * 60:
                i = dates.index(today)
                x0 = gutter + i * colw
                y = y_of(minute)
                c.create_line(x0, y, x0 + colw, y, fill=pal["NOW_LINE"], width=2)
                c.create_oval(x0 - S(5), y - S(5), x0 + S(5), y + S(5), fill=pal["NOW_LINE"], outline="")
        self._first_view_scroll(y_of, total + top_pad * 2)

    def _first_view_scroll(self, y_of, total):
        if getattr(self, "_scrolled", False):
            return
        self._scrolled = True
        now = datetime.now()
        target = max(self.hour_range[0] * 60, 6 * 60)
        if self.hour_range[0] * 60 <= now.hour * 60 <= self.hour_range[1] * 60:
            target = max(self.hour_range[0] * 60, now.hour * 60 - 60)
        self.body.yview_moveto(max(0.0, (y_of(target) - self.S(10)) / total))

    def _block_colors(self, b: Block) -> tuple[str, str, str]:
        pal = _get_palette()
        return pal["PRIORITY"].get(b.priority, pal["PRIORITY"]["NORMAL"])

    def _draw_block(self, c: tk.Canvas, b: Block, x0, y0, x1, y1):
        pal = _get_palette()
        S = self.S
        fill, edge, solid_fg = self._block_colors(b)
        selected = self.sel_key == b.key

        if b.kind == "break":
            c.create_rectangle(x0, y0, x1, y1, fill=pal["BREAK_FILL"], outline=pal["RULE"])
            if y1 - y0 > S(16):
                c.create_text(x0 + S(8), y0 + S(3), anchor="nw",
                              text=self._fit(b.name, self.f_small, int(x1 - x0 - S(12))),
                              font=self.f_small, fill=pal["INK_SOFT"])
        elif b.kind == "ghost":
            c.create_rectangle(x0, y0, x1, y1, fill=pal["PAPER"],
                               outline=pal["ACCENT"] if selected else pal["CONTROL_EDGE"],
                               dash=() if selected else (3, 3), width=2 if selected else 1)
            if y1 - y0 > S(18):
                c.create_text(x0 + S(8), y0 + S(3), anchor="nw",
                              text=self._fit(f"Slot {b.period}", self.f_small, int(x1 - x0 - S(12))),
                              font=self.f_small, fill=pal["INK_FAINT"])
        elif b.kind == "slot":
            # Timetable slots: Crisp Google card with left accent bar
            c.create_rectangle(x0, y0, x1, y1, fill=pal["WHITE"],
                               outline=pal["ACCENT"] if selected else pal["RULE"],
                               width=2 if selected else 1)
            c.create_rectangle(x0, y0, x0 + S(4), y1, fill=fill, outline="")
            room = int(x1 - x0 - S(16))
            c.create_text(x0 + S(10), y0 + S(3), anchor="nw", text=self._fit(b.name, self.f_block, room),
                          font=self.f_block, fill=pal["INK"])
            if y1 - y0 >= S(38):
                detail = f"{_clock(b.start_min)}–{_clock(b.end_min)}"
                if b.priority != "NORMAL":
                    detail = f"{PRIORITY_LABEL.get(b.priority, b.priority)} · {detail}"
                c.create_text(x0 + S(10), y0 + S(19), anchor="nw", font=self.f_small, fill=pal["INK_SOFT"],
                              text=self._fit(detail, self.f_small, room))
            if selected and b.tt is not None:
                size = S(9)
                c.create_rectangle(x1 - size - 1, y1 - size - 1, x1 - 1, y1 - 1, fill=pal["ACCENT"], outline=pal["WHITE"])
                self.handle = (x1 - size - 3, y1 - size - 3, x1 + 1, y1 + 1, b)
            if y1 - y0 >= S(54) and b.act and b.act.get("group_ids"):
                names = ", ".join(self._group_name(g) for g in b.act["group_ids"])
                c.create_text(x0 + S(10), y0 + S(34), anchor="nw", font=self.f_small, fill=pal["INK_SOFT"],
                              text=self._fit(names, self.f_small, room))
        else:
            # Custom events: Google Calendar vibrant solid fill with crisp text
            c.create_rectangle(x0, y0, x1, y1, fill=fill,
                               outline=pal["INK"] if selected else edge,
                               width=2 if selected else 1)
            room = int(x1 - x0 - S(14))
            c.create_text(x0 + S(8), y0 + S(3), anchor="nw", text=self._fit(b.name, self.f_block, room),
                          font=self.f_block, fill=solid_fg)
            if y1 - y0 >= S(38):
                detail = f"{_clock(b.start_min)}–{_clock(b.end_min)}"
                if b.priority != "NORMAL":
                    detail = f"{PRIORITY_LABEL.get(b.priority, b.priority)} · {detail}"
                c.create_text(x0 + S(8), y0 + S(19), anchor="nw", font=self.f_small, fill=solid_fg,
                              text=self._fit(detail, self.f_small, room))
        self.hits.append((x0, y0, x1, y1, b))

    def _draw_month(self):
        pal = _get_palette()
        S = self.S
        c, h = self.body, self.head
        c.delete("all")
        h.delete("all")
        width = self._canvas_width(c)
        height = max(c.winfo_height() - 4, 300)
        c.configure(scrollregion=(0, 0, width, height))
        weeks = month_calendar.Calendar(0).monthdatescalendar(self.anchor.year, self.anchor.month)
        colw = width / 7
        rowh = height / len(weeks)
        today = date.today()
        for i, name in enumerate(DAY_SHORT):
            h.create_text(i * colw + colw / 2, S(17), text=name, anchor="center", font=self.f_hour, fill=pal["INK_SOFT"])
            if i:
                h.create_line(i * colw, S(6), i * colw, S(34), fill=pal["RULE"])
        h.create_line(0, S(34) - 1, width, S(34) - 1, fill=pal["RULE"])

        by_day: dict[date, list[Block]] = {}
        for b in self.blocks:
            if b.kind in ("custom", "slot"):
                by_day.setdefault(b.start.date(), []).append(b)

        for r, week in enumerate(weeks):
            for i, d in enumerate(week):
                x0, y0 = i * colw, r * rowh
                inside = d.month == self.anchor.month
                if d == today:
                    c.create_rectangle(x0, y0, x0 + colw, y0 + rowh, fill=pal["TODAY_TINT"], outline="")
                if d == self.anchor:
                    c.create_rectangle(x0 + 1, y0 + 1, x0 + colw - 1, y0 + rowh - 1, outline=pal["ACCENT"], width=2)
                c.create_line(x0, y0 + rowh, x0 + colw, y0 + rowh, fill=pal["RULE"])
                if i:
                    c.create_line(x0, y0, x0, y0 + rowh, fill=pal["RULE"])
                size = S(24)
                cx = x0 + colw / 2
                if d == today:
                    c.create_oval(cx - size / 2, y0 + S(5), cx + size / 2, y0 + S(5) + size, fill=pal["ACCENT"], outline="")
                c.create_text(cx, y0 + S(5) + size / 2, text=str(d.day), font=self.f_bold,
                              fill=("#202124" if DARK_MODE else "#FFFFFF") if d == today else (pal["INK"] if inside else pal["INK_FAINT"]))
                items = sorted(by_day.get(d, []), key=lambda b: b.start)
                chip_h = S(18)
                room = int((rowh - S(34)) // chip_h)
                shown = items if len(items) <= room else items[:max(room - 1, 0)]
                y = y0 + S(34)
                for b in shown:
                    fill, edge, solid_fg = self._block_colors(b)
                    selected = self.sel_key == b.key
                    if b.kind == "slot":
                        c.create_rectangle(x0 + S(4), y, x0 + colw - S(4), y + chip_h - 2, fill=pal["WHITE"],
                                           outline=pal["ACCENT"] if selected else pal["RULE"], width=2 if selected else 1)
                        c.create_rectangle(x0 + S(4), y, x0 + S(7), y + chip_h - 2, fill=fill, outline="")
                        label = self._fit(f"{b.start:%H:%M} {b.name}", self.f_small, int(colw - S(22)))
                        c.create_text(x0 + S(12), y + (chip_h - 2) / 2, text=label, anchor="w", font=self.f_small, fill=pal["INK"])
                    else:
                        c.create_rectangle(x0 + S(4), y, x0 + colw - S(4), y + chip_h - 2, fill=fill,
                                           outline=pal["INK"] if selected else "", width=2 if selected else 1)
                        label = self._fit(f"{b.start:%H:%M} {b.name}", self.f_small, int(colw - S(16)))
                        c.create_text(x0 + S(9), y + (chip_h - 2) / 2, text=label, anchor="w", font=self.f_small, fill=solid_fg)
                    self.hits.append((x0 + S(4), y, x0 + colw - S(4), y + chip_h - 2, b))
                    y += chip_h
                if len(items) > len(shown):
                    c.create_text(x0 + S(10), y + S(2), anchor="nw", font=self.f_small, fill=pal["INK_SOFT"],
                                  text=f"+{len(items) - len(shown)} more")
                self.hits.append((x0, y0, x0 + colw, y0 + rowh, d))
        self.body.yview_moveto(0)
        self._scrolled = False

    def _draw_mini(self):
        pal = _get_palette()
        S = self.S
        c = self.mini
        c.delete("all")
        c.configure(bg=pal["PANEL"])
        self.mini_hits = []
        cell = S(216) / 7
        month = self.mini_month
        c.create_text(S(4), S(10), anchor="w", text=f"{month_calendar.month_name[month.month]} {month.year}",
                      font=self.f_bold, fill=pal["INK"])
        for label, x, delta in (("‹", S(178), -1), ("›", S(204), 1)):
            c.create_text(x, S(10), text=label, font=self.f_head, fill=pal["INK_SOFT"])
            self.mini_hits.append((x - S(11), 0, x + S(11), S(22), ("nav", delta)))
        for i, ch in enumerate("MTWTFSS"):
            c.create_text(i * cell + cell / 2, S(34), text=ch, font=self.f_hour, fill=pal["INK_FAINT"])
        start, _ = self._range()
        today = date.today()
        for r, week in enumerate(month_calendar.Calendar(0).monthdatescalendar(month.year, month.month)):
            y = S(52) + r * S(24)
            if self.view.get() == "Week" and week[0] == week_start(start):
                c.create_rectangle(0, y - S(1), S(216), y + S(21), fill=pal["ACCENT_SOFT"], outline="")
            for i, d in enumerate(week):
                x = i * cell + cell / 2
                if d == today:
                    c.create_oval(x - S(10), y, x + S(10), y + S(20), fill=pal["ACCENT"], outline="")
                c.create_text(x, y + S(10), text=str(d.day), font=self.f_small,
                              fill=("#202124" if DARK_MODE else "#FFFFFF") if d == today
                              else (pal["INK"] if d.month == month.month else pal["INK_FAINT"]))
                self.mini_hits.append((x - cell / 2, y, x + cell / 2, y + S(24), ("day", d)))

    def _mini_click(self, event):
        for x0, y0, x1, y1, what in self.mini_hits:
            if x0 <= event.x <= x1 and y0 <= event.y <= y1:
                if what[0] == "nav":
                    m = self.mini_month.month - 1 + what[1]
                    self.mini_month = date(self.mini_month.year + m // 12, m % 12 + 1, 1)
                    self._draw_mini()
                else:
                    self._set_anchor(what[1])
                return

    # ── grid interaction (pointer) ─────────────────────────────────────────
    def _hit(self, event):
        x, y = self.body.canvasx(event.x), self.body.canvasy(event.y)
        found = None
        for x0, y0, x1, y1, target in reversed(self.hits):
            if x0 <= x <= x1 and y0 <= y <= y1:
                if isinstance(target, Block) and target.kind == "break":
                    found = found or target
                    continue
                return target
        return found

    def _grid_point(self, event) -> tuple[int, int] | None:
        gutter, width = self.S(60), self._canvas_width(self.body)
        x, y = self.body.canvasx(event.x), self.body.canvasy(event.y)
        if x < gutter:
            return None
        day = min(6, int((x - gutter) / ((width - gutter) / 7)))
        minute = self.hour_range[0] * 60 + (y - self.S(12)) / self.S(52) * 60
        minute = max(self.hour_range[0] * 60, min(self.hour_range[1] * 60, round(minute / SNAP) * SNAP))
        return day, int(minute)

    def _on_press(self, event):
        self.body.focus_set()
        self._press, self._dragged, self._press_ghost, self._fill_drag = None, False, None, None
        x, y = self.body.canvasx(event.x), self.body.canvasy(event.y)
        if self.handle and self.handle[0] <= x <= self.handle[2] and self.handle[1] <= y <= self.handle[3]:
            self._fill_drag = {"block": self.handle[4], "range": None}
            return
        target = self._hit(event)
        if isinstance(target, Block) and target.kind == "ghost" and self.view.get() == "Week":
            point = self._grid_point(event)
            if point:
                self._press, self._press_ghost = point, target
                return
        if isinstance(target, Block):
            self._select_block(target)
            return
        if isinstance(target, date):
            self.anchor = target
            self.mini_month = target.replace(day=1)
            self._close_panel()
            return
        if self.view.get() == "Week":
            point = self._grid_point(event)
            if point:
                self._press = point

    def _on_drag(self, event):
        if self._fill_drag:
            self._fill_motion(event)
            return
        if not self._press:
            return
        point = self._grid_point(event)
        if not point or point == self._press:
            return
        self._dragged = True
        base = week_start(self.anchor)
        first, last = sorted((base + timedelta(days=self._press[0]), base + timedelta(days=point[0])))
        a, z = sorted((self._press[1], point[1]))
        z = max(z, a + SNAP)
        if self._press_ghost is not None and self._press_ghost.tt is not None:
            a, z = self._snap_cells(self._press_ghost.tt, a, z)
        self.draft = (first, last, a, z)
        self._repaint()

    def _on_release(self, event):
        if self._fill_drag:
            self._fill_finish()
        elif self._press and self._dragged and self.draft:
            first, last, a, z = self.draft
            if self._press_ghost is not None and self._press_ghost.tt is not None:
                self._open_fill(self._press_ghost.tt["id"], first, last, a, z)
            else:
                self._open_new_event(first, a, z, last)
        elif self._press and not self._dragged:
            if self._press_ghost is not None:
                self._select_block(self._press_ghost)
            else:
                self._close_panel()
        self._press, self._dragged, self._press_ghost = None, False, None

    # ── timetable cells ────────────────────────────────────────────────────
    def _layout_slots(self, tt: dict[str, Any]) -> list[dict[str, Any]]:
        try:
            return [e for e in slot_layout(tt) if e["kind"] == "slot"]
        except (KeyError, ValueError):
            return []

    def _snap_cells(self, tt: dict[str, Any], a: int, z: int) -> tuple[int, int]:
        hit = [e for e in self._layout_slots(tt) if e["start"] < z and e["end"] > a]
        return (min(e["start"] for e in hit), max(e["end"] for e in hit)) if hit else (a, z)

    def _slot_at(self, tt: dict[str, Any], minute: int) -> dict[str, Any] | None:
        slots = self._layout_slots(tt)
        if not slots:
            return None
        inside = next((e for e in slots if e["start"] <= minute < e["end"]), None)
        return inside or min(slots, key=lambda e: min(abs(minute - e["start"]), abs(minute - e["end"])))

    def _cells_in(self, tt: dict[str, Any], first: date, last: date, a: int, z: int) -> list[tuple[str, int]]:
        periods = [e["period"] for e in self._layout_slots(tt) if e["start"] < z and e["end"] > a]
        days, day = [], first
        while day <= last:
            if DAYS[day.weekday()] in tt.get("days", []):
                days.append(DAYS[day.weekday()])
            day += timedelta(days=1)
        return [(d, p) for d in days for p in periods]

    def _fill_motion(self, event):
        drag = self._fill_drag
        block = drag["block"]
        point = self._grid_point(event)
        slot = self._slot_at(block.tt, point[1]) if point else None
        if not point or slot is None:
            return
        d0, d1 = sorted((block.start.weekday(), point[0]))
        p0, p1 = sorted((block.period, slot["period"]))
        drag["range"] = (d0, d1, p0, p1)
        self._fill_preview = (d0, d1, p0, p1, block.tt)
        self._repaint()

    def _fill_finish(self):
        drag, self._fill_drag, self._fill_preview = self._fill_drag, None, None
        block = drag["block"]
        if not drag["range"] or block.act is None or block.tt is None:
            self._repaint()
            return
        d0, d1, p0, p1 = drag["range"]
        tt = block.tt
        periods = {e["period"] for e in self._layout_slots(tt)}
        cells = [(DAYS[d], p) for d in range(d0, d1 + 1) if DAYS[d] in tt.get("days", [])
                 for p in range(p0, p1 + 1) if p in periods and (d, p) != (block.start.weekday(), block.period)]
        if not cells:
            self._repaint()
            return
        self._apply_fill(tt["id"], cells, block.act["name"], block.act.get("priority", ""),
                         list(block.act.get("group_ids", [])))

    def _draw_free_time(self, c: tk.Canvas, dates: list[date], gutter: float, colw: float, y_of):
        pal = _get_palette()
        S = self.S
        resolver = ScheduleResolver(self.state.document)
        schedule = resolver.build_actual_schedule(dates[0], dates[-1])
        lo = datetime.combine(dates[0], datetime.min.time())
        gaps = resolver.calculate_free_time(schedule, lo, lo + timedelta(days=7))
        for i, day in enumerate(dates):
            midnight = datetime.combine(day, datetime.min.time())
            for gap in gaps:
                a = max(gap.start, midnight)
                z = min(gap.end, midnight + timedelta(days=1))
                s_min = max((a - midnight).total_seconds() / 60, self.hour_range[0] * 60)
                e_min = min((z - midnight).total_seconds() / 60, self.hour_range[1] * 60)
                if e_min - s_min < 15:
                    continue
                x0 = gutter + i * colw
                c.create_rectangle(x0 + S(3), y_of(s_min), x0 + colw - S(3), y_of(e_min), fill=pal["FREE_FILL"], outline="")
                if y_of(e_min) - y_of(s_min) >= S(24):
                    hours, minutes = divmod(int(e_min - s_min), 60)
                    label = "Free " + (f"{hours}h " if hours else "") + (f"{minutes}m" if minutes else "")
                    c.create_text(x0 + S(10), y_of(s_min) + S(4), anchor="nw", text=label.strip(),
                                  font=self.f_small, fill=pal["INK_SOFT"])

    def _on_double(self, event):
        target = self._hit(event)
        if isinstance(target, date):
            self.view.set("Week")
            self._set_anchor(target)

    # ── grid interaction (keyboard) ────────────────────────────────────────
    def _grid_focus_in(self):
        if self.view.get() == "Month":
            self.status_var.set("Month grid: arrow keys move between days, Enter opens that week.")
        else:
            self.status_var.set("Week grid: ↑ ↓ move between entries, ← → jump to the same time on the next day, Esc leaves.")

    def _nav_blocks(self) -> list[Block]:
        order = {"slot": 0, "custom": 0, "ghost": 1}
        return sorted((b for b in self.blocks if b.kind in order),
                      key=lambda b: (b.start, b.end, order[b.kind], b.name))

    def _selected_block(self) -> Block | None:
        return next((b for b in self.blocks if b.key == self.sel_key), None) if self.sel_key else None

    def _grid_key(self, step: tuple[str, int]):
        kind, delta = step
        if self.view.get() == "Month":
            self._set_anchor(self.anchor + timedelta(days={("move", -1): -7, ("move", 1): 7, ("hop", -1): -1, ("hop", 1): 1}[step]))
            return "break"
        current = self._selected_block()
        blocks = self._nav_blocks()
        if current is None:
            if kind == "move" and blocks:
                self._select_block(blocks[0] if delta > 0 else blocks[-1], focus=False)
                return "break"
            return None
        if kind == "move":
            index = next((i for i, b in enumerate(blocks) if b.key == current.key), 0)
            self._select_block(blocks[max(0, min(len(blocks) - 1, index + delta))], focus=False)
            return "break"
        wanted = current.start.date() + timedelta(days=delta)
        near = [b for b in blocks if b.start.date() == wanted]
        if near:
            self._select_block(min(near, key=lambda b: abs(b.start_min - current.start_min)), focus=False)
        return "break"

    def _grid_activate(self):
        if self.view.get() == "Month":
            self.view.set("Week")
            return "break"
        current = self._selected_block()
        if current:
            self._select_block(current, focus=True)
        return "break"

    # ── selection → panels ─────────────────────────────────────────────────
    def _reset_context(self):
        self.edit_rule_id = None
        self.slot_ctx = None
        self.tt_id = None
        self.group_sel = None
        self.fill_ctx = None
        self.edit_source = None
        self._range_ctx = None

    def _select_block(self, b: Block, focus: bool = True):
        self.sel_key = b.key
        self.draft = None
        if b.kind == "custom" and b.rule:
            self._open_event(b, focus)
        elif b.kind in ("slot", "ghost"):
            self._open_slot(b, focus)
        elif b.kind == "break":
            if b.tt:
                self._open_timetable(b.tt["id"], focus, keep_selection=True)
            else:
                self._close_panel()
        else:
            self.status_var.set("That entry can’t be matched to a rule, so it can’t be edited here.")
            self._show_panel("empty")
        self._redraw()
        if not focus:
            self._reveal(b)

    def _reveal(self, b: Block):
        if self.view.get() == "Month":
            return
        try:
            total = float(str(self.body.cget("scrollregion")).split()[3])
        except (IndexError, ValueError):
            return
        top_y = self.S(12) + (b.start_min - self.hour_range[0] * 60) / 60 * self.S(52)
        bottom_y = self.S(12) + (b.end_min - self.hour_range[0] * 60) / 60 * self.S(52)
        view_top = self.body.canvasy(0)
        view_bottom = self.body.canvasy(self.body.winfo_height())
        if total > 0 and (top_y < view_top + self.S(8) or bottom_y > view_bottom - self.S(8)):
            self.body.yview_moveto(max(0.0, (top_y - self.S(60)) / total))

    def _new_event(self):
        day = self.anchor
        now = datetime.now()
        a = (now.hour + 1) * 60 if day == date.today() and now.hour < 22 else 9 * 60
        self._open_new_event(day, a, a + 60)

    def _known_activities(self) -> dict[str, dict[str, Any]]:
        known: dict[str, dict[str, Any]] = {}
        for rule in self.state.activities:
            if (
                not is_generated_rule_id(rule.id)
                and isinstance(rule, (FixedActivity, FlexibleActivity))
            ):
                known.setdefault(rule.name, {"priority": rule.priority.value, "groups": []})
        for tt in self.config["timetables"]:
            for act in tt.get("activities", []):
                known.setdefault(act["name"], {"priority": act.get("priority", ""), "groups": list(act.get("group_ids", []))})
        return dict(sorted(known.items(), key=lambda kv: kv[0].casefold()))

    def _fill_reuse_lists(self):
        names = list(self._known_activities()) or ["–"]
        self.ev_reuse["values"] = names
        self.fl_reuse["values"] = names
        self.ev_reuse_var.set("")
        self.fl_reuse_var.set("")

    def _reuse_event(self):
        info = self._known_activities().get(self.ev_reuse_var.get())
        if info:
            self.ev_name.set(self.ev_reuse_var.get())
            if info["priority"]:
                self.ev_priority.set(info["priority"])

    def _reuse_fill(self):
        name = self.fl_reuse_var.get()
        info = self._known_activities().get(name)
        if not info:
            return
        self.fl_name.set(name)
        self.fl_priority.set(info["priority"])
        label = next((k for k, v in self._fill_group_choice.items() if v and v in info["groups"]), "No group")
        self.fl_group_var.set(label)

    def _best_timetable_cells(self, first: date, last: date, a: int, z: int) -> tuple[dict | None, list[tuple[str, int]]]:
        best: tuple[dict | None, list[tuple[str, int]]] = (None, [])
        for tt in self.config["timetables"]:
            cells = self._cells_in(tt, first, last, a, z)
            if len(cells) > len(best[1]):
                best = (tt, cells)
        return best

    def _open_new_event(self, day: date, a: int, z: int, last: date | None = None):
        last = last or day
        self._reset_context()
        self.draft = (day, last, a, z)
        self._range_ctx = (day, last, a, z)
        self.sel_key = None
        multi = last != day
        self.ev_title.set("New event")
        self.ev_name.set("")
        self.ev_date.set(day.isoformat())
        self.ev_start.set(_clock(a))
        self.ev_end.set(_clock(z))
        self.ev_priority.set("NORMAL")
        self.ev_until.set("")
        picked, cursor = set(), day
        while cursor <= last:
            picked.add(DAYS[cursor.weekday()])
            cursor += timedelta(days=1)
        for d in DAYS:
            self.ev_days[d].set(d in picked)
        self.ev_repeat.set("Every week" if multi else "Once")
        self._sync_repeat_fields()
        self.ev_warn.set("")
        self.ev_error.set("")
        self.ev_delete.state(["disabled"])
        self.ev_occ_frame.pack_forget()
        self._fill_reuse_lists()
        tt, cells = self._best_timetable_cells(day, last, a, z)
        self.ev_fill_btn.pack_forget()
        if tt and cells:
            self.ev_fill_btn.configure(text=f"Fill {len(cells)} slot{'s' if len(cells) != 1 else ''} of {tt['name']} instead")
            self.ev_fill_btn.pack(anchor="w", pady=(0, 8))
        self._update_hint()
        self._show_panel("event")
        self.ev_name_entry.focus_set()
        self._refresh_sidebar()
        self._redraw()

    def _open_event(self, b: Block, focus: bool = True):
        rule = b.rule
        self._reset_context()
        self.edit_rule_id = rule.id
        self.edit_source = b.start.date()
        self.ev_title.set("Edit event")
        self.ev_name.set(rule.name)
        self.ev_date.set(b.start.date().isoformat())
        self.ev_start.set(_clock(b.start_min))
        self.ev_end.set(_clock(b.end_min))
        recurrence = rule.recurrence
        kind = recurrence.type if recurrence else RecurrenceType.ONCE
        self.ev_priority.set(rule.priority.value)
        listed = set(recurrence.weekdays) if recurrence else {DAYS[b.start.weekday()]}
        for d in DAYS:
            self.ev_days[d].set(d in listed)
        self.ev_until.set(recurrence.end_date if recurrence else "")
        self.ev_repeat.set("Once" if kind == RecurrenceType.ONCE else "Every day" if kind == RecurrenceType.DAILY else "Every week")
        self._sync_repeat_fields()
        self.ev_warn.set("")
        self.ev_error.set("")
        self.ev_delete.state(["!disabled"])
        self._fill_reuse_lists()
        self.ev_fill_btn.pack_forget()
        self._update_hint()
        if kind != RecurrenceType.ONCE:
            self.ev_hint.set(self.ev_hint.get() + " Edits above apply to the entire series.")
            self.ev_occ_title.set(f"Only {DAY_LONG[b.start.weekday()]}, {b.start.day} {month_calendar.month_abbr[b.start.month]}")
            self.ev_occ_date.set(b.start.date().isoformat())
            self.ev_occ_start.set(_clock(b.start_min))
            self.ev_occ_end.set(_clock(b.end_min))
            self.ev_occ_msg.set("")
            self.ev_occ_frame.pack(fill="x")
        else:
            self.ev_occ_frame.pack_forget()
        self._show_panel("event")
        if focus:
            self.ev_name_entry.focus_set()
        self._refresh_sidebar()

    # ── ranges ─────────────────────────────────────────────────────────────
    def _event_to_fill(self):
        if not self._range_ctx:
            return
        first, last, a, z = self._range_ctx
        tt, cells = self._best_timetable_cells(first, last, a, z)
        if tt and cells:
            self._open_fill(tt["id"], first, last, a, z)

    def _fill_to_event(self):
        if self.fill_ctx:
            first, last, a, z = self.fill_ctx["range"]
            self._open_new_event(first, a, z, last)

    def _open_fill(self, tid: str, first: date, last: date, a: int, z: int):
        tt = self._tt(tid)
        cells = self._cells_in(tt, first, last, a, z) if tt else []
        if not cells:
            self._open_new_event(first, a, z, last)
            return
        self._reset_context()
        self.sel_key = None
        self.draft = (first, last, a, z)
        self.fill_ctx = {"tid": tid, "cells": cells, "range": (first, last, a, z)}
        days = sorted({d for d, _ in cells}, key=DAYS.index)
        periods = sorted({p for _, p in cells})
        taken = {(x.get("day"), int(x.get("period", 0))) for x in tt.get("activities", [])}
        replaced = sum(1 for cell in cells if cell in taken)
        where = f"{DAY_SHORT[DAYS.index(days[0])]}" + (f" to {DAY_SHORT[DAYS.index(days[-1])]}" if len(days) > 1 else "")
        slots = f"slot {periods[0]}" + (f" to {periods[-1]}" if len(periods) > 1 else "")
        note = f" {replaced} already {'has a subject and will be replaced' if replaced == 1 else 'have subjects and will be replaced'}." if replaced else ""
        self.fl_summary.set(f"{tt['name']}: {where}, {slots} ({len(cells)} slot{'s' if len(cells) != 1 else ''}).{note}")
        self.fl_name.set("")
        self.fl_priority.set("")
        self.fl_error.set("")
        self._fill_group_choice = {"No group": ""}
        self._fill_group_choice.update({f"{g['name']}  ({g['id']})": g["id"] for g in self.config["groups"]})
        self.fl_group["values"] = list(self._fill_group_choice)
        self.fl_group_var.set("No group")
        self._fill_reuse_lists()
        self._show_panel("fill")
        self.fl_name_entry.focus_set()
        self._refresh_sidebar()
        self._redraw()

    def _save_fill(self):
        ctx = self.fill_ctx
        if not ctx:
            return
        name = self.fl_name.get().strip()
        if not name:
            self.fl_error.set("Give the slots a subject.")
            return
        gid = self._fill_group_choice.get(self.fl_group_var.get(), "")
        error = self._apply_fill(ctx["tid"], ctx["cells"], name, self.fl_priority.get(), [gid] if gid else [])
        if error:
            self.fl_error.set(error)

    def _apply_fill(self, tid: str, cells: list[tuple[str, int]], name: str, priority: str, groups: list[str]) -> str:
        def mutate(config, _state):
            tt = self._tt(tid, config)
            if tt is None:
                raise ValueError("That timetable no longer exists.")
            layout = {e["period"]: e for e in self._layout_slots(tt)}
            activities = tt.setdefault("activities", [])
            made = replaced = 0
            for day, period in cells:
                slot = layout.get(period)
                if slot is None:
                    continue
                act = next((a for a in activities if a.get("day") == day and int(a.get("period", 0)) == period), None)
                if act is None:
                    taken = {a["id"] for a in activities}
                    new_id, n = f"{day.lower()}_p{period}", 2
                    while new_id in taken:
                        new_id, n = f"{day.lower()}_p{period}_{n}", n + 1
                    act = {"id": new_id, "day": day, "period": period}
                    activities.append(act)
                    made += 1
                else:
                    replaced += 1
                act.update({"name": name, "start_time": _clock(slot["start"]), "end_time": _clock(slot["end"]),
                            "group_ids": list(groups)})
                if priority:
                    act["priority"] = priority
                else:
                    act.pop("priority", None)
            return made, replaced

        try:
            made, replaced = self._commit(mutate, f"Filled slots with {name}")
        except Exception as exc:
            self.status_var.set(f"Couldn’t fill the slots: {exc}")
            return str(exc)
        self._close_panel()
        tail = f" ({replaced} replaced)" if replaced else ""
        self.status_var.set(f"Filled {made + replaced} slot{'s' if made + replaced != 1 else ''} with {name}{tail}"
                            f"  ·  Saved {datetime.now():%H:%M}  ·  Ctrl+Z to undo")
        return ""

    def _open_slot(self, b: Block, focus: bool = True):
        tt = b.tt
        if tt is None:
            self.status_var.set("This slot’s timetable could not be found in the timetable rules.")
            self._show_panel("empty")
            return
        act = b.act or {}
        code = DAYS[b.start.weekday()]
        self._reset_context()
        self.slot_ctx = {"tid": tt["id"], "day": code, "period": b.period, "act_id": act.get("id"), "date": b.start.date()}
        self.sl_title.set(f"{tt['name']} · Slot {b.period}")
        self.sl_sub.set(f"{DAY_LONG[b.start.weekday()]}, repeats weekly")
        self.sl_name.set(act.get("name", ""))
        self.sl_start.set(_clock(b.start_min))
        self.sl_end.set(_clock(b.end_min))
        self.sl_priority.set(act.get("priority", ""))
        self.sl_warn.set("")
        self.sl_error.set("")
        self.sl_clear.state(["!disabled"] if act else ["disabled"])
        self.sl_groups = list(act.get("group_ids", []))
        for d in DAYS:
            self.sl_copy_days[d].set(False)
        self._refresh_slot_groups()
        self._show_panel("slot")
        if focus:
            self.sl_name_entry.focus_set()
        self._refresh_sidebar()

    def _refresh_slot_groups(self):
        pal = _get_palette()
        for child in self.sl_groups_box.winfo_children():
            child.destroy()
        if not self.sl_groups:
            tk.Label(self.sl_groups_box, text="Not in any group.", font=self.f_small, bg=pal["PANEL"], fg=pal["INK_SOFT"],
                     anchor="w").pack(fill="x")
        for gid in self.sl_groups:
            row = tk.Frame(self.sl_groups_box, bg=pal["PANEL"])
            row.pack(fill="x", pady=1)
            tk.Label(row, text=self._group_name(gid), font=self.f_ui, bg=pal["PANEL"], fg=pal["INK"], anchor="w").pack(
                side="left", fill="x", expand=True)
            ttk.Button(row, text="Remove", style="Quiet.TButton", command=lambda g=gid: self._slot_remove_group(g)).pack(side="right")
        available = [g for g in self.config["groups"] if g["id"] not in self.sl_groups]
        self._group_choice = {f"{g['name']}  ({g['id']})": g["id"] for g in available}
        self.sl_group_combo["values"] = list(self._group_choice)
        self.sl_group_var.set(next(iter(self._group_choice), ""))

    def _slot_add_group(self):
        gid = self._group_choice.get(self.sl_group_var.get())
        if not gid:
            self.sl_error.set("No other group available. Create one under Groups on the left.")
            return
        self.sl_error.set("")
        self.sl_groups.append(gid)
        self._slot_groups_changed(f"Added to {self._group_name(gid)}")

    def _slot_remove_group(self, gid: str):
        if gid in self.sl_groups:
            self.sl_groups.remove(gid)
        self.sl_error.set("")
        self._slot_groups_changed(f"Removed from {self._group_name(gid)}")

    def _slot_groups_changed(self, message: str):
        self._refresh_slot_groups()
        if self.slot_ctx and self.slot_ctx.get("act_id"):
            self._save_slot()
        else:
            self.status_var.set(f"{message}. Saved together with the slot’s subject.")

    # ── event editing ──────────────────────────────────────────────────────
    def _save_event(self):
        try:
            name = self.ev_name.get().strip()
            if not name:
                raise ValueError("Give the event a title.")
            target = parse_date(self.ev_date.get())
            s, e = parse_time(self.ev_start.get()), parse_time(self.ev_end.get())
            if s >= e:
                raise ValueError("The event must end after it starts.")
            start, end = _clock(s), _clock(e)
            repeat = self.ev_repeat.get()
            days = [d for d in DAYS if self.ev_days[d].get()]
            if repeat == "Every week" and not days:
                raise ValueError("Pick at least one day for the weekly repeat.")
            until = parse_date(self.ev_until.get()).isoformat() if repeat != "Once" and self.ev_until.get().strip() else None
            if until and date.fromisoformat(until) < target:
                raise ValueError("“Repeat until” must be on or after the start date.")
            priority = Priority(self.ev_priority.get().lower())
            edit_id = self.edit_rule_id
            draft = self.draft
            dates = [target]
            if repeat == "Once" and not edit_id and draft and draft[0] != draft[1]:
                dates = [draft[0] + timedelta(days=i) for i in range((draft[1] - draft[0]).days + 1)]

            def mutate(_config, state):
                existing = next((r for r in state.activities if r.id == edit_id), None) if edit_id else None
                if existing and is_generated_rule_id(existing.id):
                    raise ValueError("This belongs to a timetable. Edit it from its slot.")
                if existing and not isinstance(existing, FixedActivity):
                    raise ValueError("This event is not a fixed activity.")
                if existing and existing.day_time_windows:
                    raise ValueError("This rule has different times on different days. "
                                     f"Change it from the command bar: change {existing.id} --time HH:MM-HH:MM")
                old = existing.recurrence if existing else None
                if repeat == "Once":
                    recurrence = RecurrenceRule(type=RecurrenceType.ONCE)
                elif repeat == "Every day":
                    recurrence = RecurrenceRule(type=RecurrenceType.DAILY, except_days=list(old.except_days) if old else [],
                                            start_date=(old.start_date if old else None) or target.isoformat(),
                                            end_date=until)
                else:
                    recurrence = RecurrenceRule(type=RecurrenceType.WEEKLY, weekdays=days,
                                            except_days=list(old.except_days) if old else [],
                                            start_date=(old.start_date if old else None) or target.isoformat(),
                                            end_date=until)
                if existing:
                    existing.name, existing.priority = name, priority
                    existing.start_time, existing.end_time = start, end
                    existing.date = target.isoformat() if repeat == "Once" else None
                    existing.recurrence = recurrence
                    state.replace_activity(existing.id, existing)
                    return [existing.id]
                prefix = {"Once": "custom__", "Every day": "custom_daily__"}.get(repeat, "custom_weekly__")
                made, taken = [], {r.id for r in state.activities}
                slug = slug_id(name)
                for when in dates:
                    if repeat == "Once":
                        base = f"{prefix}{slug}_{when.isoformat().replace('-', '')}" if len(dates) > 1 else f"{prefix}{slug}"
                    else:
                        base = f"{prefix}{slug}"
                    rule_id = allocate_id(base, taken)
                    taken.add(rule_id)
                    state.add_activity(FixedActivity(
                        id=rule_id, name=name, start_time=start, end_time=end,
                        date=when.isoformat() if repeat == "Once" else None,
                        recurrence=recurrence, priority=priority,
                        scheduling_policy=SchedulingPolicy.FIXED))
                    made.append(rule_id)
                return made

            made = self._commit(mutate, f"Saved {name}", timetables=False)
        except Exception as exc:
            self.ev_error.set(str(exc))
            return
        self.edit_rule_id = made[0]
        self.edit_source = target
        self.draft = None
        self.ev_title.set("Edit event")
        self.ev_error.set("")
        self.ev_delete.state(["!disabled"])
        self.ev_fill_btn.pack_forget()
        self._set_anchor(target)
        self.ev_warn.set(self._overlap_note(target, s, e, made[0]))
        extra = f" on {len(made)} days" if len(made) > 1 else ""
        self._saved(f"Saved “{name}”{extra}")

    def _occurrence(self, mode: str):
        rule_id, source = self.edit_rule_id, self.edit_source
        if not rule_id or source is None:
            return
        try:
            if mode == "cancel":
                action, new_date, window = OccurrenceAction.CANCEL, None, None
            else:
                new_date = parse_date(self.ev_occ_date.get())
                s, e = parse_time(self.ev_occ_start.get()), parse_time(self.ev_occ_end.get())
                if s >= e:
                    raise ValueError("The event must end after it starts.")
                window = TimeInterval(_clock(s), _clock(e))
                action = OccurrenceAction.MOVE if new_date != source else OccurrenceAction.CHANGE_TIME

            def mutate(_config, state):
                result = create_exception(state, rule_id, action, source, new_date, window)
                if result.status == "REQUIRES_AI":
                    clash = ", ".join(c.name for c in result.conflicts[:3]) or "something else"
                    raise ValueError(f"Clashes with {clash}; nothing was changed.")
                state.document = result.state.document

            self._commit(mutate, f"{'Cancelled' if mode == 'cancel' else 'Changed'} {source.isoformat()}", timetables=False)
        except Exception as exc:
            self.ev_occ_msg.set(str(exc))
            return
        self._close_panel()
        day = f"{DAY_SHORT[source.weekday()]} {source.day} {month_calendar.month_abbr[source.month]}"
        self._saved(f"Cancelled {day}" if mode == "cancel" else f"Updated {day}")

    def _delete_event(self):
        rule_id = self.edit_rule_id
        rule = next((r for r in self.state.activities if r.id == rule_id), None)
        if not rule or is_generated_rule_id(rule.id):
            return

        def mutate(_config, state):
            state.remove_activity(rule_id)

        try:
            self._commit(mutate, f"Deleted {rule.name}", timetables=False)
        except Exception as exc:
            self.ev_error.set(str(exc))
            return
        self._close_panel()
        self.status_var.set(f"Deleted “{rule.name}”  ·  Ctrl+Z to undo")

    def _delete_selected(self):
        if self.edit_rule_id and self.panels["event"].winfo_ismapped():
            self._delete_event()

    # ── timetable slot editing ─────────────────────────────────────────────
    def _save_slot(self):
        ctx = self.slot_ctx
        if not ctx:
            return
        try:
            name = self.sl_name.get().strip()
            if not name:
                raise ValueError("Give the slot a subject, or click Clear.")
            s, e = parse_time(self.sl_start.get()), parse_time(self.sl_end.get())
            if s >= e:
                raise ValueError("The slot must end after it starts.")
            groups, priority = list(self.sl_groups), self.sl_priority.get()
            tid, day, period, act_id = ctx["tid"], ctx["day"], ctx["period"], ctx.get("act_id")

            def mutate(config, _state):
                tt = self._tt(tid, config)
                if tt is None:
                    raise ValueError("That timetable no longer exists.")
                activities = tt.setdefault("activities", [])
                act = next((a for a in activities if a["id"] == act_id), None) if act_id else None
                if act is None:
                    act = next((a for a in activities if a["day"] == day and int(a.get("period", 0)) == period), None)
                if act is None:
                    taken = {a["id"] for a in activities}
                    new_id, n = f"{day.lower()}_p{period}", 2
                    while new_id in taken:
                        new_id, n = f"{day.lower()}_p{period}_{n}", n + 1
                    act = {"id": new_id, "day": day, "period": period}
                    activities.append(act)
                act.update({"name": name, "start_time": _clock(s), "end_time": _clock(e), "group_ids": groups})
                if priority:
                    act["priority"] = priority
                else:
                    act.pop("priority", None)
                return act["id"]

            aid = self._commit(mutate, f"Saved {name}")
        except Exception as exc:
            self.sl_error.set(str(exc))
            return
        midnight = datetime.combine(ctx["date"], datetime.min.time())
        self.sel_key = ("slot", (midnight + timedelta(minutes=s)).isoformat(), name)
        ctx["act_id"] = aid
        self.sl_error.set("")
        self.sl_clear.state(["!disabled"])
        self._refresh_slot_groups()
        self.sl_warn.set(self._overlap_note(ctx["date"], s, e, generated_rule_id(tid, aid)))
        self._redraw()
        self._saved(f"Saved {name} on {DAY_SHORT[DAYS.index(day)]}")

    def _copy_slot_to_days(self):
        ctx = self.slot_ctx
        if not ctx:
            return
        tt = self._tt(ctx["tid"])
        name = self.sl_name.get().strip()
        days = [d for d in DAYS if self.sl_copy_days[d].get() and d != ctx["day"] and d in (tt or {}).get("days", [])]
        if not name:
            self.sl_error.set("Give the slot a subject first.")
            return
        if not days:
            self.sl_error.set("Select at least one other active day to copy to.")
            return
        error = self._apply_fill(ctx["tid"], [(d, ctx["period"]) for d in days], name, self.sl_priority.get(),
                                 list(self.sl_groups))
        if error:
            self.sl_error.set(error)

    def _clear_slot(self):
        ctx = self.slot_ctx
        if not ctx or not ctx.get("act_id"):
            return
        tid, act_id = ctx["tid"], ctx["act_id"]

        def mutate(config, _state):
            tt = self._tt(tid, config)
            if tt is None:
                raise ValueError("That timetable no longer exists.")
            tt["activities"] = [a for a in tt.get("activities", []) if a["id"] != act_id]

        try:
            self._commit(mutate, "Cleared a slot")
        except Exception as exc:
            self.sl_error.set(str(exc))
            return
        self._close_panel()
        self.status_var.set("Cleared the subject  ·  Ctrl+Z to undo")

    def _open_timetable_from_slot(self):
        if self.slot_ctx:
            self._open_timetable(self.slot_ctx["tid"])

    # ── timetable rules ────────────────────────────────────────────────────
    def _open_timetable(self, tid: str, focus: bool = True, keep_selection: bool = False):
        tt = self._tt(tid)
        if not tt:
            return
        self._reset_context()
        if not keep_selection:
            self.sel_key = None
        self.draft = None
        self.tt_id = tid
        self.tt_name.set(tt.get("name", ""))
        self.tt_id_var.set(tt["id"])
        self.tt_desc.set(tt.get("description", ""))
        self.tt_place.set(tt.get("place_tag", ""))
        for d in DAYS:
            self.tt_days[d].set(d in tt.get("days", []))
        self.tt_start.set(tt["start_time"])
        self.tt_end.set(tt["end_time"])
        self.tt_period.set(str(tt.get("period_minutes", 45)))
        self._load_break_rows(tt.get("breaks", []))
        self.tt_error.set("")
        hidden = [a for a in tt.get("activities", []) if a.get("day") not in tt.get("days", [])]
        self.tt_warn.set(f"{len(hidden)} slot subject{'s' if len(hidden) != 1 else ''} fall on inactive days and are hidden." if hidden else "")
        self._show_panel("timetable")
        self._refresh_sidebar()
        if focus:
            self.tt_name_entry.focus_set()
        self._redraw()

    def _load_break_rows(self, breaks: list[dict[str, Any]]):
        for row in self._break_rows:
            row["frame"].destroy()
        self._break_rows = []
        for brk in breaks:
            self._add_break_row(brk)

    def _add_break_row(self, brk: dict[str, Any] | None = None):
        pal = _get_palette()
        brk = brk or {}
        frame = tk.Frame(self.tt_breaks_box, bg=pal["PANEL"], highlightthickness=1, highlightbackground=pal["RULE"], padx=8, pady=6)
        frame.pack(fill="x", pady=(0, 6))
        row = {
            "frame": frame,
            "extra": {k: v for k, v in brk.items() if k not in ("name", "start_time", "end_time")},
            "name": tk.StringVar(value=brk.get("name", "")),
            "start": tk.StringVar(value=brk.get("start_time", "")),
            "end": tk.StringVar(value=brk.get("end_time", "")),
        }
        self._field(frame, "Break name", row["name"], submit=self._save_timetable)
        pair = self._pair(frame)
        self._field(pair, "Starts", row["start"], side="first", submit=self._save_timetable)
        self._field(pair, "Ends", row["end"], side="last", submit=self._save_timetable)
        ttk.Button(frame, text="Remove break", style="Quiet.TButton", command=lambda r=row: self._remove_break_row(r)).pack(anchor="w")
        self._break_rows.append(row)

    def _remove_break_row(self, row: dict[str, Any]):
        row["frame"].destroy()
        self._break_rows = [r for r in self._break_rows if r is not row]

    def _read_breaks(self, day_start: int, day_end: int) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        spans: list[tuple[int, int, str]] = []
        taken = {r["extra"]["id"] for r in self._break_rows if r["extra"].get("id")}
        for row in self._break_rows:
            name, bs, be = (row[k].get().strip() for k in ("name", "start", "end"))
            if not (name or bs or be):
                continue
            if not (name and bs and be):
                raise ValueError("A break needs a name, start time, and end time.")
            s, e = parse_time(bs), parse_time(be)
            if s >= e:
                raise ValueError(f"“{name}” must end after it starts.")
            if s < day_start or e > day_end:
                raise ValueError(f"“{name}” must fall inside the day ({_clock(day_start)}–{_clock(day_end)}).")
            item = dict(row["extra"])
            if not item.get("id"):
                item["id"] = unique_id("break", taken)
                taken.add(item["id"])
            item.update({"name": name, "start_time": _clock(s), "end_time": _clock(e)})
            item.setdefault("priority", "HIGH")
            item.setdefault("override_policy", "never")
            out.append(item)
            spans.append((s, e, name))
        spans.sort()
        for (_, end_a, name_a), (start_b, _, name_b) in zip(spans, spans[1:]):
            if start_b < end_a:
                raise ValueError(f"“{name_a}” and “{name_b}” overlap.")
        return sorted(out, key=lambda b: _minutes(b["start_time"]))

    def _save_timetable(self):
        tid = self.tt_id
        if not tid:
            return
        try:
            name = self.tt_name.get().strip()
            if not name:
                raise ValueError("Give the timetable a name.")
            new_id = clean_id(self.tt_id_var.get(), "timetable")
            days = [d for d in DAYS if self.tt_days[d].get()]
            if not days:
                raise ValueError("Pick at least one active day.")
            start, end = parse_time(self.tt_start.get()), parse_time(self.tt_end.get())
            if start >= end:
                raise ValueError("The day must end after it starts.")
            try:
                period = int(self.tt_period.get().strip())
            except ValueError:
                raise ValueError("Slot length must be a whole number of minutes.") from None
            if not 1 <= period <= 1440:
                raise ValueError("Slot length must be between 1 and 1440 minutes.")
            breaks = self._read_breaks(start, end)
            description, place = self.tt_desc.get().strip(), self.tt_place.get().strip()

            def mutate(config, _state):
                tt = self._tt(tid, config)
                if tt is None:
                    raise ValueError("That timetable no longer exists.")
                if new_id != tid and self._tt(new_id, config):
                    raise ValueError("Another timetable already uses that ID.")
                tt.update({"id": new_id, "name": name, "description": description, "place_tag": place, "days": days,
                           "start_time": _clock(start), "end_time": _clock(end), "period_minutes": period, "breaks": breaks})
                return len([a for a in tt.get("activities", []) if a.get("day") not in days])

            hidden = self._commit(mutate, f"Saved {name}")
        except Exception as exc:
            self.tt_error.set(str(exc))
            return
        self.tt_id = new_id
        self.tt_error.set("")
        self.tt_warn.set(f"{hidden} slot subject{'s' if hidden != 1 else ''} fall on inactive days and are hidden." if hidden else "")
        self._load_break_rows(breaks)
        self._refresh_sidebar()
        self._redraw()
        self._saved(f"Saved {name}")

    def _delete_timetable(self):
        tt = self._tt(self.tt_id)
        if not tt:
            return
        count = len(tt.get("activities", []))
        if not messagebox.askyesno(
                "Delete timetable",
                f"Delete “{tt['name']}” and its {count} slot subject{'s' if count != 1 else ''}?\n\n"
                "Ctrl+Z undoes this until you close the app.", parent=self.root):
            return
        tid = tt["id"]

        def mutate(config, _state):
            config["timetables"] = [t for t in config["timetables"] if t["id"] != tid]

        try:
            self._commit(mutate, f"Deleted {tt['name']}")
        except Exception as exc:
            self.tt_error.set(str(exc))
            return
        self._close_panel()
        self.status_var.set(f"Deleted “{tt['name']}”  ·  Ctrl+Z to undo")

    def _add_school_template(self):
        if self._tt("school_week"):
            self._open_timetable("school_week")
            self.status_var.set("School week timetable already exists; opened it instead.")
            return
        template = _school_template()

        def mutate(config, _state):
            for group in template["groups"]:
                if not self._group(group["id"], config):
                    config["groups"].append(group)
            config["timetables"].extend(template["timetables"])

        try:
            self._commit(mutate, "Added the School timetable")
        except Exception as exc:
            self.status_var.set(f"Couldn’t add the template: {exc}")
            return
        self._open_timetable("school_week")
        self._saved("Added the School timetable")

    def _add_blank_timetable(self):
        tid = unique_id("timetable", {t["id"] for t in self.config["timetables"]})
        number = tid.rsplit("_", 1)[1]

        def mutate(config, _state):
            config["timetables"].append({
                "id": tid, "name": f"Timetable {number}", "description": "", "place_tag": "",
                "days": ["MON", "TUE", "WED", "THU", "FRI"], "start_time": "09:00", "end_time": "17:00",
                "period_minutes": 60, "breaks": [], "activities": [],
            })

        try:
            self._commit(mutate, f"Added Timetable {number}")
        except Exception as exc:
            self.status_var.set(f"Couldn’t add a timetable: {exc}")
            return
        self._open_timetable(tid)
        self._saved(f"Added Timetable {number}")

    # ── groups ─────────────────────────────────────────────────────────────
    def _members_of(self, gid: str) -> list[tuple[str, str, str]]:
        out = []
        for tt in self.config["timetables"]:
            for act in tt.get("activities", []):
                if gid in act.get("group_ids", []):
                    out.append((tt["id"], act["id"],
                                f"{tt['name']}  ·  {DAY_SHORT[DAYS.index(act['day'])]} slot {act.get('period', '?')}  ·  {act['name']}"))
        return out

    def _open_group(self, gid: str, focus: bool = True):
        group = self._group(gid)
        if not group:
            return
        self._reset_context()
        self.sel_key = None
        self.draft = None
        self.group_sel = gid
        self.gp_name.set(group.get("name", ""))
        self.gp_id_var.set(group["id"])
        self.gp_desc.set(group.get("description", ""))
        self.gp_error.set("")
        members = self._members_of(gid)
        self._member_refs = [(t, a) for t, a, _ in members]
        self.gp_members.delete(0, tk.END)
        for _, _, label in members:
            self.gp_members.insert(tk.END, label)
        if not members:
            self.gp_members.insert(tk.END, "No slots yet. Add this group from a slot’s panel.")
        self.gp_members_lbl.configure(text=f"Members ({len(members)})")
        self._show_panel("group")
        self._refresh_sidebar()
        if focus:
            self.gp_name_entry.focus_set()
        self._redraw()

    def _jump_to_member(self):
        picked = self.gp_members.curselection()
        if not picked or picked[0] >= len(self._member_refs):
            return
        tid, aid = self._member_refs[picked[0]]
        tt = self._tt(tid)
        act = next((a for a in (tt or {}).get("activities", []) if a["id"] == aid), None)
        if not act:
            return
        target = week_start(self.anchor) + timedelta(days=DAYS.index(act["day"]))
        self.view.set("Week")
        self._set_anchor(target)
        block = next((b for b in self.blocks if b.kind == "slot" and b.tt and b.tt["id"] == tid
                      and b.act and b.act["id"] == aid and b.start.date() == target), None)
        if block:
            self._select_block(block, focus=False)
        else:
            self.status_var.set("That slot isn’t on the grid this week.")

    def _add_group(self):
        gid = unique_id("group", {g["id"] for g in self.config["groups"]})
        number = gid.rsplit("_", 1)[1]

        def mutate(config, _state):
            config["groups"].append({"id": gid, "name": f"New group {number}", "description": ""})

        try:
            self._commit(mutate, f"Added group {number}")
        except Exception as exc:
            self.status_var.set(f"Couldn’t add a group: {exc}")
            return
        self._open_group(gid)
        self._saved(f"Added New group {number}")

    def _save_group(self):
        gid = self.group_sel
        if not gid:
            return
        try:
            name = self.gp_name.get().strip()
            if not name:
                raise ValueError("Give the group a name.")
            new_id = clean_id(self.gp_id_var.get(), "group")
            description = self.gp_desc.get().strip()

            def mutate(config, _state):
                group = self._group(gid, config)
                if group is None:
                    raise ValueError("That group no longer exists.")
                if new_id != gid and self._group(new_id, config):
                    raise ValueError("Another group already uses that ID.")
                group.update({"id": new_id, "name": name, "description": description})
                if new_id != gid:
                    for tt in config["timetables"]:
                        for act in tt.get("activities", []):
                            act["group_ids"] = [new_id if x == gid else x for x in act.get("group_ids", [])]

            self._commit(mutate, f"Saved {name}")
        except Exception as exc:
            self.gp_error.set(str(exc))
            return
        self.group_sel = new_id
        self.gp_error.set("")
        self._open_group(new_id, focus=False)
        self._saved(f"Saved {name}")

    def _delete_group(self):
        group = self._group(self.group_sel)
        if not group:
            return
        gid = group["id"]

        def mutate(config, _state):
            config["groups"] = [g for g in config["groups"] if g["id"] != gid]
            for tt in config["timetables"]:
                for act in tt.get("activities", []):
                    act["group_ids"] = [x for x in act.get("group_ids", []) if x != gid]

        try:
            self._commit(mutate, f"Deleted group {group['name']}")
        except Exception as exc:
            self.gp_error.set(str(exc))
            return
        self._close_panel()
        self.status_var.set(f"Deleted group “{group['name']}”  ·  Ctrl+Z to undo")

    # ── sidebar ────────────────────────────────────────────────────────────
    def _row(self, parent, title: str, subtitle: str, edge: str, active: bool, command: Callable[[], None]):
        pal = _get_palette()
        bg = pal["ACCENT_SOFT"] if active else pal["PANEL"]
        row = tk.Frame(parent, bg=bg, padx=8, pady=5, cursor="hand2", takefocus=True, highlightthickness=1,
                       highlightbackground=pal["ACCENT"] if active else pal["PANEL"], highlightcolor=pal["ACCENT"])
        row.pack(fill="x", pady=1)
        dot = tk.Canvas(row, width=self.S(12), height=self.S(12), bg=bg, highlightthickness=0)
        dot.pack(side="left", padx=(0, 8), anchor="n", pady=3)
        dot.create_oval(1, 1, self.S(11), self.S(11), fill=edge, outline="")
        text = tk.Frame(row, bg=bg)
        text.pack(side="left", fill="x", expand=True)
        tk.Label(text, text=title, font=self.f_bold, bg=bg, fg=pal["INK"], anchor="w", justify="left",
                 wraplength=self.S(172)).pack(fill="x")
        if subtitle:
            tk.Label(text, text=subtitle, font=self.f_small, bg=bg, fg=pal["INK_SOFT"], anchor="w", justify="left",
                     wraplength=self.S(172)).pack(fill="x")
        for widget in (row, dot, text, *row.winfo_children(), *text.winfo_children()):
            widget.bind("<Button-1>", lambda _e: command())
        row.bind("<Return>", lambda _e: command())
        row.bind("<space>", lambda _e: command())
        return row

    def _refresh_sidebar(self):
        pal = _get_palette()
        for frame in (self.tt_rows, self.group_rows):
            for child in frame.winfo_children():
                child.destroy()
        if not self.config["timetables"]:
            tk.Label(self.tt_rows, text="No timetables yet. Click + to add one.",
                     wraplength=self.S(210), justify="left", anchor="w", font=self.f_small,
                     bg=pal["PANEL"], fg=pal["INK_SOFT"]).pack(fill="x", pady=4)
        for tt in self.config["timetables"]:
            days = [d for d in DAYS if d in tt.get("days", [])]
            span = (f"{DAY_SHORT[DAYS.index(days[0])]}–{DAY_SHORT[DAYS.index(days[-1])]}" if len(days) > 1
                    else DAY_SHORT[DAYS.index(days[0])] if days else "No days")
            detail = f"{span} · {tt.get('start_time', '')}–{tt.get('end_time', '')}"
            if tt.get("place_tag"):
                detail += f"\n{tt['place_tag']}"
            self._row(self.tt_rows, tt["name"], detail, pal["ACCENT"], tt["id"] == self.tt_id,
                      lambda tid=tt["id"]: self._open_timetable(tid))
        if not self.config["groups"]:
            tk.Label(self.group_rows, text="No groups yet. Click + to label related slots.",
                     wraplength=self.S(210), justify="left", anchor="w", font=self.f_small,
                     bg=pal["PANEL"], fg=pal["INK_SOFT"]).pack(fill="x", pady=4)
        for group in self.config["groups"]:
            count = len(self._members_of(group["id"]))
            self._row(self.group_rows, group["name"], f"{count} slot{'s' if count != 1 else ''}", pal["PRIORITY"]["LOW"][0],
                      group["id"] == self.group_sel, lambda gid=group["id"]: self._open_group(gid))

    def _tick(self):
        if self.view.get() == "Week":
            self._redraw()
        self.root.after(60000, self._tick)


def main(focus: str | None = None):
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    UnifiedCalendarGUI(root, focus=focus)
    root.mainloop()


if __name__ == "__main__":
    main()