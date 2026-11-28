"""Talks to the game hub when Tetris runs in the hub's iframe (pygbag).

The hub and the game exchange ``{source: 'game-hub', v: 1, type, payload}``
messages with ``postMessage`` (see "Games in an iframe" in the hub's SDK
README). On the desktop there is no hub: ``connect()`` returns a ``Hub``
without a window, and every call does nothing.
"""

import json
import sys

SOURCE = "game-hub"
VERSION = 1

# pygbag cannot call Python from a JS event listener, so a small listener
# queues the hub's messages (only those from the parent page) and the game
# loop takes them every frame as a JSON string.
LISTEN_JS = """
(() => {
  if (window.gameHubTake) return
  const inbox = []
  window.addEventListener('message', (e) => {
    const d = e.data
    if (e.source === window.parent && d && d.source === 'game-hub' && d.v === 1) inbox.push(d)
  })
  window.gameHubTake = () => JSON.stringify(inbox.splice(0))
})()
"""


class Hub:
    """The game's side of the bridge. ``window`` is the browser's window, or None on the desktop."""

    def __init__(self, window=None):
        self.window = window
        self.settings = None  # the hub's latest {playerName, theme, sound}, once it has sent them
        if window is not None:
            window.eval(LISTEN_JS)
            self.send("ready")

    @property
    def connected(self):
        return self.window is not None

    @property
    def muted(self):
        """True when the player turned the sound off in the hub (Tetris has no sound yet)."""
        return bool(self.settings) and self.settings.get("sound") is False

    def send(self, type, payload=None):
        if self.window is None:
            return
        message = {"source": SOURCE, "v": VERSION, "type": type}
        if payload is not None:
            message["payload"] = payload
        # The hub's address is not known here; the hub checks where messages come from.
        self.window.parent.postMessage(self.window.JSON.parse(json.dumps(message)), "*")

    def take(self):
        """The hub's messages since the last call, as dicts; keeps the latest settings."""
        if self.window is None:
            return []
        messages = json.loads(str(self.window.gameHubTake()))
        for message in messages:
            if message.get("type") == "settings":
                self.settings = message.get("payload")
        return messages

    def game_started(self):
        self.send("game:started")

    def game_over(self, score):
        self.send("game:over", {"score": score})
        self.send("score:add", {"value": score})


def connect():
    """The hub bridge in the browser (pygbag), a no-op ``Hub`` everywhere else."""
    if sys.platform != "emscripten":
        return Hub()
    import platform  # pygbag's platform module has the browser's window

    return Hub(platform.window)
