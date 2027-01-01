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
        ((300, 900), (288, 576)),  # tall: the short edge is never under MIN_EDGE
        ((2014, 712), (576, 288)),  # a wide strip: black bars above and below (Jev refused 512 x 181)
        ((2000, 200), (576, 288)),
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


def run(decider, *, seconds=1.0, in_front=lambda: True, killswitch=None, p=None, idle_s=play.IDLE_STOP_S):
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
            idle_s=idle_s,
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
    assert images == 1 and q.kind == "choice" and q.options == ["left", "right", "drop", "wait", "game_over"]
    assert "Grab a prize" in q.instructions and "left = press left" in q.instructions
    assert text == ""  # the frame alone: a list of the last actions made the model idle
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


def test_with_no_time_limit_it_plays_until_the_game_is_over():
    # One frame that looks like an ending is not the end; three running are.
    decider = Script(["left", "game_over", "left", "left", "game_over", "game_over", "game_over", "left"])
    result, backend, said, executor = run(decider, seconds=None)
    assert result.stopped == "the game is over" and len(decider.calls) == 7
    assert result.chosen["left"] == 3 and result.chosen["game_over"] == 4
    assert keys(backend).count(("key_down", "left")) == 3 and executor.held.keys == []


def test_with_no_time_limit_a_game_with_nothing_to_do_ends_by_itself():
    result, backend, _, _ = run(Script(["left", "wait"]), seconds=None, idle_s=2.0)
    assert result.stopped == "nothing to do for 0.0333333 minutes"
    assert keys(backend) == [("key_down", "left"), ("key_up", "left")]
    assert 2.0 <= result.seconds < 4.0


def test_a_window_left_behind_another_ends_the_game(monkeypatch):
    monkeypatch.setattr(play, "PAUSED_STOP_S", 3.0)
    decider = Script(["left"])
    result, _, said, _ = run(decider, seconds=None, in_front=lambda: False)
    assert decider.calls == [] and "another window stayed in front" in result.stopped
    assert sum(line.startswith("paused") for line in said) == 1


def test_game_over_is_not_a_name_for_an_action():
    with pytest.raises(play.ProfileError, match="game_over"):
        play.make_profile("Win.", {"game_over": "press a", "tap": "click 500 500"})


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


# ------------------------------------------------------------------ from the app


@pytest.mark.parametrize(
    "text",
    [
        "O'yinni o'yna.",
        "Shu o'yinni o'ynab ber",
        "Öyinni boşqarib ber aytganimni bajar.",
        "Şu ekrandagi Youtubedagi öyinni öyna va yutib ber.",
        "Ўйинни ўйна",
        "play this game",
        "Play the game for me",
        "game mode",
    ],
)
def test_a_request_to_play_the_game_is_heard(text):
    assert play.wants_play(text)


@pytest.mark.parametrize(
    "text",
    [
        "O'yinni yop",
        "Kalkulyatorni och",
        "play some music",
        "open the game",
        "o'yin haqida gapirib ber",
        "O'yinchoq do'konini qidir",
        "",
    ],
)
def test_other_requests_are_not_game_mode(text):
    assert not play.wants_play(text)


def test_the_game_is_named_after_its_window_title():
    assert play.game_name("(9) Claw Master - YouTube, group CLOCKSTER — Yandex", "Yandex") == "Claw Master"
    assert play.game_name("Solitaire", "Solitaire") == "Solitaire"
    assert play.game_name("", "Chess") == "Chess" and play.game_name("") == "game"
    assert play.slug("Claw Master!") == "claw-master" and play.slug("...") == "game"


def test_a_saved_profile_is_found_by_the_window_title(tmp_path):
    (tmp_path / "claw-master.toml").write_text(profile().to_toml(), encoding="utf-8")
    titled = play.make_profile("Clear the board.", {"tap": "click 500 500"}, title="Bubble Pop")
    (tmp_path / "anything.toml").write_text(titled.to_toml(), encoding="utf-8")
    (tmp_path / "broken.toml").write_text("goal = ", encoding="utf-8")
    path, found = play.find_profile("(9) Claw Master - YouTube — Yandex", tmp_path)
    assert path.name == "claw-master.toml" and "claw" in found.goal
    assert play.find_profile("BUBBLE POP 2 | Games", tmp_path)[0].name == "anything.toml"
    assert play.find_profile("Inbox - Mail", tmp_path) is None
    assert play.find_profile("", tmp_path) is None and play.find_profile("Claw Master", tmp_path / "none") is None


def test_a_new_profile_never_replaces_a_saved_one(tmp_path):
    p = play.make_profile("Win.", {"tap": "click 500 500"}, title="Claw Master")
    assert play.save_profile(p, tmp_path).name == "claw-master.toml"
    assert play.save_profile(p, tmp_path).name == "claw-master-2.toml"
    assert play.load_profile(tmp_path / "claw-master.toml").title == "Claw Master"


class FakeFront:
    def __init__(self, bundle="ru.yandex.desktop.yandex-browser", title="(9) Claw Master - YouTube — Yandex"):
        self.bundle, self.title = bundle, title

    def front_window(self):
        return (42, 7)

    def bundle_id(self, pid):
        return self.bundle

    def app_name(self, pid):
        return "Yandex"

    def window_title(self, win, pid):
        return self.title


class FakeProvider:
    name = "fake:planner"

    def __init__(self, reply):
        self.reply, self.seen = reply, []

    async def stream(self, messages, *, images=(), tools=(), max_tokens=800):
        self.seen.append((messages, len(images)))
        yield self.reply


def for_app(tmp_path, monkeypatch, **kw):
    monkeypatch.setattr(play, "window_rect", lambda win: play.Rect(0, 30, 1440, 870))
    monkeypatch.setattr("freefall.capture.displays.list_displays", lambda: [DISPLAY])
    said = []

    async def say(text):
        said.append(text)

    args = dict(
        mode="drive",
        say=say,
        seconds=0.4,
        front=FakeFront(),
        backend=FakeBackend("screencapturekit"),
        decider=Script(["left"]),
        input_backend=DryRunBackend(),
        folder=tmp_path,
    )
    from freefall.config import Config

    cfg = kw.pop("cfg", None) or Config()
    args.update(kw)
    return asyncio.run(play.run_for_app(cfg, **args)), said, args


def test_the_app_plays_a_saved_game_in_drive(tmp_path, monkeypatch):
    (tmp_path / "claw-master.toml").write_text(profile(interval_ms=100).to_toml(), encoding="utf-8")
    (found, result), said, args = for_app(tmp_path, monkeypatch)
    assert result.ticks >= 1 and result.chosen["left"] == result.ticks
    assert ("key_down", "left") in keys(args["input_backend"])
    assert said == ["Playing Claw Master until it ends. Esc twice stops it."]


def test_the_app_only_shows_its_choices_in_dry_run(tmp_path, monkeypatch):
    (tmp_path / "claw-master.toml").write_text(profile(interval_ms=100).to_toml(), encoding="utf-8")
    (_, result), said, _ = for_app(tmp_path, monkeypatch, mode="dry-run")
    assert result.ticks >= 1 and said[-1].startswith("Dry run of Claw Master")


@pytest.mark.parametrize("mode", ["background", "guide"])
def test_the_app_refuses_game_mode_outside_drive(tmp_path, monkeypatch, mode):
    with pytest.raises(play.PlayRefused, match="needs Drive"):
        for_app(tmp_path, monkeypatch, mode=mode)


def test_the_app_refuses_game_mode_with_the_offline_checker(tmp_path, monkeypatch):
    from freefall.config import Config

    # What an app-started brain is left with when its decider has no key (cli.serve_notes).
    with pytest.raises(play.PlayRefused, match="reads images"):
        for_app(tmp_path, monkeypatch, decider=None, cfg=Config(decider="local"))


def test_a_game_not_played_before_is_set_up_once_and_saved(tmp_path, monkeypatch):
    planner = FakeProvider("goal: Pop the bubbles.\narea: 0 0 720 435\naction tap: click 500 500\n")
    (found, result), said, args = for_app(
        tmp_path, monkeypatch, provider=planner, front=FakeFront(title="Bubble Pop - Games"), decider=Script(["tap"])
    )
    assert found.title == "Bubble Pop" and found.area is not None and result.chosen["tap"] >= 1
    assert len(planner.seen) == 1 and planner.seen[0][1] == 1  # one screenshot, once
    saved = tmp_path / "bubble-pop.toml"
    assert saved.exists() and play.load_profile(saved).title == "Bubble Pop"
    assert said[0].startswith("I have not played Bubble Pop before") and str(saved) in said[1]
    # The next time the saved file is used and the planner is not asked.
    for_app(
        tmp_path, monkeypatch, provider=planner, front=FakeFront(title="Bubble Pop - Games"), decider=Script(["tap"])
    )
    assert len(planner.seen) == 1


def test_a_setup_the_planner_gets_wrong_is_refused_in_words(tmp_path, monkeypatch):
    with pytest.raises(play.PlayRefused, match="could not work out how Bubble Pop is played"):
        for_app(tmp_path, monkeypatch, provider=FakeProvider("no idea"), front=FakeFront(title="Bubble Pop"))
    assert list(tmp_path.iterdir()) == []


def test_freefalls_own_window_in_front_is_not_a_game(tmp_path, monkeypatch):
    front = FakeFront(bundle="ai.freefall.app")
    assert asyncio.run(play._game_window(front, 0.0)) is None
    assert asyncio.run(play._game_window(FakeFront(), 0.0)) == (42, 7)
    real = play._game_window

    async def at_once(front, wait_s=3.0):
        return await real(front, 0.0)

    monkeypatch.setattr(play, "_game_window", at_once)
    with pytest.raises(play.PlayRefused, match="Bring the game to the front"):
        for_app(tmp_path, monkeypatch, front=front)


# ------------------------------------------------------------------ the session


def session_run(text, fake, *, user=True, mode=None, stop_after=None):
    from unittest.mock import AsyncMock

    from freefall.config import Config
    from freefall.server.session import Session

    async def run():
        s = Session(Config())
        s.emit = AsyncMock()
        if mode:
            s.mode = mode
        original = play.run_for_app
        play.run_for_app = fake
        try:
            described = await s.start(text, user=user)
            if stop_after is not None:
                await asyncio.sleep(stop_after)
                await s.stop()
            else:
                await s.job
            task = s.tasks.get(described["task_id"])
            return s.describe(task), s.tasks.notes(task.id), s.emit.await_args_list, s.status
        finally:
            play.run_for_app = original
            await s.close()

    return asyncio.run(run())


def test_play_this_game_in_the_app_runs_the_game_loop():
    calls = []

    async def fake(cfg, *, mode, say, **kw):
        calls.append(mode)
        await say("Playing Claw Master until it ends. Esc twice stops it.")
        result = play.PlayResult(ticks=12, acted=5, seconds=8.0, stopped="the game is over")
        result.decide_ms, result.grab_ms = [400.0] * 12, [100.0] * 12
        result.chosen.update({"left": 5, "wait": 7})
        return profile(), result

    described, notes, emitted, status = session_run("O'yinni o'yna", fake)
    assert calls == ["dry-run"]  # the session's mode decides whether anything is pressed
    assert described["state"] == "done" and status == "Listening"
    assert notes[0].startswith("Playing Claw Master") and any("12 decisions" in n for n in notes)
    says = [c.kwargs["text"] for c in emitted if c.args[:1] == ("say",)]
    assert says[0].startswith("Playing Claw Master") and says[-1].startswith("Stopped playing (the game is over)")


def test_a_refused_game_says_why_and_ends_the_task():
    async def fake(cfg, *, mode, say, **kw):
        raise play.PlayRefused("Game mode uses your real mouse and keyboard, so it needs Drive.")

    described, notes, emitted, _ = session_run("play this game", fake)
    assert described["state"] == "stopped" and notes == [
        "Game mode uses your real mouse and keyboard, so it needs Drive."
    ]
    assert any(c.args[:1] == ("error",) and c.kwargs["code"] == "play" for c in emitted)


def test_stop_ends_a_game_being_played():
    started = asyncio.Event()

    async def fake(cfg, *, mode, say, **kw):
        started.set()
        await asyncio.Event().wait()

    described, notes, _, status = session_run("play this game", fake, stop_after=0.05)
    assert described["state"] == "stopped" and status == "Paused"
    assert notes == ["User stopped the task"]


def test_only_the_user_in_the_app_starts_game_mode(monkeypatch):
    from freefall.config import Config
    from freefall.server.session import MissingKey, Session

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    async def run():
        s = Session(Config())
        called = []
        s.start_play = lambda *a, **k: called.append(a)
        # An MCP caller's "play this game" goes to the planner, which has no key here.
        with pytest.raises(MissingKey):
            await s.start("play this game", user=False)
        await s.close()
        return called

    assert asyncio.run(run()) == []


def test_with_drive_allowed_a_game_plays_for_real_from_background():
    from unittest.mock import AsyncMock

    from freefall.config import Config
    from freefall.server.session import Session

    async def run(consent, mode):
        s = Session(Config())
        s.emit = AsyncMock()
        s.modes = {"dry-run", "background", "drive", "guide"}
        s.consent, s.mode = consent, mode
        seen = []

        async def fake(cfg, *, mode, say, **kw):
            seen.append(mode)
            return profile(), play.PlayResult(ticks=1, stopped="the game is over", why="over")

        original, play.run_for_app = play.run_for_app, fake
        try:
            await s.start("o'yinni o'yna", user=True)
            await s.job
        finally:
            play.run_for_app = original
            await s.close()
        return seen

    assert asyncio.run(run(True, "background")) == ["drive"]
    assert asyncio.run(run(False, "background")) == ["background"]  # refused there: no Drive consent
    assert asyncio.run(run(True, "dry-run")) == ["dry-run"]  # Dry-run never presses
    assert asyncio.run(run(True, "guide")) == ["guide"]


def test_someone_who_speaks_uzbek_is_answered_in_uzbek(tmp_path, monkeypatch):
    from freefall.config import Config

    with pytest.raises(play.PlayRefused, match="Drive kerak"):
        for_app(tmp_path, monkeypatch, mode="background", cfg=Config(stt_language="uz"))
    (tmp_path / "claw-master.toml").write_text(profile(interval_ms=100).to_toml(), encoding="utf-8")
    _, said, _ = for_app(tmp_path, monkeypatch, cfg=Config(stt_language="uz"))
    assert said == ["Claw Master o'yinini tugaguncha o'ynayman. To'xtatish: Esc ikki marta."]
    over = play.PlayResult(ticks=3, stopped="the game is over", why="over")
    assert (
        play.words("uz", "stopped", why=play.ending("uz", over), ticks=3)
        == "O'yin to'xtadi (o'yin tugadi): 3 ta qaror."
    )
    assert play.ending("en", over) == "the game is over" and play.ending("fr", over) == "the game is over"
    assert play.ending("uz", play.PlayResult(stopped="something odd")) == "something odd"
    assert set(play.WORDS["uz"]) == set(play.WORDS["en"])


# ------------------------------------------------------------------ aiming: the model picks the point

RTS = {"attack": "click @ right", "move": "click @ right", "pick": "click @", "stop": "press s"}
AIMS = {"attack": "the nearest enemy unit", "move": "a safe place to go"}


def rts(**kw):
    return play.make_profile("Destroy the enemy base.", dict(RTS), aim=dict(AIMS), interval_ms=100, **kw)


class AimScript:
    """A decider that answers the action and every aim question from a list of
    (action, {question: cell}) rows, then keeps giving the last one."""

    name = "aim-script"

    def __init__(self, rows):
        self.rows = list(rows)
        self.calls = []

    async def decide(self, questions, *, text="", images=(), state=None):
        self.calls.append((questions, text))
        action, cells = self.rows.pop(0) if len(self.rows) > 1 else self.rows[0]
        return [Answer("action", "choice", choice=action)] + [
            Answer(q.name, "choice", choice=cells.get(q.name, "a1")) for q in questions[1:]
        ]


def test_a_line_with_an_at_sign_is_aimed_by_the_model():
    a = play.parse_action("attack", "click @ right")
    assert a.aimed and a.text == "click @ right"
    (cmd,) = a.steps_at(250, 750)
    assert cmd.verb == "click" and cmd.args == {"x": 250, "y": 750, "button": "right", "count": 1}
    assert not play.parse_action("fire", "press space").aimed


def test_an_aimed_point_can_be_moved_to_draw_a_box_around_it():
    a = play.parse_action("box", "drag @-120,-120 @+120,+120")
    (cmd,) = a.steps_at(500, 500)
    assert cmd.verb == "drag" and [cmd.args[k] for k in ("x1", "y1", "x2", "y2")] == [380, 380, 620, 620]
    # Near an edge the box is cut to the game area, never outside it.
    (cmd,) = a.steps_at(30, 980)
    assert [cmd.args[k] for k in ("x1", "y1", "x2", "y2")] == [0, 860, 150, 999]


@pytest.mark.parametrize(
    "lines, why",
    [
        ("press @", "not a command line"),
        ("hold @", "not a command line"),
        ("wait @", "@ is a point"),
        ("click @,5", "with spaces around it"),
        ("click @right", "with spaces around it"),
        ("type @", "not allowed in a game"),
    ],
)
def test_an_at_sign_is_only_a_point(lines, why):
    with pytest.raises(play.ProfileError, match=why):
        play.parse_action("bad", lines)


def test_ctrl_with_one_digit_is_a_control_group_and_nothing_else_with_ctrl_is():
    a = play.parse_action("group", "press ctrl+1")
    assert [(c.verb, c.args.get("key"), c.args.get("modifier")) for c in a.steps] == [
        ("hold", "control", True),
        ("wait", None, None),
        ("hold", "1", False),
        ("wait", None, None),
        ("release", "1", False),
        ("release", "control", True),
    ]
    for bad in ("press ctrl+w", "press ctrl+shift+1", "press ctrl+f4", "hold control", "press alt+1", "press cmd+1"):
        with pytest.raises(play.ProfileError, match="could leave the game"):
            play.parse_action("bad", bad)


def test_cells_are_named_like_a_chessboard_and_map_to_their_middle():
    names = play.cell_names(4, 2)
    assert names == ["a1", "b1", "c1", "d1", "a2", "b2", "c2", "d2"]
    assert play.cell_point("a1", 4, 2) == (125, 250)
    assert play.cell_point("D2", 4, 2) == (875, 750)
    for bad in ("e1", "a3", "a0", "", "11", "aa1", None):
        assert play.cell_point(bad, 4, 2) is None
    every = [play.cell_point(n, *play.DEFAULT_GRID) for n in play.cell_names(*play.DEFAULT_GRID)]
    assert len(set(every)) == 160 and all(0 <= x < 1000 and 0 <= y < 1000 for x, y in every)


@pytest.mark.parametrize("grid", [[1, 5], [30, 5], [5, 40], "wide", [8], [20, 14]])
def test_a_grid_is_a_few_columns_and_rows(grid):
    with pytest.raises(play.ProfileError, match="grid"):
        rts(grid=grid)


def test_an_aim_is_only_for_an_aimed_action_and_there_are_few_of_them():
    with pytest.raises(play.ProfileError, match="not an action with @"):
        play.make_profile("Win.", dict(RTS), aim={"stop": "the enemy"})
    with pytest.raises(play.ProfileError, match="not an action with @"):
        play.make_profile("Win.", dict(RTS), aim={"missing": "the enemy"})
    many = {f"a{i}": "click @" for i in range(4)}
    with pytest.raises(play.ProfileError, match="different things to aim at"):
        play.make_profile("Win.", many, aim={n: f"thing {n}" for n in many})
    shared = play.make_profile("Win.", many, aim={n: "the enemy" for n in many})
    assert shared.aims == ["the enemy"]


def test_each_thing_aimed_at_is_one_question_in_the_same_call():
    p = rts(grid=[4, 3])
    assert p.aims == ["the nearest enemy unit", "a safe place to go", play.DEFAULT_AIM]
    qs = play.aim_questions(p)
    assert [q.name for q in qs] == ["aim1", "aim2", "aim3"]
    assert qs[0].kind == "choice" and qs[0].options == play.cell_names(4, 3)
    assert "4 columns named a to d" in qs[0].instructions and "Pick the cell that holds the nearest enemy unit." in (
        qs[0].instructions
    )
    assert play.aim_question_of(p, p.actions["move"]) == "aim2"
    assert play.aim_question_of(p, p.actions["pick"]) == "aim3"
    assert "@ is a point on the frame" in play.question(p).instructions
    assert play.aim_questions(profile()) == [] and "@ is a point" not in play.question(profile()).instructions


def test_the_point_leans_toward_the_cells_next_to_the_one_picked():
    assert play.aim_point("b2", None, 4, 4) == play.cell_point("b2", 4, 4) == (375, 375)
    # Half of the answer on b2 and half on c2: the border between them.
    assert play.aim_point("b2", {"b2": 0.5, "c2": 0.5}, 4, 4) == (500, 375)
    assert play.aim_point("b2", {"b2": 0.5, "b3": 0.25, "c2": 0.25}, 4, 4) == (437, 437)
    # A cell far from the one picked, a name that is no cell and a share that is no number count for nothing.
    assert play.aim_point("b2", {"b2": 0.6, "d4": 0.4, "zz": 1, "c2": "much"}, 4, 4) == (375, 375)
    assert play.aim_point("b2", {"b2": 0.0, "a1": -1}, 4, 4) == (375, 375)
    assert play.aim_point("z9", {"b2": 1.0}, 4, 4) is None


def test_a_click_lands_between_two_cells_the_model_split_its_answer_over():
    class Split:
        name = "split"

        async def decide(self, questions, *, text="", images=(), state=None):
            return [Answer("action", "choice", choice="attack")] + [
                Answer(q.name, "choice", choice="c1", probabilities={"c1": 0.5, "d1": 0.5, "a2": 0.0})
                for q in questions[1:]
            ]

    result, backend, said, _ = run(Split(), seconds=0.1, p=rts(grid=[4, 2]))
    downs = [(e.x, e.y) for e in backend.posted if e.kind == "mouse_down"]
    # The game area is 800 x 600 at 320,150: the border of c1 and d1 is three quarters across.
    assert downs[0] == pytest.approx((320 + 800 * 0.75, 150 + 600 * 0.25), abs=1.0)
    assert any("attack@c1" in line for line in said)


def test_the_model_picks_where_the_action_lands():
    p = rts(grid=[4, 2])
    decider = AimScript(
        [("attack", {"aim1": "d2", "aim2": "a1"}), ("move", {"aim1": "d2", "aim2": "a1"}), ("stop", {})]
    )
    result, backend, said, _ = run(decider, seconds=0.25, p=p)
    downs = [(e.x, e.y, e.button) for e in backend.posted if e.kind == "mouse_down"]
    # The game area is 800 x 600 at 320,150: d2 is its lower right cell, a1 its upper left.
    assert downs[0][:2] == pytest.approx((320 + 800 * 0.875, 150 + 600 * 0.75), abs=1.0) and downs[0][2] == "right"
    assert downs[1][:2] == pytest.approx((320 + 800 * 0.125, 150 + 600 * 0.25), abs=1.0)
    assert ("key_down", "s") in keys(backend)
    assert len(decider.calls[0][0]) == 4  # the action and the three aims, one call
    assert decider.calls[2][1] == ""
    assert any("attack@d2" in line for line in said)
    assert result.acted >= 3


def test_an_aimed_action_with_no_cell_of_the_grid_is_a_failed_decision():
    result, backend, said, _ = run(AimScript([("attack", {"aim1": "z9"})]), seconds=5, p=rts(grid=[4, 2]))
    assert not [e for e in backend.posted if e.kind == "mouse_down"]
    assert result.why == "failed" and "no cell of the grid" in result.stopped


def test_an_action_that_is_not_aimed_needs_no_cell():
    result, backend, _, _ = run(AimScript([("stop", {"aim1": "z9"})]), seconds=0.15, p=rts(grid=[4, 2]))
    assert ("key_down", "s") in keys(backend) and result.failures == 0


def test_an_aimed_profile_round_trips_with_its_grid_and_aims(tmp_path):
    p = rts(grid=[12, 8])
    path = tmp_path / "rts.toml"
    path.write_text(p.to_toml(), encoding="utf-8")
    text = path.read_text(encoding="utf-8")
    assert "grid = [12, 8]" in text and '[aim]\nattack = "the nearest enemy unit"' in text
    again = play.load_profile(path)
    assert again.grid == (12, 8) and again.aims == p.aims
    assert {n: a.text for n, a in again.actions.items()} == {n: a.text for n, a in p.actions.items()}
    assert "grid" not in profile().to_toml() and "[aim]" not in profile().to_toml()


def test_the_cells_are_drawn_on_the_game_not_on_the_bars_around_it():
    plain = play.fit_frame(Image.new("RGB", (1024, 200), "blue"), 512)
    marked = play.fit_frame(Image.new("RGB", (1024, 200), "blue"), 512, lambda img: play.mark_grid(img, 16, 10))
    assert marked.size == plain.size == (576, 288)  # a strip of a game: black bars above and below
    assert marked.getpixel((256, 5)) == (0, 0, 0) and marked.getpixel((256, 280)) == (0, 0, 0)  # the bars stay black
    assert marked.tobytes() != plain.tobytes()
    game = marked.crop((0, 88, 576, 200))
    raw = game.tobytes()
    assert any(raw[i] > 200 and raw[i + 1] > 200 and raw[i + 2] < 80 for i in range(0, len(raw), 3))  # the yellow names


def test_frames_of_an_aimed_profile_carry_the_cells():
    def grab(grid):
        g = play.Grabber(
            FakeBackend("screencapturekit"),
            play.Rect(320, 150, 800, 600),
            SessionClock(),
            displays=[DISPLAY],
            grid=grid,
        )
        return g.grab().jpeg

    assert grab((16, 10)) != grab(None)


def test_the_planner_can_set_up_a_game_where_the_player_aims():
    reply = """goal: Kill the enemy hero.
hint: Stay near your own units.
area: 0 0 1000 600
interval_ms: 400
action attack: click @ right
action move: click @ right
action spell: press q; click @
action hold: press h
aim attack: the nearest enemy
aim move: a safe spot near your own units
aim hold: nothing
aim ghost: nothing"""
    p = play.parse_auto(reply, (1000, 600))
    assert p.actions["attack"].aimed and p.actions["spell"].aimed and not p.actions["hold"].aimed
    assert p.aims == ["the nearest enemy", "a safe spot near your own units", play.DEFAULT_AIM]
    assert any("16 x 10 cells" in line for line in play.describe(p))
    assert "click @" in play.AUTO_SYSTEM and "aim <name>" in play.AUTO_SYSTEM


def test_a_grid_may_be_written_as_columns_x_rows():
    with pytest.raises(play.ProfileError, match="grid"):
        play._grid("40x2")
    assert play._grid("20x12") == (20, 12)  # the most cells a decision model takes as options
    assert play._grid("12x8") == (12, 8) and play._grid("12 x 8") == (12, 8) and play._grid(None) == play.DEFAULT_GRID
