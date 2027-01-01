"""Game mode (`freefall play`): a short, fast loop that plays what is in the
window in front.

The planner loop reads the screen, writes command lines and checks each one,
which takes a second or more a step and asks before a click it cannot name.
A game needs several decisions a second on a canvas that names nothing. So
this loop is a different shape:

  profile   a goal and a few named actions, each a short list of Freefall
            command lines (`press left`, `click 500 800`, `hold right`).
            Written by hand, or once by the planner from a screenshot (--auto).
  tick      one frame of the game window goes to the decision model with one
            question, "which action now?", and the answer's lines run.
  aim       a pointer line may say `@` where the point goes (`click @ right`):
            the same call then also asks which cell of a lettered grid drawn
            along the frame's edges holds the target, so the model picks
            where, not only what (a unit on a map is never in a fixed place).

What keeps it inside the game:

  - only the profile's actions run, and a profile may hold only pointer and
    plain key lines: no text, no shortcuts with Cmd, Ctrl, Alt or the Windows
    key (but Ctrl with one digit, a game's control groups), no `open` or
    `menu`;
  - pointer lines are written on a 0..1000 grid over the game area, and an
    aimed point is a cell of that area, so neither can land outside it;
  - input is posted only while the window that was in front at the start
    still is; another window in front pauses the loop and releases held keys;
  - Esc twice stops it. So does the game ending (the decision model says so
    three times running), five minutes with nothing to do, and a time limit
    when one is given (--seconds).

Nothing is posted without --live: the default prints what it would do.
"""

from __future__ import annotations

import asyncio
import re
import statistics
import sys
import time
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from .commands import Command, Rejected, parse_line
from .types import DisplayGeometry, Frame, Message

GRID = 1000  # pointer lines of a profile are written on a GRID x GRID square over the game area
MAX_ACTIONS = 12
MAX_LINES = 6  # command lines in one action
MAX_ACTION_MS = 1500  # waits inside one action, in all
MIN_INTERVAL_MS = 50
MAX_INTERVAL_MS = 5000
NOTHING = "wait"  # the action every profile has: do nothing this tick
# The answer every question also offers: the game has ended. Picked OVER_IN_A_ROW
# times running, the loop stops (one frame that looks like an ending is not enough).
OVER = "game_over"
OVER_IN_A_ROW = 3
# With no time limit the loop still ends by itself when it has had nothing to
# do, or its window has been behind another, for this long: a game that was
# closed or left alone should not go on costing a decision every half second.
IDLE_STOP_S = 300.0
PAUSED_STOP_S = 600.0
ALLOWED_VERBS = frozenset({"press", "hold", "release", "click", "double", "drag", "move", "wait"})
# A shortcut can leave the game (Cmd+Q, Alt+Tab, Ctrl+W), so no action holds one of these.
REFUSED_KEYS = frozenset({"cmd", "rightcmd", "control", "rightcontrol", "option", "rightoption", "fn"})
_NAME = re.compile(r"^[a-z][a-z0-9_]{0,23}$")
# `@` in a pointer line is the point the decision model picks each tick, and
# `@-120,-120` that point moved by so much of the 0..1000 grid (a box around
# it: drag @-120,-120 @+120,+120).
AIM = "@"
_AIM = re.compile(r"(?<!\S)@(?:([+-]\d{1,3}),([+-]\d{1,3}))?(?!\S)")
AIM_VERBS = frozenset({"click", "double", "drag", "move"})
# The cells the model picks from: columns a, b, c... left to right, rows 1, 2,
# 3... top to bottom. On synthetic 512 x 320 frames Jev put the point a median
# 15 px from the target with 16 x 10 and the names drawn along the edges, 38 px
# with 12 x 8 and nothing drawn (20 frames each, January 2027).
DEFAULT_GRID = (16, 10)
MAX_COLS, MAX_ROWS = 20, 14
# Jev takes up to 252 options in one question and refuses 260 (HTTP 422), so a
# grid has at most this many cells.
MAX_CELLS = 240
MAX_AIMS = 3  # different things to aim at in one profile: one question each
MAX_AIM_CHARS = 160
DEFAULT_AIM = "the place on the frame where the action picked should happen"
# Ctrl with one digit is how a strategy game keeps its control groups. Nothing
# else with Ctrl is allowed: in a browser Ctrl+digit changes the tab, so it is
# for a game in a window of its own.
_DIGITS = frozenset("0123456789")
COMBO_LEAD_MS = 30  # how long a modifier is down before the key it goes with
MAX_FAILURES = 5  # decisions failing in a row before the loop gives up
# A decision model refuses a frame that is too thin: Jev answers "Invalid
# image dimensions" to any frame under 280 px on its short edge (512 x 181,
# 512 x 256 and 512 x 270 refused; 512 x 280 and 288 x 288 taken, January
# 2027). So a frame is at least this on its short edge and no longer than
# MAX_SHAPE times it: a wide or tall strip of a game is scaled up, then padded
# with black.
MIN_EDGE = 288
MAX_SHAPE = 2.0
# How long `press <key>` holds the key here. The planner's press is down and up
# at once, which a game that reads the keyboard once a frame can miss.
TAP_MS = 60


class ProfileError(ValueError):
    """A profile that cannot be played, in words for the person who wrote it."""


def _hold(verb: str, key: str) -> Command:
    from .act.keys import MODIFIERS

    return Command(verb, {"key": key, "modifier": key in MODIFIERS}, f"{verb} {key}")


def _steps(lines: Sequence[Command]) -> list[Command]:
    """What runs: each `press` as keys held for a moment, not down and up at
    once (a game that reads the keyboard once a frame can miss that). A combo
    holds its first keys, taps the last and lets go in reverse."""
    out: list[Command] = []
    for cmd in lines:
        keys = cmd.args.get("keys") or []
        if cmd.verb != "press" or not keys:
            out.append(cmd)
            continue
        *lead, key = keys
        for k in lead:
            out += [_hold("hold", k), Command("wait", {"ms": COMBO_LEAD_MS}, f"wait {COMBO_LEAD_MS}")]
        out += [_hold("hold", key), Command("wait", {"ms": TAP_MS}, f"wait {TAP_MS}"), _hold("release", key)]
        out += [_hold("release", k) for k in reversed(lead)]
    return out


def aim_line(raw: str, x: int, y: int) -> str:
    """`raw` with every `@` replaced by the point x y (0..GRID), moved by its
    offset and kept inside the grid."""

    def point(m: re.Match) -> str:
        px = min(GRID - 1, max(0, x + int(m.group(1) or 0)))
        py = min(GRID - 1, max(0, y + int(m.group(2) or 0)))
        return f"{px} {py}"

    return _AIM.sub(point, raw)


@dataclass
class Action:
    name: str
    lines: list[Command] = field(default_factory=list)  # as written (an aimed action: at the middle)
    written: list[str] = field(default_factory=list)  # the lines of an aimed action, with their @
    aim: str = ""  # what the model aims an aimed action at ("the nearest enemy")

    @property
    def aimed(self) -> bool:
        return bool(self.written)

    @property
    def raw(self) -> list[str]:
        return self.written or [c.raw for c in self.lines]

    @property
    def text(self) -> str:
        return "; ".join(self.raw) or "do nothing"

    @property
    def steps(self) -> list[Command]:
        return _steps(self.lines)

    def steps_at(self, x: int, y: int) -> list[Command]:
        """What runs with the aimed point at x y on the 0..GRID grid."""
        if not self.aimed:
            return self.steps
        lines = []
        for i, raw in enumerate(self.written):
            cmd = parse_line(aim_line(raw, x, y), width=GRID, height=GRID, index=i)
            if cmd is None or isinstance(cmd, Rejected):
                raise ProfileError(f"action {self.name}: {raw!r} does not fit the point {x} {y}")
            lines.append(cmd)
        return _steps(lines)


@dataclass
class Profile:
    goal: str
    actions: dict[str, Action]
    interval_ms: int = 300
    hint: str = ""
    # The game inside the window, as x0 y0 x1 y1 on the 0..1000 grid of the
    # window (a game in a browser tab); None = the whole window.
    area: tuple[int, int, int, int] | None = None
    # Words of the window title this profile is for ("Claw Master"): how the
    # app finds it for "play this game". Empty: the file's name is used.
    title: str = ""
    # Columns and rows of the cells an aimed action picks its point from.
    grid: tuple[int, int] = DEFAULT_GRID

    @property
    def aimed(self) -> bool:
        return any(a.aimed for a in self.actions.values())

    @property
    def aims(self) -> list[str]:
        """The different things the aimed actions aim at, in the actions' order."""
        return list(dict.fromkeys(a.aim or DEFAULT_AIM for a in self.actions.values() if a.aimed))

    def to_toml(self) -> str:
        def s(text: str) -> str:
            return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'

        out = [f"title = {s(self.title)}"] if self.title else []
        out += [f"goal = {s(self.goal)}", f"interval_ms = {self.interval_ms}"]
        if self.hint:
            out.append(f"hint = {s(self.hint)}")
        if self.area:
            out.append(f"area = [{', '.join(str(v) for v in self.area)}]")
        if self.aimed:
            out.append(f"grid = [{self.grid[0]}, {self.grid[1]}]")
        out += ["", "[actions]"]
        out += [f"{a.name} = {s('; '.join(a.raw))}" for a in self.actions.values()]
        if told := [a for a in self.actions.values() if a.aimed and a.aim]:
            out += ["", "[aim]"]
            out += [f"{a.name} = {s(a.aim)}" for a in told]
        return "\n".join(out) + "\n"


def parse_action(name: str, text: str) -> Action:
    """One action from its name and its lines (`;` or a line break between
    them). Empty text is an action that does nothing."""
    name = name.strip().lower()
    if not _NAME.match(name):
        raise ProfileError(f"action name {name!r}: use a short lowercase word such as left, jump or drop")
    lines: list[Command] = []
    written: list[str] = []
    waited = 0
    for i, raw in enumerate(part.strip() for part in re.split(r"[;\n]", text)):
        if not raw:
            continue
        aimed = AIM in raw
        if aimed and _AIM.sub("", raw).count(AIM):
            raise ProfileError(f"action {name}: in {raw!r} write the point as @ or @+DX,+DY with spaces around it")
        # An aimed line is read with its point in the middle, then at both far
        # corners: it must be a command wherever the model aims it.
        cmd = parse_line(aim_line(raw, GRID // 2, GRID // 2), width=GRID, height=GRID, index=i)
        if cmd is None or isinstance(cmd, Rejected):
            why = f" ({cmd.reason})" if cmd is not None else ""
            raise ProfileError(f"action {name}: {raw!r} is not a command line{why}")
        if cmd.verb not in ALLOWED_VERBS:
            raise ProfileError(
                f"action {name}: {cmd.verb!r} is not allowed in a game (use {', '.join(sorted(ALLOWED_VERBS))})"
            )
        if aimed:
            if cmd.verb not in AIM_VERBS:
                raise ProfileError(f"action {name}: {AIM} is a point, for {', '.join(sorted(AIM_VERBS))} lines only")
            for x, y in ((0, 0), (GRID - 1, GRID - 1)):
                if not isinstance(parse_line(aim_line(raw, x, y), width=GRID, height=GRID, index=i), Command):
                    raise ProfileError(f"action {name}: {raw!r} is not a command line at every point")
        keys = cmd.args.get("keys") or ([cmd.args["key"]] if "key" in cmd.args else [])
        group = cmd.verb == "press" and len(keys) == 2 and keys[0] == "control" and keys[1] in _DIGITS
        if (bad := [k for k in keys if k in REFUSED_KEYS]) and not group:
            raise ProfileError(
                f"action {name}: {raw!r} uses {bad[0]}, and a shortcut could leave the game "
                "(only Ctrl with one digit, a control group, is allowed)"
            )
        if cmd.verb == "wait":
            waited += int(cmd.args.get("ms", 0))
        lines.append(cmd)
        written.append(raw)
    if len(lines) > MAX_LINES:
        raise ProfileError(f"action {name}: at most {MAX_LINES} lines in one action")
    if waited > MAX_ACTION_MS:
        raise ProfileError(f"action {name}: its waits add up to {waited} ms, more than {MAX_ACTION_MS}")
    return Action(name, lines, written if any(AIM in raw for raw in written) else [])


def _area(value: Any) -> tuple[int, int, int, int] | None:
    if value in (None, "", []):
        return None
    try:
        x0, y0, x1, y1 = (int(round(float(v))) for v in value)
    except (TypeError, ValueError):
        raise ProfileError("area: four numbers x0 y0 x1 y1 on the 0..1000 grid of the window") from None
    if not (0 <= x0 < x1 <= GRID and 0 <= y0 < y1 <= GRID) or x1 - x0 < 50 or y1 - y0 < 50:
        raise ProfileError("area: x0 y0 x1 y1 inside 0..1000, at least 50 wide and 50 high")
    return x0, y0, x1, y1


def _grid(value: Any) -> tuple[int, int]:
    if value in (None, "", []):
        return DEFAULT_GRID
    try:
        if isinstance(value, str):
            value = re.split(r"[x×,\s]+", value.strip().lower())
        cols, rows = (int(v) for v in value)
    except (TypeError, ValueError):
        raise ProfileError("grid: two numbers, columns then rows, such as [16, 10]") from None
    if not (2 <= cols <= MAX_COLS and 2 <= rows <= MAX_ROWS) or cols * rows > MAX_CELLS:
        raise ProfileError(
            f"grid: 2 to {MAX_COLS} columns and 2 to {MAX_ROWS} rows, at most {MAX_CELLS} cells in all "
            "(a decision model takes only so many options)"
        )
    return cols, rows


def cell_names(cols: int, rows: int) -> list[str]:
    """a1, b1, ... along the top row, then the next row down."""
    return [f"{chr(97 + c)}{r + 1}" for r in range(rows) for c in range(cols)]


def _cell(name: str, cols: int, rows: int) -> tuple[int, int] | None:
    """The column and row of a cell name, counted from 0, or None when there is no such cell."""
    m = re.fullmatch(r"([a-z])(\d{1,2})", (name or "").strip().lower())
    if not m:
        return None
    c, r = ord(m.group(1)) - 97, int(m.group(2)) - 1
    return (c, r) if 0 <= c < cols and 0 <= r < rows else None


def cell_point(name: str, cols: int, rows: int) -> tuple[int, int] | None:
    """The middle of a cell on the 0..GRID grid, or None when there is no such cell."""
    at = _cell(name, cols, rows)
    if at is None:
        return None
    return int((at[0] + 0.5) * GRID / cols), int((at[1] + 0.5) * GRID / rows)


def aim_point(name: str, shares: dict[str, float] | None, cols: int, rows: int) -> tuple[int, int] | None:
    """Where an aim answer points on the 0..GRID grid. With the cell alone it
    is the cell's middle. A model that also says how likely every cell is
    (`shares`) splits its answer between two cells when the thing sits near
    their border, so the point is the middle of the cell picked and of the
    eight around it, each weighed by its share. On 80 test scenes 1440 px
    wide that put the point within 45 px of the target 69 times, the middle
    of the picked cell 60 times (Jev, 16 x 10 cells, January 2027)."""
    at = _cell(name, cols, rows)
    if at is None:
        return None
    x = y = total = 0.0
    for other, share in (shares or {}).items():
        there = _cell(str(other), cols, rows)
        if there is None or abs(there[0] - at[0]) > 1 or abs(there[1] - at[1]) > 1:
            continue
        try:
            weight = float(share)
        except (TypeError, ValueError):
            continue
        if weight > 0:
            x, y, total = x + (there[0] + 0.5) * weight, y + (there[1] + 0.5) * weight, total + weight
    if total <= 0:
        return cell_point(name, cols, rows)
    return int(x / total * GRID / cols), int(y / total * GRID / rows)


def make_profile(
    goal: str,
    actions: dict[str, str],
    *,
    interval_ms: int = 300,
    hint: str = "",
    area: Any = None,
    title: str = "",
    grid: Any = None,
    aim: dict[str, str] | None = None,
) -> Profile:
    goal = " ".join(str(goal).split())
    if not goal:
        raise ProfileError("the profile needs a goal: one sentence on what winning looks like")
    if len(goal) > 400 or len(hint) > 600:
        raise ProfileError("keep the goal under 400 characters and the hint under 600")
    parsed = {a.name: a for a in (parse_action(n, t) for n, t in actions.items())}
    if len(parsed) != len(actions):
        raise ProfileError("two actions have the same name")
    if not any(a.lines for a in parsed.values()):
        raise ProfileError("the profile needs at least one action that does something")
    if OVER in parsed:
        raise ProfileError(f"{OVER} is the answer for a game that has ended: name the action something else")
    parsed.setdefault(NOTHING, Action(NOTHING))
    if len(parsed) > MAX_ACTIONS:
        raise ProfileError(f"at most {MAX_ACTIONS} actions")
    for key, what in (aim or {}).items():
        action = parsed.get(str(key).strip().lower())
        if action is None or not action.aimed:
            raise ProfileError(f"aim: {key!r} is not an action with {AIM} in its lines")
        action.aim = " ".join(str(what).split()).rstrip(".")
        if len(action.aim) > MAX_AIM_CHARS:
            raise ProfileError(f"aim {key}: keep it under {MAX_AIM_CHARS} characters")
    if len({a.aim or DEFAULT_AIM for a in parsed.values() if a.aimed}) > MAX_AIMS:
        raise ProfileError(f"aim: at most {MAX_AIMS} different things to aim at (actions may share one)")
    try:
        interval = int(interval_ms)
    except (TypeError, ValueError):
        raise ProfileError("interval_ms: a number of milliseconds") from None
    if not MIN_INTERVAL_MS <= interval <= MAX_INTERVAL_MS:
        raise ProfileError(f"interval_ms: between {MIN_INTERVAL_MS} and {MAX_INTERVAL_MS}")
    return Profile(
        goal,
        parsed,
        interval,
        " ".join(str(hint).split()),
        _area(area),
        " ".join(str(title).split())[:80],
        _grid(grid),
    )


def load_profile(path: str | Path) -> Profile:
    try:
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise ProfileError(f"cannot read {path}: {exc.strerror or exc}") from None
    except tomllib.TOMLDecodeError as exc:
        raise ProfileError(f"{path} is not valid TOML: {exc}") from None
    actions = data.get("actions")
    if not isinstance(actions, dict) or not all(isinstance(v, str) for v in actions.values()):
        raise ProfileError(f'{path}: an [actions] table of name = "command lines" is needed')
    aim = data.get("aim", {})
    if not isinstance(aim, dict) or not all(isinstance(v, str) for v in aim.values()):
        raise ProfileError(f'{path}: [aim] is a table of action = "what to aim it at"')
    return make_profile(
        data.get("goal", ""),
        actions,
        interval_ms=data.get("interval_ms", 300),
        hint=data.get("hint", ""),
        area=data.get("area"),
        title=data.get("title", ""),
        grid=data.get("grid"),
        aim=aim,
    )


# ------------------------------------------------------------------ the window


@dataclass(frozen=True)
class Rect:
    """A rectangle in global screen space (points on macOS, pixels on Windows)."""

    x: float
    y: float
    w: float
    h: float

    def inside(self, area: tuple[int, int, int, int] | None) -> "Rect":
        if area is None:
            return self
        x0, y0, x1, y1 = area
        return Rect(
            self.x + self.w * x0 / GRID,
            self.y + self.h * y0 / GRID,
            self.w * (x1 - x0) / GRID,
            self.h * (y1 - y0) / GRID,
        )


def parse_region(text: str) -> Rect:
    try:
        x, y, w, h = (float(v) for v in re.split(r"[,\s]+", text.strip()))
    except ValueError:
        raise ProfileError("--region: four numbers X,Y,W,H in screen points") from None
    if w < 50 or h < 50:
        raise ProfileError("--region: at least 50 wide and 50 high")
    return Rect(x, y, w, h)


def window_rect(win: int) -> Rect | None:
    """Where a window is on screen, or None when it cannot be read."""
    try:
        if sys.platform == "darwin":
            import Quartz as Q

            for w in Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionIncludingWindow, win) or []:
                b = w.get("kCGWindowBounds") or {}
                if int(w.get("kCGWindowNumber", 0)) == win and b.get("Width", 0) and b.get("Height", 0):
                    return Rect(float(b["X"]), float(b["Y"]), float(b["Width"]), float(b["Height"]))
            return None
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            from ._win32 import ensure_dpi_aware

            ensure_dpi_aware()
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            rect, origin = wintypes.RECT(), wintypes.POINT(0, 0)
            # The client area: the game without the title bar and borders.
            if not user32.GetClientRect(wintypes.HWND(win), ctypes.byref(rect)):
                return None
            if not user32.ClientToScreen(wintypes.HWND(win), ctypes.byref(origin)):
                return None
            if rect.right <= 0 or rect.bottom <= 0:
                return None
            return Rect(float(origin.x), float(origin.y), float(rect.right), float(rect.bottom))
    except Exception:
        return None
    return None


def mark_grid(img, cols: int, rows: int):
    """`img` with the cells an aimed action picks from drawn on it: faint
    lines, the column letters along the top edge and the row numbers down the
    left one. Names in every cell hid too much of the game and were no more
    exact."""
    from PIL import ImageDraw, ImageFont

    img = img.convert("RGB")
    w, h = img.size
    draw = ImageDraw.Draw(img, "RGBA")
    font = ImageFont.load_default()
    for c in range(1, cols):
        draw.line([c * w / cols, 0, c * w / cols, h], fill=(255, 255, 255, 70))
    for r in range(1, rows):
        draw.line([0, r * h / rows, w, r * h / rows], fill=(255, 255, 255, 70))
    for c in range(cols):
        x = (c + 0.5) * w / cols
        draw.rectangle([x - 5, 0, x + 5, 11], fill=(0, 0, 0, 170))
        draw.text((x - 3, 0), chr(97 + c), fill=(255, 255, 0, 255), font=font)
    for r in range(rows):
        y = (r + 0.5) * h / rows
        name = str(r + 1)
        draw.rectangle([0, y - 6, 7 * len(name) + 1, y + 6], fill=(0, 0, 0, 170))
        draw.text((1, y - 6), name, fill=(255, 255, 0, 255), font=font)
    return img


def fit_frame(img, max_edge: int, mark: Callable[[Any], Any] | None = None):
    """`img` at the size a decision model takes: its long edge near
    `max_edge`, its short edge at least MIN_EDGE, never more than MAX_SHAPE
    times longer than it is short (black bars make up the rest). `mark` draws
    on the game before the bars are added, so what it draws lines up with the
    game area and not with the padded frame."""
    from PIL import Image

    w, h = img.size
    long, short = max(w, h), max(min(w, h), 1)
    if long / short > MAX_SHAPE:
        scale = max(max_edge, MIN_EDGE * MAX_SHAPE) / long  # bars fill the short edge below
    else:
        scale = max(max_edge / long, MIN_EDGE / short)
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    if size != (w, h):
        img = img.resize(size, Image.BILINEAR)
        w, h = size
    if mark is not None:
        img = mark(img)
    short = max(MIN_EDGE, round(max(w, h) / MAX_SHAPE))
    if min(w, h) >= short:
        return img
    canvas = Image.new("RGB", (max(w, short), max(h, short)), "black")
    canvas.paste(img, ((canvas.width - w) // 2, (canvas.height - h) // 2))
    return canvas


class Grabber:
    """Frames of one rectangle of the screen, small enough to decide on fast."""

    def __init__(
        self,
        backend,
        rect: Rect,
        clock,
        *,
        max_edge: int = 512,
        jpeg_quality: int = 60,
        displays=None,
        keep: str | Path | None = None,
        grid: tuple[int, int] | None = None,
    ):
        from .capture.displays import display_at, list_displays

        # The cells to draw on every frame, for a profile that aims (Profile.grid).
        self.mark = (lambda img: mark_grid(img, *grid)) if grid else None
        self.backend = backend
        self.rect = rect
        self.clock = clock
        self.max_edge = max_edge
        self.jpeg_quality = jpeg_quality
        shown = displays if displays is not None else list_displays()
        cx, cy = rect.x + rect.w / 2, rect.y + rect.h / 2
        self.display = display_at(cx, cy, shown) or (shown[0] if shown else None)
        if self.display is None:
            raise ProfileError("no display to capture")
        self.region = DisplayGeometry(
            self.display.display_id, rect.x, rect.y, rect.w, rect.h, self.display.scale, self.display.is_main
        )
        self.seq = 0
        # --save-frames: every frame is also written here, to see what the decider saw.
        self.keep = Path(keep) if keep else None
        if self.keep is not None:
            self.keep.mkdir(parents=True, exist_ok=True)

    def grab(self) -> Frame:
        from .capture.gate import encode_jpeg

        t = self.clock.now()
        if getattr(self.backend, "name", "") == "mss":
            # mss grabs a rectangle
            img = fit_frame(self.backend.grab(self.region, self.max_edge), self.max_edge, self.mark)
        else:
            d = self.display
            # The whole display, scaled so the game area's long edge comes out near max_edge.
            long_pt = max(d.width_pt, d.height_pt)
            share = max(max(self.rect.w, self.rect.h) / long_pt, 0.05)
            full = self.backend.grab(d, min(int(long_pt * d.scale), int(self.max_edge / share) + 1))
            sx, sy = full.width / d.width_pt, full.height / d.height_pt
            box = (
                max(0, int((self.rect.x - d.x) * sx)),
                max(0, int((self.rect.y - d.y) * sy)),
                min(full.width, int((self.rect.x - d.x + self.rect.w) * sx)),
                min(full.height, int((self.rect.y - d.y + self.rect.h) * sy)),
            )
            if box[2] - box[0] < 8 or box[3] - box[1] < 8:
                raise ProfileError("the game area is off the screen")
            img = fit_frame(full.crop(box), self.max_edge, self.mark)
        self.seq += 1
        jpeg = encode_jpeg(img, self.jpeg_quality)
        if self.keep is not None:
            (self.keep / f"{self.seq:05d}.jpg").write_bytes(jpeg)
        return Frame(jpeg, img.width, img.height, t, seq=self.seq, display=self.region)

    def grid_frame(self) -> Frame:
        """What a profile's pointer lines are mapped with: the 0..1000 grid over the area."""
        return Frame(b"", GRID, GRID, self.clock.now(), display=self.region)


# ------------------------------------------------------------------ the loop


def question(profile: Profile):
    from .decide.base import Question

    listed = "; ".join(f"{a.name} = {a.text}" for a in profile.actions.values())
    text = (
        "The image is one frame of a game being played right now. "
        f"Goal: {profile.goal} "
        + (f"{profile.hint} " if profile.hint else "")
        + f"Pick the one action to take at this moment. Actions: {listed}. "
        + (f"{AIM} is a point on the frame, picked in another question. " if profile.aimed else "")
        + f"Act whenever an action fits what the frame shows; pick {NOTHING} only when none does. "
        f"Pick {OVER} only when the game has ended: a game over, defeat, victory or final score screen."
    )
    return Question("action", "choice", text, options=[*profile.actions, OVER])


def aim_questions(profile: Profile) -> list:
    """One question for each different thing the profile aims at: which cell
    of the grid drawn on the frame holds it. Asked in the same call as the
    action, so aiming costs no second round trip."""
    from .decide.base import Question

    cols, rows = profile.grid
    cells = cell_names(cols, rows)
    out = []
    for i, what in enumerate(profile.aims, 1):
        text = (
            "The image is one frame of a game being played right now. "
            f"Goal: {profile.goal} "
            + (f"{profile.hint} " if profile.hint else "")
            + f"The frame is divided into {cols} columns named a to {chr(96 + cols)} from left to right and "
            f"{rows} rows numbered 1 to {rows} from top to bottom, with the column letters along the top edge and "
            f"the row numbers along the left edge. Pick the cell that holds {what}. "
            "If it is not on the frame, pick the cell nearest to where it would be."
        )
        out.append(Question(f"aim{i}", "choice", text, options=cells))
    return out


def aim_question_of(profile: Profile, action: Action) -> str:
    """The name of the question that aims `action`."""
    return f"aim{profile.aims.index(action.aim or DEFAULT_AIM) + 1}"


@dataclass
class PlayResult:
    ticks: int = 0
    acted: int = 0
    failures: int = 0
    paused_ticks: int = 0
    seconds: float = 0.0
    stopped: str = ""
    why: str = ""  # over | esc | limit | idle | away | failed, for ENDINGS
    decide_ms: list[float] = field(default_factory=list)
    grab_ms: list[float] = field(default_factory=list)
    chosen: Counter = field(default_factory=Counter)

    def summary(self) -> list[str]:
        out = [f"stopped: {self.stopped}", f"{self.ticks} decisions in {self.seconds:.1f} s, {self.acted} acted on"]
        if self.decide_ms:
            ordered = sorted(self.decide_ms)
            p95 = ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))]
            out.append(
                f"decision: median {statistics.median(ordered):.0f} ms, p95 {p95:.0f} ms; "
                f"frame: median {statistics.median(self.grab_ms):.0f} ms"
            )
        if self.chosen:
            out.append("actions: " + ", ".join(f"{n} x{c}" for n, c in self.chosen.most_common()))
        if self.failures:
            out.append(f"{self.failures} decisions failed")
        if self.paused_ticks:
            out.append("paused while another window was in front")
        return out


async def play(
    profile: Profile,
    *,
    decider,
    grabber,
    executor,
    killswitch,
    in_front: Callable[[], bool] = lambda: True,
    seconds: float | None = None,
    idle_s: float | None = IDLE_STOP_S,
    out: Callable[[str], None] = print,
    log: Callable[[dict], None] | None = None,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Any] = asyncio.sleep,
) -> PlayResult:
    """Run the loop until Esc twice, the game ends (OVER picked OVER_IN_A_ROW
    times running), nothing was worth doing for `idle_s`, the window stayed
    behind another for PAUSED_STOP_S, too many decisions failed in a row, or
    `seconds` passed (None or 0: no time limit). Held keys and buttons are
    released on every way out."""
    qs = [question(profile), *aim_questions(profile)]
    res = PlayResult()
    start = monotonic()
    deadline = start + seconds if seconds else None
    useful = start  # when an action other than doing nothing was last picked
    paused_at: float | None = None
    over = 0
    failing = 0
    paused = False
    said: set[str] = set()
    try:
        while True:
            tick = monotonic()
            if killswitch.stopped:
                res.stopped = killswitch.reason or "stopped"
                res.why = "esc" if "Esc" in res.stopped else ""
                break
            if deadline is not None and tick >= deadline:
                res.stopped, res.why = f"time limit ({seconds:g} s)", "limit"
                break
            if not in_front():
                if not paused:
                    paused = True
                    paused_at = tick
                    executor.release_all()
                    out("paused: another window is in front (bring the game back, or press Esc twice)")
                elif paused_at is not None and tick - paused_at >= PAUSED_STOP_S:
                    res.stopped, res.why = f"another window stayed in front for {PAUSED_STOP_S / 60:g} minutes", "away"
                    break
                res.paused_ticks += 1
                await sleep(0.2)
                continue
            if paused:
                paused = False
                useful = tick  # the time away does not count as idle
                out("resumed")
            try:
                frame = await asyncio.to_thread(grabber.grab)
                grabbed = monotonic()
                if not in_front():
                    continue  # another window came in front while grabbing: its picture is not sent
                # The frame and nothing else. A list of the last actions was sent
                # here once, and Jev then picked "nothing" on frames it acted on
                # without the list (24 saved frames asked again, January 2027:
                # 13 of 14 idle picks came back idle with the list, none without).
                answers = await decider.decide(qs, images=[frame])
                decided = monotonic()
                got = {a.name: a for a in answers}
                choice = getattr(got.get("action"), "choice", None)
                if choice != OVER and choice not in profile.actions:
                    raise ValueError("the decision model named no action of the profile")
                cell, point = "", None
                if choice != OVER and profile.actions[choice].aimed:
                    aimed = got.get(aim_question_of(profile, profile.actions[choice]))
                    cell = (getattr(aimed, "choice", None) or "").strip().lower()
                    point = aim_point(cell, getattr(aimed, "probabilities", None), *profile.grid)
                    if point is None:
                        raise ValueError("the decision model named no cell of the grid")
            except Exception as exc:  # a failed decision is a skipped tick, never an action
                failing += 1
                res.failures += 1
                why = f"{type(exc).__name__}: {exc}"
                if why not in said:
                    said.add(why)
                    out(f"decision failed ({why})")
                if failing >= MAX_FAILURES:
                    res.stopped, res.why = f"{MAX_FAILURES} decisions failed in a row: {why}", "failed"
                    break
                await sleep(min(1.0, 0.2 * failing))
                continue
            failing = 0
            res.ticks += 1
            res.grab_ms.append((grabbed - tick) * 1000)
            res.decide_ms.append((decided - grabbed) * 1000)
            res.chosen[choice] += 1
            shown = f"{choice}{AIM}{cell}" if cell else choice
            if choice == OVER:
                over += 1
                out(f"{decided - start:6.1f}s  {choice:<10} {(decided - grabbed) * 1000:5.0f} ms")
                if over >= OVER_IN_A_ROW:
                    res.stopped, res.why = "the game is over", "over"
                    break
                await sleep(max(0.0, profile.interval_ms / 1000 - (monotonic() - tick)))
                continue
            over = 0
            if choice != NOTHING:
                useful = decided
            elif idle_s and decided - useful >= idle_s:
                res.stopped, res.why = f"nothing to do for {idle_s / 60:g} minutes", "idle"
                break
            action = profile.actions[choice]
            ran = ""
            # The decision took time: check again before anything is posted.
            if action.lines and not killswitch.stopped and in_front():
                grid = grabber.grid_frame()
                for cmd in action.steps_at(*point) if point else action.steps:
                    r = await executor.execute(cmd, grid)
                    if r.error:
                        ran = f" (not run: {r.error})"
                        break
                else:
                    res.acted += 1
            out(f"{decided - start:6.1f}s  {shown:<10} {(decided - grabbed) * 1000:5.0f} ms{ran}")
            if log:
                log(
                    {
                        "t": round(decided - start, 3),
                        "action": choice,
                        "cell": cell,
                        "grab_ms": round((grabbed - tick) * 1000, 1),
                        "decide_ms": round((decided - grabbed) * 1000, 1),
                        "ran": not ran and bool(action.lines),
                    }
                )
            rest = profile.interval_ms / 1000 - (monotonic() - tick)
            if rest > 0:
                await sleep(rest)
    finally:
        executor.release_all()
        res.seconds = monotonic() - start
    return res


# ------------------------------------------------------------------ --auto

AUTO_SYSTEM = f"""You set up a game for a fast player model. You get one screenshot of a window with a game in it.
Reply with these lines only, no other text:

goal: <one sentence: what the player should achieve>
hint: <one or two sentences the player needs at every moment: what to avoid, when to act>
area: X0 Y0 X1 Y1
interval_ms: <milliseconds between decisions, 150 to 1000>
action <name>: <command lines separated by ;>
aim <name>: <what that action's @ is aimed at>

Rules:
- area is the game itself inside the screenshot, in pixels of the screenshot (its size is given with it). Leave browser bars, page text and ads out.
- 2 to 8 actions. Names are short lowercase words (left, right, jump, drop, fire).
- Command lines: press <key> | hold <key> | release <key> | click X Y | click X Y right | double X Y | drag X1 Y1 X2 Y2 | move X Y | wait MS
- When what to click is in a different place every time (a unit, an enemy, a spot on a map), write {AIM} instead of X Y: "click {AIM}", "click {AIM} right". The player then picks the point itself each time. Add one "aim <name>:" line saying what that action is aimed at, such as "the nearest enemy". At most {MAX_AIMS} different aims; actions may share one. Controls that stay in one place (a button, a card) keep X Y.
- Keys: left right up down space return tab escape, letters a-z, digits 0-9, shift. Never cmd, control, option.
- X and Y of pointer lines are on a 0..{GRID} grid over the area (not over the screenshot): 500 500 is the middle of the game.
- An action that moves for a while is: hold right; wait 150; release right
- The player sees one frame, picks one action, then sees the next frame. An action named {NOTHING} (do nothing) always exists; do not list it.
- Use the controls the game shows on screen (read its hints, in any language) or that this kind of game normally has.
- A game played with the mouse or by touch gets pointer actions, not keys. "Hold to aim, let go to act" is one drag per action: drag from where the control starts to one target, so offer a few targets (far left, left, middle, right, far right). "Tap to act" is click X Y."""


def parse_auto(text: str, size: tuple[int, int] | None = None) -> Profile:
    """The profile in the planner's reply to AUTO_SYSTEM. `size` is the
    screenshot's width and height: the reply's area is in its pixels."""
    fields: dict[str, str] = {}
    actions: dict[str, str] = {}
    aims: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip().strip("`").strip()
        if m := re.match(r"^action\s+([A-Za-z][\w]*)\s*:\s*(.*)$", line, re.I):
            actions[m.group(1).lower()] = m.group(2)
        elif m := re.match(r"^aim\s+([A-Za-z][\w]*)\s*:\s*(.*)$", line, re.I):
            aims[m.group(1).lower()] = m.group(2)[:MAX_AIM_CHARS]
        elif m := re.match(r"^(goal|hint|area|interval_ms)\s*:\s*(.*)$", line, re.I):
            fields[m.group(1).lower()] = m.group(2).strip()
    actions.pop(NOTHING, None)
    if not actions:
        raise ProfileError("the model wrote no actions")
    area: Any = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", fields.get("area", ""))] or None
    if area and size and len(area) == 4:
        w, h = size
        area = [min(GRID, max(0, v * GRID / edge)) for v, edge in zip(area, (w, h, w, h), strict=True)]
        if area[2] - area[0] > 0.97 * GRID and area[3] - area[1] > 0.97 * GRID:
            area = None  # the whole window
    interval = re.search(r"\d+", fields.get("interval_ms", ""))
    # An aim line for an action that has no @ (or is not there) is dropped, not an error.
    aims = {n: what for n, what in aims.items() if AIM in actions.get(n, "") and what.strip()}
    return make_profile(
        fields.get("goal", ""),
        actions,
        interval_ms=int(interval.group()) if interval else 300,
        hint=fields.get("hint", ""),
        area=area,
        aim=aims,
    )


async def auto_profile(provider, frame: Frame, *, note: str = "") -> Profile:
    """Ask the planner once for a profile of the game in `frame`."""
    ask = f"Set up this game. The screenshot is {frame.width} x {frame.height} pixels." + (
        f" The user says: {note}" if note else ""
    )
    text = ""
    async for delta in provider.stream(
        [Message("system", AUTO_SYSTEM), Message("user", ask)], images=[frame], max_tokens=500
    ):
        text += delta
    return parse_auto(text, (frame.width, frame.height))


def describe(profile: Profile) -> list[str]:
    out = [f"goal: {profile.goal}"]
    if profile.hint:
        out.append(f"hint: {profile.hint}")
    if profile.area:
        out.append("game area inside the window: " + " ".join(str(v) for v in profile.area) + f" (of {GRID})")
    out.append(f"one decision about every {profile.interval_ms} ms")
    out += [f"  {a.name:<10} {a.text}" for a in profile.actions.values()]
    if profile.aimed:
        cols, rows = profile.grid
        out.append(f"{AIM} is a point the decision model picks: one of {cols} x {rows} cells drawn on the frame")
        out += [f"  aimed at: {what}" for what in profile.aims]
    return out


def flag_actions(items: Sequence[str]) -> dict[str, str]:
    """--action name="press left" flags as a name -> lines table."""
    out: dict[str, str] = {}
    for item in items:
        name, sep, lines = item.partition("=")
        if not sep:
            raise ProfileError(f'--action {item!r}: write it as name="press left"')
        if name.strip().lower() in out:
            raise ProfileError(f"--action {name.strip()!r} is given twice")
        out[name.strip().lower()] = lines.strip().strip("\"'")
    return out


# ------------------------------------------------------------------ the command


async def _countdown(seconds: float, what: str, out: Callable[[str], None]) -> None:
    if seconds <= 0:
        return
    out(f"{what} in {seconds:g} s: bring the game window to the front now")
    await asyncio.sleep(seconds)


def _front_window(front) -> tuple[int, int] | None:
    try:
        return front.front_window()
    except Exception:
        return None


async def run_cli(args, cfg, *, out: Callable[[str], None] = print) -> int:
    """`freefall play`. Returns the exit code: 0 played, 2 could not start."""
    import json

    from .act.backend import make_input_backend
    from .act.executor import Executor
    from .act.focus import make_front_app
    from .capture.backends import make_backend
    from .clock import SessionClock
    from .decide import get_decider
    from .providers._http import aclose_all
    from .safety import KillSwitch

    live = bool(args.live)
    front = make_front_app()
    if front is None:
        out("error: game mode needs macOS or Windows (it reads which window is in front)")
        return 2
    try:
        profile: Profile | None = None
        if args.profile:
            profile = load_profile(args.profile)
        elif args.action:
            profile = make_profile(args.goal or "", flag_actions(args.action), interval_ms=args.interval_ms or 300)
        elif not args.auto:
            out("error: give --profile FILE, or --goal with --action, or --auto to let the planner set the game up")
            return 2
        region = parse_region(args.region) if args.region else None
        backend = make_backend(args.capture_backend, cfg.exclude_bundle_ids)
    except Exception as exc:
        out(f"error: {exc}")
        return 2
    clock = SessionClock()
    decider = get_decider(cfg.decider, cfg)
    monitor = None
    try:
        if profile is None:
            from .providers import get_provider

            await _countdown(args.delay, "looking at the game", out)
            seen = _front_window(front)
            rect = region or (window_rect(seen[0]) if seen else None)
            if rect is None:
                out("error: could not read the window in front (is a window open and in front?)")
                return 2
            look = Grabber(backend, rect, clock, max_edge=1024, jpeg_quality=70)
            provider = get_provider(cfg.provider, cfg)
            out(f"asking {provider.name} to set the game up (one screenshot of that window goes to it)")
            profile = await auto_profile(provider, await asyncio.to_thread(look.grab), note=args.goal or "")
        if args.interval_ms:
            profile.interval_ms = min(MAX_INTERVAL_MS, max(MIN_INTERVAL_MS, int(args.interval_ms)))
        if getattr(args, "grid", None):
            profile.grid = _grid(args.grid)
        for line in describe(profile):
            out(line)
        if args.save:
            Path(args.save).write_text(profile.to_toml(), encoding="utf-8")
            out(f"saved to {args.save} (play it again with --profile {args.save})")
        name = getattr(decider, "name", cfg.decider)
        out(f"each decision sends one small frame of the game window to {name}")
        if not live:
            out("dry run: nothing is pressed or clicked (add --live to play)")
        elif not args.yes:
            answer = await asyncio.to_thread(input, "Play with these actions? [y/N] ")
            if answer.strip().lower() not in ("y", "yes", "ha"):
                out("not started")
                return 0
        await _countdown(args.delay, "starting", out)
        target = _front_window(front)
        if target is None:
            out("error: could not read the window in front")
            return 2
        rect = region or window_rect(target[0])
        if rect is None:
            out("error: could not read where the window in front is")
            return 2
        rect = rect.inside(profile.area)
        app = front.app_name(target[1]) or "the window in front"
        limit = f"up to {args.seconds:g} s" if args.seconds else "until the game ends"
        out(f"playing in {app}: {rect.w:.0f} x {rect.h:.0f} at {rect.x:.0f},{rect.y:.0f}, {limit}")
        grabber = Grabber(
            backend,
            rect,
            clock,
            max_edge=args.max_edge,
            keep=args.save_frames,
            grid=profile.grid if profile.aimed else None,
        )
        killswitch = KillSwitch()
        executor = Executor(make_input_backend(live), clock, killswitch, live=live)
        if not args.no_tap:
            from .act.interrupt import UserInputMonitor

            loop = asyncio.get_running_loop()
            monitor = UserInputMonitor(
                killswitch, on_kill=lambda: loop.call_soon_threadsafe(out, "Esc twice: stopping")
            ).start()
            if monitor.error:
                out(f"warning: {monitor.error}; Esc twice is OFF")
                if live:
                    out("refusing --live without the input monitor (Esc twice must work)")
                    return 2
            else:
                out("Esc twice within 1 s stops it")
        elif live:
            out("refusing --live with --no-tap (Esc twice must work)")
            return 2
        log_file = None
        log = None
        if not args.no_log:
            runs = Path(cfg.runs_dir)
            runs.mkdir(parents=True, exist_ok=True)
            log_path = runs / f"play-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
            log_file = log_path.open("w", encoding="utf-8")
            log_file.write(json.dumps({"profile": profile.to_toml(), "decider": name, "live": live}) + "\n")

            def log(row: dict) -> None:
                log_file.write(json.dumps(row) + "\n")

        try:
            result = await play(
                profile,
                decider=decider,
                grabber=grabber,
                executor=executor,
                killswitch=killswitch,
                in_front=lambda: _front_window(front) == target,
                seconds=args.seconds,
                out=out,
                log=log,
            )
        finally:
            if log_file is not None:
                log_file.close()
        for line in result.summary():
            out(line)
        return 0
    except ProfileError as exc:
        out(f"error: {exc}")
        return 2
    except KeyboardInterrupt:
        out("stopped (Ctrl-C)")
        return 0
    finally:
        if monitor is not None:
            monitor.stop()
        await aclose_all()


# ------------------------------------------------------------------ from the app
# "Play this game", said or typed in the app, starts the same loop in the brain
# the app runs on this computer: the brain captures the game window and posts
# the input itself, since a round trip to the client for every frame and every
# key would cost the speed this mode is for.

_UZ_O = "(?:ö|o['’ʻ‘`ʼ]?)"
_UZ_SH = "(?:ş|sh)"
PLAY_REQUEST = re.compile(
    r"\b(?:play|start playing|keep playing)\b[^.?!]{0,40}\bgame\b"
    r"|\bgame mode\b"
    # Uzbek: "o'yinni o'yna", "shu o'yinni o'ynab ber", "o'yinni boshqar", in the
    # Latin of either alphabet and in Cyrillic.
    rf"|\b{_UZ_O}yin\w*\b[^.?!]{{0,40}}\b(?:{_UZ_O}yna\w*|bo{_UZ_SH}qar\w*)"
    r"|\bўйин\w*\b[^.?!]{0,40}\b(?:ўйна\w*|бошқар\w*)",
    re.I,
)
FREEFALL_BUNDLE = "ai.freefall.app"
_TITLE_COUNT = re.compile(r"^\(\d+\)\s*")  # "(9) Claw Master - YouTube": unread counts
_TITLE_SPLIT = re.compile(r"\s+[-–—|:·]\s+")


class PlayRefused(Exception):
    """Game mode cannot start, in words for the user."""


# What game mode tells the user in the app, in English and, for someone who
# speaks Uzbek to it (stt_language uz), in Uzbek: the request was spoken in
# that language, and a refusal nobody can read is a dead end.
WORDS = {
    "en": {
        "needs_drive": "Game mode uses your real mouse and keyboard, so it needs Drive: turn on Settings > Safety > "
        "Allow Drive mode. In Dry-run it only shows what it would do.",
        "needs_decider": "Game mode needs a decision model that reads images. Set one in "
        '~/.config/freefall/config.toml, for example decider = "jev:openrouter:typesafe/jev-1.14".',
        "needs_desktop": "Game mode needs macOS or Windows.",
        "needs_owner": "Game mode works in the Freefall app on the computer its brain runs on.",
        "no_window": "I could not read the window in front. Bring the game to the front and ask again.",
        "new_game": "I have not played {name} before: looking at it once to set it up.",
        "no_setup": "I could not work out how {name} is played ({why}).",
        "saved": "Saved how to play it in {path}. Edit that file if it plays badly.",
        "playing": "Playing {name} until it ends. Esc twice stops it.",
        "dry": "Dry run of {name}: I only pick the actions, nothing is pressed. Esc twice stops it.",
        "stopped": "Stopped playing ({why}): {ticks} decisions.",
        "not_started": "The game did not start: {why}",
    },
    "uz": {
        "needs_drive": "O'yin rejimi haqiqiy sichqoncha va klaviaturani boshqaradi, shuning uchun Drive kerak: "
        "Settings > Safety > Allow Drive mode'ni yoqing. Dry-run'da faqat nima qilishini ko'rsatadi.",
        "needs_decider": "O'yin rejimiga rasmni ko'radigan qaror modeli kerak. Uni "
        '~/.config/freefall/config.toml faylida yozing, masalan decider = "jev:openrouter:typesafe/jev-1.14".',
        "needs_desktop": "O'yin rejimi macOS yoki Windows'da ishlaydi.",
        "needs_owner": "O'yin rejimi miyasi shu kompyuterda ishlayotgan Freefall ilovasida ishlaydi.",
        "no_window": "Oldindagi oynani o'qiy olmadim. O'yinni oldinga chiqarib, qayta ayting.",
        "new_game": "{name} o'yinini avval o'ynamaganman: sozlash uchun unga bir marta qarayman.",
        "no_setup": "{name} qanday o'ynalishini aniqlay olmadim ({why}).",
        "saved": "Qanday o'ynashni {path} fayliga saqladim. Yomon o'ynasa, shu faylni tahrirlang.",
        "playing": "{name} o'yinini tugaguncha o'ynayman. To'xtatish: Esc ikki marta.",
        "dry": "{name}: quruq rejim, faqat amallarni tanlayman, hech narsa bosilmaydi. To'xtatish: Esc ikki marta.",
        "stopped": "O'yin to'xtadi ({why}): {ticks} ta qaror.",
        "not_started": "O'yin boshlanmadi: {why}",
    },
}
# Why the loop ended (PlayResult.why), for the same two languages.
ENDINGS = {
    "over": ("the game is over", "o'yin tugadi"),
    "esc": ("Esc twice", "Esc ikki marta bosildi"),
    "limit": ("time limit", "vaqt chegarasi"),
    "idle": ("nothing to do for a while", "uzoq vaqt qiladigan ish bo'lmadi"),
    "away": ("another window stayed in front", "boshqa oyna oldinda qolib ketdi"),
    "failed": ("the decision model kept failing", "qaror modeli ketma-ket xato berdi"),
}


def words(lang: str | None, key: str, **values: Any) -> str:
    table = WORDS.get((lang or "en").lower()[:2], WORDS["en"])
    return table.get(key, WORDS["en"][key]).format(**values)


def ending(lang: str | None, result: "PlayResult") -> str:
    """Why the game stopped, for the user: in their language where the cause
    is one of the usual ones, else as the loop put it."""
    pair = ENDINGS.get(result.why)
    if pair is None:
        return result.stopped
    return pair[1] if (lang or "en").lower()[:2] == "uz" else pair[0]


def wants_play(text: str) -> bool:
    """A request to play the game on screen ("play this game", "o'yinni o'yna")."""
    return bool(PLAY_REQUEST.search(text or ""))


def games_dir() -> Path:
    """Where profiles the app plays by window title live, one TOML file each."""
    return Path.home() / ".config" / "freefall" / "games"


def game_name(title: str, app: str = "") -> str:
    """The game's name from a window title: its first part, without an unread
    count ("(9) Claw Master - YouTube — Yandex" -> "Claw Master")."""
    first = _TITLE_SPLIT.split(_TITLE_COUNT.sub("", (title or "").strip()))[0].strip()
    return (first or app or "game")[:60]


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "game"


def find_profile(title: str, folder: Path | None = None) -> tuple[Path, Profile] | None:
    """The saved profile for a window title: the first file whose `title`
    (or, without one, whose name: claw-master.toml -> "claw master") is in the
    title. A file that does not load is skipped."""
    folder = folder or games_dir()
    shown = " ".join((title or "").lower().split())
    if not shown or not folder.is_dir():
        return None
    for path in sorted(folder.glob("*.toml")):
        try:
            profile = load_profile(path)
        except ProfileError:
            continue
        key = " ".join((profile.title or path.stem.replace("-", " ").replace("_", " ")).lower().split())
        if len(key) >= 3 and key in shown:
            return path, profile
    return None


def save_profile(profile: Profile, folder: Path | None = None) -> Path:
    """Write a new profile file named after its title; never over another one."""
    folder = folder or games_dir()
    folder.mkdir(parents=True, exist_ok=True)
    base = slug(profile.title or "game")
    path = folder / f"{base}.toml"
    n = 2
    while path.exists():
        path = folder / f"{base}-{n}.toml"
        n += 1
    path.write_text(profile.to_toml(), encoding="utf-8")
    return path


async def _game_window(front, wait_s: float = 3.0):
    """The window in front that is not Freefall's own (a request typed in the
    popover leaves the popover in front for a moment)."""
    deadline = time.monotonic() + wait_s
    while True:
        target = _front_window(front)
        if target is not None and (front.bundle_id(target[1]) or "").lower() != FREEFALL_BUNDLE:
            return target
        if time.monotonic() >= deadline:
            return None
        await asyncio.sleep(0.2)


async def run_for_app(
    cfg,
    *,
    mode: str,
    say: Callable[[str], Any],
    seconds: float | None = None,
    front=None,
    backend=None,
    decider=None,
    provider=None,
    input_backend=None,
    folder: Path | None = None,
) -> tuple[Profile, PlayResult]:
    """Play the game in the front window for the app's "play this game".
    Drive plays for real; Dry-run shows the choices and posts nothing; the
    other modes are refused, since a game takes the real mouse and keyboard.
    `say` (async) tells the user what is happening. The keyword arguments
    after `seconds` are for tests."""
    from .act.backend import make_input_backend
    from .act.executor import Executor
    from .act.focus import make_front_app
    from .capture.backends import make_backend
    from .clock import SessionClock
    from .config import split_spec
    from .safety import KillSwitch

    lang = getattr(cfg, "stt_language", "") or "en"
    if mode not in ("drive", "dry-run"):
        raise PlayRefused(words(lang, "needs_drive"))
    if decider is None and split_spec(cfg.decider)[0] in ("local", "heuristic", "none"):
        raise PlayRefused(words(lang, "needs_decider"))
    front = front or make_front_app()
    if front is None:
        raise PlayRefused(words(lang, "needs_desktop"))
    target = await _game_window(front)
    rect = window_rect(target[0]) if target else None
    if target is None or rect is None:
        raise PlayRefused(words(lang, "no_window"))
    app = front.app_name(target[1]) or ""
    title = getattr(front, "window_title", lambda *_: "")(*target) or ""
    name = game_name(title, app)
    clock = SessionClock()
    if backend is None:
        # Freefall's own overlay (the companion) stays out of the frames.
        backend = make_backend("auto", [*cfg.exclude_bundle_ids, FREEFALL_BUNDLE])
    if decider is None:
        from .decide import get_decider

        decider = get_decider(cfg.decider, cfg)
    found = find_profile(title, folder)
    if found is not None:
        profile = found[1]
    else:
        if provider is None:
            from .providers import get_provider

            provider = get_provider(cfg.provider, cfg)
        await say(words(lang, "new_game", name=name))
        look = Grabber(backend, rect, clock, max_edge=1024, jpeg_quality=70)
        try:
            profile = await auto_profile(provider, await asyncio.to_thread(look.grab))
        except ProfileError as exc:
            raise PlayRefused(words(lang, "no_setup", name=name, why=exc)) from None
        profile.title = name
        saved = save_profile(profile, folder)
        await say(words(lang, "saved", path=saved))
    live = mode == "drive"
    grabber = Grabber(backend, rect.inside(profile.area), clock, grid=profile.grid if profile.aimed else None)
    killswitch = KillSwitch()
    executor = Executor(input_backend or make_input_backend(live), clock, killswitch, live=live)
    await say(words(lang, "playing" if live else "dry", name=name))
    result = await play(
        profile,
        decider=decider,
        grabber=grabber,
        executor=executor,
        killswitch=killswitch,
        in_front=lambda: _front_window(front) == target,
        seconds=seconds,
        out=lambda _line: None,  # one line a decision: too many for the app
    )
    return profile, result
