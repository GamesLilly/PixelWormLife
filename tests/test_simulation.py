import unittest
from unittest.mock import patch

from wormsim.core import CircularBody, WormColony, WormWorld


class CircularBodyTests(unittest.TestCase):
    def test_ring_buffer_overwrites_tail_without_shifting_segments(self):
        body = CircularBody([10, 11, 12], initial_capacity=4)
        body.push_head(13, grow=True)
        self.assertEqual(list(body.segments_head_to_tail()), [13, 12, 11, 10])
        body.push_head(14, grow=False)
        self.assertEqual(list(body.segments_head_to_tail()), [14, 13, 12, 11])
        self.assertEqual(body.length, 4)

    def test_ring_buffer_expands_only_when_growth_exceeds_capacity(self):
        body = CircularBody([1, 2, 3], initial_capacity=4)
        old_capacity = body.capacity
        body.push_head(4, grow=True)
        self.assertEqual(body.capacity, old_capacity)
        body.push_head(5, grow=True)
        self.assertGreater(body.capacity, old_capacity)
        self.assertEqual(list(body.segments_head_to_tail()), [5, 4, 3, 2, 1])


class WormWorldTests(unittest.TestCase):
    def test_each_move_is_exactly_one_integer_cardinal_cell(self):
        world = WormWorld(width=48, height=36, seed=4, food_target=0)
        old_x, old_y = world.worm.head_xy(world.width)
        world.step()
        new_x, new_y = world.worm.head_xy(world.width)
        self.assertIsInstance(new_x, int)
        self.assertIsInstance(new_y, int)
        self.assertEqual(abs(new_x - old_x) + abs(new_y - old_y), 1)

    def test_food_consumption_schedules_growth(self):
        world = WormWorld(width=48, height=36, seed=7, food_target=0)
        worm = world.worm
        food_index = worm.head_index + 1
        world.food_map[food_index] = 1
        world.food_positions.add(food_index)

        world.step()
        self.assertEqual(worm.food_eaten, 1)
        self.assertEqual(worm.growth_pending, 5)
        self.assertEqual(worm.length, 9)

        world.step(5)
        self.assertEqual(worm.growth_pending, 0)
        self.assertEqual(worm.length, 14)

    def test_worlds_have_independent_food_randomness_and_occupancy(self):
        first = WormWorld(width=48, height=36, seed=100, food_target=12)
        second = WormWorld(width=48, height=36, seed=200, food_target=12)
        second_food_before = set(second.food_positions)
        second_body_before = list(second.worm.body.segments_head_to_tail())
        second_tick_before = second.tick

        first.step(20)

        self.assertIsNot(first.occupancy, second.occupancy)
        self.assertIsNot(first.food_map, second.food_map)
        self.assertIsNot(first.rng, second.rng)
        self.assertEqual(second.food_positions, second_food_before)
        self.assertEqual(list(second.worm.body.segments_head_to_tail()), second_body_before)
        self.assertEqual(second.tick, second_tick_before)

    def test_occupancy_matches_unique_body_cells_after_many_moves(self):
        world = WormWorld(width=80, height=60, seed=12, food_target=20)
        world.step(120)
        body_cells = list(world.worm.body.segments_head_to_tail())
        self.assertEqual(len(body_cells), len(set(body_cells)))
        self.assertEqual(sum(world.occupancy), len(body_cells))
        self.assertTrue(all(0 <= index < world.area for index in body_cells))

    def test_astar_path_respects_predicted_tail_release(self):
        world = WormWorld(width=48, height=36, seed=31, food_target=0)
        worm = world.worm
        body = worm._body_tail_to_head()
        tail = body[0]

        result = worm._astar_path(world, worm.head_index, {tail}, body, 0)

        self.assertIsNotNone(result)
        path, target = result
        self.assertEqual(target, tail)
        self.assertTrue(path)
        self.assertEqual(
            abs(path[0] % world.width - worm.head_index % world.width)
            + abs(path[0] // world.width - worm.head_index // world.width),
            1,
        )
        release_at = worm._release_steps(body, 0)
        for tick, cell in enumerate(path, start=1):
            self.assertTrue(cell not in release_at or tick >= release_at[cell])

    def test_food_route_is_cached_and_followed_one_cell_per_tick(self):
        world = WormWorld(width=48, height=36, seed=32, food_target=0)
        worm = world.worm
        head_x, head_y = worm.head_xy(world.width)
        target = (head_y - 7) * world.width + head_x
        world.food_map[target] = 1
        world.food_positions.add(target)

        _, selected_food = worm._find_next_step(world)
        self.assertEqual(selected_food, target)
        self.assertTrue(worm._planned_path)
        self.assertEqual(worm._planned_path[-1], target)
        expected_next = worm._planned_path[1]

        world.step()
        self.assertEqual(worm._path_cursor, 1)
        with patch.object(worm, "_astar_path", side_effect=AssertionError("cached route was replanned")):
            world.step()

        self.assertEqual(worm.head_index, expected_next)
        self.assertEqual(worm._path_cursor, 2)

    def test_when_food_is_absent_worm_plans_a_route_to_its_tail(self):
        world = WormWorld(width=48, height=36, seed=33, food_target=0)
        worm = world.worm

        next_step, target = worm._find_next_step(world)

        self.assertTrue(worm.alive)
        self.assertIsNone(target)
        self.assertEqual(worm._planned_mode, "tail")
        self.assertEqual(next_step, worm._planned_path[0])
        self.assertTrue(worm._planned_path)

    def test_no_legal_neighbor_ends_the_worm(self):
        world = WormWorld(width=48, height=36, seed=34, food_target=0)
        worm = world.worm
        worm.growth_pending = 4
        x, y = worm.head_xy(world.width)
        for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
            world.occupancy[(y + dy) * world.width + x + dx] = 1

        world.step()

        self.assertFalse(worm.alive)

    def test_food_count_is_refilled_after_consumption(self):
        world = WormWorld(width=48, height=36, seed=9, food_target=10)
        worm = world.worm
        food_index = worm.head_index + 1
        world.food_map[food_index] = 1
        world.food_positions.add(food_index)
        world.step()
        self.assertEqual(world.food_count, 10)
        self.assertEqual(worm.food_eaten, 1)


class WormColonyTests(unittest.TestCase):
    def test_add_worm_creates_new_independent_world_and_selects_it(self):
        colony = WormColony(width=48, height=36, seed=5, food_target=12)
        first = colony.selected_world
        first_food = set(first.food_positions)

        new_index = colony.add_worm()
        second = colony.selected_world

        self.assertEqual(new_index, 1)
        self.assertIsNot(first, second)
        self.assertIsNot(first.occupancy, second.occupancy)
        self.assertIsNot(first.food_map, second.food_map)
        self.assertIsNot(first.rng, second.rng)
        self.assertEqual(first.food_positions, first_food)

    def test_all_worms_continue_simulating_independently(self):
        colony = WormColony(width=48, height=36, seed=10, food_target=8)
        colony.add_worm()
        first, second = colony.worlds
        expected_second = WormWorld(width=48, height=36, seed=11, food_target=8)

        colony.step(7)
        expected_second.step(7)

        self.assertEqual(first.tick, 7)
        self.assertEqual(second.tick, 7)
        self.assertIsNot(first.occupancy, second.occupancy)
        self.assertEqual(second.worm.head_index, expected_second.worm.head_index)
        self.assertEqual(list(second.worm.body.segments_head_to_tail()),
                         list(expected_second.worm.body.segments_head_to_tail()))
        self.assertEqual(second.rng.getstate(), expected_second.rng.getstate())
        self.assertEqual(second.food_positions, expected_second.food_positions)
        self.assertEqual(second.food_count, 8)

    def test_selecting_and_resetting_world_does_not_replace_other_worlds(self):
        colony = WormColony(width=48, height=36, seed=20, food_target=6)
        colony.add_worm()
        first = colony.worlds[0]
        colony.select(0)
        colony.reset_selected()
        self.assertIsNot(first, colony.worlds[0])
        self.assertIsNot(colony.worlds[0], colony.worlds[1])
        with self.assertRaises(IndexError):
            colony.select(99)


if __name__ == "__main__":
    unittest.main()
