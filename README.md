# Tetris

A Tetris clone written in Python with [pygame-ce](https://pyga.me/).

## Requirements

- Python 3.15+
- pygame-ce 2.5.8 (installed from `requirements.txt`)

## Run

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt      # Windows: .venv\Scripts\pip
.venv/bin/python main.py
```

Controls: ←/→ move, ↓ soft drop, ↑ rotate, Space hard drop, P or Esc
pause/resume, R or Enter new game after "Game Over".

Escape pauses instead of quitting, on every platform, so the game behaves the
same on the desktop and in the browser. On the desktop you quit by closing the
window. In the browser (pygbag, `sys.platform == "emscripten"`) the game never
ends its loop, because a stopped loop freezes the iframe in the game hub; a
window-close event is ignored there too.

Levels: every 10 cleared lines raises the level by one. Pieces fall every
300 ms at level 1, 25 ms faster per level, down to 50 ms. Clearing 1/2/3/4 lines
at once scores 100/300/500/800 × level.

## UI tests

The tests in `tests/` start the real game window headlessly
(`SDL_VIDEODRIVER=dummy`), send key events through pygame's event queue,
step the game loop frame by frame, and check the game state and the rendered
pixels. A screenshot of the window is saved to `test-results/` for every
failing test.

```sh
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

CI (`.github/workflows/ci.yml`) runs the same tests on every push and pull
request and uploads `test-results/` as an artifact when they fail.

## Web version (WebAssembly)

The game also runs in the browser via [pygbag](https://pypi.org/project/pygbag/):

```bash
python -m pip install -r requirements-web.txt
python scripts/build_web.py          # -> build/web/ (static files)
python -m http.server 5004 -d build/web
```

Open http://localhost:5004 and click once to start (browsers require a user
gesture before audio/media can start). The browser runtime is CPython 3.12
loaded from the pygbag CDN, so game code must stay compatible with 3.12.
`build/web/` can be hosted on any static host. In the game hub it is served
on port 5004.

### In the game hub

In the hub's iframe, `hub.py` talks to the hub with `postMessage` (the
protocol is in the hub's SDK README, "Games in an iframe"): Tetris sends
`ready` when it starts, `game:started` for every new game and `game:over` plus
`score:add` with the final score when a game is lost, so the hub saves it
under the player's name. It pauses on the hub's `hub:pause` (tab hidden,
settings or menu open) and resumes on `hub:resume`, unless the player paused
it. It keeps the hub's `settings` (Tetris has no sound yet to mute). On the
desktop `hub.py` does nothing. `tests/test_hub.py` checks it with the browser
window faked.
