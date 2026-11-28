"""The bridge to the game hub (hub.py), with the browser's window faked.

In the browser Tetris posts its messages to the hub page (``window.parent``)
and takes the hub's messages from a queue that a small JS listener fills; the
fake window records the posts and lets a test queue hub messages.
"""

import json
import sys
import types

import pygame as pg

import hub
import settings
from conftest import lose, post_key


class FakeWindow:
    """Stands in for pygbag's ``platform.window``."""

    def __init__(self):
        self.posted = []   # (message, target origin) posted to the hub page
        self.inbox = []    # hub messages waiting for the game to take them
        self.scripts = []
        self.parent = types.SimpleNamespace(postMessage=lambda message, target: self.posted.append((message, target)))
        self.JSON = types.SimpleNamespace(parse=json.loads)

    def eval(self, code):
        self.scripts.append(code)

    def gameHubTake(self):
        taken, self.inbox = self.inbox, []
        return json.dumps(taken)

    def deliver(self, type, payload=None):
        message = {"source": "game-hub", "v": 1, "type": type}
        if payload is not None:
            message["payload"] = payload
        self.inbox.append(message)

    def sent(self):
        """The types and payloads posted so far."""
        return [(m["type"], m.get("payload")) for m, _ in self.posted]


def browser_game(make_game, letters="TIOSZLJ"):
    window = FakeWindow()
    return make_game(letters, hub=hub.Hub(window)), window


def test_messages_use_the_versioned_envelope_and_go_to_the_parent(make_game):
    _, window = browser_game(make_game)
    message, target = window.posted[0]
    assert message == {"source": "game-hub", "v": 1, "type": "ready"}
    assert target == "*"
    assert window.scripts, "the JS listener for the hub's messages is installed"


def test_ready_then_game_started_at_startup(make_game):
    _, window = browser_game(make_game)
    assert window.sent() == [("ready", None), ("game:started", None)]


def test_game_over_sends_the_final_score_once(make_game):
    game, window = browser_game(make_game, "O")
    lose(game)
    final = settings.SCORE
    game.frame()  # later frames on the game-over screen send nothing more
    game.frame()
    assert window.sent()[2:] == [("game:over", {"score": final}), ("score:add", {"value": final})]


def test_game_over_sends_the_score_from_cleared_lines(make_game):
    game, window = browser_game(make_game, "O")
    settings.SCORE = 1200  # as if lines had been cleared
    lose(game)
    assert ("score:add", {"value": 1200}) in window.sent()
    assert ("game:over", {"score": 1200}) in window.sent()


def test_restart_sends_game_started_again(make_game):
    game, window = browser_game(make_game, "O")
    lose(game)
    game.press(pg.K_r)
    assert window.sent()[-1] == ("game:started", None)
    lose(game)
    assert [t for t, _ in window.sent()].count("score:add") == 2


def test_hub_pause_pauses_and_hub_resume_resumes(make_game):
    game, window = browser_game(make_game)
    before = game.active_cells()
    window.deliver("hub:pause")
    game.frame()
    assert game.state == settings.GAME_STATE.PAUSED
    game.frame(dt_ms=5000)
    assert game.active_cells() == before

    window.deliver("hub:resume")
    game.frame()
    assert game.state == settings.GAME_STATE.PLAYING


def test_hub_resume_keeps_a_pause_the_player_chose(make_game):
    game, window = browser_game(make_game)
    game.press(pg.K_p)
    window.deliver("hub:pause")
    window.deliver("hub:resume")
    game.frame()
    assert game.state == settings.GAME_STATE.PAUSED


def test_player_can_resume_a_hub_pause(make_game):
    game, window = browser_game(make_game)
    window.deliver("hub:pause")
    game.frame()
    game.press(pg.K_p)
    assert game.state == settings.GAME_STATE.PLAYING


def test_hub_pause_does_not_touch_the_game_over_screen(make_game):
    game, window = browser_game(make_game, "O")
    lose(game)
    window.deliver("hub:pause")
    window.deliver("hub:resume")
    game.frame()
    assert game.state == settings.GAME_STATE.LOST


def test_settings_from_the_hub_are_kept(make_game):
    game, window = browser_game(make_game)
    assert game.app.hub.settings is None
    window.deliver("settings", {"playerName": "Ada", "theme": "dark", "sound": False})
    game.frame()
    assert game.app.hub.settings == {"playerName": "Ada", "theme": "dark", "sound": False}


def test_unknown_messages_are_ignored(make_game):
    game, window = browser_game(make_game)
    window.deliver("cheat", {"score": 1})
    game.frame()
    assert game.state == settings.GAME_STATE.PLAYING


def test_desktop_hub_is_a_no_op(make_game):
    game = make_game("O")
    assert not game.app.hub.connected
    lose(game)          # sends nothing, raises nothing
    game.press(pg.K_r)
    assert game.state == settings.GAME_STATE.PLAYING


def test_connect_uses_pygbag_window_only_in_the_browser(monkeypatch):
    assert not hub.connect().connected  # desktop / pytest
    window = FakeWindow()
    monkeypatch.setattr(sys, "platform", "emscripten")
    monkeypatch.setitem(sys.modules, "platform", types.SimpleNamespace(window=window))
    connected = hub.connect()
    assert connected.connected
    assert window.sent() == [("ready", None)]


def test_web_build_ships_every_game_module():
    from conftest import ROOT

    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import build_web
    finally:
        sys.path.pop(0)
    assert set(build_web.SOURCES) == {p.name for p in ROOT.glob("*.py")}


def test_hub_message_without_a_type_is_ignored(make_game):
    game, window = browser_game(make_game)
    window.inbox.append({"source": "game-hub", "v": 1, "payload": {}})
    game.frame()  # must not end the game loop
    assert game.state == settings.GAME_STATE.PLAYING


def test_hub_pause_applies_before_that_frames_gravity(make_game):
    game, window = browser_game(make_game)
    before = game.active_cells()
    window.deliver("hub:pause")
    game.frame(dt_ms=5000)  # a throttled frame, as when the tab was hidden
    assert game.state == settings.GAME_STATE.PAUSED
    assert game.active_cells() == before


def test_loss_and_restart_in_one_frame_still_reports_the_score(make_game):
    game, window = browser_game(make_game, "O")
    for _ in range(30):  # hard drops until the stack is full, then Enter, all in one frame
        post_key(pg.K_SPACE)
    post_key(pg.K_RETURN)
    game.frame()
    assert [t for t, _ in window.sent()] == ["ready", "game:started", "game:over", "score:add", "game:started"]
