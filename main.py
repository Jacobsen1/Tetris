#!/usr/bin/env python3
import asyncio
import sys

import pygame as pg

from Fig import EMPTY_COLOR
from Figures import Figures
from game import Game
import hub as game_hub
import settings

FALL_INTERVAL_MS = 300       # level 1
FALL_SPEEDUP_MS = 25         # faster per level ...
MIN_FALL_INTERVAL_MS = 50    # ... down to this floor
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
OVERLAY_ALPHA = 170

PAUSE_KEYS = (pg.K_p, pg.K_ESCAPE)
RESTART_KEYS = (pg.K_r, pg.K_RETURN, pg.K_KP_ENTER)


def fall_interval_ms(level):
    """Milliseconds between automatic one-row drops at ``level`` (1-based)."""
    return max(MIN_FALL_INTERVAL_MS, FALL_INTERVAL_MS - FALL_SPEEDUP_MS * (level - 1))


def in_browser():
    """True when running as WebAssembly via pygbag (e.g. in the game hub iframe)."""
    return sys.platform == "emscripten"


class TetrisApp:
    """Owns the window, the game state and the main loop.

    The loop is split into ``step()`` so the game can be driven frame by
    frame (e.g. from UI tests running with ``SDL_VIDEODRIVER=dummy``).
    """

    def __init__(self, rng=None, hub=None) -> None:
        pg.init()
        # the game hub around the iframe in the browser; a no-op on the desktop
        self.hub = hub or game_hub.connect()

        self.main_screen = pg.display.set_mode(settings.WINDOW_SIZE)
        pg.display.set_caption("Tetris")
        side = settings.WINDOW_WIDTH - settings.GAME_WIDTH
        self.game_screen = pg.surface.Surface(settings.GAME_SIZE)
        self.next_fig_screen = pg.surface.Surface((side, side))
        self.score_screen = pg.surface.Surface((side, side))
        self.level_screen = pg.surface.Surface((side, side))
        self.overlay = pg.surface.Surface(settings.GAME_SIZE)
        self.overlay.fill(BLACK)
        self.overlay.set_alpha(OVERLAY_ALPHA)

        self.myfont = pg.font.SysFont('Roboto', 30)
        self.score_font = pg.font.SysFont('Roboto', 45)
        # (rendered title, x position centring it in its side panel)
        self.next_fig_title = self._panel_title('Next Figure', side)
        self.score_title = self._panel_title('Score', side)
        self.level_title = self._panel_title('Level', side)
        # overlay texts rendered once, not every frame while paused / lost
        self.paused_text = self._render_lines("Paused", "P / Esc to resume")
        self.game_over_text = self._render_lines("Game Over", "R / Enter for a new game")

        self.figures = Figures(rng)
        self.clock = pg.time.Clock()
        self.new_game()

    def new_game(self):
        settings.init()
        self.game = Game(settings)
        self.x, self.y, self.fig_mat = self.new_figure()
        self.fall_time = 0
        self.paused_by_hub = False
        self.loss_reported = False
        self.hub.game_started()

    @property
    def state(self):
        return settings.GAME_STATE.CURRENT

    @state.setter
    def state(self, value):
        settings.GAME_STATE.CURRENT = value

    def new_figure(self):
        self.game.set_new_color()
        x, y, fig_mat = self.figures.select_figure()
        if not self.game.fits(x, y, fig_mat):  # no room for the new piece
            self.state = settings.GAME_STATE.LOST
        self.game.set_figure(x, y, fig_mat)
        return x, y, fig_mat

    def check_events(self, event):
        game, x, y, fig_mat = self.game, self.x, self.y, self.fig_mat
        if event.key == pg.K_LEFT and game.check_collision(x, y, fig_mat, "LEFT"):
            pg.key.set_repeat(400, 75)
            x, y = game.update_fig(x, y, fig_mat, "LEFT")
        elif event.key == pg.K_RIGHT and game.check_collision(x, y, fig_mat, "RIGHT"):
            pg.key.set_repeat(400, 75)
            x, y = game.update_fig(x, y, fig_mat, "RIGHT")
        elif event.key == pg.K_DOWN and game.check_collision(x, y, fig_mat):
            pg.key.set_repeat(1, 50)
            x, y = game.update_fig(x, y, fig_mat, "DOWN")
        elif event.key == pg.K_UP and game.check_collision(x, y, self.figures.get_next_fig_mat(), "ROTATE"):
            pg.key.set_repeat(0)
            new_mat = self.figures.rotate()
            game.rotate(x, y, fig_mat, new_mat)
            fig_mat = new_mat
        elif event.key == pg.K_SPACE:
            game.handle_space_event(x, y, fig_mat)
            x, y, fig_mat = self.new_figure()

        self.x, self.y, self.fig_mat = x, y, fig_mat

    def handle_key(self, event):
        states = settings.GAME_STATE
        if self.state == states.PLAYING:
            if event.key in PAUSE_KEYS:
                self.state = states.PAUSED
            else:
                self.check_events(event)
        elif self.state == states.PAUSED:
            if event.key in PAUSE_KEYS:
                self.state = states.PLAYING
                self.paused_by_hub = False
        elif self.state == states.LOST and event.key in RESTART_KEYS:
            self.report_loss()  # before the new game, in case both came in one frame
            self.new_game()

    def handle_hub_message(self, message):
        """hub:pause pauses a running game; hub:resume resumes it unless the player paused it."""
        states = settings.GAME_STATE
        if message.get("type") == "hub:pause" and self.state == states.PLAYING:
            self.state = states.PAUSED
            self.paused_by_hub = True
        elif message.get("type") == "hub:resume" and self.paused_by_hub:
            self.state = states.PLAYING
            self.paused_by_hub = False

    def report_loss(self):
        """Send the hub the final score, once per lost game."""
        if self.state == settings.GAME_STATE.LOST and not self.loss_reported:
            self.loss_reported = True
            self.hub.game_over(settings.SCORE)

    def _panel_title(self, text, panel_width):
        return self.myfont.render(text, True, WHITE), panel_width / 2 - self.myfont.size(text)[0] / 2

    @staticmethod
    def _draw_panel(surface, title):
        """Draw a side panel's frame and its centred title."""
        pg.draw.rect(surface, EMPTY_COLOR, [(0, 0), surface.get_size()], 2, 3)
        text, x = title
        surface.blit(text, (x, 15))

    def _draw_value_panel(self, surface, title, value):
        """Side panel with a title and a big centred number."""
        self._draw_panel(surface, title)
        text = str(value)
        text_w, text_h = self.score_font.size(text)
        panel_w, panel_h = surface.get_size()
        surface.blit(self.score_font.render(text, True, EMPTY_COLOR),
                     (panel_w / 2 - text_w / 2, panel_h / 2 - text_h / 2))

    def _render_lines(self, *lines):
        return [self.myfont.render(line, True, WHITE) for line in lines]

    def _draw_overlay(self, rendered_lines):
        """Dim the board and centre pre-rendered text lines on it (pause / game over)."""
        self.game_screen.blit(self.overlay, (0, 0))
        w, h = self.game_screen.get_size()
        line_h = self.myfont.get_linesize()
        top = h / 2 - line_h * len(rendered_lines) / 2
        for i, text in enumerate(rendered_lines):
            self.game_screen.blit(text, (w / 2 - text.get_width() / 2, top + i * line_h))

    def draw(self):
        for surface in (self.game_screen, self.next_fig_screen, self.score_screen, self.level_screen):
            surface.fill(BLACK)
        self.game.draw(self.game_screen)
        self.game.draw_outlines(self.x, self.y, self.fig_mat)
        if self.state == settings.GAME_STATE.PAUSED:
            self._draw_overlay(self.paused_text)
        elif self.state == settings.GAME_STATE.LOST:
            self._draw_overlay(self.game_over_text)
        self.game.draw_next_fig(self.next_fig_screen, self.figures.get_next_fig())
        self._draw_panel(self.next_fig_screen, self.next_fig_title)
        self._draw_value_panel(self.score_screen, self.score_title, settings.SCORE)
        self._draw_value_panel(self.level_screen, self.level_title, self.game.level)

        side = self.score_screen.get_height()
        self.main_screen.blit(self.game_screen, (0, 0))
        self.main_screen.blit(self.next_fig_screen, (settings.GAME_WIDTH, 0))
        self.main_screen.blit(self.score_screen, (settings.GAME_WIDTH, side))
        self.main_screen.blit(self.level_screen, (settings.GAME_WIDTH, 2 * side))

        pg.display.flip()

    def step(self, dt_ms):
        """Advance the game by one frame that took ``dt_ms`` milliseconds."""
        states = settings.GAME_STATE
        # first, so a hub:pause stops this frame's gravity too
        for message in self.hub.take():
            self.handle_hub_message(message)

        if self.state == states.PLAYING:
            self.fall_time += dt_ms
            if self.fall_time >= fall_interval_ms(self.game.level):
                self.fall_time = 0
                self.x, self.y = self.game.update_fig(self.x, self.y, self.fig_mat, "DOWN")

        for event in pg.event.get():
            # In the browser there is no window to close: never end the loop there.
            if event.type == pg.QUIT and not in_browser():
                self.state = states.QUIT
            elif event.type == pg.KEYDOWN:
                self.handle_key(event)

        # SELECTING NEW FIGURE WHEN COLLISION IS DETECTED
        if self.state == states.PLAYING and not self.game.check_collision(self.x, self.y, self.fig_mat):
            self.x, self.y, self.fig_mat = self.new_figure()
            self.fall_time = 0

        self.report_loss()
        self.draw()

    async def run(self):
        # Async so pygbag (WebAssembly) can hand control back to the browser
        # every frame; on the desktop asyncio.run() drives it the same way.
        while self.state != settings.GAME_STATE.QUIT:
            # tick() returns the real time since the last frame, including its wait
            self.step(self.clock.tick(60))
            await asyncio.sleep(0)
        pg.quit()


def main():
    asyncio.run(TetrisApp().run())


if __name__ == "__main__":
    main()
