import math
from dataclasses import asdict
from pathlib import Path

import pytest

from sandbox.bot.heading_safety import HeadingSafetyEvaluator
from sandbox.bot.perception import PerceivedObstacle, PerceivedSnake, PerceivedThreat, Perception
from sandbox.bot.safety_gate import SafetyGate
from sandbox.bot.strategy import EvalResult, Strategy, StrategyMode
from sandbox.config import Config
from sandbox.food import FoodItem
from sandbox.snake import Snake
from sandbox.tools.validate_scenarios import run_all_scenarios
from sandbox.vector import Vector2


def _state(my_snake=None, threats=None, enemies=None, foods=None):
    snake = my_snake or Snake(1, 0, 0, 0)
    state = Perception(vision_radius=600).build(snake, [snake], foods or [])
    state.visible_threats = threats or []
    state.visible_obstacles = [
        PerceivedObstacle(
            pos=threat.pos,
            source_id=threat.source_id,
            distance=threat.distance,
            radius=threat.radius,
        )
        for threat in state.visible_threats
    ]
    state.visible_snakes = enemies or []
    state.highest_threat = max(state.visible_threats, key=lambda threat: threat.score) if threats else None
    state.nearest_threat = min(state.visible_threats, key=lambda threat: threat.distance) if threats else None
    state.active_threat_count = len(state.visible_threats)
    state.persistent_threat_count = sum(
        1
        for threat in state.visible_threats
        if threat.persistent_frames >= Perception.PERSISTENT_THREAT_FRAMES
    )
    state.closing_threat_count = sum(
        1
        for threat in state.visible_threats
        if threat.velocity is not None
        and (
            threat.velocity.x * (snake.pos.x - threat.pos.x)
            + threat.velocity.y * (snake.pos.y - threat.pos.y)
        )
        > 0
    )
    return state


def _shadow_state(my_pos=(0, 0), target_pos=(300, 0), obstacles=None, mass=120):
    my = Snake(1, my_pos[0], my_pos[1], 0)
    my.mass = mass
    my.speed = Config.BASE_SPEED
    target = PerceivedSnake(
        id=497,
        head=Vector2(target_pos[0], target_pos[1]),
        mass=100,
        distance=math.hypot(target_pos[0] - my_pos[0], target_pos[1] - my_pos[1]),
        radius=Config.get_radius(100),
        speed=Config.BASE_SPEED,
        heading=0.0,
        wanted_heading=0.0,
    )
    state = _state(my_snake=my, enemies=[target])
    state.visible_obstacles = obstacles or []
    state.active_threat_count = 0
    return state


def _obstacle(x, y, radius=45.0):
    return PerceivedObstacle(
        pos=Vector2(x, y),
        source_id=9,
        distance=math.hypot(x, y),
        radius=radius,
    )


def _threat(x, y, *, radius=10.0, velocity=None, persistent_frames=1):
    distance = math.hypot(x, y)
    angle_diff = math.atan2(y, x)
    in_forward_cone = abs(angle_diff) < Perception.FORWARD_CONE_ANGLE
    return PerceivedThreat(
        pos=Vector2(x, y),
        source_id=2,
        distance=distance,
        score=600 - distance,
        angle_diff=angle_diff,
        in_forward_cone=in_forward_cone,
        radius=radius,
        velocity=velocity,
        persistent_frames=persistent_frames,
    )


def _assert_eval_equivalent(wrapper_result, extracted_result):
    assert asdict(wrapper_result) == asdict(extracted_result)


def test_heading_safety_module_exists_and_strategy_wrapper_delegates():
    source = Path("sandbox/bot/strategy.py").read_text(encoding="utf-8")

    assert Path("sandbox/bot/heading_safety.py").exists()
    assert "HeadingSafetyEvaluator" in source
    assert "return self.heading_safety.evaluate_heading(" in source


def test_extracted_heading_safety_matches_wrapper_for_close_obstacle():
    strategy = Strategy()
    state = _state()
    state.visible_obstacles = [_obstacle(10, 12, radius=10.0)]

    wrapper_result = strategy._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)
    extracted_result = HeadingSafetyEvaluator(strategy).evaluate_heading(0.0, 1.0, 0.0, state, 10.0)

    _assert_eval_equivalent(wrapper_result, extracted_result)
    assert wrapper_result.collision_risk > 0.5


def test_extracted_heading_safety_matches_wrapper_for_centered_obstacle():
    strategy = Strategy()
    state = _state()
    state.visible_obstacles = [_obstacle(120, 0, radius=10.0)]

    wrapper_result = strategy._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)
    extracted_result = HeadingSafetyEvaluator(strategy).evaluate_heading(0.0, 1.0, 0.0, state, 10.0)

    _assert_eval_equivalent(wrapper_result, extracted_result)
    assert wrapper_result.collision_risk > 0.5


def test_extracted_heading_safety_matches_wrapper_for_boundary_space():
    strategy = Strategy()
    my = Snake(1, Config.WORLD_RADIUS - 20, 0, 0)
    state = _state(my_snake=my)

    wrapper_result = strategy._evaluate_heading(0.0, 1.0, 0.0, state, 100.0)
    extracted_result = HeadingSafetyEvaluator(strategy).evaluate_heading(0.0, 1.0, 0.0, state, 100.0)

    _assert_eval_equivalent(wrapper_result, extracted_result)
    assert wrapper_result.boundary_forward_distance < 100.0
    assert wrapper_result.open_space_score == pytest.approx(0.1)


def test_extracted_heading_safety_matches_wrapper_for_enemy_head_intercept():
    strategy = Strategy()
    enemy = PerceivedSnake(
        id=2,
        head=Vector2(75, 80),
        mass=100,
        distance=110,
        radius=Config.get_radius(100),
        speed=Config.BASE_SPEED,
        heading=-math.pi / 2,
    )
    state = _state(enemies=[enemy])

    wrapper_result = strategy._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)
    extracted_result = HeadingSafetyEvaluator(strategy).evaluate_heading(0.0, 1.0, 0.0, state, 10.0)

    _assert_eval_equivalent(wrapper_result, extracted_result)
    assert wrapper_result.enemy_head_intercept_risk == pytest.approx(2.0)


def test_extracted_heading_safety_matches_wrapper_for_corridor_density():
    strategy = Strategy()
    state = _state()
    state.visible_obstacles = [
        _obstacle(110 + index * 10, 13, radius=10.0)
        for index in range(Strategy.DENSE_CORRIDOR_THREAT_COUNT)
    ]

    wrapper_result = strategy._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)
    extracted_result = HeadingSafetyEvaluator(strategy).evaluate_heading(0.0, 1.0, 0.0, state, 10.0)

    _assert_eval_equivalent(wrapper_result, extracted_result)
    assert wrapper_result.collision_corridor_density >= Strategy.DENSE_CORRIDOR_THREAT_COUNT


def test_shadow_keeps_previous_side_when_candidates_are_similar(monkeypatch):
    monkeypatch.setattr(Config, "AI_BEHAVIOR_MODE", "shadow")
    strategy = Strategy()

    first = strategy.decide(_shadow_state(my_pos=(0, 120)))
    previous_side = strategy._last_shadow_side_sign
    second = strategy.decide(_shadow_state(my_pos=(0, -120)))

    assert first.mode == StrategyMode.SHADOW_TARGET
    assert second.mode == StrategyMode.SHADOW_TARGET
    assert strategy._last_shadow_side_sign == previous_side


def test_shadow_switches_side_when_opposite_is_materially_safer(monkeypatch):
    monkeypatch.setattr(Config, "AI_BEHAVIOR_MODE", "shadow")
    strategy = Strategy()
    strategy.decide(_shadow_state(my_pos=(0, 120)))
    previous_side = strategy._last_shadow_side_sign

    blocker_y = 70.0 if previous_side == 1.0 else -70.0
    result = strategy.decide(
        _shadow_state(
            my_pos=(0, 120),
            obstacles=[_obstacle(190, blocker_y), _obstacle(210, blocker_y)],
        )
    )

    assert result.mode == StrategyMode.SHADOW_TARGET
    assert strategy._last_shadow_side_sign == -previous_side


def test_shadow_keeps_previous_offset_when_scores_are_similar(monkeypatch):
    monkeypatch.setattr(Config, "AI_BEHAVIOR_MODE", "shadow")
    strategy = Strategy()
    strategy.decide(_shadow_state(my_pos=(0, 120)))
    strategy._last_shadow_offset_multiplier = 1.9

    strategy.decide(_shadow_state(my_pos=(0, 120)))

    assert strategy._last_shadow_offset_multiplier == pytest.approx(1.9)


def test_shadow_heading_jump_suppresses_catch_up_boost(monkeypatch):
    monkeypatch.setattr(Config, "AI_BEHAVIOR_MODE", "shadow")
    strategy = Strategy()
    strategy.decide(_shadow_state(my_pos=(0, 120), mass=200))
    strategy._last_shadow_heading = math.pi

    result = strategy.decide(_shadow_state(my_pos=(0, -500), mass=200))

    assert result.mode == StrategyMode.SHADOW_TARGET
    assert result.shadow_requested_boost is False
    assert result.use_boost is False


def test_ai_behavior_mode_default_remains_normal():
    assert Config.AI_BEHAVIOR_MODE == "normal"


def test_direct_forward_body_collision_remains_unsafe():
    state = _state(threats=[_threat(70, 0, persistent_frames=3)])

    result = Strategy()._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)

    assert result.collision_risk == 1.0
    assert result.collision_lateral_offset == pytest.approx(0.0)
    assert result.threat_confidence is not None


def test_close_obstacle_in_heading_corridor_still_hard_collision():
    my = Snake(1, 0, 0, 0)
    my.mass = 100
    state = _state(my_snake=my)
    state.visible_obstacles = [_obstacle(10, 12, radius=10.0)]

    result = Strategy()._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)

    assert result.collision_risk > 0.5
    assert result.collision_threat_distance == pytest.approx(10.0)


def test_centered_obstacle_in_heading_corridor_still_hard_collision():
    my = Snake(1, 0, 0, 0)
    my.mass = 100
    state = _state(my_snake=my)
    state.visible_obstacles = [_obstacle(120, 0, radius=10.0)]

    result = Strategy()._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)

    assert result.collision_risk > 0.5
    assert result.collision_lateral_offset == pytest.approx(0.0)


def test_lateral_body_threat_outside_core_corridor_is_soft_pressure():
    my = Snake(1, 0, 0, 0)
    my.mass = 100
    state = _state(my_snake=my, threats=[_threat(120, 13, radius=10.0)])

    result = Strategy()._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)
    safe_angle, safe_boost, overridden, reason = SafetyGate().filter_action(state, 0.0, False)

    assert 0.0 < result.collision_risk <= Strategy.THREAT_CORRIDOR_SOFT_RISK
    assert result.collision_lateral_offset == pytest.approx(13.0)
    assert overridden is False
    assert safe_boost is False
    assert safe_angle == pytest.approx(0.0)
    assert reason == "none"


def test_dense_corridor_alone_is_soft_pressure_not_projected_collision():
    my = Snake(1, 0, 0, 0)
    my.mass = 100
    state = _state(my_snake=my)
    state.visible_obstacles = [
        _obstacle(110 + index * 10, 13, radius=10.0)
        for index in range(Strategy.DENSE_CORRIDOR_THREAT_COUNT)
    ]

    result = Strategy()._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)
    open_result = Strategy()._evaluate_heading(0.0, 1.0, 0.0, _state(my_snake=my), 10.0)

    assert result.collision_corridor_density >= Strategy.DENSE_CORRIDOR_THREAT_COUNT
    assert 0.0 < result.collision_risk <= 0.5
    assert result.collision_risk > open_result.collision_risk


def test_shadow_heading_dense_corridor_alone_is_not_rejected_as_projected_collision():
    state = _shadow_state(
        obstacles=[
            _obstacle(110 + index * 10, 13, radius=10.0)
            for index in range(Strategy.DENSE_CORRIDOR_THREAT_COUNT)
        ],
    )

    result = Strategy()._evaluate_heading(
        0.0,
        1.0,
        0.0,
        state,
        10.0,
        shadow_target_id=497,
    )

    assert result.collision_corridor_density >= Strategy.DENSE_CORRIDOR_THREAT_COUNT
    assert result.collision_risk <= 0.5


def test_body_obstacle_ray_check_uses_current_spatial_position():
    my = Snake(1, 0, 0, 0)
    my.speed = 100.0
    my.mass = 100
    state = _state(
        my_snake=my,
        threats=[
            _threat(
                120,
                    0,
                radius=10.0,
                velocity=Vector2(0.0, -40.0),
                persistent_frames=3,
            )
        ],
    )

    result = Strategy()._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)

    assert result.collision_risk == 1.0
    assert result.collision_threat_distance == pytest.approx(120.0)
    assert result.collision_lateral_offset < state.my_radius + state.visible_obstacles[0].radius


def test_dense_lateral_threat_field_is_soft_until_close_or_centered():
    my = Snake(1, 0, 0, 0)
    my.mass = 100
    threats = [
        _threat(120 + index * 0.1, 13, radius=10.0)
        for index in range(Strategy.DENSE_THREAT_FIELD_COUNT)
    ]
    state = _state(my_snake=my, threats=threats)

    result = Strategy()._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)
    safe_angle, safe_boost, overridden, reason = SafetyGate().filter_action(state, 0.0, False)

    assert result.collision_risk <= 0.5
    assert overridden is False
    assert safe_boost is False
    assert safe_angle == pytest.approx(0.0)
    assert reason == "none"


def test_receding_dense_corridor_is_threadable_soft_pressure():
    my = Snake(1, 0, 0, 0)
    my.mass = 100
    threats = [
        _threat(
            110 + index * 10,
            14,
            radius=10.0,
            velocity=Vector2(3.0, 0.0),
            persistent_frames=3,
        )
        for index in range(5)
    ]
    state = _state(my_snake=my, threats=threats)
    state.closing_threat_count = 0

    result = Strategy()._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)
    safe_angle, _, overridden, reason = SafetyGate().filter_action(state, 0.0, False)

    assert result.collision_corridor_density >= Strategy.DENSE_CORRIDOR_THREAT_COUNT
    assert result.threat_receding is None
    assert 0.0 < result.collision_risk <= 0.5
    assert overridden is False
    assert safe_angle == pytest.approx(0.0)
    assert reason == "none"


def test_closing_dense_corridor_still_blocks_the_lane():
    my = Snake(1, 0, 0, 0)
    my.mass = 100
    threats = [
        _threat(
            110 + index * 10,
            14,
            radius=10.0,
            velocity=Vector2(-3.0, 0.0),
            persistent_frames=3,
        )
        for index in range(5)
    ]
    state = _state(my_snake=my, threats=threats)

    result = Strategy()._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)
    _, _, overridden, reason = SafetyGate().filter_action(state, 0.0, False)

    assert result.collision_corridor_density >= Strategy.DENSE_CORRIDOR_THREAT_COUNT
    assert result.threat_receding is None
    assert 0.0 < result.collision_risk <= 0.5
    assert overridden is False
    assert reason == "none"


def test_pressure_escape_prefers_lane_with_receding_traffic():
    receding_lane = [
        _threat(
            140 + index * 5,
            28,
            radius=10.0,
            velocity=Vector2(3.0, 0.0),
            persistent_frames=3,
        )
        for index in range(8)
    ]
    closing_left = [
        _threat(
            140 * math.cos(math.radians(45)) + index,
            140 * math.sin(math.radians(45)) + index,
            radius=10.0,
            velocity=Vector2(-2.0, -2.0),
            persistent_frames=3,
        )
        for index in range(8)
    ]
    closing_right = [
        _threat(
            140 * math.cos(math.radians(-45)) + index,
            140 * math.sin(math.radians(-45)) - index,
            radius=10.0,
            velocity=Vector2(-2.0, 2.0),
            persistent_frames=3,
        )
        for index in range(8)
    ]
    state = _state(threats=receding_lane + closing_left + closing_right)
    state.closing_threat_count = Strategy.DENSE_CLOSING_THREAT_COUNT

    plan = Strategy().select_pressure_escape(state)

    assert plan is not None
    assert abs(plan.heading) <= math.radians(22.5)


def test_obstacle_confidence_ignores_segment_velocity():
    receding = _state(
        threats=[_threat(120, 13, radius=10.0, velocity=Vector2(5, 0), persistent_frames=3)]
    )
    closing = _state(
        threats=[_threat(120, 13, radius=10.0, velocity=Vector2(-5, 0), persistent_frames=3)]
    )

    receding_result = Strategy()._evaluate_heading(0.0, 1.0, 0.0, receding, 10.0)
    closing_result = Strategy()._evaluate_heading(0.0, 1.0, 0.0, closing, 10.0)

    assert receding_result.threat_receding is None
    assert closing_result.threat_receding is None
    assert receding_result.threat_confidence == pytest.approx(closing_result.threat_confidence)


def test_distant_lateral_non_closing_threat_does_not_dominate_food_route():
    food = FoodItem(80, 0, 4.0)
    state = _state(
        threats=[_threat(260, 90, radius=10.0, velocity=Vector2(2, 0))],
        foods=[food],
    )

    result = Strategy().decide(state)

    assert result.mode == StrategyMode.SEEK_FOOD
    assert result.target_pos.x == pytest.approx(80.0)
    assert result.target_pos.y == pytest.approx(0.0)


def test_seek_food_is_blocked_under_heavy_threat_pressure():
    food = FoodItem(80, 0, 4.0)
    threats = [
        _threat(260 + index * 0.1, 500, radius=10.0, velocity=Vector2(2, 0))
        for index in range(Strategy.DENSE_THREAT_FIELD_COUNT)
    ]
    state = _state(threats=threats, foods=[food])

    result = Strategy().decide(state)

    assert result.mode == StrategyMode.AVOID_THREAT
    assert result.defensive_reason == "Pressure escape"
    assert result.target_pos is not None


def test_seek_food_is_blocked_by_orphan_body_pressure_without_visible_snakes():
    food = FoodItem(80, 0, 4.0)
    threats = [
        _threat(230 + index * 0.1, 130, radius=10.0, velocity=Vector2(2, 1), persistent_frames=3)
        for index in range(Strategy.ORPHAN_BODY_PRESSURE_THREAT_COUNT)
    ]
    state = _state(threats=threats, foods=[food])
    state.visible_snakes = []

    result = Strategy().decide(state)

    assert result.mode == StrategyMode.RECOVER_AFTER_PRESSURE
    assert result.defensive_reason == "Orphan body pressure"
    assert result.target_pos is not None


def test_pressure_escape_dirty_fallback_prefers_largest_collision_clearance(monkeypatch):
    state = _state(foods=[FoodItem(80, 0, 4.0)])
    state.closing_threat_count = Strategy.DENSE_CLOSING_THREAT_COUNT
    strategy = Strategy()

    def fake_evaluate_heading(heading, ray_dx, ray_dy, perception, min_turn_radius):
        del ray_dx, ray_dy, perception, min_turn_radius
        distance = 220.0 if abs(heading - math.pi / 2) < 0.001 else 30.0
        return EvalResult(
            collision_risk=1.0,
            open_space_score=0.5,
            boundary_forward_distance=300.0,
            collision_threat_distance=distance,
        )

    monkeypatch.setattr(strategy, "_evaluate_heading", fake_evaluate_heading)

    plan = strategy.select_pressure_escape(state)

    assert plan is not None
    assert plan.heading == pytest.approx(math.pi / 2)


def test_heavy_pressure_uses_escape_lane_before_generic_threat_dodge():
    threats = [
        _threat(
            math.cos(math.radians(angle)) * 170,
            math.sin(math.radians(angle)) * 170,
            radius=10.0,
            velocity=Vector2(-math.cos(math.radians(angle)), -math.sin(math.radians(angle))),
            persistent_frames=3,
        )
        for angle in range(45, 316, 15)
    ]
    state = _state(threats=threats, foods=[FoodItem(80, 0, 4.0)])
    state.closing_threat_count = Strategy.DENSE_CLOSING_THREAT_COUNT

    result = Strategy().decide(state)

    assert result.mode == StrategyMode.AVOID_THREAT
    assert result.defensive_reason in {"Circle squeeze counter", "Pressure escape"}
    assert result.best_escape_heading is not None
    assert result.anti_coil_escape_active is True


def test_heavy_pressure_still_selects_escape_when_all_lanes_are_dirty():
    threats = [
        _threat(
            math.cos(math.radians(angle)) * 80,
            math.sin(math.radians(angle)) * 80,
            radius=14.0,
            velocity=Vector2(-math.cos(math.radians(angle)), -math.sin(math.radians(angle))),
            persistent_frames=3,
        )
        for angle in range(0, 360, 10)
    ]
    state = _state(threats=threats, foods=[FoodItem(80, 0, 4.0)])
    state.closing_threat_count = Strategy.DENSE_CLOSING_THREAT_COUNT

    result = Strategy().decide(state)

    assert result.mode == StrategyMode.AVOID_THREAT
    assert result.defensive_reason == "Pressure escape"
    assert result.best_escape_heading is not None
    assert result.anti_coil_escape_active is True


def test_recover_after_pressure_delays_immediate_food_greed():
    strategy = Strategy()
    pressure = [
        _threat(260 + index * 0.1, 500, radius=10.0, velocity=Vector2(2, 0))
        for index in range(Strategy.DENSE_THREAT_FIELD_COUNT)
    ]

    first = strategy.decide(_state(threats=pressure, foods=[FoodItem(80, 0, 4.0)]))
    second = strategy.decide(_state(foods=[FoodItem(80, 0, 4.0)]))

    assert first.mode == StrategyMode.AVOID_THREAT
    assert second.mode == StrategyMode.RECOVER_AFTER_PRESSURE
    assert second.defensive_reason == "Recover after pressure"


def test_recover_after_pressure_blocks_food_until_residual_pressure_clears():
    strategy = Strategy()
    pressure = [
        _threat(260 + index * 0.1, 500, radius=10.0, velocity=Vector2(2, 0))
        for index in range(Strategy.DENSE_THREAT_FIELD_COUNT)
    ]
    residual = [
        _threat(180 + index * 0.1, 140, radius=10.0, velocity=Vector2(1, 1), persistent_frames=3)
        for index in range(Strategy.PRESSURE_RECOVERY_RESIDUAL_THREAT_COUNT + 3)
    ]

    first = strategy.decide(_state(threats=pressure, foods=[FoodItem(80, 0, 4.0)]))
    second = strategy.decide(_state(threats=residual, foods=[FoodItem(80, 0, 4.0)]))

    assert first.mode == StrategyMode.AVOID_THREAT
    assert second.mode == StrategyMode.RECOVER_AFTER_PRESSURE
    assert second.defensive_reason == "Recover after pressure"


def test_food_target_stickiness_reduces_adjacent_pellet_twitch():
    strategy = Strategy()

    first = strategy.decide(_state(foods=[FoodItem(100, 0, 1.0), FoodItem(140, 0, 1.0)]))
    second = strategy.decide(_state(foods=[FoodItem(104, 0, 1.0), FoodItem(90, 40, 1.8)]))

    assert first.mode == StrategyMode.SEEK_FOOD
    assert second.mode == StrategyMode.SEEK_FOOD
    assert second.target_pos.x == pytest.approx(104.0)
    assert second.target_pos.y == pytest.approx(0.0)


def test_close_off_angle_food_uses_setup_lane_instead_of_orbiting_pellet():
    state = _state(foods=[FoodItem(20, 40, 1.0)])

    result = Strategy().decide(state)

    assert result.mode == StrategyMode.SEEK_FOOD
    assert result.target_pos.x > 100.0
    assert result.target_pos.y > 0.0
    assert result.target_pos.x != pytest.approx(20.0)
    assert result.target_pos.y != pytest.approx(40.0)


def test_front_reachable_food_still_targets_food_directly():
    state = _state(foods=[FoodItem(50, 0, 1.0)])

    result = Strategy().decide(state)

    assert result.mode == StrategyMode.SEEK_FOOD
    assert result.target_pos.x == pytest.approx(50.0)
    assert result.target_pos.y == pytest.approx(0.0)


def test_food_threat_penalty_uses_projected_threat_motion():
    stationary = _state(
        threats=[_threat(50, 0, radius=10.0)],
        foods=[FoodItem(100, 0, 4.0)],
    )
    moving_away = _state(
        threats=[_threat(50, 0, radius=10.0, velocity=Vector2(-200.0, 0.0))],
        foods=[FoodItem(100, 0, 4.0)],
    )
    closing = _state(
        threats=[_threat(170, 0, radius=10.0, velocity=Vector2(-100.0, 0.0))],
        foods=[FoodItem(100, 0, 4.0)],
    )

    strategy = Strategy()

    assert strategy.score_food(moving_away.visible_food[0], moving_away) > strategy.score_food(
        stationary.visible_food[0],
        stationary,
    )
    assert strategy.score_food(closing.visible_food[0], closing) < strategy.score_food(
        moving_away.visible_food[0],
        moving_away,
    )


def test_boundary_escape_scores_safe_heading_instead_of_hard_center_target():
    my = Snake(1, Config.WORLD_RADIUS - 40, 0, math.pi)
    my.mass = 100
    my.recompute_segments()
    center_lane_blocker = _threat(Config.WORLD_RADIUS - 160, 0, radius=18.0, persistent_frames=3)
    state = _state(my_snake=my, threats=[center_lane_blocker])
    state.boundary_distance = 40.0

    result = Strategy().decide(state)

    assert result.mode == StrategyMode.AVOID_BOUNDARY
    assert result.use_boost is True
    assert result.boost_reason == "Boundary escape"
    assert result.target_pos is not None
    assert abs(result.target_pos.y) > 1.0


def test_circle_squeeze_with_high_closing_count_stays_defensive():
    angles = (67.5, 90, 112.5, 135, 157.5, 180, 202.5, 225, 247.5, 270, 292.5)
    threats = [
        _threat(
            math.cos(math.radians(angle)) * 90,
            math.sin(math.radians(angle)) * 90,
            radius=10.0,
            velocity=Vector2(-math.cos(math.radians(angle)), -math.sin(math.radians(angle))),
            persistent_frames=3,
        )
        for angle in angles
    ]
    state = _state(threats=threats, foods=[FoodItem(80, 0, 4.0)])
    state.closing_threat_count = Strategy.DENSE_CLOSING_THREAT_COUNT

    result = Strategy().decide(state)

    assert result.mode == StrategyMode.AVOID_THREAT
    assert result.circle_squeeze_counter_active is True
    assert result.loot_cluster_target_kind is None


def test_true_projected_collision_still_triggers_safety_gate_override():
    state = _state(threats=[_threat(60, 0, radius=12.0, persistent_frames=3)])

    safe_angle, safe_boost, overridden, reason = SafetyGate().filter_action(state, 0.0, True)

    assert overridden is True
    assert reason == "projected_collision"
    assert safe_boost is False
    assert abs(safe_angle) > 0.1


def test_true_enemy_head_intercept_still_triggers():
    enemy = PerceivedSnake(
        id=2,
        head=Vector2(75, 80),
        mass=100,
        distance=110,
        radius=Config.get_radius(100),
        speed=Config.BASE_SPEED,
        heading=-math.pi / 2,
    )
    state = _state(enemies=[enemy])

    result = Strategy()._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)
    safe_angle, safe_boost, overridden, reason = SafetyGate().filter_action(state, 0.0, True)

    assert result.enemy_head_intercept_risk == 2.0
    assert result.enemy_intercept_heading_delta_deg is not None
    assert overridden is True
    assert reason == "enemy_head_intercept"
    assert safe_boost is False


def test_existing_harness_scenarios_still_pass(tmp_path):
    results = run_all_scenarios(reports_dir=tmp_path)

    assert results
