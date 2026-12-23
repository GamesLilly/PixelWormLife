"""Integer-grid artificial-life simulation core.

The simulation core deliberately has no pygame dependency so it can be tested
headlessly and reused by future multi-world simulation runners.
"""

from __future__ import annotations

import random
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
DEFAULT_FOOD_TARGET = 48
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
    """Autonomous worm whose position and movement are strictly integer-based."""

    def __init__(self, tail_to_head: list[int]) -> None:
        self.body = CircularBody(tail_to_head)
        self.energy = INITIAL_ENERGY
        self.growth_pending = 0
        self.alive = True
        self.food_eaten = 0
        self.last_target_index: int | None = None

        # Reused BFS work buffers avoid allocating a new grid for every search.
        area = max(tail_to_head) + 1
        self._visited: list[int] = [0] * area
        self._parent: list[int] = [-1] * area
        self._queue: list[int] = [0] * area
        self._search_token = 0

    def prepare_world_buffers(self, area: int) -> None:
        if len(self._visited) == area:
            return
        self._visited = [0] * area
        self._parent = [-1] * area
        self._queue = [0] * area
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

    def _choose_safe_random_step(self, world: "WormWorld") -> int:
        width = world.width
        x, y = self.head_xy(width)
        tail = self.body.tail_index
        can_vacate_tail = self.growth_pending == 0
        options: list[int] = []
        for dx, dy in DIRECTIONS:
            nx = x + dx
            ny = y + dy
            if nx < 0 or ny < 0 or nx >= width or ny >= world.height:
                continue
            candidate = ny * width + nx
            if world.occupancy[candidate] and not (can_vacate_tail and candidate == tail):
                continue
            options.append(candidate)
        if not options:
            self.alive = False
            return self.head_index
        return world.rng.choice(options)

    def step(self, world: "WormWorld") -> None:
        if not self.alive:
            return
        if self.energy <= 0:
            self.alive = False
            return

        next_index, target_index = self._find_next_step(world)
        self.last_target_index = target_index
        if not self.alive:
            return

        tail_index = self.body.tail_index
        growing_this_step = self.growth_pending > 0
        if world.occupancy[next_index] and not (
            not growing_this_step and next_index == tail_index
        ):
            # A stale or blocked route must never force the worm through itself.
            next_index = self._choose_safe_random_step(world)
            if not self.alive:
                return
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
            self.last_target_index = None
            self.growth_pending += GROWTH_PER_FOOD
            self.energy = min(MAX_ENERGY, self.energy + ENERGY_PER_FOOD)

        if self.energy <= 0:
            self.alive = False

    def _find_next_step(self, world: "WormWorld") -> tuple[int, int | None]:
        """Follow the current food target directly, using BFS when obstructed."""
        target = self.last_target_index
        if target is not None and world.food_map[target]:
            head_x, head_y = self.head_xy(world.width)
            target_x = target % world.width
            target_y = target // world.width
            tail = self.body.tail_index
            tail_passable = self.growth_pending == 0
            direct_candidates: list[int] = []
            if target_x != head_x:
                direct_candidates.append(head_y * world.width + head_x + (1 if target_x > head_x else -1))
            if target_y != head_y:
                direct_candidates.append((head_y + (1 if target_y > head_y else -1)) * world.width + head_x)
            for candidate in direct_candidates:
                if not world.occupancy[candidate] or (tail_passable and candidate == tail):
                    return candidate, target

        # Search buffers are reused between runs; the token makes clearing the
        # whole visited array unnecessary for every food search.
        self.prepare_world_buffers(world.area)
        self._search_token += 1
        if self._search_token >= 2_000_000_000:
            self._visited[:] = [0] * world.area
            self._search_token = 1
        token = self._search_token
        start = self.head_index
        tail = self.body.tail_index
        tail_passable = self.growth_pending == 0
        width = world.width
        height = world.height

        queue = self._queue
        visited = self._visited
        parent = self._parent
        queue[0] = start
        read = 0
        write = 1
        visited[start] = token
        parent[start] = start
        found: int | None = None

        while read < write and found is None:
            current = queue[read]
            read += 1
            cx = current % width
            cy = current // width
            neighbors: list[int] = []
            if cy > 0:
                neighbors.append(current - width)
            if cx + 1 < width:
                neighbors.append(current + 1)
            if cy + 1 < height:
                neighbors.append(current + width)
            if cx > 0:
                neighbors.append(current - 1)

            for neighbor in neighbors:
                if visited[neighbor] == token:
                    continue
                if world.food_map[neighbor]:
                    parent[neighbor] = current
                    found = neighbor
                    break
                if world.occupancy[neighbor] and not (tail_passable and neighbor == tail):
                    visited[neighbor] = token
                    continue
                visited[neighbor] = token
                parent[neighbor] = current
                queue[write] = neighbor
                write += 1

        if found is not None:
            first = found
            while parent[first] != start:
                first = parent[first]
            return first, found

        self.last_target_index = None
        return self._choose_safe_random_step(world), None


class WormWorld:
    """One fully independent 2D plane containing one worm and its own food."""

    def __init__(
        self,
        width: int = DEFAULT_WORLD_WIDTH,
        height: int = DEFAULT_WORLD_HEIGHT,
        seed: int = 1,
        food_target: int = DEFAULT_FOOD_TARGET,
        initial_length: int = INITIAL_WORM_LENGTH,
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
        self.occupancy = bytearray(self.area)
        self.food_map = bytearray(self.area)
        self.food_positions: set[int] = set()
        self.tick = 0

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
        )



class WormColony:
    """Owns multiple autonomous worms, each in a separate private world."""

    def __init__(
        self,
        width: int = DEFAULT_WORLD_WIDTH,
        height: int = DEFAULT_WORLD_HEIGHT,
        seed: int = 1,
        food_target: int = DEFAULT_FOOD_TARGET,
    ) -> None:
        self.width = int(width)
        self.height = int(height)
        self.food_target = int(food_target)
        self._next_seed = int(seed) + 1
        self.worlds: list[WormWorld] = [
            WormWorld(
                width=self.width,
                height=self.height,
                seed=seed,
                food_target=self.food_target,
            )
        ]
        self.selected_index = 0

    @property
    def selected_world(self) -> WormWorld:
        return self.worlds[self.selected_index]

    def add_worm(self) -> int:
        """Create a worm with a completely independent plane and food supply."""
        world = WormWorld(
            width=self.width,
            height=self.height,
            seed=self._next_seed,
            food_target=self.food_target,
        )
        self._next_seed += 1
        self.worlds.append(world)
        self.selected_index = len(self.worlds) - 1
        return self.selected_index

    def select(self, index: int) -> None:
        if index < 0 or index >= len(self.worlds):
            raise IndexError("Worm index out of range.")
        self.selected_index = index

    def reset_selected(self) -> None:
        previous = self.selected_world
        self.worlds[self.selected_index] = WormWorld(
            width=previous.width,
            height=previous.height,
            seed=self._next_seed,
            food_target=previous.food_target,
        )
        self._next_seed += 1

    def step(self, steps: int = 1) -> None:
        """Advance every living world; viewing another worm never pauses it."""
        for world in self.worlds:
            world.step(steps)
