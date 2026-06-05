import math

import pytest

from sandbox.bot.controller import BotController
from sandbox.bot.perception import PerceivedObstacle, PerceivedSnake, Perception, PerceptionState
from sandbox.bot.unified_heading_scorer import UnifiedHeadingChoice, UnifiedHeadingScorer
from sandbox.config import Config
from sandbox.snake import Snake
from sandbox.vector import Vector2


def _state(
    *,
    obstacles=None,
    snakes=None,
    angle=0.0,
) -> PerceptionState:
    return PerceptionState(
        my_id=1,
        my_head=Vector2(0, 0),
        my_angle=angle,
        my_mass=Config.INITIAL_MASS,
        my_speed=Config.BASE_SPEED,
        my_radius=Config.get_radius(Config.INITIAL_MASS),
        boundary_distance=Config.WORLD_RADIUS,
        visible_obstacles=obstacles or [],
        visible_snakes=snakes or [],
    )


def test_unified_heading_scorer_returns_candidate_choice():
    choice = UnifiedHeadingScorer().choose(
        _state(),
        current_heading=0.0,
        requested_heading=0.0,
        final_heading=0.0,
    )

    assert isinstance(choice, UnifiedHeadingChoice)
    assert len(choice.top_candidates) == 3
    assert choice.best_heading_score.total_score == pytest.approx(choice.selected_score)
    assert choice.candidate_count >= 32
    assert choice.heading_span > math.pi
    assert choice.unique_top_headings == 3


def test_candidate_generation_evaluates_more_than_tiny_arc():
    choice = UnifiedHeadingScorer().choose(
        _state(),
        current_heading=0.1,
        requested_heading=0.2,
        final_heading=0.3,
    )

    assert choice.candidate_count > 3
    assert choice.heading_span > math.radians(300.0)
    assert choice.turn_cost_spread > 3.0


def test_negative_body_clearance_penalizes_even_when_collision_risk_is_zero():
    my_radius = Config.get_radius(Config.INITIAL_MASS)
    obstacle = PerceivedObstacle(
        pos=Vector2(-1, 0),
        source_id=2,
        distance=1.0,
        radius=my_radius,
    )
    score = UnifiedHeadingScorer().score_heading(
        _state(obstacles=[obstacle]),
        0.0,
        current_heading=0.0,
    )

    assert score.collision_risk == 0.0
    assert score.nearest_body_clearance < 0.0
    assert score.body_clearance_score < 0.0
    assert score.reason == "negative_body_clearance"


def test_candidate_specific_projected_clearance_differs_by_heading():
    my_radius = Config.get_radius(Config.INITIAL_MASS)
    obstacle = PerceivedObstacle(
        pos=Vector2(8, 0),
        source_id=2,
        distance=8.0,
        radius=my_radius,
    )
    scorer = UnifiedHeadingScorer()
    into_body = scorer.score_heading(
        _state(obstacles=[obstacle]),
        0.0,
        current_heading=0.0,
    )
    across_body = scorer.score_heading(
        _state(obstacles=[obstacle]),
        math.pi / 2,
        current_heading=0.0,
    )

    assert into_body.min_projected_body_clearance != across_body.min_projected_body_clearance
    assert across_body.min_projected_body_clearance > into_body.min_projected_body_clearance
    assert across_body.trajectory_clearance_score > into_body.trajectory_clearance_score


def test_higher_body_clearance_scores_better_than_negative_clearance():
    my_radius = Config.get_radius(Config.INITIAL_MASS)
    scorer = UnifiedHeadingScorer()
    negative = scorer.score_heading(
        _state(obstacles=[
            PerceivedObstacle(
                pos=Vector2(-1, 0),
                source_id=2,
                distance=1.0,
                radius=my_radius,
            )
        ]),
        0.0,
        current_heading=0.0,
    )
    safer = scorer.score_heading(
        _state(obstacles=[
            PerceivedObstacle(
                pos=Vector2(260, 80),
                source_id=2,
                distance=272.0,
                radius=my_radius,
            )
        ]),
        0.0,
        current_heading=0.0,
    )

    assert safer.body_clearance_score > negative.body_clearance_score
    assert safer.total_score > negative.total_score


def test_projected_clearance_can_beat_low_turn_stuck_heading():
    my_radius = Config.get_radius(Config.INITIAL_MASS)
    obstacle = PerceivedObstacle(
        pos=Vector2(8, 0),
        source_id=2,
        distance=8.0,
        radius=my_radius,
    )
    scorer = UnifiedHeadingScorer()
    low_turn_stuck = scorer.score_heading(
        _state(obstacles=[obstacle]),
        0.0,
        current_heading=0.0,
    )
    escape_lane = scorer.score_heading(
        _state(obstacles=[obstacle]),
        math.pi / 2,
        current_heading=0.0,
    )

    assert low_turn_stuck.turn_cost_penalty < escape_lane.turn_cost_penalty
    assert escape_lane.total_score > low_turn_stuck.total_score


def test_negative_global_clearance_does_not_flatten_projected_clearance_scores():
    my_radius = Config.get_radius(Config.INITIAL_MASS)
    obstacle = PerceivedObstacle(
        pos=Vector2(8, 0),
        source_id=2,
        distance=8.0,
        radius=my_radius,
    )
    choice = UnifiedHeadingScorer().choose(
        _state(obstacles=[obstacle]),
        current_heading=0.0,
        requested_heading=0.0,
        final_heading=0.0,
    )

    assert choice.clearance_score_spread > 0.0
    assert choice.top_heading_span > 0.0
    assert choice.top_candidates[0].heading != pytest.approx(0.0)


def test_top_candidates_follow_projected_clearance_not_fixed_tiny_arc():
    my_radius = Config.get_radius(Config.INITIAL_MASS)
    obstacle = PerceivedObstacle(
        pos=Vector2(8, 0),
        source_id=2,
        distance=8.0,
        radius=my_radius,
    )
    choice = UnifiedHeadingScorer().choose(
        _state(obstacles=[obstacle]),
        current_heading=0.0,
        requested_heading=0.0,
        final_heading=0.0,
    )
    top_headings = [round(score.heading, 3) for score in choice.top_candidates]

    assert top_headings != [0.0, 0.196, 0.393]
    assert any(abs(abs(score.heading) - math.pi / 2) < math.radians(30.0) for score in choice.top_candidates)


def test_enemy_head_intercept_risk_penalizes_heading():
    scorer = UnifiedHeadingScorer()
    crossing_enemy = PerceivedSnake(
        id=2,
        head=Vector2(75, 80),
        mass=100,
        distance=110,
        radius=Config.get_radius(100),
        speed=Config.BASE_SPEED,
        heading=-math.pi / 2,
    )
    non_crossing_enemy = PerceivedSnake(
        id=2,
        head=Vector2(75, 80),
        mass=100,
        distance=110,
        radius=Config.get_radius(100),
        speed=Config.BASE_SPEED,
        heading=math.pi / 2,
    )

    risky = scorer.score_heading(
        _state(snakes=[crossing_enemy]),
        0.0,
        current_heading=0.0,
    )
    safe = scorer.score_heading(
        _state(snakes=[non_crossing_enemy]),
        0.0,
        current_heading=0.0,
    )

    assert risky.enemy_head_intercept_risk > safe.enemy_head_intercept_risk
    assert risky.total_score < safe.total_score


def test_turn_cost_penalizes_sharp_unnecessary_turns():
    scorer = UnifiedHeadingScorer()
    state = _state()

    straight = scorer.score_heading(state, 0.0, current_heading=0.0)
    reverse = scorer.score_heading(state, math.pi, current_heading=0.0)

    assert reverse.turn_cost_penalty > straight.turn_cost_penalty
    assert reverse.total_score < straight.total_score


def test_controller_records_unified_scorer_telemetry_without_changing_final_action():
    old_survival = Config.SURVIVAL_KERNEL_ENABLED
    old_geometry = Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED
    Config.SURVIVAL_KERNEL_ENABLED = False
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = False
    s = Snake(1, 0, 0, 0)
    controller = BotController(s)

    try:
        action = controller.update([s], [])
    finally:
        Config.SURVIVAL_KERNEL_ENABLED = old_survival
        Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = old_geometry

    assert action.target_angle == pytest.approx(controller.last_decision["final_heading"])
    assert s.target_angle == pytest.approx(action.target_angle)
    assert "unified_scorer_selected_heading" in controller.last_decision
    assert controller.last_decision["unified_scorer_selected_score"] is not None
    assert controller.last_decision["unified_scorer_current_score"] is not None
    assert controller.last_decision["unified_scorer_requested_score"] is not None
    assert controller.last_decision["unified_scorer_final_score"] is not None
    assert isinstance(controller.last_decision["unified_scorer_agrees_with_final"], bool)
    assert len(controller.last_decision["unified_scorer_top_candidates"]) == 3
    assert controller.last_decision["unified_scorer_candidate_count"] >= 32
    assert controller.last_decision["unified_scorer_heading_span"] > math.pi
    assert controller.last_decision["unified_scorer_score_spread"] >= 0.0
    assert controller.last_decision["unified_scorer_clearance_score_spread"] >= 0.0
    assert controller.last_decision["unified_scorer_turn_cost_spread"] >= 0.0


def test_missing_geometry_does_not_crash_scorer():
    s = Snake(1, 0, 0, 0)
    state = Perception(vision_radius=200).build(s, [s], [])

    choice = UnifiedHeadingScorer().choose(
        state,
        current_heading=s.angle,
        requested_heading=s.angle,
        final_heading=s.angle,
    )

    assert choice.selected_heading is not None
    assert choice.best_heading_score.nearest_body_clearance is None
    assert choice.best_heading_score.nearest_head_clearance is None
