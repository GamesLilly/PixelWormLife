"""Integer-grid artificial-life simulation core.

The simulation core deliberately has no pygame dependency so it can be tested
headlessly and reused by future multi-world simulation runners.
"""

from __future__ import annotations

import random
from collections import deque
from typing import Iterator

# Direction order is stable so seeded simulations are reproducible.
DIRECTIONS: tuple[tuple[int, int], ...] = (
    (0, -1),  # up
    (1, 0),   # right
    (0, 1),   # down
    (-1, 0),  # left
)

EMPTY = -1
DEFAULT_WORLD_WIDTH = 240
DEFAULT_WORLD_HEIGHT = 160
DEFAULT_FOOD_TARGET = 16
DEFAULT_INITIAL_POPULATION = 8
INITIAL_WORM_LENGTH = 9
GROWTH_PER_FOOD = 5
INITIAL_ENERGY = 420
MAX_ENERGY = 720
ENERGY_PER_FOOD = 300


class CircularBody:
    """A worm body stored tail-to-head in a circular integer buffer.

    A normal move overwrites the slot that just left the tail. No existing
    segment coordinates are copied or shifted. When the body grows past the
    allocated capacity, the buffer doubles and is compacted only once per
    capacity expansion.
    """

    def __init__(self, tail_to_head: list[int], initial_capacity: int = 64) -> None:
        if not tail_to_head:
            raise ValueError("A worm body must contain at least one segment.")
        capacity = max(initial_capacity, len(tail_to_head) + 1)
        self._slots: list[int] = [EMPTY] * capacity
        self._slots[: len(tail_to_head)] = tail_to_head
        self._head_slot = len(tail_to_head) - 1
        self.length = len(tail_to_head)

    @property
    def capacity(self) -> int:
        return len(self._slots)

    @property
    def head_index(self) -> int:
        return self._slots[self._head_slot]

    @property
    def tail_index(self) -> int:
        return self._slots[(self._head_slot - self.length + 1) % self.capacity]

    def segment_from_head(self, offset: int) -> int:
        """Return a segment index: offset 0 is the head, length-1 is tail."""
        if offset < 0 or offset >= self.length:
            raise IndexError("Body segment offset out of range.")
        return self._slots[(self._head_slot - offset) % self.capacity]

    def segments_head_to_tail(self) -> Iterator[int]:
        for offset in range(self.length):
            yield self.segment_from_head(offset)

    def _expand(self) -> None:
        ordered_tail_to_head = [
            self.segment_from_head(offset)
            for offset in range(self.length - 1, -1, -1)
        ]
        new_capacity = max(self.capacity * 2, self.length + 1)
        self._slots = [EMPTY] * new_capacity
        self._slots[: self.length] = ordered_tail_to_head
        self._head_slot = self.length - 1

    def push_head(self, index: int, grow: bool) -> None:
        if grow and self.length >= self.capacity:
            self._expand()
        self._head_slot = (self._head_slot + 1) % self.capacity
        self._slots[self._head_slot] = index
        if grow:
            self.length += 1


class Worm:
    """Autonomous worm with time-aware A* path planning and escape checks."""

    MAX_FOOD_ROUTE_ATTEMPTS = 4

    def __init__(self, tail_to_head: list[int]) -> None:
        self.body = CircularBody(tail_to_head)
        self.energy = INITIAL_ENERGY
        self.growth_pending = 0
        self.alive = True
        self.food_eaten = 0
        self.last_target_index: int | None = None

        # Reused A* arrays. Search tokens avoid clearing the complete arrays
        # before every search; only cells visited in the current search change.
        buffer_size = max(tail_to_head) + 1
        self._search_seen: list[int] = [0] * buffer_size
        self._search_parent: list[int] = [-1] * buffer_size
        self._search_cost: list[int] = [0] * buffer_size
        self._search_token = 0

        # Cached route; cursor advancement is O(1).
        self._planned_path: list[int] = []
        self._path_cursor = 0
        self._planned_target: int | None = None
        self._planned_mode: str | None = None

    def prepare_world_buffers(self, area: int) -> None:
        if len(self._search_seen) == area:
            return
        self._search_seen = [0] * area
        self._search_parent = [-1] * area
        self._search_cost = [0] * area
        self._search_token = 0

    @property
    def head_index(self) -> int:
        return self.body.head_index

    @property
    def length(self) -> int:
        return self.body.length

    def head_xy(self, width: int) -> tuple[int, int]:
        index = self.head_index
        return index % width, index // width

    def _body_tail_to_head(self) -> list[int]:
        return [
            self.body.segment_from_head(offset)
            for offset in range(self.body.length - 1, -1, -1)
        ]

    @staticmethod
    def _release_steps(body_tail_to_head: list[int], growth_pending: int) -> dict[int, int]:
        """Tick when each current body cell becomes empty."""
        return {
            index: growth_pending + offset + 1
            for offset, index in enumerate(body_tail_to_head)
        }

    def _astar_path(
        self,
        world: "WormWorld",
        start: int,
        goals: set[int],
        body_tail_to_head: list[int],
        growth_pending: int,
    ) -> tuple[list[int], int] | None:
        """Find a shortest cardinal path with time-aware body collision checks.

        A body segment can be entered only on or after the tick when it is
        predicted to leave that cell. The path excludes start and includes goal.
        """
        if not goals:
            return None

        from heapq import heappop, heappush
        from itertools import count

        self.prepare_world_buffers(world.area)
        self._search_token += 1
        if self._search_token >= 2_000_000_000:
            self._search_seen[:] = [0] * world.area
            self._search_token = 1
        token = self._search_token

        release_at = self._release_steps(body_tail_to_head, growth_pending)
        goal_coordinates = [(goal % world.width, goal // world.width) for goal in goals]
        width = world.width
        height = world.height

        def heuristic(index: int) -> int:
            x = index % width
            y = index // width
            return min(abs(x - gx) + abs(y - gy) for gx, gy in goal_coordinates)

        seen = self._search_seen
        parent = self._search_parent
        cost = self._search_cost
        serial = count()
        start_h = heuristic(start)
        open_heap: list[tuple[int, int, int, int, int]] = [
            (start_h, start_h, 0, next(serial), start)
        ]
        seen[start] = token
        parent[start] = start
        cost[start] = 0
        found: int | None = None

        while open_heap:
            _, _, current_cost, _, current = heappop(open_heap)
            if seen[current] != token or current_cost != cost[current]:
                continue
            if current in goals:
                found = current
                break

            x = current % width
            y = current // width
            neighbors = (
                current - width if y > 0 else -1,
                current + 1 if x + 1 < width else -1,
                current + width if y + 1 < height else -1,
                current - 1 if x > 0 else -1,
            )
            next_cost = current_cost + 1

            for neighbor in neighbors:
                if neighbor < 0:
                    continue
                release_tick = release_at.get(neighbor, 0)
                if release_tick and next_cost < release_tick:
                    continue
                if seen[neighbor] == token and next_cost >= cost[neighbor]:
                    continue

                seen[neighbor] = token
                parent[neighbor] = current
                cost[neighbor] = next_cost
                h = heuristic(neighbor)
                heappush(
                    open_heap,
                    (next_cost + h, h, next_cost, next(serial), neighbor),
                )

        if found is None:
            return None

        path: list[int] = []
        cursor = found
        while cursor != start:
            path.append(cursor)
            cursor = parent[cursor]
            if cursor < 0:
                return None
        path.reverse()
        return path, found

    def _clear_plan(self) -> None:
        self._planned_path = []
        self._path_cursor = 0
        self._planned_target = None
        self._planned_mode = None
        self.last_target_index = None

    def _is_legal_next(self, world: "WormWorld", candidate: int) -> bool:
        head_x, head_y = self.head_xy(world.width)
        x = candidate % world.width
        y = candidate // world.width
        if abs(head_x - x) + abs(head_y - y) != 1:
            return False
        if not world.occupancy[candidate]:
            return True
        return self.growth_pending == 0 and candidate == self.body.tail_index

    def _simulate_path(
        self,
        path: list[int],
        food_target: int,
    ) -> tuple[list[int], int] | None:
        """Predict the complete body and pending growth after a candidate route."""
        # A route can be long and the body can contain thousands of cells.
        # deque.popleft() and set membership keep each simulated move O(1),
        # avoiding repeated linear scans and list.pop(0) shifts.
        body = deque(self._body_tail_to_head())
        occupied_cells = set(body)
        growth = self.growth_pending

        for destination in path:
            growing = growth > 0
            if destination in occupied_cells and (growing or destination != body[0]):
                return None
            if growing:
                growth -= 1
            else:
                released_tail = body.popleft()
                occupied_cells.remove(released_tail)
            body.append(destination)
            occupied_cells.add(destination)
            if destination == food_target:
                growth += GROWTH_PER_FOOD

        return list(body), growth

    def _has_tail_escape(
        self,
        world: "WormWorld",
        body_tail_to_head: list[int],
        growth_pending: int,
    ) -> bool:
        """Require a time-feasible path from the post-food head to its tail."""
        if len(body_tail_to_head) <= 1:
            return True
        escape = self._astar_path(
            world,
            body_tail_to_head[-1],
            {body_tail_to_head[0]},
            body_tail_to_head,
            growth_pending,
        )
        return escape is not None

    def _food_route_is_safe(
        self,
        world: "WormWorld",
        path: list[int],
        food_target: int,
    ) -> bool:
        simulated = self._simulate_path(path, food_target)
        if simulated is None:
            return False
        body_after_food, growth_after_food = simulated
        return self._has_tail_escape(world, body_after_food, growth_after_food)

    def _set_plan(self, path: list[int], target: int, mode: str) -> None:
        self._planned_path = path
        self._path_cursor = 0
        self._planned_target = target
        self._planned_mode = mode
        self.last_target_index = target if mode == "food" else None

    def _plan_food_route(self, world: "WormWorld") -> bool:
        remaining_food = set(world.food_positions)
        body = self._body_tail_to_head()
        attempts = min(len(remaining_food), self.MAX_FOOD_ROUTE_ATTEMPTS)

        for _ in range(attempts):
            result = self._astar_path(
                world,
                self.head_index,
                remaining_food,
                body,
                self.growth_pending,
            )
            if result is None:
                break
            path, target = result
            remaining_food.discard(target)
            if not path or not self._is_legal_next(world, path[0]):
                continue
            if self._food_route_is_safe(world, path, target):
                self._set_plan(path, target, "food")
                return True
        return False

    def _plan_tail_route(self, world: "WormWorld") -> bool:
        tail = self.body.tail_index
        result = self._astar_path(
            world,
            self.head_index,
            {tail},
            self._body_tail_to_head(),
            self.growth_pending,
        )
        if result is None:
            return False
        path, target = result
        if not path or not self._is_legal_next(world, path[0]):
            return False
        self._set_plan(path, target, "tail")
        return True

    def _reachable_space(
        self,
        world: "WormWorld",
        start: int,
        body_tail_to_head: list[int],
    ) -> int:
        """Count empty cells connected to a candidate head position."""
        blocked = bytearray(world.area)
        for index in body_tail_to_head:
            blocked[index] = 1
        seen = bytearray(world.area)
        queue = [start]
        seen[start] = 1
        reached = 1
        read = 0
        width = world.width
        height = world.height

        while read < len(queue):
            current = queue[read]
            read += 1
            x = current % width
            y = current // width
            neighbors = (
                current - width if y > 0 else -1,
                current + 1 if x + 1 < width else -1,
                current + width if y + 1 < height else -1,
                current - 1 if x > 0 else -1,
            )
            for neighbor in neighbors:
                if neighbor < 0 or blocked[neighbor] or seen[neighbor]:
                    continue
                seen[neighbor] = 1
                queue.append(neighbor)
                reached += 1
        return reached

    def _best_survival_step(self, world: "WormWorld") -> int | None:
        """Choose a legal move leaving the largest connected free area."""
        head_x, head_y = self.head_xy(world.width)
        tail = self.body.tail_index
        body = self._body_tail_to_head()
        choices: list[tuple[tuple[int, int], int]] = []

        for dx, dy in DIRECTIONS:
            x = head_x + dx
            y = head_y + dy
            if x < 0 or y < 0 or x >= world.width or y >= world.height:
                continue
            candidate = y * world.width + x
            if world.occupancy[candidate] and not (
                candidate == tail and self.growth_pending == 0
            ):
                continue

            next_body = body.copy()
            if self.growth_pending == 0:
                next_body.pop(0)
            next_body.append(candidate)
            free_area = self._reachable_space(world, candidate, next_body)
            if world.food_positions:
                food_distance = min(
                    abs(x - food % world.width) + abs(y - food // world.width)
                    for food in world.food_positions
                )
            else:
                food_distance = world.area
            choices.append(((free_area, -food_distance), candidate))

        if not choices:
            return None
        best_score = max(score for score, _ in choices)
        best = [candidate for score, candidate in choices if score == best_score]
        return world.rng.choice(best)

    def _find_next_step(self, world: "WormWorld") -> tuple[int, int | None]:
        """Follow a cached safe route, then plan food, tail, or open-space escape."""
        if self._planned_path and self._path_cursor < len(self._planned_path):
            target_still_valid = (
                self._planned_mode != "food"
                or (
                    self._planned_target is not None
                    and world.food_map[self._planned_target]
                )
            )
            candidate = self._planned_path[self._path_cursor]
            if target_still_valid and self._is_legal_next(world, candidate):
                return candidate, (
                    self._planned_target if self._planned_mode == "food" else None
                )
            self._clear_plan()

        if world.food_positions and self._plan_food_route(world):
            return self._planned_path[0], self._planned_target

        self._clear_plan()
        if self._plan_tail_route(world):
            return self._planned_path[0], None

        self._clear_plan()
        fallback = self._best_survival_step(world)
        if fallback is None:
            self.alive = False
            return self.head_index, None
        return fallback, None

    def step(self, world: "WormWorld") -> None:
        if not self.alive:
            return
        if self.energy <= 0:
            self.alive = False
            return

        next_index, _ = self._find_next_step(world)
        if not self.alive:
            return

        following_cached_plan = (
            self._path_cursor < len(self._planned_path)
            and self._planned_path[self._path_cursor] == next_index
        )
        tail_index = self.body.tail_index
        growing_this_step = self.growth_pending > 0

        if world.occupancy[next_index] and not (
            not growing_this_step and next_index == tail_index
        ):
            self._clear_plan()
            fallback = self._best_survival_step(world)
            if fallback is None:
                self.alive = False
                return
            next_index = fallback
            following_cached_plan = False
            growing_this_step = self.growth_pending > 0
            tail_index = self.body.tail_index

        if not growing_this_step:
            world.occupancy[tail_index] = 0
        else:
            self.growth_pending -= 1

        self.body.push_head(next_index, grow=growing_this_step)
        world.occupancy[next_index] = 1
        self.energy -= 1

        if world.food_map[next_index]:
            world.food_map[next_index] = 0
            world.food_positions.remove(next_index)
            self.food_eaten += 1
            self.growth_pending += GROWTH_PER_FOOD
            self.energy = min(MAX_ENERGY, self.energy + ENERGY_PER_FOOD)
            self._clear_plan()
        elif following_cached_plan:
            self._path_cursor += 1
            if self._path_cursor >= len(self._planned_path):
                self._clear_plan()
        else:
            self._clear_plan()

        if self.energy <= 0:
            self.alive = False

class WormWorld:
    """One fully independent 2D plane containing one worm and its own food."""

    def __init__(
        self,
        width: int = DEFAULT_WORLD_WIDTH,
        height: int = DEFAULT_WORLD_HEIGHT,
        seed: int = 1,
        food_target: int = DEFAULT_FOOD_TARGET,
        initial_length: int = INITIAL_WORM_LENGTH,
        spawn_randomly: bool = False,
    ) -> None:
        if width < initial_length + 4 or height < 5:
            raise ValueError("World is too small for the requested starting worm.")
        if food_target < 0:
            raise ValueError("food_target cannot be negative.")

        self.width = int(width)
        self.height = int(height)
        self.area = self.width * self.height
        self.seed = int(seed)
        self.rng = random.Random(self.seed)
        self.food_target = int(food_target)
        self.spawn_randomly = bool(spawn_randomly)
        self.occupancy = bytearray(self.area)
        self.food_map = bytearray(self.area)
        self.food_positions: set[int] = set()
        self.tick = 0

        if self.spawn_randomly:
            margin = initial_length - 1
            head_x = self.rng.randint(margin, self.width - 1 - margin)
            head_y = self.rng.randint(margin, self.height - 1 - margin)
            direction_x, direction_y = self.rng.choice(DIRECTIONS)
            tail_to_head = [
                (head_y - direction_y * offset) * self.width
                + (head_x - direction_x * offset)
                for offset in range(initial_length - 1, -1, -1)
            ]
        else:
            head_x = self.width // 2
            head_y = self.height // 2
            tail_to_head = [
                head_y * self.width + (head_x - offset)
                for offset in range(initial_length - 1, -1, -1)
            ]
        self.worm = Worm(tail_to_head)
        self.worm.prepare_world_buffers(self.area)
        for index in tail_to_head:
            self.occupancy[index] = 1
        self.refill_food()

    @property
    def food_count(self) -> int:
        return len(self.food_positions)

    def _spawn_food(self, count: int = 1) -> int:
        spawned = 0
        for _ in range(count):
            candidate = -1
            # Random probing is quick when the plane is sparsely occupied.
            for _attempt in range(64):
                index = self.rng.randrange(self.area)
                if not self.occupancy[index] and not self.food_map[index]:
                    candidate = index
                    break
            # Deterministic fallback guarantees termination on dense planes.
            if candidate < 0:
                start = self.rng.randrange(self.area)
                for offset in range(self.area):
                    index = (start + offset) % self.area
                    if not self.occupancy[index] and not self.food_map[index]:
                        candidate = index
                        break
            if candidate < 0:
                break
            self.food_map[candidate] = 1
            self.food_positions.add(candidate)
            spawned += 1
        return spawned

    def refill_food(self) -> None:
        missing = self.food_target - self.food_count
        if missing > 0:
            self._spawn_food(missing)

    def step(self, steps: int = 1) -> None:
        if steps < 0:
            raise ValueError("steps cannot be negative.")
        for _ in range(steps):
            if not self.worm.alive:
                break
            self.worm.step(self)
            self.tick += 1
            self.refill_food()

    def reset(self, seed: int | None = None) -> "WormWorld":
        return WormWorld(
            width=self.width,
            height=self.height,
            seed=self.seed if seed is None else seed,
            food_target=self.food_target,
            initial_length=INITIAL_WORM_LENGTH,
            spawn_randomly=self.spawn_randomly,
        )



class WormColony:
    """Manages a reusable pool of independent worm slots.

    Inactive slots keep their last statistics and can be reused whenever a
    new worm is added or an active worm dies.
    """

    def __init__(
        self,
        width: int = DEFAULT_WORLD_WIDTH,
        height: int = DEFAULT_WORLD_HEIGHT,
        seed: int = 1,
        food_target: int = DEFAULT_FOOD_TARGET,
        initial_population: int = DEFAULT_INITIAL_POPULATION,
    ) -> None:
        if initial_population < 1:
            raise ValueError("initial_population must be at least one.")
        self.width = int(width)
        self.height = int(height)
        self.food_target = int(food_target)
        self._next_seed = int(seed)
        self._next_worm_id = 1
        self.death_count = 0
        # Death snapshots are drained by the renderer and baked into one image.
        self.death_events: list[tuple[int, tuple[int, ...]]] = []
        self.worlds: list[WormWorld] = []
        self.worm_ids: list[int] = []
        self.active_flags: list[bool] = []
        self.selected_index = 0
        self.records: list[dict[str, int | bool]] = []
        self._record_by_id: dict[int, dict[str, int | bool]] = {}

        for _ in range(initial_population):
            worm_id, world = self._create_world()
            self.worlds.append(world)
            self.worm_ids.append(worm_id)
            self.active_flags.append(True)
            self._register_record(worm_id, world)

    @property
    def active_count(self) -> int:
        return sum(self.active_flags)

    @property
    def active_indices(self) -> tuple[int, ...]:
        return tuple(index for index, active in enumerate(self.active_flags) if active)

    def _register_record(self, worm_id: int, world: WormWorld) -> None:
        record: dict[str, int | bool] = {
            "worm_id": worm_id,
            "length": world.worm.length,
            "food_eaten": world.worm.food_eaten,
            "energy": world.worm.energy,
            "survival_ticks": world.tick,
            "alive": world.worm.alive,
            "active": True,
        }
        self.records.append(record)
        self._record_by_id[worm_id] = record

    def _update_record(self, worm_id: int, world: WormWorld) -> None:
        record = self._record_by_id[worm_id]
        record["length"] = world.worm.length
        record["food_eaten"] = world.worm.food_eaten
        record["energy"] = world.worm.energy
        record["survival_ticks"] = world.tick
        record["alive"] = world.worm.alive

    def drain_death_events(self) -> tuple[tuple[int, tuple[int, ...]], ...]:
        """Return and clear body snapshots for newly deceased worms.

        The UI converts these short-lived events into a single merged raster
        layer, so historical worm bodies never remain as separate objects.
        """
        events = tuple(self.death_events)
        self.death_events.clear()
        return events

    @property
    def selected_world(self) -> WormWorld:
        """Currently highlighted active worm."""
        return self.worlds[self.selected_index]

    @property
    def total_food_eaten(self) -> int:
        return sum(
            self.worlds[index].worm.food_eaten
            for index in self.active_indices
        )

    def _create_world(self) -> tuple[int, WormWorld]:
        worm_id = self._next_worm_id
        seed = self._next_seed
        self._next_worm_id += 1
        self._next_seed += 1
        world = WormWorld(
            width=self.width,
            height=self.height,
            seed=seed,
            food_target=self.food_target,
            spawn_randomly=True,
        )
        return worm_id, world

    def add_worm(self) -> int:
        """Activate an inactive slot first, or append a new slot if needed."""
        worm_id, world = self._create_world()
        inactive_index = next(
            (index for index, active in enumerate(self.active_flags) if not active),
            None,
        )
        if inactive_index is None:
            inactive_index = len(self.worlds)
            self.worlds.append(world)
            self.worm_ids.append(worm_id)
            self.active_flags.append(True)
        else:
            previous_id = self.worm_ids[inactive_index]
            self._update_record(previous_id, self.worlds[inactive_index])
            self._record_by_id[previous_id]["active"] = False
            self.worlds[inactive_index] = world
            self.worm_ids[inactive_index] = worm_id
            self.active_flags[inactive_index] = True
        self._register_record(worm_id, world)
        self.selected_index = inactive_index
        return inactive_index

    def remove_selected(self) -> bool:
        """Deactivate the selected worm without deleting its world or history."""
        if self.active_count <= 1:
            return False
        index = self.selected_index
        worm_id = self.worm_ids[index]
        world = self.worlds[index]
        self._update_record(worm_id, world)
        self._record_by_id[worm_id]["active"] = False
        self.active_flags[index] = False
        self.selected_index = self.active_indices[0]
        return True

    def select(self, index: int) -> None:
        if index < 0 or index >= len(self.worlds) or not self.active_flags[index]:
            raise IndexError("Worm index is not active.")
        self.selected_index = index

    def reset_selected(self) -> None:
        """Replace the highlighted worm while retaining its previous record."""
        old_id = self.worm_ids[self.selected_index]
        self._update_record(old_id, self.worlds[self.selected_index])
        self._record_by_id[old_id]["active"] = False
        worm_id, world = self._create_world()
        self.worlds[self.selected_index] = world
        self.worm_ids[self.selected_index] = worm_id
        self._register_record(worm_id, world)

    def step(self, steps: int = 1) -> None:
        """Advance active worlds and reuse inactive slots when worms die."""
        if steps < 0:
            raise ValueError("steps cannot be negative.")
        for _ in range(steps):
            # Snapshot the active slots: a replacement activated in a slot
            # later in the list must not receive an extra tick in this round.
            for index in self.active_indices:
                if not self.active_flags[index]:
                    continue
                world = self.worlds[index]
                worm_id = self.worm_ids[index]
                world.step(1)
                self._update_record(worm_id, world)
                if not world.worm.alive:
                    body_snapshot = tuple(world.worm.body.segments_head_to_tail())
                    self.death_events.append((worm_id, body_snapshot))
                    self._record_by_id[worm_id]["active"] = False
                    self.death_count += 1

                    # Prefer a slot that was already inactive before this
                    # death. If none exists, replace the dead slot itself.
                    replacement_index = next(
                        (
                            slot for slot, active in enumerate(self.active_flags)
                            if not active
                        ),
                        index,
                    )
                    self.active_flags[index] = False
                    replacement_id, replacement = self._create_world()
                    self.worlds[replacement_index] = replacement
                    self.worm_ids[replacement_index] = replacement_id
                    self.active_flags[replacement_index] = True
                    self._register_record(replacement_id, replacement)
                    if self.selected_index == index:
                        self.selected_index = replacement_index
