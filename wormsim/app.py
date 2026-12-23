"""Pygame-ce presentation layer for PixelWormLife."""

from __future__ import annotations

import sys

import pygame

from .core import DEFAULT_WORLD_HEIGHT, DEFAULT_WORLD_WIDTH, WormWorld

WORLD_WIDTH = DEFAULT_WORLD_WIDTH
WORLD_HEIGHT = DEFAULT_WORLD_HEIGHT
PIXEL_SCALE = 4
WORLD_X = 20
WORLD_Y = 86
WORLD_PIXEL_WIDTH = WORLD_WIDTH * PIXEL_SCALE
WORLD_PIXEL_HEIGHT = WORLD_HEIGHT * PIXEL_SCALE
PANEL_X = WORLD_X + WORLD_PIXEL_WIDTH + 28
PANEL_WIDTH = 250
WINDOW_WIDTH = PANEL_X + PANEL_WIDTH + 20
WINDOW_HEIGHT = WORLD_Y + WORLD_PIXEL_HEIGHT + 28
BASE_TICKS_PER_SECOND = 18
SPEED_LEVELS = (1, 2, 4, 8, 16)

COLORS = {
    "background": (9, 14, 20),
    "panel": (17, 25, 34),
    "border": (42, 57, 70),
    "text": (228, 237, 244),
    "muted": (133, 151, 165),
    "green": (83, 226, 155),
    "food": (255, 190, 74),
    "red": (245, 104, 104),
    "world": (5, 10, 15),
}


def _draw_text(surface: pygame.Surface, font: pygame.font.Font, text: str,
               color: tuple[int, int, int], position: tuple[int, int]) -> None:
    surface.blit(font.render(text, True, color), position)


def _draw_panel(surface: pygame.Surface, rect: pygame.Rect, title: str,
                title_font: pygame.font.Font) -> int:
    pygame.draw.rect(surface, COLORS["panel"], rect, border_radius=10)
    pygame.draw.rect(surface, COLORS["border"], rect, width=1, border_radius=10)
    _draw_text(surface, title_font, title, COLORS["text"], (rect.x + 16, rect.y + 14))
    return rect.y + 54


def _render_world(world: WormWorld, surface: pygame.Surface,
                  scaled_surface: pygame.Surface) -> None:
    surface.fill(COLORS["world"])
    for index in world.food_positions:
        x = index % world.width
        y = index // world.width
        surface.set_at((x, y), COLORS["food"])

    worm = world.worm
    # Draw tail first so that the head remains visually distinct.
    for offset in range(worm.length - 1, -1, -1):
        index = worm.body.segment_from_head(offset)
        x = index % world.width
        y = index // world.width
        if offset == 0:
            color = (224, 255, 237)
        else:
            shade = max(0, 90 - min(offset, 90))
            color = (48 + shade // 3, 174 + shade // 2, 119 + shade // 4)
        surface.set_at((x, y), color)

    pygame.transform.scale(surface, scaled_surface.get_size(), scaled_surface)


def _draw_hud(screen: pygame.Surface, world: WormWorld, paused: bool,
              speed: int, title_font: pygame.font.Font,
              heading_font: pygame.font.Font, body_font: pygame.font.Font,
              small_font: pygame.font.Font) -> None:
    worm = world.worm
    _draw_text(screen, title_font, "PIXEL WORM LIFE", COLORS["text"], (WORLD_X, 18))
    _draw_text(screen, small_font, "AUTONOMOUS PIXEL ECOSYSTEM  /  BUILD 0.1", COLORS["muted"],
               (WORLD_X + 250, 27))

    panel = pygame.Rect(PANEL_X, WORLD_Y, PANEL_WIDTH, WORLD_PIXEL_HEIGHT)
    y = _draw_panel(screen, panel, "WORLD 01", heading_font)
    status = "PAUSED" if paused else ("ALIVE" if worm.alive else "LIFE ENDED")
    status_color = COLORS["muted"] if paused else (COLORS["green"] if worm.alive else COLORS["red"])
    _draw_text(screen, small_font, "STATUS", COLORS["muted"], (PANEL_X + 16, y))
    _draw_text(screen, heading_font, status, status_color, (PANEL_X + 16, y + 20))
    y += 72

    stats = (
        ("BODY LENGTH", f"{worm.length:,} px"),
        ("ENERGY", f"{worm.energy:,}"),
        ("FOOD EATEN", f"{worm.food_eaten:,}"),
        ("FOOD ON PLANE", f"{world.food_count:,}"),
        ("WORLD TICKS", f"{world.tick:,}"),
        ("SIMULATION SPEED", f"{speed}x"),
    )
    for label, value in stats:
        _draw_text(screen, small_font, label, COLORS["muted"], (PANEL_X + 16, y))
        value_surface = body_font.render(value, True, COLORS["text"])
        screen.blit(value_surface, (PANEL_X + PANEL_WIDTH - 16 - value_surface.get_width(), y + 18))
        y += 62

    y += 2
    pygame.draw.line(screen, COLORS["border"], (PANEL_X + 16, y),
                     (PANEL_X + PANEL_WIDTH - 16, y), 1)
    y += 18
    _draw_text(screen, heading_font, "CONTROLS", COLORS["text"], (PANEL_X + 16, y))
    y += 38
    controls = (
        ("SPACE", "Pause / resume"),
        ("+ / -", "Simulation speed"),
        ("R", "Restart this world"),
        ("ESC", "Exit"),
    )
    for key, description in controls:
        _draw_text(screen, small_font, key, COLORS["green"], (PANEL_X + 16, y))
        _draw_text(screen, small_font, description, COLORS["muted"], (PANEL_X + 82, y))
        y += 31

    y += 12
    pygame.draw.line(screen, COLORS["border"], (PANEL_X + 16, y),
                     (PANEL_X + PANEL_WIDTH - 16, y), 1)
    y += 17
    _draw_text(screen, small_font, "ONE WORM / ONE PRIVATE PLANE", COLORS["muted"],
               (PANEL_X + 16, y))
    _draw_text(screen, small_font, "INTEGER GRID  ·  4 DIRECTIONS", COLORS["muted"],
               (PANEL_X + 16, y + 24))


def main() -> None:
    pygame.init()
    pygame.display.set_caption("PixelWormLife")
    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
    clock = pygame.time.Clock()

    # Default pygame font avoids external font-file dependencies.
    title_font = pygame.font.Font(None, 38)
    heading_font = pygame.font.Font(None, 28)
    body_font = pygame.font.Font(None, 23)
    small_font = pygame.font.Font(None, 19)

    world_surface = pygame.Surface((WORLD_WIDTH, WORLD_HEIGHT))
    scaled_surface = pygame.Surface((WORLD_PIXEL_WIDTH, WORLD_PIXEL_HEIGHT))
    world = WormWorld(seed=1)
    paused = False
    speed_index = 0
    accumulator = 0.0
    next_seed = 2
    running = True

    while running:
        delta_seconds = min(clock.tick(60) / 1000.0, 0.2)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_SPACE:
                    paused = not paused
                elif event.key == pygame.K_r:
                    world = WormWorld(seed=next_seed)
                    next_seed += 1
                    accumulator = 0.0
                elif event.key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
                    speed_index = min(speed_index + 1, len(SPEED_LEVELS) - 1)
                elif event.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                    speed_index = max(speed_index - 1, 0)

        speed = SPEED_LEVELS[speed_index]
        if not paused and world.worm.alive:
            accumulator += delta_seconds * BASE_TICKS_PER_SECOND * speed
            # Bound catch-up work after a window stall so the UI remains usable.
            steps = min(int(accumulator), 240)
            if steps:
                world.step(steps)
                accumulator -= steps

        screen.fill(COLORS["background"])
        pygame.draw.rect(screen, COLORS["border"],
                         (WORLD_X - 1, WORLD_Y - 1, WORLD_PIXEL_WIDTH + 2,
                          WORLD_PIXEL_HEIGHT + 2), width=1, border_radius=2)
        _render_world(world, world_surface, scaled_surface)
        screen.blit(scaled_surface, (WORLD_X, WORLD_Y))
        _draw_hud(screen, world, paused, speed, title_font, heading_font,
                  body_font, small_font)
        pygame.display.flip()

    pygame.quit()
    sys.exit(0)
