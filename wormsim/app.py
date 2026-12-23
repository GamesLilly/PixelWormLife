"""Pygame-ce presentation layer for PixelWormLife."""

from __future__ import annotations

import sys

import pygame

from .core import DEFAULT_WORLD_HEIGHT, DEFAULT_WORLD_WIDTH, WormColony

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
LIST_VISIBLE_ROWS = 4
LIST_ROW_HEIGHT = 23

ADD_BUTTON_RECT = pygame.Rect(PANEL_X, 18, PANEL_WIDTH, 42)
LIST_RECT = pygame.Rect(PANEL_X + 12, WORLD_Y + 78, PANEL_WIDTH - 24,
                        LIST_VISIBLE_ROWS * LIST_ROW_HEIGHT)

COLORS = {
    "background": (9, 14, 20),
    "panel": (17, 25, 34),
    "border": (42, 57, 70),
    "text": (228, 237, 244),
    "muted": (133, 151, 165),
    "green": (83, 226, 155),
    "green_dark": (25, 67, 51),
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


def _render_world(world, surface: pygame.Surface,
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


def _draw_add_button(screen: pygame.Surface, font: pygame.font.Font,
                     hovered: bool) -> None:
    color = (38, 103, 74) if hovered else COLORS["green_dark"]
    pygame.draw.rect(screen, color, ADD_BUTTON_RECT, border_radius=8)
    pygame.draw.rect(screen, COLORS["green"], ADD_BUTTON_RECT, width=1, border_radius=8)
    label = font.render("+  ADD WORM", True, COLORS["text"])
    screen.blit(label, label.get_rect(center=ADD_BUTTON_RECT.center))


def _draw_worm_list(screen: pygame.Surface, colony, scroll: int,
                    font: pygame.font.Font) -> None:
    header_y = WORLD_Y + 56
    _draw_text(screen, font, f"WORMS  ·  {len(colony.worlds)}", COLORS["muted"],
               (PANEL_X + 16, header_y))

    old_clip = screen.get_clip()
    screen.set_clip(LIST_RECT)
    for visible_row in range(LIST_VISIBLE_ROWS):
        world_index = scroll + visible_row
        if world_index >= len(colony.worlds):
            break
        row = pygame.Rect(LIST_RECT.x, LIST_RECT.y + visible_row * LIST_ROW_HEIGHT,
                          LIST_RECT.width, LIST_ROW_HEIGHT - 2)
        world = colony.worlds[world_index]
        selected = world_index == colony.selected_index
        if selected:
            pygame.draw.rect(screen, COLORS["green_dark"], row, border_radius=4)
        state = "ALIVE" if world.worm.alive else "DEAD"
        state_color = COLORS["green"] if world.worm.alive else COLORS["red"]
        label = f"WORM {world_index + 1:02d}   {world.worm.length:>4}px"
        _draw_text(screen, font, label,
                   COLORS["text"] if selected else COLORS["muted"],
                   (row.x + 7, row.y + 2))
        state_surface = font.render(state, True, state_color)
        screen.blit(state_surface, (row.right - state_surface.get_width() - 7, row.y + 2))
    screen.set_clip(old_clip)

    if len(colony.worlds) > LIST_VISIBLE_ROWS:
        _draw_text(screen, font, "Mouse wheel to scroll worm list",
                   COLORS["muted"], (PANEL_X + 16, LIST_RECT.bottom + 3))


def _draw_hud(screen: pygame.Surface, colony, paused: bool, speed: int,
              scroll: int, title_font: pygame.font.Font,
              heading_font: pygame.font.Font, body_font: pygame.font.Font,
              small_font: pygame.font.Font) -> None:
    world = colony.selected_world
    worm = world.worm
    _draw_text(screen, title_font, "PIXEL WORM LIFE", COLORS["text"], (WORLD_X, 18))
    _draw_text(screen, small_font, "AUTONOMOUS PIXEL ECOSYSTEM  /  BUILD 0.2", COLORS["muted"],
               (WORLD_X + 250, 27))
    _draw_add_button(screen, body_font, ADD_BUTTON_RECT.collidepoint(pygame.mouse.get_pos()))

    panel = pygame.Rect(PANEL_X, WORLD_Y, PANEL_WIDTH, WORLD_PIXEL_HEIGHT)
    y = _draw_panel(screen, panel,
                    f"WORLD {colony.selected_index + 1:02d}", heading_font)
    _draw_worm_list(screen, colony, scroll, small_font)

    status_y = WORLD_Y + 198
    status = "PAUSED" if paused else ("ALIVE" if worm.alive else "LIFE ENDED")
    status_color = COLORS["muted"] if paused else (
        COLORS["green"] if worm.alive else COLORS["red"]
    )
    _draw_text(screen, small_font, "STATUS", COLORS["muted"],
               (PANEL_X + 16, status_y))
    _draw_text(screen, heading_font, status, status_color,
               (PANEL_X + 84, status_y - 4))

    stats_y = WORLD_Y + 231
    stats = (
        ("BODY LENGTH", f"{worm.length:,} px"),
        ("ENERGY", f"{worm.energy:,}"),
        ("FOOD EATEN", f"{worm.food_eaten:,}"),
        ("FOOD ON PLANE", f"{world.food_count:,}"),
        ("WORLD TICKS", f"{world.tick:,}"),
        ("SIMULATION SPEED", f"{speed}x"),
    )
    for label, value in stats:
        _draw_text(screen, small_font, label, COLORS["muted"],
                   (PANEL_X + 16, stats_y))
        value_surface = body_font.render(value, True, COLORS["text"])
        screen.blit(value_surface,
                    (PANEL_X + PANEL_WIDTH - 16 - value_surface.get_width(), stats_y + 14))
        stats_y += 34

    divider_y = WORLD_Y + 447
    pygame.draw.line(screen, COLORS["border"], (PANEL_X + 16, divider_y),
                     (PANEL_X + PANEL_WIDTH - 16, divider_y), 1)
    controls_y = divider_y + 12
    _draw_text(screen, heading_font, "CONTROLS", COLORS["text"],
               (PANEL_X + 16, controls_y))
    controls_y += 29
    controls = (
        ("SPACE", "Pause / resume all"),
        ("+ / -", "Simulation speed"),
        ("R", "Restart selected"),
        ("ESC", "Exit"),
    )
    for key, description in controls:
        _draw_text(screen, small_font, key, COLORS["green"],
                   (PANEL_X + 16, controls_y))
        _draw_text(screen, small_font, description, COLORS["muted"],
                   (PANEL_X + 82, controls_y))
        controls_y += 24


def main() -> None:
    pygame.init()
    pygame.display.set_caption("PixelWormLife")
    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
    clock = pygame.time.Clock()

    title_font = pygame.font.Font(None, 38)
    heading_font = pygame.font.Font(None, 28)
    body_font = pygame.font.Font(None, 23)
    small_font = pygame.font.Font(None, 18)

    world_surface = pygame.Surface((WORLD_WIDTH, WORLD_HEIGHT))
    scaled_surface = pygame.Surface((WORLD_PIXEL_WIDTH, WORLD_PIXEL_HEIGHT))
    colony = WormColony(seed=1)
    paused = False
    speed_index = 0
    accumulator = 0.0
    world_scroll = 0
    running = True

    while running:
        delta_seconds = min(clock.tick(60) / 1000.0, 0.2)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.MOUSEBUTTONDOWN:
                if event.button == 1:
                    if ADD_BUTTON_RECT.collidepoint(event.pos):
                        colony.add_worm()
                        world_scroll = max(0, len(colony.worlds) - LIST_VISIBLE_ROWS)
                        accumulator = 0.0
                    elif LIST_RECT.collidepoint(event.pos):
                        row = (event.pos[1] - LIST_RECT.y) // LIST_ROW_HEIGHT
                        selected = world_scroll + row
                        if 0 <= selected < len(colony.worlds):
                            colony.select(selected)
                elif event.button == 4 and LIST_RECT.collidepoint(event.pos):
                    world_scroll = max(0, world_scroll - 1)
                elif event.button == 5 and LIST_RECT.collidepoint(event.pos):
                    world_scroll = min(
                        max(0, len(colony.worlds) - LIST_VISIBLE_ROWS),
                        world_scroll + 1,
                    )
            elif event.type == pygame.MOUSEWHEEL:
                mouse_position = getattr(event, "pos", pygame.mouse.get_pos())
                if LIST_RECT.collidepoint(mouse_position):
                    world_scroll = max(
                        0,
                        min(max(0, len(colony.worlds) - LIST_VISIBLE_ROWS),
                            world_scroll - event.y),
                    )
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_SPACE:
                    paused = not paused
                elif event.key == pygame.K_r:
                    colony.reset_selected()
                    accumulator = 0.0
                elif event.key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
                    speed_index = min(speed_index + 1, len(SPEED_LEVELS) - 1)
                elif event.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                    speed_index = max(speed_index - 1, 0)
                elif event.key == pygame.K_TAB:
                    colony.select((colony.selected_index + 1) % len(colony.worlds))
                    world_scroll = min(
                        max(0, len(colony.worlds) - LIST_VISIBLE_ROWS),
                        max(0, colony.selected_index - LIST_VISIBLE_ROWS + 1),
                    )

        speed = SPEED_LEVELS[speed_index]
        if not paused:
            accumulator += delta_seconds * BASE_TICKS_PER_SECOND * speed
            steps = min(int(accumulator), 240)
            if steps:
                colony.step(steps)
                accumulator -= steps

        screen.fill(COLORS["background"])
        pygame.draw.rect(screen, COLORS["border"],
                         (WORLD_X - 1, WORLD_Y - 1, WORLD_PIXEL_WIDTH + 2,
                          WORLD_PIXEL_HEIGHT + 2), width=1, border_radius=2)
        _render_world(colony.selected_world, world_surface, scaled_surface)
        screen.blit(scaled_surface, (WORLD_X, WORLD_Y))
        _draw_hud(screen, colony, paused, speed, world_scroll,
                  title_font, heading_font, body_font, small_font)
        pygame.display.flip()

    pygame.quit()
    sys.exit(0)
