"""Pygame-ce presentation layer for PixelWormLife."""

from __future__ import annotations

import colorsys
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
PANEL_X = WORLD_X + WORLD_PIXEL_WIDTH + 24
PANEL_WIDTH = 274
WINDOW_WIDTH = PANEL_X + PANEL_WIDTH + 20
WINDOW_HEIGHT = WORLD_Y + WORLD_PIXEL_HEIGHT + 28
BASE_TICKS_PER_SECOND = 18
SPEED_LEVELS = (1, 2, 4, 8, 16, 32, 64, 128)
# 128x requests 38.4 ticks per frame at the 60 FPS target; 48 leaves modest headroom.
MAX_STEPS_PER_FRAME = 48
MAX_ACCUMULATED_TICKS = MAX_STEPS_PER_FRAME * 3
DEATH_LAYER_DARKEN_PERCENT = 10

TABLE_X = PANEL_X + 12
TABLE_WIDTH = PANEL_WIDTH - 24
TABLE_SCROLLBAR_WIDTH = 7
TABLE_SCROLLBAR_GAP = 3
TABLE_CONTENT_WIDTH = TABLE_WIDTH - TABLE_SCROLLBAR_WIDTH - TABLE_SCROLLBAR_GAP
TABLE_HEADER_Y = WORLD_Y + 102
TABLE_ROW_Y = TABLE_HEADER_Y + 25
TABLE_ROW_HEIGHT = 23
TABLE_VISIBLE_ROWS = 16
TABLE_HEIGHT = TABLE_ROW_HEIGHT * TABLE_VISIBLE_ROWS
TABLE_RECT = pygame.Rect(
    TABLE_X,
    TABLE_ROW_Y,
    TABLE_CONTENT_WIDTH,
    TABLE_HEIGHT,
)
TABLE_SCROLLBAR_RECT = pygame.Rect(
    TABLE_X + TABLE_CONTENT_WIDTH + TABLE_SCROLLBAR_GAP,
    TABLE_ROW_Y,
    TABLE_SCROLLBAR_WIDTH,
    TABLE_HEIGHT,
)
TABLE_INTERACTION_RECT = pygame.Rect(
    TABLE_X, TABLE_ROW_Y, TABLE_WIDTH, TABLE_HEIGHT
)
_OTHER_COLUMN_WIDTH = (TABLE_CONTENT_WIDTH - 62) // 4
COLUMN_WIDTHS = (62, _OTHER_COLUMN_WIDTH, _OTHER_COLUMN_WIDTH,
                 _OTHER_COLUMN_WIDTH, TABLE_CONTENT_WIDTH - 62 - 3 * _OTHER_COLUMN_WIDTH)
COLUMN_TITLES = ("WORM", "LEN", "FOOD", "ENERGY", "AGE")

ACTION_BUTTON_GAP = 8
ACTION_BUTTON_WIDTH = (PANEL_WIDTH - ACTION_BUTTON_GAP) // 2
ADD_BUTTON_RECT = pygame.Rect(PANEL_X, 18, ACTION_BUTTON_WIDTH, 42)
REMOVE_BUTTON_RECT = pygame.Rect(
    PANEL_X + ACTION_BUTTON_WIDTH + ACTION_BUTTON_GAP,
    18,
    PANEL_WIDTH - ACTION_BUTTON_WIDTH - ACTION_BUTTON_GAP,
    42,
)

COLORS = {
    "background": (9, 14, 20),
    "panel": (17, 25, 34),
    "border": (42, 57, 70),
    "grid": (54, 69, 82),
    "header": (31, 44, 56),
    "row_a": (14, 22, 30),
    "row_b": (20, 29, 38),
    "selected": (37, 63, 60),
    "text": (228, 237, 244),
    "muted": (133, 151, 165),
    "green": (83, 226, 155),
    "green_dark": (25, 67, 51),
    "food": (255, 190, 74),
    "world": (5, 10, 15),
}


def _worm_color(worm_id: int) -> tuple[int, int, int]:
    """Generate a stable, distinguishable display color for each worm ID."""
    hue = (worm_id * 0.618033988749895) % 1.0
    red, green, blue = colorsys.hsv_to_rgb(hue, 0.76, 0.96)
    return int(red * 255), int(green * 255), int(blue * 255)


def _food_color(color: tuple[int, int, int]) -> tuple[int, int, int]:
    return tuple(channel + (255 - channel) // 2 for channel in color)


def _draw_text(surface: pygame.Surface, font: pygame.font.Font, text: str,
               color: tuple[int, int, int], position: tuple[int, int]) -> None:
    surface.blit(font.render(text, True, color), position)


def _draw_add_button(screen: pygame.Surface, font: pygame.font.Font,
                     hovered: bool) -> None:
    color = (38, 103, 74) if hovered else COLORS["green_dark"]
    pygame.draw.rect(screen, color, ADD_BUTTON_RECT, border_radius=8)
    pygame.draw.rect(screen, COLORS["green"], ADD_BUTTON_RECT, width=1, border_radius=8)
    label = font.render("+ ADD WORM", True, COLORS["text"])
    screen.blit(label, label.get_rect(center=ADD_BUTTON_RECT.center))


def _draw_remove_button(
    screen: pygame.Surface,
    font: pygame.font.Font,
    hovered: bool,
    enabled: bool,
) -> None:
    if enabled:
        fill = (91, 58, 54) if hovered else (63, 43, 42)
        border = (207, 126, 112)
        text_color = COLORS["text"]
    else:
        fill = COLORS["panel"]
        border = COLORS["border"]
        text_color = COLORS["muted"]
    pygame.draw.rect(screen, fill, REMOVE_BUTTON_RECT, border_radius=8)
    pygame.draw.rect(screen, border, REMOVE_BUTTON_RECT, width=1, border_radius=8)
    label = font.render("- DISABLE", True, text_color)
    screen.blit(label, label.get_rect(center=REMOVE_BUTTON_RECT.center))


def _max_table_scroll(total: int) -> int:
    return max(0, total - TABLE_VISIBLE_ROWS)


def _scrollbar_thumb_rect(total: int, scroll: int) -> pygame.Rect:
    track = TABLE_SCROLLBAR_RECT
    if total <= TABLE_VISIBLE_ROWS:
        return track.copy()
    thumb_height = max(24, track.height * TABLE_VISIBLE_ROWS // total)
    thumb_height = min(track.height, thumb_height)
    travel = track.height - thumb_height
    max_scroll = _max_table_scroll(total)
    thumb_y = track.y + round(travel * min(max(scroll, 0), max_scroll) / max_scroll)
    return pygame.Rect(track.x, thumb_y, track.width, thumb_height)


def _scroll_from_pointer(pointer_y: int, drag_offset: int, total: int) -> int:
    if total <= TABLE_VISIBLE_ROWS:
        return 0
    thumb = _scrollbar_thumb_rect(total, 0)
    travel = TABLE_SCROLLBAR_RECT.height - thumb.height
    if travel <= 0:
        return 0
    thumb_y = min(
        TABLE_SCROLLBAR_RECT.bottom - thumb.height,
        max(TABLE_SCROLLBAR_RECT.y, pointer_y - drag_offset),
    )
    fraction = (thumb_y - TABLE_SCROLLBAR_RECT.y) / travel
    return round(_max_table_scroll(total) * fraction)


def _selected_record_index(colony: WormColony) -> int:
    """Return the row index in the newest-first table ordering."""
    selected_id = colony.worm_ids[colony.selected_index]
    record_index = next(
        index for index, record in enumerate(colony.records)
        if int(record["worm_id"]) == selected_id
    )
    return len(colony.records) - 1 - record_index


def _scroll_to_show_record(scroll: int, row_index: int, total: int) -> int:
    """Adjust the table window only when the requested row is out of view."""
    if row_index < scroll:
        return row_index
    if row_index >= scroll + TABLE_VISIBLE_ROWS:
        return min(_max_table_scroll(total), row_index - TABLE_VISIBLE_ROWS + 1)
    return scroll


def _body_segment_color(
    color: tuple[int, int, int], offset_from_head: int
) -> tuple[int, int, int]:
    if offset_from_head == 0:
        return tuple(min(255, channel + 50) for channel in color)
    shade = 0.58 + 0.42 * (1 - min(offset_from_head, 100) / 100)
    return tuple(int(channel * shade) for channel in color)


def _bake_death_events(
    dead_layer: pygame.Surface,
    events: tuple[tuple[int, tuple[int, ...]], ...],
) -> None:
    """Merge newly deceased bodies into one persistent transparent image."""
    darkening_multiplier = round(
        (100 - DEATH_LAYER_DARKEN_PERCENT) * 255 / 100
    )
    for worm_id, body_head_to_tail in events:
        # Fade the accumulated trails before merging this newly deceased worm.
        # BLEND_RGB_MULT preserves each pixel's alpha channel.
        dead_layer.fill(
            (darkening_multiplier,) * 3,
            special_flags=pygame.BLEND_RGB_MULT,
        )
        color = _worm_color(worm_id)
        for offset in range(len(body_head_to_tail) - 1, -1, -1):
            index = body_head_to_tail[offset]
            point = (index % WORLD_WIDTH, index // WORLD_WIDTH)
            segment_color = _body_segment_color(color, offset)
            # One RGBA pixel per grid cell; later deaths replace overlapping pixels.
            dead_layer.set_at(point, (*segment_color, 190))


def _render_all_worlds(
    colony: WormColony,
    surface: pygame.Surface,
    scaled_surface: pygame.Surface,
    dead_layer: pygame.Surface,
) -> None:
    """Overlay every independent plane on the shared display grid.

    Worlds remain independent in simulation. This is only a visual projection:
    overlapping cells are drawn in worm-ID order, with each worm's own color.
    """
    surface.fill(COLORS["world"])
    surface.blit(dead_layer, (0, 0))

    # Food is drawn after the cached death image so active entities stay visible.
    for worm_id, world, active in zip(
        colony.worm_ids, colony.worlds, colony.active_flags
    ):
        if not active:
            continue
        color = _food_color(_worm_color(worm_id))
        for index in world.food_positions:
            surface.set_at((index % WORLD_WIDTH, index // WORLD_WIDTH), color)

    for worm_id, world, active in zip(
        colony.worm_ids, colony.worlds, colony.active_flags
    ):
        if not active:
            continue
        color = _worm_color(worm_id)
        for offset in range(world.worm.length - 1, -1, -1):
            index = world.worm.body.segment_from_head(offset)
            point = (index % WORLD_WIDTH, index // WORLD_WIDTH)
            surface.set_at(point, _body_segment_color(color, offset))

    pygame.transform.scale(surface, scaled_surface.get_size(), scaled_surface)


def _draw_statistics_table(
    screen: pygame.Surface,
    colony: WormColony,
    scroll: int,
    small_font: pygame.font.Font,
    header_font: pygame.font.Font,
    value_font: pygame.font.Font,
) -> None:
    total = len(colony.records)
    first_row = scroll + 1
    last_row = min(total, scroll + TABLE_VISIBLE_ROWS)
    selected_id = colony.worm_ids[colony.selected_index]

    _draw_text(screen, header_font, "POPULATION STATISTICS",
               COLORS["text"], (TABLE_X, WORLD_Y + 16))
    _draw_text(screen, small_font,
               f"ACTIVE  {colony.active_count}/{len(colony.worlds)}",
               COLORS["green"], (TABLE_X, WORLD_Y + 51))
    _draw_text(screen, small_font, f"DEATHS  {colony.death_count:,}",
               COLORS["muted"], (TABLE_X + 112, WORLD_Y + 51))
    _draw_text(screen, small_font, f"SHOWING  {first_row}-{last_row}",
               COLORS["muted"], (TABLE_X, WORLD_Y + 77))

    header_rect = pygame.Rect(TABLE_X, TABLE_HEADER_Y, TABLE_CONTENT_WIDTH, 25)
    pygame.draw.rect(screen, COLORS["header"], header_rect)
    pygame.draw.rect(screen, COLORS["grid"], header_rect, width=1)

    x = TABLE_X
    for index, title in enumerate(COLUMN_TITLES):
        _draw_text(screen, small_font, title, COLORS["text"], (x + 5, TABLE_HEADER_Y + 5))
        x += COLUMN_WIDTHS[index]
        if index < len(COLUMN_WIDTHS) - 1:
            pygame.draw.line(screen, COLORS["grid"], (x, TABLE_HEADER_Y),
                             (x, TABLE_HEADER_Y + 25), 1)

    old_clip = screen.get_clip()
    screen.set_clip(TABLE_RECT)
    for visible_row in range(TABLE_VISIBLE_ROWS):
        worm_index = scroll + visible_row
        if worm_index >= total:
            break
        record = colony.records[total - 1 - worm_index]
        worm_id = int(record["worm_id"])
        alive = bool(record["alive"])
        active = bool(record["active"])
        row_y = TABLE_ROW_Y + visible_row * TABLE_ROW_HEIGHT
        row_rect = pygame.Rect(TABLE_X, row_y, TABLE_CONTENT_WIDTH, TABLE_ROW_HEIGHT)
        if worm_id == selected_id:
            row_color = COLORS["selected"]
        else:
            row_color = COLORS["row_a"] if visible_row % 2 == 0 else COLORS["row_b"]
        pygame.draw.rect(screen, row_color, row_rect)

        age_seconds = int(record["survival_ticks"]) // BASE_TICKS_PER_SECOND
        age_text = f"{age_seconds // 60:02d}:{age_seconds % 60:02d}"
        values = (f"W{worm_id:03d}", f"{int(record['length']):,}",
                  f"{int(record['food_eaten']):,}", f"{int(record['energy']):,}",
                  age_text)
        is_currently_active = active and alive
        text_color = COLORS["text"] if is_currently_active else COLORS["muted"]
        x = TABLE_X
        for column, value in enumerate(values):
            if column == 0:
                dot_y = row_y + TABLE_ROW_HEIGHT // 2
                dot_color = _worm_color(worm_id) if is_currently_active else COLORS["muted"]
                pygame.draw.circle(screen, dot_color, (x + 9, dot_y), 4)
                shown_name = (
                    value if is_currently_active
                    else f"{value}†" if not alive
                    else f"{value}·"
                )
                _draw_text(screen, small_font, shown_name, text_color, (x + 17, row_y + 4))
            else:
                rendered = value_font.render(value, True, text_color)
                screen.blit(rendered, (x + COLUMN_WIDTHS[column] - rendered.get_width() - 5,
                                       row_y + 3))
            x += COLUMN_WIDTHS[column]

        pygame.draw.line(screen, COLORS["grid"],
                         (TABLE_X, row_y + TABLE_ROW_HEIGHT - 1),
                         (TABLE_X + TABLE_CONTENT_WIDTH, row_y + TABLE_ROW_HEIGHT - 1), 1)

    screen.set_clip(old_clip)

    # Spreadsheet-like vertical column separators continue through the rows.
    x = TABLE_X
    for width in COLUMN_WIDTHS[:-1]:
        x += width
        pygame.draw.line(screen, COLORS["grid"], (x, TABLE_ROW_Y),
                         (x, TABLE_RECT.bottom), 1)
    pygame.draw.rect(screen, COLORS["grid"], TABLE_RECT, width=1)

    # Visible proportional scrollbar; the thumb can be dragged or the track
    # can be clicked to jump to a position in the history.
    pygame.draw.rect(screen, COLORS["row_a"], TABLE_SCROLLBAR_RECT, border_radius=4)
    pygame.draw.rect(screen, COLORS["grid"], TABLE_SCROLLBAR_RECT, width=1, border_radius=4)
    thumb_rect = _scrollbar_thumb_rect(total, scroll)
    thumb_color = COLORS["green"] if total > TABLE_VISIBLE_ROWS else COLORS["muted"]
    pygame.draw.rect(screen, thumb_color, thumb_rect, border_radius=4)

    if total > TABLE_VISIBLE_ROWS:
        _draw_text(screen, small_font, "WHEEL  ·  DRAG BAR TO SCROLL",
                   COLORS["muted"], (TABLE_X, TABLE_RECT.bottom + 5))


def _draw_footer(
    screen: pygame.Surface,
    colony: WormColony,
    paused: bool,
    speed: int,
    heading_font: pygame.font.Font,
    small_font: pygame.font.Font,
) -> None:
    top = TABLE_RECT.bottom + (30 if len(colony.records) > TABLE_VISIBLE_ROWS else 16)
    pygame.draw.line(screen, COLORS["border"], (TABLE_X, top),
                     (TABLE_X + TABLE_CONTENT_WIDTH, top), 1)
    _draw_text(screen, heading_font, "SIMULATION", COLORS["text"], (TABLE_X, top + 12))
    state = "PAUSED" if paused else "RUNNING"
    state_color = COLORS["muted"] if paused else COLORS["green"]
    _draw_text(screen, small_font, state, state_color, (TABLE_X, top + 43))
    _draw_text(screen, small_font, f"SPEED  {speed}x", COLORS["muted"],
               (TABLE_X + 94, top + 43))
    _draw_text(screen, small_font, f"TICK  {colony.selected_world.tick:,}",
               COLORS["muted"], (TABLE_X + 170, top + 43))
    _draw_text(screen, small_font, "SPACE PAUSE   +/- SPEED (1-128x)",
               COLORS["muted"], (TABLE_X, top + 72))
    _draw_text(screen, small_font, "R REPLACE   - DISABLE SELECTED",
               COLORS["muted"], (TABLE_X, top + 91))


def main() -> None:
    pygame.init()
    pygame.display.set_caption("PixelWormLife")
    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
    clock = pygame.time.Clock()

    title_font = pygame.font.Font(None, 38)
    heading_font = pygame.font.Font(None, 25)
    body_font = pygame.font.Font(None, 23)
    value_font = pygame.font.Font(None, 18)
    small_font = pygame.font.Font(None, 17)

    world_surface = pygame.Surface((WORLD_WIDTH, WORLD_HEIGHT))
    scaled_surface = pygame.Surface((WORLD_PIXEL_WIDTH, WORLD_PIXEL_HEIGHT))
    dead_layer = pygame.Surface((WORLD_WIDTH, WORLD_HEIGHT), pygame.SRCALPHA, 32)
    dead_layer.fill((0, 0, 0, 0))
    colony = WormColony(seed=1)
    paused = False
    speed_index = 0
    accumulator = 0.0
    table_scroll = 0
    scroll_drag_offset: int | None = None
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
                        table_scroll = 0
                    elif REMOVE_BUTTON_RECT.collidepoint(event.pos):
                        if colony.remove_selected():
                            table_scroll = _scroll_to_show_record(
                                table_scroll,
                                _selected_record_index(colony),
                                len(colony.records),
                            )
                    elif TABLE_SCROLLBAR_RECT.collidepoint(event.pos):
                        thumb = _scrollbar_thumb_rect(len(colony.records), table_scroll)
                        if thumb.collidepoint(event.pos):
                            scroll_drag_offset = event.pos[1] - thumb.y
                        else:
                            scroll_drag_offset = thumb.height // 2
                            table_scroll = _scroll_from_pointer(
                                event.pos[1], scroll_drag_offset, len(colony.records)
                            )
                    elif TABLE_RECT.collidepoint(event.pos):
                        row = (event.pos[1] - TABLE_ROW_Y) // TABLE_ROW_HEIGHT
                        selected = table_scroll + row
                        if 0 <= selected < len(colony.records):
                            selected_record = colony.records[len(colony.records) - 1 - selected]
                            if bool(selected_record["alive"]) and bool(selected_record["active"]):
                                colony.select(colony.worm_ids.index(int(selected_record["worm_id"])))
                elif event.button == 4 and TABLE_INTERACTION_RECT.collidepoint(event.pos):
                    table_scroll = max(0, table_scroll - 1)
                elif event.button == 5 and TABLE_INTERACTION_RECT.collidepoint(event.pos):
                    table_scroll = min(
                        _max_table_scroll(len(colony.records)),
                        table_scroll + 1,
                    )
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                scroll_drag_offset = None
            elif event.type == pygame.MOUSEMOTION and scroll_drag_offset is not None:
                table_scroll = _scroll_from_pointer(
                    event.pos[1], scroll_drag_offset, len(colony.records)
                )
            elif event.type == pygame.MOUSEWHEEL:
                mouse_position = getattr(event, "pos", pygame.mouse.get_pos())
                if TABLE_INTERACTION_RECT.collidepoint(mouse_position):
                    table_scroll = max(
                        0,
                        min(
                            _max_table_scroll(len(colony.records)),
                            table_scroll - event.y,
                        ),
                    )
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_SPACE:
                    paused = not paused
                elif event.key == pygame.K_r:
                    colony.reset_selected()
                    table_scroll = 0
                elif event.key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
                    speed_index = min(speed_index + 1, len(SPEED_LEVELS) - 1)
                elif event.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                    speed_index = max(speed_index - 1, 0)
                elif event.key == pygame.K_TAB:
                    active_indices = colony.active_indices
                    current_position = active_indices.index(colony.selected_index)
                    next_index = active_indices[(current_position + 1) % len(active_indices)]
                    colony.select(next_index)
                    table_scroll = _scroll_to_show_record(
                        table_scroll,
                        _selected_record_index(colony),
                        len(colony.records),
                    )

        speed = SPEED_LEVELS[speed_index]
        if not paused:
            # Limit catch-up work so a slow simulation cannot monopolize the
            # render loop and make the window appear frozen.
            accumulator = min(
                accumulator + delta_seconds * BASE_TICKS_PER_SECOND * speed,
                MAX_ACCUMULATED_TICKS,
            )
            steps = min(int(accumulator), MAX_STEPS_PER_FRAME)
            if steps:
                colony.step(steps)
                _bake_death_events(dead_layer, colony.drain_death_events())
                accumulator -= steps

        screen.fill(COLORS["background"])
        pygame.draw.rect(screen, COLORS["border"],
                         (WORLD_X - 1, WORLD_Y - 1, WORLD_PIXEL_WIDTH + 2,
                          WORLD_PIXEL_HEIGHT + 2), width=1, border_radius=2)
        _render_all_worlds(colony, world_surface, scaled_surface, dead_layer)
        screen.blit(scaled_surface, (WORLD_X, WORLD_Y))

        _draw_text(screen, title_font, "PIXEL WORM LIFE", COLORS["text"], (WORLD_X, 18))
        _draw_text(screen, small_font, "MULTI-WORM PIXEL ECOSYSTEM  /  BUILD 0.3",
                   COLORS["muted"], (WORLD_X + 250, 27))
        mouse_position = pygame.mouse.get_pos()
        add_hovered = ADD_BUTTON_RECT.collidepoint(mouse_position)
        remove_hovered = REMOVE_BUTTON_RECT.collidepoint(mouse_position)
        _draw_add_button(screen, body_font, add_hovered)
        _draw_remove_button(
            screen, body_font, remove_hovered, colony.active_count > 1
        )

        panel = pygame.Rect(PANEL_X, WORLD_Y, PANEL_WIDTH, WORLD_PIXEL_HEIGHT)
        pygame.draw.rect(screen, COLORS["panel"], panel, border_radius=10)
        pygame.draw.rect(screen, COLORS["border"], panel, width=1, border_radius=10)
        _draw_statistics_table(screen, colony, table_scroll, small_font,
                                heading_font, value_font)
        _draw_footer(screen, colony, paused, speed, heading_font, small_font)
        pygame.display.flip()

    pygame.quit()
    sys.exit(0)
