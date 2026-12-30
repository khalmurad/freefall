"""Game mode (freefall play): profiles, the game area, and the loop.

Nothing here captures a screen, calls a model or posts input: the decider is
scripted, frames come from a fake backend and events go to DryRunBackend.
"""

import asyncio

import pytest
from PIL import Image

from freefall import play
from freefall.act.executor import Executor
from freefall.act.mapping import Mapping
from freefall.act.quartz import DryRunBackend
from freefall.cli import main
from freefall.clock import SessionClock
from freefall.decide.base import Answer
from freefall.safety import KillSwitch
from freefall.types import DisplayGeometry

ACTIONS = {"left": "press left", "right": "press right", "drop": "press space"}


def profile(**kw):
    return play.make_profile("Grab a prize with the claw.", dict(ACTIONS), **kw)


# ------------------------------------------------------------------ profiles


def test_a_profile_always_has_an_action_that_does_nothing():
    p = profile()
    assert list(p.actions) == ["left", "right", "drop", "wait"]
    assert p.actions["wait"].lines == [] and p.actions["wait"].text == "do nothing"


def test_a_one_key_press_is_held_long_enough_for_a_game_to_see():
    steps = profile().actions["left"].steps
    assert [(c.verb, c.args.get("key"), c.args.get("ms")) for c in steps] == [
        ("hold", "left", None),
        ("wait", None, play.TAP_MS),
        ("release", "left", None),
    ]
    assert profile().actions["left"].text == "press left"  # shown as written


def test_an_action_may_be_several_lines():
    a = play.parse_action("dash", "hold right; wait 150; release right")
    assert [c.verb for c in a.lines] == ["hold", "wait", "release"]
    assert [c.verb for c in a.steps] == ["hold", "wait", "release"]
    assert play.parse_action("aim", "click 500 800").lines[0].args == {"x": 500, "y": 800, "button": "left", "count": 1}


@pytest.mark.parametrize(
    "lines, why",
    [
        ("type hello", "not allowed in a game"),
        ('open "Terminal"', "not allowed in a game"),
        ("press cmd+q", "could leave the game"),
        ("press control+w", "could leave the game"),
        ("hold option", "could leave the game"),
        ("click 1200 500", "not a command line"),
        ("dance", "not a command line"),
        ("wait 900; wait 900", "more than"),
        ("; ".join(["press a"] * 7), "at most"),
    ],
)
def test_lines_that_could_leave_the_game_are_refused(lines, why):
    with pytest.raises(play.ProfileError, match=why):
        play.parse_action("bad", lines)


@pytest.mark.parametrize("name", ["", "Left Turn", "9lives", "x" * 30])
def test_action_names_are_short_lowercase_words(name):
    with pytest.raises(play.ProfileError, match="action name"):
        play.parse_action(name, "press left")


def test_a_profile_needs_a_goal_and_something_to_do():
    with pytest.raises(play.ProfileError, match="goal"):
        play.make_profile("  ", dict(ACTIONS))
    with pytest.raises(play.ProfileError, match="at least one action"):
        play.make_profile("Win.", {"idle": ""})
    with pytest.raises(play.ProfileError, match="interval_ms"):
        profile(interval_ms=5)
    with pytest.raises(play.ProfileError, match="at most"):
        play.make_profile("Win.", {f"a{i}": "press a" for i in range(play.MAX_ACTIONS)})


@pytest.mark.parametrize("area", [[0, 0, 10, 10], [500, 0, 400, 900], [0, 0, 1200, 900], ["a", 1, 2, 3], [1, 2, 3]])
def test_a_game_area_must_be_a_real_rectangle_inside_the_window(area):
    with pytest.raises(play.ProfileError, match="area"):
        profile(area=area)


def test_a_profile_file_round_trips(tmp_path):
    p = play.make_profile(
        'Reach the "exit".',
        {"jump": "press space", "run": "hold right; wait 200; release right"},
        interval_ms=250,
        hint="Avoid the red blocks.",
        area=[100, 150, 900, 950],
    )
    path = tmp_path / "game.toml"
    path.write_text(p.to_toml(), encoding="utf-8")
    again = play.load_profile(path)
    assert again.goal == p.goal and again.hint == p.hint and again.interval_ms == 250
    assert again.area == (100, 150, 900, 950)
    assert {n: a.text for n, a in again.actions.items()} == {n: a.text for n, a in p.actions.items()}


def test_a_bad_profile_file_says_what_is_wrong(tmp_path):
    with pytest.raises(play.ProfileError, match="cannot read"):
        play.load_profile(tmp_path / "missing.toml")
    (tmp_path / "bad.toml").write_text("goal = ", encoding="utf-8")
    with pytest.raises(play.ProfileError, match="not valid TOML"):
        play.load_profile(tmp_path / "bad.toml")
    (tmp_path / "none.toml").write_text('goal = "Win."\n', encoding="utf-8")
    with pytest.raises(play.ProfileError, match=r"\[actions\]"):
        play.load_profile(tmp_path / "none.toml")


def test_action_flags_become_a_table():
    assert play.flag_actions(['left="press left"', "drop=press space"]) == {"left": "press left", "drop": "press space"}
    with pytest.raises(play.ProfileError, match="write it as"):
        play.flag_actions(["press left"])
    with pytest.raises(play.ProfileError, match="twice"):
        play.flag_actions(["a=press a", "A=press b"])


def test_the_planners_setup_reply_becomes_a_profile():
    reply = """Here is the setup:
goal: Move the claw over a prize and drop it to grab the prize.
hint: Drop only when the claw is right above a prize.
area: 180 120 820 930
interval_ms: 400 ms
action left: press left
action right: press right
action drop: click 500 900
action wait: wait 100
"""
    p = play.parse_auto(reply)
    assert p.goal.startswith("Move the claw") and p.hint.startswith("Drop only")
    assert p.area == (180, 120, 820, 930) and p.interval_ms == 400
    # The area is written in pixels of the screenshot the planner saw.
    assert play.parse_auto(reply.replace("180 120 820 930", "17 113 716 522"), (1024, 619)).area == (17, 183, 699, 843)
    assert play.parse_auto(reply.replace("180 120 820 930", "0 0 1024 619"), (1024, 619)).area is None
    assert {n: a.text for n, a in p.actions.items()} == {
        "left": "press left",
        "right": "press right",
        "drop": "click 500 900",
        "wait": "do nothing",
    }


def test_a_setup_reply_with_a_shortcut_or_no_actions_is_refused():
    with pytest.raises(play.ProfileError, match="no actions"):
        play.parse_auto("goal: Win.\n")
    with pytest.raises(play.ProfileError, match="could leave the game"):
        play.parse_auto("goal: Win.\naction quit: press cmd+q\n")


# ------------------------------------------------------------------ the area


def test_the_game_area_is_a_part_of_the_window():
    window = play.Rect(100, 50, 800, 600)
    assert window.inside(None) == window
    assert window.inside((250, 500, 750, 1000)) == play.Rect(300, 350, 400, 300)
    assert play.parse_region("10, 20, 300, 200") == play.Rect(10, 20, 300, 200)
    with pytest.raises(play.ProfileError, match="--region"):
        play.parse_region("10,20,30")


class FakeBackend:
    def __init__(self, name):
        self.name = name
        self.asked = []

    def grab(self, display, max_edge):
        self.asked.append((display, max_edge))
        if self.name == "mss":
            return Image.new("RGB", (400, 300), "blue")
        # A whole 1440 x 900 display, scaled as asked.
        scale = max_edge / 1440
        return Image.new("RGB", (max_edge, int(900 * scale)), "green")


DISPLAY = DisplayGeometry(1, 0.0, 0.0, 1440.0, 900.0, 2.0)


def test_a_frame_holds_only_the_game_area_and_maps_back_to_the_screen():
    rect = play.Rect(320, 150, 800, 600)
    backend = FakeBackend("screencapturekit")
    g = play.Grabber(backend, rect, SessionClock(), max_edge=512, displays=[DISPLAY])
    frame = g.grab()
    assert frame.width == 512 and abs(frame.height - 384) <= 1  # the area's 4:3 shape, not the display's
    assert backend.asked[0][0] is DISPLAY
    m = Mapping.for_frame(g.grid_frame())
    assert m.to_global(0, 0) == (320.4, 150.3)
    assert m.to_global(500, 500) == (720.4, 450.3)  # the middle of the game
    gx, gy = m.to_global(5000, 5000)  # clamped: never outside the area
    assert gx < rect.x + rect.w and gy < rect.y + rect.h


def test_mss_grabs_the_rectangle_itself():
    backend = FakeBackend("mss")
    g = play.Grabber(backend, play.Rect(10, 20, 400, 300), SessionClock(), displays=[DISPLAY])
    frame = g.grab()
    region = backend.asked[0][0]
    assert (region.x, region.y, region.width_pt, region.height_pt) == (10, 20, 400, 300)
    assert (frame.width, frame.height) == (512, 384)  # scaled to the size the decider gets


@pytest.mark.parametrize(
    "size, fitted",
    [
        ((800, 600), (512, 384)),
        ((3000, 2000), (512, 341)),
        ((300, 900), (256, 512)),  # tall: the short edge is never under MIN_EDGE
        ((2014, 712), (512, 256)),  # a wide strip: black bars above and below (Jev refused 512 x 181)
        ((2000, 200), (512, 256)),
        ((100, 100), (512, 512)),
    ],
)
def test_a_frame_has_a_shape_the_decision_model_takes(size, fitted):
    out = play.fit_frame(Image.new("RGB", size, "white"), 512)
    assert out.size == fitted
    assert min(out.size) >= play.MIN_EDGE and max(out.size) / min(out.size) <= play.MAX_SHAPE


def test_an_area_off_the_screen_is_an_error():
    g = play.Grabber(
        FakeBackend("screencapturekit"), play.Rect(5000, 5000, 400, 300), SessionClock(), displays=[DISPLAY]
    )
    with pytest.raises(play.ProfileError, match="off the screen"):
        g.grab()


# ------------------------------------------------------------------ the loop


class Script:
    """A decider that answers from a list, then keeps giving the last one."""

    name = "script"

    def __init__(self, choices, kill=None, kill_at=None):
        self.choices = list(choices)
        self.calls = []
        self.kill, self.kill_at = kill, kill_at

    async def decide(self, questions, *, text="", images=(), state=None):
        self.calls.append((questions[0], text, len(images)))
        if self.kill is not None and len(self.calls) == self.kill_at:
            self.kill.trigger("Esc pressed twice")
        choice = self.choices.pop(0) if len(self.choices) > 1 else self.choices[0]
        if isinstance(choice, Exception):
            raise choice
        return [Answer("action", "choice", choice=choice)]


class Clock:
    """Time that only moves when the loop sleeps or a decision is made."""

    def __init__(self):
        self.t = 0.0

    def now(self):
        self.t += 0.01
        return self.t

    async def sleep(self, s):
        self.t += s


def run(decider, *, seconds=1.0, in_front=lambda: True, killswitch=None, p=None):
    killswitch = killswitch or KillSwitch()
    backend = DryRunBackend()
    executor = Executor(backend, SessionClock(), killswitch, live=True)
    grabber = play.Grabber(
        FakeBackend("screencapturekit"), play.Rect(320, 150, 800, 600), SessionClock(), displays=[DISPLAY]
    )
    clock = Clock()
    said = []
    result = asyncio.run(
        play.play(
            p or profile(interval_ms=100),
            decider=decider,
            grabber=grabber,
            executor=executor,
            killswitch=killswitch,
            in_front=in_front,
            seconds=seconds,
            out=said.append,
            monotonic=clock.now,
            sleep=clock.sleep,
        )
    )
    return result, backend, said, executor


def keys(backend):
    return [(e.kind, e.key) for e in backend.posted if e.kind.startswith("key")]


def test_each_decision_runs_its_action_and_sees_one_frame():
    decider = Script(["left", "left", "drop", "wait"])
    result, backend, said, _ = run(decider, seconds=0.5)
    assert keys(backend)[:6] == [
        ("key_down", "left"),
        ("key_up", "left"),
        ("key_down", "left"),
        ("key_up", "left"),
        ("key_down", "space"),
        ("key_up", "space"),
    ]
    assert len(keys(backend)) == 6  # wait posts nothing
    assert result.chosen["left"] == 2 and result.chosen["drop"] == 1 and result.acted == 3
    assert result.stopped.startswith("time limit")
    q, text, images = decider.calls[3]
    assert images == 1 and q.kind == "choice" and q.options == ["left", "right", "drop", "wait"]
    assert "Grab a prize" in q.instructions and "left = press left" in q.instructions
    assert text == "Recent actions, oldest first: left, left, drop"
    assert any("left" in line and "ms" in line for line in said)


def test_pointer_actions_land_inside_the_game_area():
    p = play.make_profile("Tap the target.", {"tap": "click 500 500"}, interval_ms=100)
    _, backend, _, _ = run(Script(["tap"]), seconds=0.15, p=p)
    downs = [(e.x, e.y) for e in backend.posted if e.kind == "mouse_down"]
    assert downs and set(downs) == {(720.4, 450.3)}


def test_another_window_in_front_pauses_and_lets_go_of_held_keys():
    front = {"ok": True}
    p = play.make_profile("Run right.", {"run": "hold right"}, interval_ms=100)

    class Leaves(Script):
        async def decide(self, questions, **kw):
            answer = await super().decide(questions, **kw)
            if len(self.calls) == 2:
                front["ok"] = False  # the user switches away after the second decision
            return answer

    decider = Leaves(["run"])
    result, backend, said, executor = run(decider, seconds=1.0, in_front=lambda: front["ok"], p=p)
    assert len(decider.calls) == 2  # no frame is sent while paused
    assert keys(backend) == [("key_down", "right"), ("key_up", "right")]
    assert executor.held.keys == []
    assert result.paused_ticks > 0 and any(line.startswith("paused") for line in said)


def test_esc_twice_stops_before_the_decided_action_runs():
    kill = KillSwitch()
    decider = Script(["left"], kill=kill, kill_at=2)
    result, backend, _, executor = run(decider, seconds=5.0, killswitch=kill)
    assert keys(backend) == [("key_down", "left"), ("key_up", "left")]  # the first decision only
    assert result.stopped == "Esc pressed twice" and executor.held.keys == []


def test_a_failed_decision_never_acts_and_the_loop_gives_up_after_a_few():
    decider = Script([RuntimeError("HTTP 402")])
    result, backend, said, _ = run(decider, seconds=60.0)
    assert backend.posted == [] and result.ticks == 0
    assert result.failures == play.MAX_FAILURES and "failed in a row" in result.stopped
    assert sum("decision failed" in line for line in said) == 1  # said once, not every tick


def test_an_answer_outside_the_profile_is_a_failed_decision():
    result, backend, _, _ = run(Script(["quit", "left"]), seconds=0.3)
    assert result.failures == 1 and result.chosen["left"] >= 1
    assert ("key_down", "left") in keys(backend)


def test_the_summary_names_speed_and_choices():
    result, _, _, _ = run(Script(["left", "wait"]), seconds=0.4)
    text = "\n".join(result.summary())
    assert "decisions in" in text and "median" in text and "left x1" in text


# ------------------------------------------------------------------ the command


def test_play_refuses_the_offline_checker(capsys):
    assert main(["play", "--decider", "local", "--goal", "Win.", "--action", "a=press a"]) == 2
    assert "cannot see a game" in capsys.readouterr().err


def test_play_names_the_missing_key(capsys, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    code = main(["play", "--decider", "jev:openrouter:typesafe/jev-1.14", "--goal", "Win.", "--action", "a=press a"])
    assert code == 2
    assert "OPENROUTER_API_KEY" in capsys.readouterr().err
