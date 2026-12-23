import unittest
from unittest.mock import patch

import pygame

from wormsim.app import WORLD_HEIGHT, WORLD_WIDTH, _bake_death_events, _body_segment_color, _worm_color
from wormsim.core import (
    DEFAULT_FOOD_TARGET,
    DEFAULT_INITIAL_POPULATION,
    CircularBody,
    WormColony,
    WormWorld,
)


class DeadLayerTests(unittest.TestCase):
    def test_death_events_are_baked_into_one_rgba_surface(self):
        layer = pygame.Surface((WORLD_WIDTH, WORLD_HEIGHT), pygame.SRCALPHA, 32)
        first_id = 17
        first_head = WORLD_WIDTH * 10 + 7
        first_tail = WORLD_WIDTH * 10 + 6

        _bake_death_events(layer, ((first_id, (first_head, first_tail)),))

        self.assertEqual(
            layer.get_at((7, 10)),
            (*_body_segment_color(_worm_color(first_id), 0), 190),
        )
        self.assertEqual(
            layer.get_at((6, 10)),
            (*_body_segment_color(_worm_color(first_id), 1), 190),
        )

        previous_tail = layer.get_at((6, 10))
        second_id = 18
        _bake_death_events(layer, ((second_id, (first_head,)),))
        self.assertEqual(
            layer.get_at((7, 10)),
            (*_body_segment_color(_worm_color(second_id), 0), 190),
        )
        faded_tail = layer.get_at((6, 10))
        self.assertLess(sum(faded_tail[:3]), sum(previous_tail[:3]))
        self.assertEqual(faded_tail.a, previous_tail.a)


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
    def test_default_food_target_is_reduced_for_multiple_worms(self):
        world = WormWorld(seed=3)
        self.assertEqual(DEFAULT_FOOD_TARGET, 16)
        self.assertEqual(world.food_count, 16)

    def test_path_simulation_preserves_unique_body_cells_with_growth(self):
        world = WormWorld(width=48, height=36, seed=123, food_target=0)
        worm = world.worm
        first_step = worm.head_index + 1
        second_step = first_step + 1

        simulated = worm._simulate_path([first_step, second_step], first_step)

        self.assertIsNotNone(simulated)
        body_after, growth_after = simulated
        self.assertEqual(len(body_after), worm.length + 1)
        self.assertEqual(len(body_after), len(set(body_after)))
        self.assertEqual(growth_after, 4)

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
    def test_colony_starts_with_eight_active_worms_by_default(self):
        colony = WormColony(seed=101)
        self.assertEqual(DEFAULT_INITIAL_POPULATION, 8)
        self.assertEqual(len(colony.worlds), 8)
        self.assertEqual(colony.active_count, 8)
        self.assertEqual(len(set(map(id, colony.worlds))), 8)
        self.assertEqual(len(set(colony.worm_ids)), 8)

    def test_remove_selected_deactivates_without_deleting_slot_or_history(self):
        colony = WormColony(
            width=48, height=36, seed=102, food_target=0, initial_population=3
        )
        old_world = colony.worlds[0]
        old_id = colony.worm_ids[0]
        self.assertTrue(colony.remove_selected())
        self.assertEqual(colony.active_count, 2)
        self.assertFalse(colony.active_flags[0])
        self.assertIs(colony.worlds[0], old_world)
        self.assertFalse(colony._record_by_id[old_id]["active"])
        self.assertTrue(colony._record_by_id[old_id]["alive"])
        colony.step(5)
        self.assertEqual(old_world.tick, 0)

    def test_add_worm_reuses_inactive_slot_before_growing_pool(self):
        colony = WormColony(
            width=48, height=36, seed=103, food_target=0, initial_population=2
        )
        old_id = colony.worm_ids[0]
        old_world = colony.worlds[0]
        colony.remove_selected()
        reused_index = colony.add_worm()
        self.assertEqual(reused_index, 0)
        self.assertEqual(len(colony.worlds), 2)
        self.assertEqual(colony.active_count, 2)
        self.assertIsNot(colony.worlds[0], old_world)
        self.assertNotEqual(colony.worm_ids[0], old_id)
        self.assertFalse(colony._record_by_id[old_id]["active"])

    def test_death_uses_previously_inactive_slot_first(self):
        colony = WormColony(
            width=48, height=36, seed=104, food_target=0, initial_population=2
        )
        inactive_world = colony.worlds[0]
        colony.remove_selected()
        dead_slot = colony.selected_index
        dead_world = colony.worlds[dead_slot]
        dead_id = colony.worm_ids[dead_slot]
        dead_world.worm.energy = 0

        colony.step(1)

        replacement_slot = 0
        self.assertEqual(colony.active_count, 1)
        self.assertFalse(colony.active_flags[dead_slot])
        self.assertTrue(colony.active_flags[replacement_slot])
        self.assertIsNot(colony.worlds[replacement_slot], inactive_world)
        self.assertIs(colony.worlds[dead_slot], dead_world)
        self.assertFalse(colony._record_by_id[dead_id]["alive"])
        self.assertEqual(colony.death_count, 1)

    def test_add_worm_creates_new_independent_world_and_selects_it(self):
        colony = WormColony(width=48, height=36, seed=5, food_target=12, initial_population=1)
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
        colony = WormColony(width=48, height=36, seed=10, food_target=8, initial_population=1)
        colony.add_worm()
        first, second = colony.worlds
        expected_second = WormWorld(width=48, height=36, seed=11, food_target=8, spawn_randomly=True)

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


    def test_colony_respawns_dead_worm_in_same_population_slot(self):
        colony = WormColony(width=48, height=36, seed=40, food_target=0, initial_population=1)
        old_world = colony.worlds[0]
        old_id = colony.worm_ids[0]
        worm = old_world.worm
        worm.growth_pending = 4
        x, y = worm.head_xy(old_world.width)
        for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
            old_world.occupancy[(y + dy) * old_world.width + x + dx] = 1

        colony.step(1)

        self.assertEqual(len(colony.worlds), 1)
        self.assertEqual(colony.death_count, 1)
        self.assertEqual(colony.worm_ids[0], old_id + 1)
        self.assertIsNot(colony.worlds[0], old_world)
        self.assertTrue(colony.worlds[0].worm.alive)
        self.assertEqual(colony.worlds[0].tick, 0)

    def test_random_spawn_places_complete_body_inside_world(self):
        first = WormWorld(width=48, height=36, seed=77, food_target=5,
                          spawn_randomly=True)
        second = WormWorld(width=48, height=36, seed=78, food_target=5,
                           spawn_randomly=True)
        first_body = list(first.worm.body.segments_head_to_tail())
        second_body = list(second.worm.body.segments_head_to_tail())

        self.assertEqual(len(first_body), 9)
        self.assertEqual(len(second_body), 9)
        self.assertTrue(all(0 <= cell < first.area for cell in first_body))
        self.assertTrue(all(0 <= cell < second.area for cell in second_body))
        self.assertNotEqual(first.worm.head_index, second.worm.head_index)

    def test_multiple_worms_keep_fixed_population_after_respawn(self):
        colony = WormColony(width=48, height=36, seed=90, food_target=0, initial_population=1)
        colony.add_worm()
        colony.add_worm()
        population = len(colony.worlds)
        dead_world = colony.worlds[1]
        dead_world.worm.energy = 0

        colony.step(1)

        self.assertEqual(len(colony.worlds), population)
        self.assertEqual(colony.death_count, 1)
        self.assertIsNot(colony.worlds[1], dead_world)
        self.assertTrue(colony.worlds[1].worm.alive)

    def test_dead_worm_statistics_are_retained_after_respawn(self):
        colony = WormColony(width=48, height=36, seed=121, food_target=0, initial_population=1)
        old_id = colony.worm_ids[0]
        colony.worlds[0].worm.energy = 0
        colony.step(1)
        self.assertEqual(len(colony.records), 2)
        self.assertEqual(colony.records[0]["worm_id"], old_id)
        self.assertFalse(colony.records[0]["alive"])
        self.assertEqual(colony.records[0]["survival_ticks"], 1)
        self.assertEqual(colony.records[0]["energy"], 0)
        self.assertTrue(colony.records[1]["alive"])

    def test_live_worm_survival_time_is_updated(self):
        colony = WormColony(width=48, height=36, seed=122, food_target=0, initial_population=1)
        colony.step(7)
        self.assertEqual(colony.records[0]["survival_ticks"], 7)
        self.assertTrue(colony.records[0]["alive"])

    def test_death_body_snapshot_is_drained_once_without_retaining_old_world(self):
        colony = WormColony(
            width=48, height=36, seed=123, food_target=0, initial_population=1
        )
        old_world = colony.worlds[0]
        old_id = colony.worm_ids[0]
        expected_body = tuple(old_world.worm.body.segments_head_to_tail())
        old_world.worm.energy = 0

        colony.step(1)

        self.assertIsNot(colony.worlds[0], old_world)
        self.assertEqual(colony.worm_ids[0], old_id + 1)
        self.assertEqual(colony.drain_death_events(), ((old_id, expected_body),))
        self.assertEqual(colony.drain_death_events(), ())

    def test_selecting_and_resetting_world_does_not_replace_other_worlds(self):
        colony = WormColony(width=48, height=36, seed=20, food_target=6, initial_population=1)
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
