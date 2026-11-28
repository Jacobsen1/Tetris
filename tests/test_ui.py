"""UI tests that drive the real pygame window headlessly with key events."""

import asyncio
import os
import subprocess
import sys

import pygame as pg
import pytest

import settings
from conftest import LANDED_COLOR, ROOT, post_key
from main import fall_interval_ms

BOTTOM = settings.BOARD_HEIGHT - 1


def rows(cells):
    return {r for r, _ in cells}


def cols(cells):
    return {c for _, c in cells}


def lose(game):
    for _ in range(30):
        if game.state == settings.GAME_STATE.LOST:
            return
        game.press(pg.K_SPACE)
    raise AssertionError("game did not end")


# --- start-up -----------------------------------------------------------------

def test_app_process_starts_and_keeps_running():
    env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
    proc = subprocess.Popen([sys.executable, "main.py"], cwd=ROOT, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        with pytest.raises(subprocess.TimeoutExpired):  # still running = started fine
            proc.wait(timeout=2)
    finally:
        proc.kill()
        proc.wait()


def test_window_opens_with_board_and_side_panels(game):
    surface = pg.display.get_surface()
    assert surface.get_size() == (540, 720)
    assert pg.display.get_caption()[0] == "Tetris"
    assert game.state == settings.GAME_STATE.PLAYING


def test_first_piece_spawns_at_top_and_is_rendered(game):
    # T piece, rotation 0: one cell in row 0, three in row 1, columns 5-7
    assert game.active_cells() == {(0, 6), (1, 5), (1, 6), (1, 7)}
    color = game.app.game.current_color
    for r, c in game.active_cells():
        assert game.pixel(r, c) == color


def test_next_piece_preview_is_drawn(game):
    next_color = game.app.game.next_color
    surface = pg.display.get_surface()
    panel = range(settings.GAME_WIDTH, settings.WINDOW_WIDTH)
    found = any(tuple(surface.get_at((x, y)))[:3] == next_color
                for x in panel for y in range(0, 180, 3))
    assert found, "next-piece preview not rendered in side panel"


def test_ghost_outline_shows_landing_position(game):
    ghost = game.ghost_cells()
    assert len(ghost) == 4
    assert max(rows(ghost)) == BOTTOM
    assert cols(ghost) == cols(game.active_cells())


# --- movement -------------------------------------------------------------------

def test_gravity_moves_piece_down_over_time(game):
    before = game.active_cells()
    game.frame(dt_ms=299)
    assert game.active_cells() == before
    game.frame(dt_ms=1)
    assert game.active_cells() == {(r + 1, c) for r, c in before}


def test_arrow_keys_move_piece_left_and_right(game):
    before = game.active_cells()
    game.press(pg.K_LEFT)
    assert game.active_cells() == {(r, c - 1) for r, c in before}
    game.press(pg.K_RIGHT, times=2)
    assert game.active_cells() == {(r, c + 1) for r, c in before}


def test_walls_stop_the_piece(game):
    game.press(pg.K_LEFT, times=15)
    assert min(cols(game.active_cells())) == 0
    game.press(pg.K_RIGHT, times=20)
    assert max(cols(game.active_cells())) == settings.BOARD_WIDTH - 1


def test_down_arrow_soft_drops_one_row(game):
    before = game.active_cells()
    game.press(pg.K_DOWN)
    assert game.active_cells() == {(r + 1, c) for r, c in before}


def test_up_arrow_rotates_piece(game):
    game.press(pg.K_DOWN)  # leave room above the T for rotation
    game.press(pg.K_UP)
    # T rotation 1 (pointing right), origin moved down one row
    assert game.active_cells() == {(1, 6), (2, 6), (2, 7), (3, 6)}
    game.press(pg.K_UP, times=3)  # full turn back to start orientation
    assert game.active_cells() == {(1, 6), (2, 5), (2, 6), (2, 7)}


# --- landing / line clears ---------------------------------------------------------

def test_space_hard_drops_and_spawns_next_piece(game):
    first_color = game.app.game.current_color
    game.press(pg.K_SPACE)
    assert game.placed_cells() == {(BOTTOM - 1, 6), (BOTTOM, 5), (BOTTOM, 6), (BOTTOM, 7)}
    for r, c in game.placed_cells():
        assert game.pixel(r, c) == first_color
    # next piece (I) appears at the top in a new colour
    assert game.active_cells() == {(1, 5), (1, 6), (1, 7), (1, 8)}
    assert game.app.game.current_color != first_color


def test_piece_lands_by_falling_and_next_piece_spawns(game):
    for _ in range(settings.BOARD_HEIGHT + 2):
        game.frame(dt_ms=300)
        if game.placed_cells():
            break
    assert len(game.placed_cells()) == 4
    assert max(rows(game.placed_cells())) == BOTTOM
    assert len(game.active_cells()) == 4
    assert min(rows(game.active_cells())) <= 1


def test_completed_line_is_cleared_and_stack_shifts_down(make_game):
    game = make_game("IO")
    # bottom row full except the four columns the I piece will drop into
    for c in [0, 1, 2, 3, 4, 9, 10, 11]:
        game.fill(BOTTOM, c)
    game.fill(BOTTOM - 1, 0)  # one block resting on top of the row
    game.frame()

    game.press(pg.K_SPACE)

    assert game.placed_cells() == {(BOTTOM, 0)}
    assert game.pixel(BOTTOM, 1) == (0, 0, 0)


def test_line_completed_by_falling_piece_is_cleared_when_it_lands(make_game):
    game = make_game("IO")
    for c in [0, 1, 2, 3, 4, 9, 10, 11]:
        game.fill(BOTTOM, c)
    game.fill(BOTTOM - 1, 0)
    game.frame()

    # let the I piece fall into the gap by gravity (no hard drop)
    for _ in range(settings.BOARD_HEIGHT + 2):
        game.frame(dt_ms=300)
        if (BOTTOM, 5) in game.placed_cells():
            break

    assert game.placed_cells() == {(BOTTOM, 0)}
    assert game.pixel(BOTTOM, 1) == (0, 0, 0)


def test_rotating_next_to_landed_blocks_keeps_them(make_game):
    game = make_game("T")
    game.press(pg.K_UP, times=2)   # T pointing down: top row of its 3x3 box is empty
    game.press(pg.K_DOWN, times=3)
    x, y = game.app.x, game.app.y
    game.fill(x, y)                # landed block in the empty top-left corner of the box
    game.frame()

    game.press(pg.K_UP)            # rotation itself is allowed: target cells are free

    assert (x, y) in game.placed_cells()
    assert game.pixel(x, y) == LANDED_COLOR


# --- game over / quitting ------------------------------------------------------------

def test_stacking_to_the_top_ends_the_game(make_game):
    game = make_game("O")
    lose(game)

    # game-over screen keeps rendering and ignores non-keyboard events
    game.post(pg.MOUSEMOTION, pos=(10, 10), rel=(1, 1), buttons=(0, 0, 0))
    game.press(pg.K_LEFT)
    assert game.state == settings.GAME_STATE.LOST

    game.press(pg.K_ESCAPE)  # Escape no longer quits; only R / Enter leave the game-over screen
    assert game.state == settings.GAME_STATE.LOST


def test_new_piece_spawning_into_blocks_ends_the_game(make_game):
    game = make_game("OT")
    game.fill(1, 7)                # block where the next piece (T) will appear
    game.frame()
    bottom_rows_before = {cell for cell in game.placed_cells() if cell[0] >= BOTTOM - 1}

    game.press(pg.K_SPACE)         # O lands, T spawns overlapping (1, 7)
    assert game.state == settings.GAME_STATE.LOST

    landed = {cell for cell in game.placed_cells() if cell[0] >= BOTTOM - 1}
    game.press(pg.K_SPACE)         # hard drop must not stamp the piece into the bottom rows
    assert {cell for cell in game.placed_cells() if cell[0] >= BOTTOM - 1} == landed
    assert bottom_rows_before == set()


def test_closing_window_quits(game):
    game.post(pg.QUIT)
    assert game.state == settings.GAME_STATE.QUIT


def test_closing_window_is_ignored_in_the_browser(game, monkeypatch):
    monkeypatch.setattr(sys, "platform", "emscripten")
    game.post(pg.QUIT)
    assert game.state == settings.GAME_STATE.PLAYING


@pytest.mark.parametrize("key", [pg.K_LEFT, pg.K_RIGHT, pg.K_DOWN, pg.K_UP, pg.K_SPACE, pg.K_ESCAPE])
def test_run_loop_exits_cleanly_when_window_is_closed(game, key):
    post_key(key)
    pg.event.post(pg.event.Event(pg.QUIT))
    asyncio.run(game.app.run())  # returns once the close event is processed
    assert not pg.display.get_init()


def test_escape_does_not_end_the_loop_in_the_browser(game, monkeypatch):
    monkeypatch.setattr(sys, "platform", "emscripten")
    post_key(pg.K_ESCAPE)
    with pytest.raises(TimeoutError):  # loop must keep running inside the hub iframe
        asyncio.run(asyncio.wait_for(game.app.run(), timeout=0.3))
    assert pg.display.get_init()
    assert game.state != settings.GAME_STATE.QUIT

    game.press(pg.K_ESCAPE)  # resume: input is accepted again
    before = game.active_cells()
    game.press(pg.K_LEFT)
    assert game.active_cells() == {(r, c - 1) for r, c in before}


# --- pause -----------------------------------------------------------------------------

@pytest.mark.parametrize("key", [pg.K_p, pg.K_ESCAPE])
def test_pause_stops_falling_and_input_until_resumed(game, key):
    color = game.app.game.current_color
    before = game.active_cells()
    game.press(key)
    assert game.state == settings.GAME_STATE.PAUSED

    game.frame(dt_ms=5000)
    game.press(pg.K_LEFT)
    game.press(pg.K_SPACE)
    assert game.active_cells() == before
    assert game.placed_cells() == set()
    # "Paused" overlay dims the board
    assert all(game.pixel(r, c) != color for r, c in before)

    game.press(key)
    assert game.state == settings.GAME_STATE.PLAYING
    assert all(game.pixel(r, c) == color for r, c in before)
    game.frame(dt_ms=300)
    assert game.active_cells() == {(r + 1, c) for r, c in before}


# --- restart -----------------------------------------------------------------------------

@pytest.mark.parametrize("key", [pg.K_r, pg.K_RETURN, pg.K_KP_ENTER])
def test_restart_after_loss_starts_a_fresh_game(make_game, key):
    game = make_game("O")
    lose(game)
    game.press(key)

    assert game.state == settings.GAME_STATE.PLAYING
    assert game.placed_cells() == set()
    assert len(game.active_cells()) == 4
    assert settings.SCORE == 0
    assert game.app.game.level == 1
    before = game.active_cells()
    game.press(pg.K_LEFT)  # new game accepts input
    assert game.active_cells() == {(r, c - 1) for r, c in before}


def test_restart_keys_do_nothing_while_playing(game):
    game.press(pg.K_SPACE)
    placed = game.placed_cells()
    game.press(pg.K_r)
    game.press(pg.K_RETURN)
    assert game.placed_cells() == placed


# --- levels -------------------------------------------------------------------------------

def test_fall_speed_curve():
    speeds = [fall_interval_ms(level) for level in range(1, 30)]
    assert speeds[0] == 300
    assert all(a > b for a, b in zip(speeds, speeds[1:]) if a > speeds[-1])
    assert speeds == sorted(speeds, reverse=True)
    assert speeds[-1] >= 50


def clear_bottom_lines(game, count):
    for _ in range(count):
        for c in [0, 1, 2, 3, 4, 9, 10, 11]:
            game.fill(BOTTOM, c)
        game.press(pg.K_SPACE)  # I piece drops into columns 5-8 and completes the row


def test_clearing_lines_scores_and_raises_level_and_speed(make_game):
    game = make_game("I")
    clear_bottom_lines(game, 9)
    assert game.placed_cells() == set()
    assert settings.SCORE > 0
    assert game.app.game.level == 1

    clear_bottom_lines(game, 1)
    assert game.app.game.lines == 10
    assert game.app.game.level == 2

    interval = fall_interval_ms(2)
    assert interval < fall_interval_ms(1)
    before = game.active_cells()
    game.frame(dt_ms=interval - 1)
    assert game.active_cells() == before
    game.frame(dt_ms=1)
    assert game.active_cells() == {(r + 1, c) for r, c in before}


# --- regressions found in code review -------------------------------------------------------

def test_pieces_fall_in_real_time_when_the_loop_runs(game):
    before = min(rows(game.active_cells()))
    with pytest.raises(TimeoutError):
        asyncio.run(asyncio.wait_for(game.app.run(), timeout=1.0))
    # 1 s at 300 ms per row is ~3 rows; frame CPU time alone would be far less
    assert min(rows(game.active_cells())) - before >= 2
