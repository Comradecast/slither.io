import math
from contextlib import contextmanager
from pathlib import Path
import pytest
from sandbox.vector import Vector2
from sandbox.snake import Snake
from sandbox.food import FoodItem
from sandbox.config import Config
from sandbox.bot.perception import Perception, PerceivedThreat, PerceivedSnake
from sandbox.bot.strategy import Strategy, StrategyMode, StrategyResult
from sandbox.bot.steering import Steering
from sandbox.bot.controller import BotController
from sandbox.bot.safety_gate import SafetyGate
from sandbox.bot.unified_heading_scorer import HeadingScore, UnifiedHeadingChoice


@contextmanager
def legacy_controller_path():
    old_survival = Config.SURVIVAL_KERNEL_ENABLED
    old_geometry = Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED
    old_legacy = Config.LEGACY_CONTROLLER_TELEMETRY_ENABLED
    Config.SURVIVAL_KERNEL_ENABLED = False
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = False
    Config.LEGACY_CONTROLLER_TELEMETRY_ENABLED = True
    try:
        yield
    finally:
        Config.SURVIVAL_KERNEL_ENABLED = old_survival
        Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = old_geometry
        Config.LEGACY_CONTROLLER_TELEMETRY_ENABLED = old_legacy


@pytest.fixture(autouse=True)
def restore_controller_flags():
    old_survival = Config.SURVIVAL_KERNEL_ENABLED
    old_geometry = Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED
    old_legacy = Config.LEGACY_CONTROLLER_TELEMETRY_ENABLED
    Config.SURVIVAL_KERNEL_ENABLED = False
    yield
    Config.SURVIVAL_KERNEL_ENABLED = old_survival
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = old_geometry
    Config.LEGACY_CONTROLLER_TELEMETRY_ENABLED = old_legacy


def _controller_source() -> str:
    return Path("sandbox/bot/controller.py").read_text(encoding="utf-8")


def test_survival_kernel_path_owns_live_heading_authority_source():
    source = _controller_source()
    update_block = source[source.index("    def update("):source.index("    def _update_geometry_foundation")]

    assert "if Config.SURVIVAL_KERNEL_ENABLED:" in update_block
    assert update_block.index("return self._update_survival_kernel") < update_block.index(
        "if Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED:"
    )
    survival_block = source[
        source.index("    def _update_survival_kernel"):
        source.index("    def _update_geometry_foundation")
    ]
    assert "action = BotAction(target_angle=decision.heading, boost=decision.boost)" in survival_block
    assert "self.safety_gate.filter_action" not in survival_block
    assert "_unified_scorer_telemetry" not in survival_block


def test_geometry_foundation_path_remains_available_but_after_survival_source():
    source = _controller_source()
    update_block = source[source.index("    def update("):source.index("    def _update_geometry_foundation")]
    geometry_block = source[
        source.index("    def _update_geometry_foundation"):
        source.index("    def _observed_movement_heading")
    ]

    assert "if Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED:" in update_block
    assert update_block.index("return self._update_geometry_foundation") < update_block.index(
        "strategy_result = self.strategy.decide"
    )
    assert "BotAction(target_angle=invariant.heading, boost=invariant.boost)" in geometry_block
    assert "self.safety_gate.filter_action" not in geometry_block
    assert "_unified_scorer_telemetry" not in geometry_block


def test_bot_controller_uses_survival_kernel_when_enabled():
    Config.SURVIVAL_KERNEL_ENABLED = True
    snake = Snake(1, 0, 0, 0)
    controller = BotController(snake)

    action = controller.update([snake], [], raw_hazard={"raw_hazard_pressure_level": "safe"})
    decision = controller.last_decision

    assert decision["controller_architecture"] == "survival_kernel"
    assert decision["survival_kernel_enabled"] is True
    assert decision["survival_kernel_selected"] is True
    assert action.target_angle == pytest.approx(decision["survival_selected_heading"])
    assert action.boost is False
    assert decision["survival_final_boost"] is False


def test_survival_kernel_final_action_cannot_be_countermanded_by_legacy_layers():
    Config.SURVIVAL_KERNEL_ENABLED = True
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = True
    Config.LEGACY_CONTROLLER_TELEMETRY_ENABLED = True
    snake = Snake(1, 0, 0, 0)
    controller = BotController(snake)

    action = controller.update(
        [snake, Snake(2, 80, 0, math.pi)],
        [FoodItem(100, 0, 10.0)],
        raw_hazard={"raw_hazard_active": True, "raw_hazard_pressure_level": "danger"},
    )
    decision = controller.last_decision

    assert decision["controller_architecture"] == "survival_kernel"
    assert decision["final_heading"] == pytest.approx(decision["survival_selected_heading"])
    assert action.target_angle == pytest.approx(decision["survival_selected_heading"])
    assert decision["survival_legacy_bypassed"] is True
    assert action.boost is False


def test_geometry_foundation_legacy_controller_is_telemetry_only_source():
    source = _controller_source()
    geometry_block = source[
        source.index("    def _update_geometry_foundation"):
        source.index("    def _observed_movement_heading")
    ]

    assert "legacy_telemetry = (" in geometry_block
    assert "self._legacy_controller_comparison(perception_state)" in geometry_block
    assert "action = BotAction(target_angle=invariant.heading, boost=invariant.boost)" in geometry_block
    assert '"legacy_final_heading": safe_heading' in source
    assert '"final_heading": action.target_angle' in geometry_block


def test_geometry_foundation_boost_authority_is_explicit_source():
    source = _controller_source()
    geometry_block = source[
        source.index("    def _update_geometry_foundation"):
        source.index("    def _observed_movement_heading")
    ]

    assert '"requested_boost": geometry_decision.boost' in geometry_block
    assert '"final_boost": action.boost' in geometry_block
    assert "self._update_escape_boost_state(action.boost, geometry_decision.boost)" in geometry_block


def test_geometry_foundation_last_decision_includes_boost_telemetry_fields():
    snake = Snake(1, 0, 0, 0)
    controller = BotController(snake)
    action = controller.update([snake], [])
    decision = controller.last_decision

    assert decision["controller_architecture"] == "geometry_foundation"
    assert decision["geometry_foundation_selected_boost_requested"] is False
    assert decision["geometry_foundation_selected_boost_allowed"] is False
    assert decision["geometry_foundation_boost_safety_reason"] is None
    assert decision["geometry_foundation_final_boost"] is action.boost
    assert decision["geometry_foundation_boost_denied"] is False
    assert decision["geometry_foundation_boost_denial_reason"] is None
    assert decision["geometry_foundation_enemy_intent_enabled"] is True
    assert decision["geometry_foundation_enemy_wang_blend"] == pytest.approx(Config.ENEMY_WANG_BLEND)
    assert "geometry_foundation_enemy_head_intercept_risk" in decision
    assert "geometry_foundation_pressure_escape_bucket" in decision
    assert "geometry_foundation_near_term_body_clearance_delta" in decision
    assert "geometry_foundation_body_escape_candidate_count" in decision
    assert decision["requested_boost"] is False
    assert decision["final_boost"] is False


def test_geometry_foundation_missing_raw_visibility_is_fail_closed_without_boost():
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = True
    Config.LEGACY_CONTROLLER_TELEMETRY_ENABLED = True
    snake = Snake(1, 0, 0, 0)
    controller = BotController(snake)

    action = controller.update(
        [snake],
        [FoodItem(100.0, 0.0, value=10.0)],
        raw_hazard={
            "raw_hazard_active": True,
            "raw_hazard_pressure_level": "caution",
            "raw_hazard_source": "raw_visibility_uncertain",
            "raw_hazard_uncertainty": True,
        },
    )

    decision = controller.last_decision
    assert action.boost is False
    assert decision["geometry_foundation_final_boost"] is False
    assert decision["geometry_foundation_raw_hazard_active"] is True
    assert decision["geometry_foundation_raw_hazard_pressure_level"] == "caution"
    assert decision["geometry_foundation_raw_hazard_source"] == "raw_visibility_uncertain"
    assert decision["geometry_foundation_selected_reason"] == "raw_hazard_pressure"
    assert decision["controller_architecture"] == "geometry_foundation"


def test_geometry_foundation_last_decision_includes_pre_caution_and_expansion_telemetry_fields():
    snake = Snake(1, 0, 0, 0)
    controller = BotController(snake)
    action = controller.update([snake], [])
    decision = controller.last_decision

    assert decision["controller_architecture"] == "geometry_foundation"
    assert "geometry_foundation_pre_caution_squeeze_active" in decision
    assert "geometry_foundation_pre_caution_squeeze_reason" in decision
    assert "geometry_foundation_pre_caution_negative_body_delta_frames" in decision
    assert "geometry_foundation_pre_caution_negative_total_delta_frames" in decision
    assert "geometry_foundation_clearance_collapse_rate" in decision
    assert "geometry_foundation_escape_generation_expanded" in decision
    assert "geometry_foundation_escape_generation_reason" in decision
    assert "geometry_foundation_selected_candidate_source" in decision
    assert "geometry_foundation_selected_candidate_was_expanded" in decision
    assert "geometry_foundation_selected_candidate_was_open_arc" in decision
    assert "geometry_foundation_normal_candidate_count" in decision
    assert "geometry_foundation_expanded_candidate_count" in decision
    assert "geometry_foundation_relative_escape_candidate_count" in decision
    assert "geometry_foundation_selected_relative_escape" in decision
    assert "geometry_foundation_expanded_best_bucket" in decision
    assert "geometry_foundation_open_arc_candidate_bucket" in decision
    assert "geometry_foundation_open_arc_promotion_active" in decision
    assert "geometry_foundation_expanded_candidate_promoted" in decision
    assert "geometry_foundation_expanded_escape_candidate_count" in decision
    assert "geometry_foundation_expanded_strong_escape_candidate_count" in decision
    assert "geometry_foundation_open_arc_escape_heading" in decision
    assert "geometry_foundation_open_arc_escape_used" in decision
    assert action.boost is False
    assert decision["geometry_foundation_final_boost"] is False


def test_perception_includes_snake_state():
    s = Snake(1, 100, 200, 1.5)
    p = Perception()
    state = p.build(s, [s], [])
    assert state.my_id == 1
    assert state.my_head.x == 100
    assert state.my_head.y == 200
    assert state.my_angle == 1.5

def test_perception_lists_visible_food():
    s = Snake(1, 0, 0, 0)
    s.speed = 5.0
    f1 = FoodItem(10, 0, 1.0) # Visible
    f2 = FoodItem(Config.AI_VISION_RADIUS + 100, 0, 1.0) # Outside vision
    
    p = Perception(vision_radius=Config.AI_VISION_RADIUS)
    state = p.build(s, [s], [f1, f2])
    
    assert len(state.visible_food) == 1
    assert state.visible_food[0].pos.x == 10

def test_perception_detects_enemy_threats_not_own_body():
    my_snake = Snake(1, 0, 0, 0)
    my_snake.segments = [Vector2(0, 0), Vector2(-10, 0), Vector2(-20, 0)]
    
    enemy_snake = Snake(2, 50, 0, 0)
    enemy_snake.segments = [Vector2(50, 0), Vector2(60, 0)]
    
    p = Perception(vision_radius=100)
    state = p.build(my_snake, [my_snake, enemy_snake], [])
    
    assert state.active_threat_count == 1
    assert state.nearest_threat is not None
    assert state.nearest_threat.source_id == 2
    assert state.nearest_threat.distance == 50


def test_perception_diagnostics_include_nearest_enemy_head_and_body():
    my_snake = Snake(1, 0, 0, 0)
    enemy_snake = Snake(2, 120, 0, 0)
    enemy_snake.segments = [Vector2(120, 0), Vector2(40, 0)]

    p = Perception(vision_radius=200)
    state = p.build(my_snake, [my_snake, enemy_snake], [])

    assert state.diagnostics["perception_raw_enemy_count"] == 1
    assert state.diagnostics["perception_processed_enemy_count"] == 1
    assert state.diagnostics["perception_enemy_with_body_count"] == 1
    assert state.diagnostics["perception_body_segment_count"] >= 1
    assert state.diagnostics["perception_nearest_enemy_head_distance"] == 120
    assert state.diagnostics["perception_nearest_enemy_body_distance"] == 40
    assert state.diagnostics["perception_nearest_enemy_head_snake_id"] == 2
    assert state.diagnostics["perception_nearest_enemy_body_snake_id"] == 2


def test_perception_forward_threats_score_higher():
    # My snake faces right (0 radians)
    my_snake = Snake(1, 0, 0, 0)
    
    # Threat 1 is directly in front, distance 50
    enemy1 = Snake(2, 50, 0, 0)
    enemy1.segments = [Vector2(50, 0)]
    
    # Threat 2 is directly behind, distance 50
    enemy2 = Snake(3, -50, 0, 0)
    enemy2.segments = [Vector2(-50, 0)]
    
    p = Perception(vision_radius=100)
    state = p.build(my_snake, [my_snake, enemy1, enemy2], [])
    
    assert state.active_threat_count == 2
    assert state.highest_threat.pos.x == 50
    assert state.highest_threat.in_forward_cone == True

def test_perception_closer_threats_score_higher():
    my_snake = Snake(1, 0, 0, 0)
    
    # Both in front, different distances
    enemy1 = Snake(2, 50, 0, 0)
    enemy1.segments = [Vector2(50, 0)]
    enemy2 = Snake(3, 80, 0, 0)
    enemy2.segments = [Vector2(80, 0)]
    
    p = Perception(vision_radius=100)
    state = p.build(my_snake, [my_snake, enemy1, enemy2], [])
    
    assert state.highest_threat.pos.x == 50 # 50 is closer than 80

def test_strategy_boundary_avoidance_priority():
    # Near edge, but also near an enemy
    s = Snake(1, Config.WORLD_RADIUS - 10, 0, 0)
    enemy = Snake(2, Config.WORLD_RADIUS - 20, 0, 0)
    
    p = Perception(vision_radius=100)
    state = p.build(s, [s, enemy], [])
    
    strat = Strategy()
    result = strat.decide(state)
    
    # Boundary avoidance must take priority over threat avoidance
    assert result.mode == StrategyMode.AVOID_BOUNDARY
    assert result.defensive_reason == "Boundary proximity"


def test_boundary_distance_from_center_is_world_radius_in_any_heading():
    head = Vector2(0, 0)

    assert Strategy.boundary_distance_along_heading(head, 0.0) == pytest.approx(Config.WORLD_RADIUS)
    assert Strategy.boundary_distance_along_heading(head, math.pi / 2) == pytest.approx(Config.WORLD_RADIUS)
    assert Strategy.boundary_distance_along_heading(head, math.radians(217)) == pytest.approx(Config.WORLD_RADIUS)


def test_boundary_distance_near_east_boundary_heading_east_is_short():
    head = Vector2(Config.WORLD_RADIUS - 60, 0)

    distance = Strategy.boundary_distance_along_heading(head, 0.0)

    assert distance == pytest.approx(60.0)


def test_boundary_distance_near_east_boundary_heading_west_is_long():
    head = Vector2(Config.WORLD_RADIUS - 60, 0)

    distance = Strategy.boundary_distance_along_heading(head, math.pi)

    assert distance == pytest.approx((Config.WORLD_RADIUS * 2.0) - 60.0)


def test_enemy_projection_helper_returns_expected_future_point_heading_east():
    projected = Strategy.project_enemy_positions(
        Vector2(10, 20),
        speed=100.0,
        heading=0.0,
        sample_times=(0.5,),
    )

    sample_time, point = projected[0]

    assert sample_time == pytest.approx(0.5)
    assert point.x == pytest.approx(60.0)
    assert point.y == pytest.approx(20.0)


def test_enemy_projection_helper_returns_expected_future_point_heading_north():
    projected = Strategy.project_enemy_positions(
        Vector2(10, 20),
        speed=100.0,
        heading=math.pi / 2,
        sample_times=(0.5,),
    )

    sample_time, point = projected[0]

    assert sample_time == pytest.approx(0.5)
    assert point.x == pytest.approx(10.0)
    assert point.y == pytest.approx(70.0)


def test_safety_gate_overrides_wall_facing_boundary_heading():
    s = Snake(1, Config.WORLD_RADIUS - 60, 0, 0)
    s.mass = 5000
    s.recompute_segments()
    state = Perception(vision_radius=100).build(s, [s], [])

    safe_angle, safe_boost, overridden, reason = SafetyGate().filter_action(state, 0.0, True)

    assert overridden is True
    assert reason == "boundary_too_close"
    assert safe_boost is False
    assert safe_angle == pytest.approx(math.pi)


def test_safety_gate_allows_escape_boundary_heading():
    s = Snake(1, Config.WORLD_RADIUS - 60, 0, math.pi)
    s.mass = 5000
    s.recompute_segments()
    state = Perception(vision_radius=100).build(s, [s], [])

    safe_angle, safe_boost, overridden, reason = SafetyGate().filter_action(state, math.pi, True)

    assert overridden is False
    assert reason == "none"
    assert safe_boost is True
    assert safe_angle == pytest.approx(math.pi)


def test_strategy_detects_projected_crossing_risk():
    s = Snake(1, 0, 0, 0)
    s.speed = Config.BASE_SPEED
    state = Perception(vision_radius=200).build(s, [s], [])
    state.visible_snakes = [
        PerceivedSnake(
            id=2,
            head=Vector2(75, 80),
            mass=100,
            distance=110,
            radius=Config.get_radius(100),
            speed=Config.BASE_SPEED,
            heading=-math.pi / 2,
        )
    ]

    res = Strategy()._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)

    assert res.enemy_head_intercept_risk == 2.0
    assert res.enemy_head_intercept_time == pytest.approx(0.5)
    assert res.enemy_head_intercept_distance == pytest.approx(75.0)


def test_strategy_does_not_flag_non_crossing_projected_enemy():
    s = Snake(1, 0, 0, 0)
    s.speed = Config.BASE_SPEED
    state = Perception(vision_radius=200).build(s, [s], [])
    state.visible_snakes = [
        PerceivedSnake(
            id=2,
            head=Vector2(75, 80),
            mass=100,
            distance=110,
            radius=Config.get_radius(100),
            speed=Config.BASE_SPEED,
            heading=math.pi / 2,
        )
    ]

    res = Strategy()._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)

    assert res.enemy_head_intercept_risk == 0.0
    assert res.enemy_head_intercept_time is None


def test_safety_gate_overrides_projected_intercept():
    s = Snake(1, 0, 0, 0)
    s.speed = Config.BASE_SPEED
    enemy = Snake(2, 130, 140, -math.pi / 2)
    enemy.speed = Config.BASE_SPEED
    enemy.segments = []
    state = Perception(vision_radius=200).build(s, [s, enemy], [])

    safe_angle, safe_boost, overridden, reason = SafetyGate().filter_action(state, 0.0, True)

    assert overridden is True
    assert reason == "enemy_head_intercept"
    assert safe_boost is False


def test_safety_gate_allows_non_crossing_safe_heading():
    s = Snake(1, 0, 0, 0)
    s.speed = Config.BASE_SPEED
    s.mass = 100
    s.recompute_segments()
    enemy = Snake(2, 75, 80, math.pi / 2)
    enemy.speed = Config.BASE_SPEED
    enemy.segments = []
    state = Perception(vision_radius=200).build(s, [s, enemy], [])

    safe_angle, safe_boost, overridden, reason = SafetyGate().filter_action(state, 0.0, True)

    assert overridden is False
    assert reason == "none"
    assert safe_boost is True
    assert safe_angle == pytest.approx(0.0)

def test_strategy_threat_avoidance():
    # Safe from boundary, but near enemy
    s = Snake(1, 0, 0, 0)
    s.speed = 5.0
    enemy = Snake(2, 50, 0, 0)
    enemy.segments = [Vector2(50, 0)]
    
    p = Perception(vision_radius=100)
    state = p.build(s, [s, enemy], [])
    
    strat = Strategy()
    result = strat.decide(state)
    assert result.mode == StrategyMode.AVOID_THREAT
    assert result.target_pos.x == 50
    assert result.defensive_reason == "Forward danger"

def test_strategy_food_seeking_when_safe():
    s = Snake(1, 0, 0, 0)
    s.speed = 5.0
    f1 = FoodItem(10, 0, 1.0)
    p = Perception(vision_radius=100)
    state = p.build(s, [s], [f1])
    
    strat = Strategy()
    result = strat.decide(state)
    assert result.mode == StrategyMode.SEEK_FOOD

def test_strategy_prefers_higher_value_nearby_food():
    s = Snake(1, 0, 0, 0)
    s.speed = 5.0
    low_value = FoodItem(10, 0, 1.0)
    high_value = FoodItem(30, 0, 4.0)
    p = Perception(vision_radius=100)
    state = p.build(s, [s], [low_value, high_value])

    result = Strategy().decide(state)

    assert result.mode == StrategyMode.SEEK_FOOD
    assert result.target_pos.x == 30

def test_strategy_distant_high_value_does_not_always_win():
    s = Snake(1, 0, 0, 0)
    s.speed = 5.0
    close_reasonable = FoodItem(30, 0, 2.0)
    distant_high_value = FoodItem(500, 0, 5.0)
    p = Perception(vision_radius=600)
    state = p.build(s, [s], [close_reasonable, distant_high_value])

    result = Strategy().decide(state)

    assert result.mode == StrategyMode.SEEK_FOOD
    assert result.target_pos.x == 30

def test_strategy_prefers_front_food_over_similar_behind_food():
    s = Snake(1, 0, 0, 0)
    s.speed = 5.0
    front_food = FoodItem(40, 0, 2.0)
    behind_food = FoodItem(-40, 0, 2.0)
    p = Perception(vision_radius=100)
    state = p.build(s, [s], [behind_food, front_food])

    result = Strategy().decide(state)

    assert result.mode == StrategyMode.SEEK_FOOD
    assert result.target_pos.x == 40

def test_strategy_penalizes_food_near_known_threat():
    s = Snake(1, 0, 0, 0)
    s.speed = 5.0
    risky_high_value = FoodItem(45, 0, 5.0)
    safe_food = FoodItem(40, 80, 2.0)
    p = Perception(vision_radius=100)
    state = p.build(s, [s], [risky_high_value, safe_food])
    state.visible_threats = [
        PerceivedThreat(
            pos=Vector2(40, 0),
            source_id=2,
            distance=40,
            score=0,
            angle_diff=0,
            in_forward_cone=True,
            radius=6.0,
        )
    ]

    result = Strategy().decide(state)

    assert result.mode == StrategyMode.SEEK_FOOD
    assert result.target_pos.x == 40
    assert result.target_pos.y == 80

def test_steering_valid_heading_seek():
    s = Snake(1, 100, 100, 0)
    f = FoodItem(200, 100, 1.0)
    p = Perception(vision_radius=500)
    state = p.build(s, [s], [f])
    
    strat = Strategy()
    strat_result = strat.decide(state)
    
    steer = Steering()
    steer_result = steer.compute(strat_result, state)
    
    assert steer_result.heading == 0.0 # From (100,100) to (200,100) is 0 radians
    assert isinstance(steer_result.heading, float)

def test_steering_valid_heading_avoid_threat():
    s = Snake(1, 100, 100, 0)
    enemy = Snake(2, 200, 100, 0) # Enemy is directly to the right (0 radians)
    enemy.segments = [Vector2(200, 100)]
    
    p = Perception(vision_radius=500)
    state = p.build(s, [s, enemy], [])
    
    strat = Strategy()
    strat_result = strat.decide(state)
    assert strat_result.mode == StrategyMode.AVOID_THREAT
    
    steer = Steering()
    steer_result = steer.compute(strat_result, state)
    
    # We want to steer perpendicular to the enemy, so we should head left/right
    # In this case angle_diff is 0, so it steers left (my_angle - pi/2 = -pi/2)
    assert steer_result.heading == pytest.approx(-math.pi / 2)


def test_steering_follows_pressure_escape_target_directly():
    s = Snake(1, 0, 0, 0)
    state = Perception(vision_radius=500).build(s, [s], [])
    strat_result = StrategyResult(
        mode=StrategyMode.AVOID_THREAT,
        target_pos=Vector2(100, 0),
        defensive_reason="Pressure escape",
    )

    steer_result = Steering().compute(strat_result, state)

    assert steer_result.heading == pytest.approx(0.0)

def test_controller_returns_action_no_boost():
    s = Snake(1, 0, 0, 0)
    s.speed = 5.0
    f = FoodItem(100, 0, 1.0)
    
    controller = BotController(s)
    action = controller.update([s], [f])
    
    assert hasattr(action, 'target_angle')
    assert hasattr(action, 'boost')
    assert not action.boost # 7. Controller does not boost by default


def test_controller_applies_safety_gate_to_live_action():
    with legacy_controller_path():
        s = Snake(1, 0, 0, 0)
        s.speed = Config.BASE_SPEED
        food = FoodItem(100, 0, 5.0)
        enemy = Snake(2, 130, 140, -math.pi / 2)
        enemy.speed = Config.BASE_SPEED
        enemy.segments = []

        controller = BotController(s)
        action = controller.update([s, enemy], [food])

        assert action.target_angle != pytest.approx(0.0)
        assert s.target_angle == pytest.approx(action.target_angle)
        assert controller.last_decision is not None
        assert controller.last_decision["requested_heading"] == pytest.approx(0.0)
        assert controller.last_decision["final_heading"] == pytest.approx(action.target_angle)
        assert controller.last_decision["safety_gate_overridden"] is True
        assert controller.last_decision["safety_gate_reason"] == "enemy_head_intercept"
        assert controller.last_decision["requested_heading_quality"] is not None
        assert controller.last_decision["final_heading_quality"] is not None
        assert controller.last_decision["safetygate_fallback_quality"] is not None
        assert controller.last_decision["fallback_materially_safer"] is not None
        assert controller.last_decision["nearest_head_clearance"] is not None
        assert not action.boost


def test_controller_decision_includes_safetygate_quality_without_override():
    s = Snake(1, 0, 0, 0)
    s.speed = Config.BASE_SPEED
    controller = BotController(s)
    controller.update([s], [FoodItem(100, 0, 1.0)])

    assert controller.last_decision is not None
    assert controller.last_decision["requested_heading_quality"] is not None
    assert controller.last_decision["final_heading_quality"] is not None
    assert controller.last_decision["requested_heading_risk"] is not None
    assert controller.last_decision["final_heading_risk"] is not None
    assert controller.last_decision["safetygate_fallback_quality"] is None
    assert controller.last_decision["fallback_materially_safer"] is None


def test_controller_decision_includes_live_geometry_comparison_telemetry():
    s = Snake(1, 0, 0, 0)
    enemy = Snake(2, 80, 0, 0)
    enemy.scale = 1.0
    enemy.segments = [Vector2(80, 0), Vector2(90, 0)]
    controller = BotController(s)
    controller.update([s, enemy], [])

    assert controller.last_decision is not None
    assert controller.last_decision["geometry_controller_authority_enabled"] is False
    assert controller.last_decision["legacy_requested_heading"] is not None
    assert controller.last_decision["legacy_final_heading"] is not None
    assert controller.last_decision["geometry_selected_heading"] is not None
    assert controller.last_decision["geometry_agrees_with_legacy_final"] in {True, False}
    assert controller.last_decision["geometry_top_candidates"]
    assert controller.last_decision["nearest_scale_body_clearance"] is not None
    assert controller.last_decision["geometry_radar_best_open_distance"] is not None
    assert controller.last_decision["geometry_swept_selected_min_clearance"] is not None
    assert controller.last_decision["geometry_radar_clearance_disagreement"] in {True, False}


def test_geometry_foundation_decision_includes_current_clearance_telemetry():
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = True
    Config.LEGACY_CONTROLLER_TELEMETRY_ENABLED = True
    snake = Snake(1, 0, 0, 0)
    enemy = Snake(2, 20, 0, 0)
    enemy.segments = [Vector2(20, 0)]
    controller = BotController(snake)

    controller.update([snake, enemy], [])

    assert controller.last_decision["controller_architecture"] == "geometry_foundation"
    assert controller.last_decision["geometry_foundation_current_clearance_included"] is True
    assert controller.last_decision["geometry_foundation_current_body_clearance"] is not None
    assert controller.last_decision["geometry_foundation_effective_body_clearance"] is not None
    assert controller.last_decision["geometry_foundation_effective_total_clearance"] is not None
    assert controller.last_decision["geometry_foundation_effective_clearance_source"] is not None
    assert controller.last_decision["geometry_foundation_clearance_pressure_level"] in {
        "safe",
        "caution",
        "danger",
        "collision",
    }
    assert "geometry_foundation_no_safe_candidate" in controller.last_decision
    assert "geometry_foundation_observed_movement_heading" in controller.last_decision
    assert "geometry_foundation_selected_vs_observed_heading_error" in controller.last_decision
    assert controller.last_decision["geometry_foundation_selected_heading_reachable"] is None
    assert controller.last_decision["geometry_foundation_reachable_within_horizon"] in {True, False}
    assert controller.last_decision["geometry_foundation_max_reachable_turn"] is not None
    assert controller.last_decision["geometry_foundation_reachable_candidate_count"] >= 0


def test_geometry_foundation_observed_movement_heading_after_two_frames():
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = True
    Config.LEGACY_CONTROLLER_TELEMETRY_ENABLED = False
    snake = Snake(1, 0, 0, 0)
    controller = BotController(snake)

    controller.update([snake], [])
    snake.pos = Vector2(10.0, 0.0)
    controller.snake = snake
    controller.update([snake], [])

    assert controller.last_decision["geometry_foundation_observed_movement_heading"] == pytest.approx(0.0)
    assert isinstance(
        controller.last_decision["geometry_foundation_selected_vs_observed_heading_error"],
        float,
    )
    assert controller.last_decision["geometry_foundation_selected_heading_reachable"] in {True, False}
    assert controller.last_decision["geometry_foundation_turn_lag_pressure"] in {
        "safe",
        "caution",
        "danger",
    }
    assert controller.last_decision["geometry_foundation_heading_error_from_observed"] is not None
    assert controller.last_decision["geometry_foundation_turn_lag_penalty"] >= 0.0


class _FixedStrategy:
    def decide(self, perception_state):
        return StrategyResult(
            mode=StrategyMode.SEEK_FOOD,
            target_pos=Vector2(100, 0),
        )


class _FixedShadowStrategy:
    def decide(self, perception_state):
        return StrategyResult(
            mode=StrategyMode.SHADOW_TARGET,
            target_pos=Vector2(100, 0),
            defensive_reason="Shadow target",
            shadow_target_id=2,
            shadow_distance_error=25.0,
            shadow_target_heading=0.0,
            shadow_target_boosting=False,
            shadow_requested_boost=False,
        )


class _SequenceSafetyGate:
    def __init__(self, reasons, telemetry=None, final_boost=False):
        self.reasons = list(reasons)
        self.telemetry = telemetry or {}
        self.final_boost = final_boost
        self.last_telemetry = {}

    def filter_action(self, perception_state, requested_angle, requested_boost, **kwargs):
        reason = self.reasons.pop(0) if self.reasons else "none"
        overridden = reason in {"projected_collision", "tactical_lookahead_collision"}
        self.last_telemetry = {
            "requested_heading_quality": {"quality_score": -1.0, "collision_count": 1},
            "final_heading_quality": {"quality_score": -0.2, "collision_count": 0},
            "safetygate_fallback_quality": {
                "materially_safer": overridden,
                "better_than_requested": overridden,
            } if overridden else None,
            "nearest_body_clearance": 12.0,
            "nearest_head_clearance": 24.0,
            "requested_heading_risk": 1.0,
            "final_heading_risk": 0.2,
            "fallback_materially_safer": overridden if overridden else None,
        }
        self.last_telemetry.update(self.telemetry)
        return requested_angle, self.final_boost, overridden, reason


class _FixedUnifiedScorer:
    def __init__(
        self,
        *,
        selected_heading=1.0,
        selected_score=200.0,
        final_score=100.0,
        selected_reason=None,
        selected_min_body_clearance=None,
        final_min_body_clearance=None,
    ):
        self.selected_heading = selected_heading
        self.selected_score = selected_score
        self.final_score = final_score
        self.selected_reason = selected_reason
        self.selected_min_body_clearance = selected_min_body_clearance
        self.final_min_body_clearance = final_min_body_clearance

    def choose(
        self,
        perception_state,
        *,
        current_heading,
        requested_heading,
        final_heading,
        projected_collision_chain_length=0,
        tactical_collision_chain_length=0,
    ):
        selected = HeadingScore(
            heading=self.selected_heading,
            total_score=self.selected_score,
            body_clearance_score=0.0,
            head_clearance_score=0.0,
            projected_collision_score=0.0,
            open_space_score=1.0,
            boundary_score=1.0,
            turn_cost_penalty=0.0,
            collision_chain_penalty=0.0,
            nearest_body_clearance=None,
            nearest_head_clearance=None,
            collision_risk=0.0,
            enemy_head_intercept_risk=0.0,
            min_projected_body_clearance=self.selected_min_body_clearance,
            reason=self.selected_reason,
        )
        final = HeadingScore(
            heading=final_heading,
            total_score=self.final_score,
            body_clearance_score=0.0,
            head_clearance_score=0.0,
            projected_collision_score=0.0,
            open_space_score=1.0,
            boundary_score=1.0,
            turn_cost_penalty=0.0,
            collision_chain_penalty=0.0,
            nearest_body_clearance=None,
            nearest_head_clearance=None,
            collision_risk=0.0,
            enemy_head_intercept_risk=0.0,
            min_projected_body_clearance=self.final_min_body_clearance,
            reason=None,
        )
        current = HeadingScore(
            heading=current_heading,
            total_score=self.final_score,
            body_clearance_score=0.0,
            head_clearance_score=0.0,
            projected_collision_score=0.0,
            open_space_score=1.0,
            boundary_score=1.0,
            turn_cost_penalty=0.0,
            collision_chain_penalty=0.0,
            nearest_body_clearance=None,
            nearest_head_clearance=None,
            collision_risk=0.0,
            enemy_head_intercept_risk=0.0,
            reason=None,
        )
        requested = HeadingScore(
            heading=requested_heading,
            total_score=self.final_score,
            body_clearance_score=0.0,
            head_clearance_score=0.0,
            projected_collision_score=0.0,
            open_space_score=1.0,
            boundary_score=1.0,
            turn_cost_penalty=0.0,
            collision_chain_penalty=0.0,
            nearest_body_clearance=None,
            nearest_head_clearance=None,
            collision_risk=0.0,
            enemy_head_intercept_risk=0.0,
            reason=None,
        )
        return UnifiedHeadingChoice(
            selected_heading=self.selected_heading,
            selected_score=self.selected_score,
            current_heading_score=current,
            requested_heading_score=requested,
            final_heading_score=final,
            best_heading_score=selected,
            top_candidates=[selected, final, current],
        )


def test_projected_collision_chain_increments_and_resets():
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = False
    s = Snake(1, 0, 0, 0)
    controller = BotController(s)
    controller.strategy = _FixedStrategy()
    controller.safety_gate = _SequenceSafetyGate([
        "projected_collision",
        "projected_collision",
        "none",
    ])

    controller.update([s], [])
    assert controller.last_decision["projected_collision_chain_length"] == 1
    assert controller.last_decision["tactical_collision_chain_length"] == 0

    controller.update([s], [])
    assert controller.last_decision["projected_collision_chain_length"] == 2

    controller.update([s], [])
    assert controller.last_decision["projected_collision_chain_length"] == 0


def test_tactical_collision_chain_increments_and_resets():
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = False
    s = Snake(1, 0, 0, 0)
    controller = BotController(s)
    controller.strategy = _FixedStrategy()
    controller.safety_gate = _SequenceSafetyGate([
        "tactical_lookahead_collision",
        "boost_tactical_lookahead_collision",
        "projected_collision",
    ])

    controller.update([s], [])
    assert controller.last_decision["tactical_collision_chain_length"] == 1
    assert controller.last_decision["projected_collision_chain_length"] == 0

    controller.update([s], [])
    assert controller.last_decision["tactical_collision_chain_length"] == 2

    controller.update([s], [])
    assert controller.last_decision["tactical_collision_chain_length"] == 0
    assert controller.last_decision["projected_collision_chain_length"] == 1


def _shadow_abort_controller(telemetry, initial_chain=None):
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = False
    s = Snake(1, 0, 0, 0)
    controller = BotController(s)
    controller.strategy = _FixedShadowStrategy()
    controller.safety_gate = _SequenceSafetyGate(["projected_collision"], telemetry)
    if initial_chain is None:
        initial_chain = BotController.SHADOW_ABORT_PROJECTED_CHAIN_FRAMES - 1
    controller._projected_collision_chain_length = initial_chain
    controller.update([s], [])
    return controller


def test_shadow_target_aborts_on_projected_chain_negative_body_clearance():
    controller = _shadow_abort_controller({
        "nearest_body_clearance": -1.0,
        "nearest_head_clearance": 24.0,
        "final_heading_risk": 0.2,
    })

    assert controller.last_decision["strategy_mode"] == StrategyMode.RECOVER_AFTER_PRESSURE.value
    assert controller.last_decision["shadow_abort_active"] is True
    assert (
        controller.last_decision["shadow_abort_reason"]
        == "projected_chain_negative_body_clearance"
    )
    assert (
        controller.last_decision["shadow_abort_cooldown_remaining"]
        == BotController.SHADOW_ABORT_COOLDOWN_FRAMES
    )


def test_shadow_target_aborts_on_projected_chain_negative_head_clearance():
    controller = _shadow_abort_controller({
        "nearest_body_clearance": 12.0,
        "nearest_head_clearance": -1.0,
        "final_heading_risk": 0.2,
    })

    assert controller.last_decision["strategy_mode"] == StrategyMode.RECOVER_AFTER_PRESSURE.value
    assert (
        controller.last_decision["shadow_abort_reason"]
        == "projected_chain_negative_head_clearance"
    )


def test_shadow_target_aborts_on_projected_chain_high_final_risk():
    controller = _shadow_abort_controller({
        "nearest_body_clearance": 12.0,
        "nearest_head_clearance": 24.0,
        "final_heading_risk": BotController.SHADOW_ABORT_RISK_THRESHOLD,
    })

    assert controller.last_decision["strategy_mode"] == StrategyMode.RECOVER_AFTER_PRESSURE.value
    assert controller.last_decision["shadow_abort_reason"] == "projected_chain_final_risk"


def test_shadow_target_aborts_early_on_sustained_projected_chain_high_final_risk():
    controller = _shadow_abort_controller({
        "nearest_body_clearance": 12.0,
        "nearest_head_clearance": 24.0,
        "final_heading_risk": BotController.SHADOW_ABORT_RISK_THRESHOLD,
    }, initial_chain=BotController.SHADOW_ABORT_HIGH_RISK_PROJECTED_CHAIN_FRAMES - 1)

    assert controller.last_decision["strategy_mode"] == StrategyMode.RECOVER_AFTER_PRESSURE.value
    assert controller.last_decision["shadow_abort_reason"] == "projected_chain_final_risk"
    assert (
        controller.last_decision["shadow_abort_trigger_chain_length"]
        == BotController.SHADOW_ABORT_HIGH_RISK_PROJECTED_CHAIN_FRAMES
    )
    assert (
        controller.last_decision["shadow_abort_high_risk_projected_chain_threshold"]
        == BotController.SHADOW_ABORT_HIGH_RISK_PROJECTED_CHAIN_FRAMES
    )


def test_shadow_target_does_not_abort_high_final_risk_below_early_chain_threshold():
    controller = _shadow_abort_controller({
        "nearest_body_clearance": 12.0,
        "nearest_head_clearance": 24.0,
        "final_heading_risk": BotController.SHADOW_ABORT_RISK_THRESHOLD,
    }, initial_chain=BotController.SHADOW_ABORT_HIGH_RISK_PROJECTED_CHAIN_FRAMES - 2)

    assert controller.last_decision["strategy_mode"] == StrategyMode.SHADOW_TARGET.value
    assert controller.last_decision["shadow_abort_active"] is False
    assert controller.last_decision["shadow_abort_reason"] is None
    assert controller.last_decision["shadow_abort_trigger_chain_length"] is None


def test_shadow_target_does_not_abort_on_single_projected_collision_frame():
    controller = _shadow_abort_controller({
        "nearest_body_clearance": -1.0,
        "nearest_head_clearance": -1.0,
        "final_heading_risk": 1.0,
    }, initial_chain=0)

    assert controller.last_decision["strategy_mode"] == StrategyMode.SHADOW_TARGET.value
    assert controller.last_decision["shadow_abort_active"] is False
    assert controller.last_decision["shadow_abort_reason"] is None


def test_shadow_target_does_not_abort_when_clearance_and_risk_are_safe():
    controller = _shadow_abort_controller({
        "nearest_body_clearance": 12.0,
        "nearest_head_clearance": 24.0,
        "final_heading_risk": 0.2,
    })

    assert controller.last_decision["strategy_mode"] == StrategyMode.SHADOW_TARGET.value
    assert controller.last_decision["shadow_abort_active"] is False
    assert controller.last_decision["shadow_abort_reason"] is None


def test_shadow_abort_cooldown_prevents_immediate_shadow_reentry():
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = False
    s = Snake(1, 0, 0, 0)
    controller = BotController(s)
    controller.strategy = _FixedShadowStrategy()
    controller.safety_gate = _SequenceSafetyGate(
        ["projected_collision", "none"],
        {
            "nearest_body_clearance": -1.0,
            "nearest_head_clearance": 24.0,
            "final_heading_risk": 0.2,
        },
    )
    controller._projected_collision_chain_length = (
        BotController.SHADOW_ABORT_PROJECTED_CHAIN_FRAMES - 1
    )

    controller.update([s], [])
    assert (
        controller.last_decision["shadow_abort_reason"]
        == "projected_chain_negative_body_clearance"
    )

    controller.update([s], [])

    assert controller.last_decision["strategy_mode"] == StrategyMode.RECOVER_AFTER_PRESSURE.value
    assert controller.last_decision["shadow_abort_active"] is True
    assert controller.last_decision["shadow_abort_reason"] == "cooldown"


def _unified_override_controller(*, safety_reasons=None, telemetry=None, scorer=None, final_boost=False):
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = False
    s = Snake(1, 0, 0, 0)
    controller = BotController(s)
    controller.strategy = _FixedStrategy()
    controller.safety_gate = _SequenceSafetyGate(
        safety_reasons or ["none"],
        telemetry or {},
        final_boost=final_boost,
    )
    controller.unified_heading_scorer = scorer or _FixedUnifiedScorer()
    return controller, s


def test_unified_scorer_does_not_override_normal_frame_even_when_better():
    controller, s = _unified_override_controller(
        scorer=_FixedUnifiedScorer(selected_heading=1.25, selected_score=200.0, final_score=100.0),
    )

    action = controller.update([s], [])

    assert controller.last_decision["unified_scorer_override_active"] is False
    assert controller.last_decision["unified_scorer_override_reason"] is None
    assert action.target_angle == pytest.approx(0.0)
    assert controller.last_decision["final_heading"] == pytest.approx(0.0)


def test_unified_scorer_overrides_projected_collision_emergency_when_materially_better():
    controller, s = _unified_override_controller(
        safety_reasons=["projected_collision"],
        scorer=_FixedUnifiedScorer(selected_heading=1.25, selected_score=200.0, final_score=100.0),
    )

    action = controller.update([s], [])

    assert controller.last_decision["unified_scorer_override_active"] is True
    assert (
        controller.last_decision["unified_scorer_override_reason"]
        == "safety_gate_projected_collision"
    )
    assert controller.last_decision["unified_scorer_score_delta"] == pytest.approx(100.0)
    assert action.target_angle == pytest.approx(1.25)
    assert controller.last_decision["final_heading"] == pytest.approx(1.25)
    assert controller.last_decision["unified_scorer_original_final_heading"] == pytest.approx(0.0)
    assert controller.last_decision["unified_scorer_applied_heading"] == pytest.approx(1.25)


def test_unified_scorer_overrides_negative_body_clearance_emergency():
    controller, s = _unified_override_controller(
        telemetry={"nearest_body_clearance": -1.0},
        scorer=_FixedUnifiedScorer(selected_heading=1.0, selected_score=200.0, final_score=100.0),
    )

    controller.update([s], [])

    assert controller.last_decision["unified_scorer_override_active"] is True
    assert controller.last_decision["unified_scorer_override_reason"] == "negative_body_clearance"


def test_unified_scorer_overrides_negative_head_clearance_emergency():
    controller, s = _unified_override_controller(
        telemetry={"nearest_body_clearance": 10.0, "nearest_head_clearance": -1.0},
        scorer=_FixedUnifiedScorer(selected_heading=1.0, selected_score=200.0, final_score=100.0),
    )

    controller.update([s], [])

    assert controller.last_decision["unified_scorer_override_active"] is True
    assert controller.last_decision["unified_scorer_override_reason"] == "negative_head_clearance"


def test_unified_scorer_overrides_final_heading_risk_emergency():
    controller, s = _unified_override_controller(
        telemetry={
            "nearest_body_clearance": 10.0,
            "nearest_head_clearance": 10.0,
            "final_heading_risk": 1.0,
        },
        scorer=_FixedUnifiedScorer(selected_heading=1.0, selected_score=200.0, final_score=100.0),
    )

    controller.update([s], [])

    assert controller.last_decision["unified_scorer_override_active"] is True
    assert controller.last_decision["unified_scorer_override_reason"] == "final_heading_risk"


def test_unified_scorer_does_not_override_below_score_margin():
    controller, s = _unified_override_controller(
        safety_reasons=["projected_collision"],
        scorer=_FixedUnifiedScorer(
            selected_heading=1.0,
            selected_score=149.0,
            final_score=100.0,
        ),
    )

    action = controller.update([s], [])

    assert controller.last_decision["unified_scorer_score_delta"] == pytest.approx(49.0)
    assert controller.last_decision["unified_scorer_override_active"] is False
    assert action.target_angle == pytest.approx(0.0)


def test_unified_scorer_negative_clearance_recovery_uses_lower_projected_margin():
    controller, s = _unified_override_controller(
        telemetry={"nearest_body_clearance": -10.0},
        scorer=_FixedUnifiedScorer(
            selected_heading=1.0,
            selected_score=125.0,
            final_score=100.0,
            selected_reason="negative_body_clearance",
            selected_min_body_clearance=-4.0,
            final_min_body_clearance=-7.0,
        ),
    )

    action = controller.update([s], [])

    assert controller.last_decision["unified_scorer_override_active"] is True
    assert controller.last_decision["unified_scorer_negative_clearance_override_active"] is True
    assert (
        controller.last_decision["unified_scorer_override_reason"]
        == "negative_body_clearance_projected_improvement"
    )
    assert controller.last_decision["unified_scorer_score_delta"] == pytest.approx(25.0)
    assert (
        controller.last_decision["unified_scorer_projected_body_clearance_improvement"]
        == pytest.approx(3.0)
    )
    assert action.target_angle == pytest.approx(1.0)


def test_unified_scorer_negative_clearance_recovery_requires_projected_improvement():
    controller, s = _unified_override_controller(
        telemetry={"nearest_body_clearance": -10.0},
        scorer=_FixedUnifiedScorer(
            selected_heading=1.0,
            selected_score=125.0,
            final_score=100.0,
            selected_reason="negative_body_clearance",
            selected_min_body_clearance=-6.0,
            final_min_body_clearance=-7.0,
        ),
    )

    action = controller.update([s], [])

    assert (
        controller.last_decision["unified_scorer_projected_body_clearance_improvement"]
        == pytest.approx(1.0)
    )
    assert controller.last_decision["unified_scorer_negative_clearance_override_active"] is False
    assert controller.last_decision["unified_scorer_override_active"] is False
    assert action.target_angle == pytest.approx(0.0)


def test_unified_scorer_negative_clearance_recovery_requires_lower_score_margin():
    controller, s = _unified_override_controller(
        telemetry={"nearest_body_clearance": -10.0},
        scorer=_FixedUnifiedScorer(
            selected_heading=1.0,
            selected_score=119.0,
            final_score=100.0,
            selected_reason="negative_body_clearance",
            selected_min_body_clearance=-4.0,
            final_min_body_clearance=-7.0,
        ),
    )

    controller.update([s], [])

    assert controller.last_decision["unified_scorer_score_delta"] == pytest.approx(19.0)
    assert controller.last_decision["unified_scorer_negative_clearance_override_active"] is False
    assert controller.last_decision["unified_scorer_override_active"] is False


def test_unified_scorer_negative_clearance_recovery_requires_best_reason():
    controller, s = _unified_override_controller(
        telemetry={"nearest_body_clearance": -10.0},
        scorer=_FixedUnifiedScorer(
            selected_heading=1.0,
            selected_score=125.0,
            final_score=100.0,
            selected_reason="projected_collision_risk",
            selected_min_body_clearance=-4.0,
            final_min_body_clearance=-7.0,
        ),
    )

    controller.update([s], [])

    assert controller.last_decision["unified_scorer_negative_clearance_override_active"] is False
    assert controller.last_decision["unified_scorer_override_active"] is False


def test_unified_scorer_negative_clearance_recovery_requires_projected_data():
    controller, s = _unified_override_controller(
        telemetry={"nearest_body_clearance": -10.0},
        scorer=_FixedUnifiedScorer(
            selected_heading=1.0,
            selected_score=125.0,
            final_score=100.0,
            selected_reason="negative_body_clearance",
            selected_min_body_clearance=None,
            final_min_body_clearance=-7.0,
        ),
    )

    controller.update([s], [])

    assert controller.last_decision["unified_scorer_projected_body_clearance_improvement"] is None
    assert controller.last_decision["unified_scorer_negative_clearance_override_active"] is False
    assert controller.last_decision["unified_scorer_override_active"] is False


def test_unified_scorer_override_keeps_safety_gate_boost_value():
    controller, s = _unified_override_controller(
        safety_reasons=["projected_collision"],
        scorer=_FixedUnifiedScorer(selected_heading=1.0, selected_score=200.0, final_score=100.0),
        final_boost=True,
    )

    action = controller.update([s], [])

    assert controller.last_decision["unified_scorer_override_active"] is True
    assert action.target_angle == pytest.approx(1.0)
    assert action.boost is True
    assert controller.last_decision["final_boost"] is True


def test_unified_scorer_override_frame_count_increments_and_resets():
    s = Snake(1, 0, 0, 0)
    controller = BotController(s)
    controller.strategy = _FixedStrategy()
    controller.safety_gate = _SequenceSafetyGate([
        "projected_collision",
        "projected_collision",
        "none",
    ])
    controller.unified_heading_scorer = _FixedUnifiedScorer(
        selected_heading=1.0,
        selected_score=200.0,
        final_score=100.0,
    )

    controller.update([s], [])
    assert controller.last_decision["unified_scorer_override_frames_count"] == 1

    controller.update([s], [])
    assert controller.last_decision["unified_scorer_override_frames_count"] == 2

    controller.update([s], [])
    assert controller.last_decision["unified_scorer_override_active"] is False
    assert controller.last_decision["unified_scorer_override_frames_count"] == 0


def test_missing_scale_body_data_does_not_crash_telemetry():
    s = Snake(1, 0, 0, 0)
    enemy = Snake(2, 80, 8, 0)
    enemy.scale = None
    enemy.body_part_count = None
    enemy.fractional_body = None
    enemy.segments = [enemy.pos.copy()]

    controller = BotController(s)
    controller.update([s, enemy], [])

    assert controller.last_decision is not None
    assert "nearest_body_clearance" in controller.last_decision
    assert controller.last_decision["requested_heading_quality"] is not None


def test_controller_requests_escape_boost_for_clear_pressure_lane():
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = False
    class PressureEscapeStrategy:
        def decide(self, perception_state):
            return StrategyResult(
                mode=StrategyMode.AVOID_THREAT,
                target_pos=Vector2(220, 0),
                defensive_reason="Pressure escape",
            )

    s = Snake(1, 0, 0, 0)
    s.mass = 500
    s.speed = Config.BASE_SPEED
    s.recompute_segments()
    enemy = Snake(2, 0, 220, 0)
    enemy.segments = [Vector2(index * 8, 220) for index in range(20)]
    pressure_snakes = []
    for index in range(BotController.ESCAPE_BOOST_THREAT_COUNT):
        angle = math.radians(110 + index * 8)
        pressure = Snake(20 + index, math.cos(angle) * 220, math.sin(angle) * 220, angle)
        pressure.segments = []
        pressure_snakes.append(pressure)

    controller = BotController(s)
    controller.strategy = PressureEscapeStrategy()
    action = controller.update([s, enemy, *pressure_snakes], [])

    assert controller.last_decision is not None
    assert controller.last_decision["requested_boost"] is True
    assert action.boost is True


def test_controller_does_not_boost_into_dense_pressure_pocket():
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = False
    class PressureEscapeStrategy:
        def decide(self, perception_state):
            return StrategyResult(
                mode=StrategyMode.AVOID_THREAT,
                target_pos=Vector2(220, 0),
                defensive_reason="Pressure escape",
            )

    s = Snake(1, 0, 0, 0)
    s.mass = 500
    s.speed = Config.BASE_SPEED
    s.recompute_segments()
    enemy = Snake(2, 0, 220, 0)
    enemy.segments = [Vector2(index * 4, 220) for index in range(90)]

    controller = BotController(s)
    controller.strategy = PressureEscapeStrategy()
    action = controller.update([s, enemy], [])

    assert controller.last_decision is not None
    assert controller.last_decision["requested_boost"] is False
    assert action.boost is False


def test_controller_blocks_dense_multi_snake_pressure_boost_even_in_clear_lane():
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = False
    class PressureEscapeStrategy:
        def decide(self, perception_state):
            return StrategyResult(
                mode=StrategyMode.AVOID_THREAT,
                target_pos=Vector2(220, 0),
                defensive_reason="Pressure escape",
            )

    s = Snake(1, 0, 0, 0)
    s.mass = 500
    s.speed = Config.BASE_SPEED
    s.recompute_segments()

    upper = Snake(2, -180, 230, 0)
    upper.segments = [Vector2(-220 + index * 4, 230) for index in range(45)]
    lower = Snake(3, -180, -230, 0)
    lower.segments = [Vector2(-220 + index * 4, -230) for index in range(45)]
    dense_snakes = []
    for index in range(BotController.ESCAPE_BOOST_MAX_THREAT_COUNT + 1):
        angle = math.radians(95 + index * 6)
        pressure = Snake(20 + index, math.cos(angle) * 220, math.sin(angle) * 220, angle)
        pressure.segments = []
        dense_snakes.append(pressure)

    controller = BotController(s)
    controller.strategy = PressureEscapeStrategy()
    action = controller.update([s, upper, lower, *dense_snakes], [])

    assert controller.last_decision is not None
    assert controller.last_decision["active_threat_count"] > BotController.ESCAPE_BOOST_MAX_THREAT_COUNT
    assert controller.last_decision["requested_boost"] is False
    assert action.boost is False


def test_controller_limits_escape_boost_to_short_burst():
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = False
    class PressureEscapeStrategy:
        def decide(self, perception_state):
            return StrategyResult(
                mode=StrategyMode.AVOID_THREAT,
                target_pos=Vector2(220, 0),
                defensive_reason="Pressure escape",
            )

    s = Snake(1, 0, 0, 0)
    s.mass = 500
    s.speed = Config.BASE_SPEED
    s.recompute_segments()
    enemy = Snake(2, 0, 220, 0)
    enemy.segments = [Vector2(index * 8, 220) for index in range(20)]
    pressure_snakes = []
    for index in range(BotController.ESCAPE_BOOST_THREAT_COUNT):
        angle = math.radians(110 + index * 8)
        pressure = Snake(20 + index, math.cos(angle) * 220, math.sin(angle) * 220, angle)
        pressure.segments = []
        pressure_snakes.append(pressure)

    controller = BotController(s)
    controller.strategy = PressureEscapeStrategy()
    actions = [controller.update([s, enemy, *pressure_snakes], []) for _ in range(9)]

    assert [action.boost for action in actions[:4]] == [True] * 4
    assert actions[4].boost is False


def test_strategy_pressures_enemy_before_food_when_attack_lane_is_safe():
    s = Snake(1, 0, 0, 0)
    s.mass = 600
    s.speed = 300
    s.recompute_segments()
    enemy = Snake(2, 150, -180, math.pi / 2)
    enemy.mass = 300
    enemy.segments = []
    food = FoodItem(80, 0, 5.0)
    state = Perception(vision_radius=800).build(s, [s, enemy], [food])

    result = Strategy().decide(state)

    assert result.mode == StrategyMode.PRESSURE_ATTACK
    assert result.defensive_reason == "Pressure attack"
    assert result.attack_target_enemy_id == 2
    assert result.target_pos is not None
    assert result.target_pos.y > enemy.pos.y


def test_strategy_does_not_attack_when_enemy_is_too_close():
    s = Snake(1, 0, 0, 0)
    s.mass = 600
    s.recompute_segments()
    enemy = Snake(2, 80, 0, 0)
    enemy.mass = 300
    enemy.recompute_segments()
    state = Perception(vision_radius=800).build(s, [s, enemy], [])

    result = Strategy().decide(state)

    assert result.mode != StrategyMode.PRESSURE_ATTACK


def test_controller_does_not_boost_for_pressure_attack_lane():
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = False
    class PressureAttackStrategy:
        def decide(self, perception_state):
            return StrategyResult(
                mode=StrategyMode.PRESSURE_ATTACK,
                target_pos=Vector2(220, 0),
                defensive_reason="Pressure attack",
            )

    s = Snake(1, 0, 0, 0)
    s.mass = 500
    s.speed = Config.BASE_SPEED
    s.recompute_segments()
    enemy = Snake(2, 260, 120, 0)
    enemy.segments = []

    controller = BotController(s)
    controller.strategy = PressureAttackStrategy()
    action = controller.update([s, enemy], [])

    assert controller.last_decision is not None
    assert controller.last_decision["requested_boost"] is False
    assert action.boost is False


def test_strategy_evaluate_heading_uses_projected_enemy_snake():
    s = Snake(1, 0, 0, 0)
    s.speed = Config.BASE_SPEED
    p = Perception(vision_radius=200)
    state = p.build(s, [s], [])
    state.visible_snakes = [
        PerceivedSnake(
            id=2,
            head=Vector2(75, 80),
            mass=100,
            distance=110,
            radius=10.0,
            speed=Config.BASE_SPEED,
            heading=math.pi / 2,
        )
    ]
    
    strat = Strategy()
    res = strat._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)
    assert res.enemy_head_intercept_risk == 0.0
    
    state.visible_snakes[0].heading = -math.pi / 2
    res = strat._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)
    assert res.enemy_head_intercept_risk == 2.0


def test_strategy_evaluate_heading_uses_dynamic_enemy_radius():
    s = Snake(1, 0, 0, 0)
    s.speed = Config.BASE_SPEED
    p = Perception(vision_radius=200)
    state = p.build(s, [s], [])
    
    state.visible_snakes = [
        PerceivedSnake(
            id=2,
            head=Vector2(75, 30),
            mass=100,
            distance=82,
            radius=1.0,
            speed=Config.BASE_SPEED,
            heading=-math.pi / 2,
        )
    ]
    
    strat = Strategy()
    res_safe = strat._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)
    assert res_safe.enemy_head_intercept_risk == 0.0
    
    state.visible_snakes[0].radius = 40.0
    
    res_danger = strat._evaluate_heading(0.0, 1.0, 0.0, state, 10.0)
    assert res_danger.enemy_head_intercept_risk == 2.0

