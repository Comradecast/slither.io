import math

import pytest

from sandbox.bot.controller import BotController
from sandbox.bot.geometry_foundation_controller import (
    GeometryDecision,
    GeometryFoundationController,
    IntentContext,
    TrajectoryCandidate,
)
from sandbox.bot.strategy import StrategyMode, StrategyResult
from sandbox.config import Config
from sandbox.food import FoodItem
from sandbox.snake import Snake
from sandbox.vector import Vector2


@pytest.fixture(autouse=True)
def restore_controller_flags():
    old_geometry = Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED
    old_legacy = Config.LEGACY_CONTROLLER_TELEMETRY_ENABLED
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = True
    Config.LEGACY_CONTROLLER_TELEMETRY_ENABLED = True
    yield
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = old_geometry
    Config.LEGACY_CONTROLLER_TELEMETRY_ENABLED = old_legacy


def _enemy_body(x, y):
    enemy = Snake(2, x, y, 0)
    enemy.segments = [Vector2(x, y), Vector2(x + 20, y), Vector2(x + 40, y)]
    return enemy


def test_geometry_foundation_controller_active_by_default():
    snake = Snake(1, 0, 0, 0)
    controller = BotController(snake)

    controller.update([snake], [FoodItem(120, 0, 1.0)])

    assert controller.last_decision["controller_architecture"] == "geometry_foundation"
    assert controller.last_decision["geometry_foundation_enabled"] is True


def test_legacy_heading_no_longer_owns_action_when_geometry_is_enabled():
    class DangerousLegacyStrategy:
        def decide(self, perception_state):
            return StrategyResult(
                mode=StrategyMode.SEEK_FOOD,
                target_pos=Vector2(100, 0),
            )

    snake = Snake(1, 0, 0, 0)
    controller = BotController(snake)
    controller.strategy = DangerousLegacyStrategy()
    action = controller.update([snake, _enemy_body(50, 0)], [])

    assert controller.last_decision["legacy_requested_heading"] == pytest.approx(0.0)
    assert action.target_angle != pytest.approx(0.0)
    assert controller.last_decision["final_heading"] == pytest.approx(action.target_angle)


def test_food_bias_cannot_override_survival():
    snake = Snake(1, 0, 0, 0)
    controller = BotController(snake)
    action = controller.update([snake, _enemy_body(60, 0)], [FoodItem(120, 0, 10.0)])

    assert action.target_angle != pytest.approx(0.0)
    assert controller.last_decision["geometry_foundation_collision_imminent"] is False


def test_recovery_is_geometric_not_mode_cooldown():
    snake = Snake(1, 0, 0, 0)
    perception = BotController(snake).perception.build(
        snake,
        [snake, _enemy_body(35, 0)],
        [],
    )
    controller = GeometryFoundationController()
    decision = controller.decide(perception, IntentContext(kind="recover", reason="test"))

    assert decision.selected_candidate.clearance_trend is not None
    assert decision.reason != StrategyMode.RECOVER_AFTER_PRESSURE.value


def test_no_safe_candidate_telemetry_when_all_candidates_imminent():
    snake = Snake(1, 0, 0, 0)
    perception = BotController(snake).perception.build(
        snake,
        [snake, _enemy_body(8, 0)],
        [],
    )
    controller = GeometryFoundationController()
    decision = controller.decide(perception, IntentContext(kind="survive", reason="test"))
    invariant = controller.final_safety_invariant_check(perception, decision)
    telemetry = controller.telemetry(decision, invariant)

    assert decision.no_safe_candidate is True
    assert decision.emergency_selection_reason == "all_candidates_collision_imminent"
    assert invariant.reason == "all_candidates_collision_imminent"
    assert telemetry["geometry_foundation_no_safe_candidate"] is True
    assert telemetry["geometry_foundation_invariant_reason"] == "all_candidates_collision_imminent"
    assert telemetry["geometry_foundation_current_clearance_included"] is True


def test_least_bad_candidate_sort_uses_explicit_clearance_order():
    controller = GeometryFoundationController()

    def candidate(
        heading,
        *,
        total,
        trend,
        body,
        head,
        turn_cost,
    ):
        return TrajectoryCandidate(
            heading=heading,
            boost=False,
            samples=(),
            min_body_clearance=body,
            min_head_clearance=head,
            min_boundary_clearance=1000.0,
            min_total_clearance=total,
            clearance_trend=trend,
            collision_imminent=True,
            survival_score=-100.0,
            intent_score=0.0,
            turn_cost_score=turn_cost,
            diagnostic_score=0.0,
            total_score=-100.0,
            rejection_reason="collision_imminent",
        )

    lower_total = candidate(0.0, total=-10.0, trend=100.0, body=100.0, head=100.0, turn_cost=0.0)
    best_total = candidate(1.0, total=5.0, trend=-100.0, body=-20.0, head=-20.0, turn_cost=-50.0)
    same_total_better_trend = candidate(2.0, total=5.0, trend=10.0, body=-20.0, head=-20.0, turn_cost=-50.0)
    same_trend_better_body = candidate(3.0, total=5.0, trend=10.0, body=1.0, head=-20.0, turn_cost=-50.0)
    same_body_better_head = candidate(4.0, total=5.0, trend=10.0, body=1.0, head=2.0, turn_cost=-50.0)
    lowest_turn_cost = candidate(5.0, total=5.0, trend=10.0, body=1.0, head=2.0, turn_cost=-1.0)

    ranked = sorted(
        [
            lower_total,
            best_total,
            same_total_better_trend,
            same_trend_better_body,
            same_body_better_head,
            lowest_turn_cost,
        ],
        key=controller._least_bad_sort_key,
    )

    assert ranked[0] is lowest_turn_cost
    assert ranked[1] is same_body_better_head
    assert ranked[2] is same_trend_better_body
    assert ranked[-1] is lower_total


def test_shadow_target_no_longer_owns_heading():
    class ShadowLegacyStrategy:
        def decide(self, perception_state):
            return StrategyResult(
                mode=StrategyMode.SHADOW_TARGET,
                target_pos=Vector2(100, 0),
                shadow_target_id=2,
            )

    snake = Snake(1, 0, 0, 0)
    controller = BotController(snake)
    controller.strategy = ShadowLegacyStrategy()
    action = controller.update([snake, _enemy_body(55, 0)], [])

    assert controller.last_decision["legacy_strategy_mode"] == StrategyMode.SHADOW_TARGET.value
    assert action.target_angle != pytest.approx(0.0)


def test_safety_invariant_blocks_bad_geometry_with_materially_safer_fallback():
    snake = Snake(1, 0, 0, 0)
    perception = BotController(snake).perception.build(snake, [snake], [])
    bad = TrajectoryCandidate(
        heading=0.0,
        boost=False,
        samples=(),
        min_body_clearance=-20.0,
        min_head_clearance=None,
        min_boundary_clearance=1000.0,
        min_total_clearance=-20.0,
        clearance_trend=-5.0,
        collision_imminent=True,
        survival_score=-1000.0,
        intent_score=0.0,
        turn_cost_score=0.0,
        diagnostic_score=0.0,
        total_score=100.0,
        rejection_reason="collision_imminent",
    )
    good = TrajectoryCandidate(
        heading=math.pi / 2,
        boost=False,
        samples=(),
        min_body_clearance=80.0,
        min_head_clearance=None,
        min_boundary_clearance=1000.0,
        min_total_clearance=80.0,
        clearance_trend=20.0,
        collision_imminent=False,
        survival_score=200.0,
        intent_score=0.0,
        turn_cost_score=0.0,
        diagnostic_score=0.0,
        total_score=200.0,
        rejection_reason=None,
    )
    decision = GeometryDecision(
        heading=bad.heading,
        boost=False,
        reason="test",
        selected_candidate=bad,
        top_candidates=(bad, good),
        rejected_candidates=(bad,),
        intent_context=IntentContext(kind="survive"),
        survival_score=bad.survival_score,
        intent_score=0.0,
        turn_cost_score=0.0,
        total_score=bad.total_score,
    )

    invariant = GeometryFoundationController().final_safety_invariant_check(perception, decision)

    assert invariant.overridden is True
    assert invariant.heading == pytest.approx(math.pi / 2)
    assert invariant.fallback_materially_safer is True


def test_boost_remains_conservative_when_boost_safety_denies():
    snake = Snake(1, 0, 0, 0)
    snake.mass = Config.BOOST_MIN_MASS
    perception = BotController(snake).perception.build(snake, [snake], [])
    candidate = TrajectoryCandidate(
        heading=0.0,
        boost=True,
        samples=(),
        min_body_clearance=None,
        min_head_clearance=None,
        min_boundary_clearance=1000.0,
        min_total_clearance=1000.0,
        clearance_trend=None,
        collision_imminent=False,
        survival_score=100.0,
        intent_score=0.0,
        turn_cost_score=0.0,
        diagnostic_score=0.0,
        total_score=100.0,
        rejection_reason=None,
    )
    decision = GeometryDecision(
        heading=0.0,
        boost=True,
        reason="test",
        selected_candidate=candidate,
        top_candidates=(candidate,),
        rejected_candidates=(),
        intent_context=IntentContext(kind="survive"),
        survival_score=100.0,
        intent_score=0.0,
        turn_cost_score=0.0,
        total_score=100.0,
    )

    invariant = GeometryFoundationController().final_safety_invariant_check(perception, decision)

    assert invariant.boost is False
    assert invariant.boost_safety.allowed is False
