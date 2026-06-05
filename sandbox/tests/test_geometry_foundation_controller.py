import math
from pathlib import Path

import pytest

from sandbox.bot.controller import BotController
from sandbox.bot.geometry_foundation_controller import (
    GeometryDecision,
    GeometryFoundationController,
    IntentContext,
    TrajectoryCandidate,
)
from sandbox.bot.live_geometry import CandidateGeometry, LiveGeometryAnalysis, LiveGeometryAnalyzer, OpenArc
from sandbox.bot.live_geometry import TrajectorySample
from sandbox.bot.perception import PerceivedObstacle, PerceivedSnake, PerceptionState
from sandbox.bot.safety_gate import BoostSafetyResult
from sandbox.bot.strategy import StrategyMode, StrategyResult
from sandbox.config import Config
from sandbox.food import FoodItem
from sandbox.snake import Snake
from sandbox.vector import Vector2


def _geometry_foundation_source() -> str:
    return Path("sandbox/bot/geometry_foundation_controller.py").read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def restore_controller_flags():
    old_survival = Config.SURVIVAL_KERNEL_ENABLED
    old_geometry = Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED
    old_legacy = Config.LEGACY_CONTROLLER_TELEMETRY_ENABLED
    Config.SURVIVAL_KERNEL_ENABLED = False
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = True
    Config.LEGACY_CONTROLLER_TELEMETRY_ENABLED = True
    yield
    Config.SURVIVAL_KERNEL_ENABLED = old_survival
    Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED = old_geometry
    Config.LEGACY_CONTROLLER_TELEMETRY_ENABLED = old_legacy


def _enemy_body(x, y):
    enemy = Snake(2, x, y, 0)
    enemy.segments = [Vector2(x, y), Vector2(x + 20, y), Vector2(x + 40, y)]
    return enemy


def test_final_invariant_owns_geometry_boost_authority_source():
    source = _geometry_foundation_source()
    invariant_block = source[
        source.index("    def final_safety_invariant_check"):
        source.index("    def candidate_headings")
    ]
    telemetry_block = source[
        source.index("    def telemetry("):
        source.index("    @staticmethod")
    ]

    assert "boost_safety = self._boost_safety(perception_state, final_candidate.heading)" in invariant_block
    assert "final_boost = final_candidate.boost and boost_safety.allowed" in invariant_block
    assert "reason = boost_safety.reason" in invariant_block
    assert '"geometry_foundation_post_invariant_heading": invariant.heading' in telemetry_block
    assert '"geometry_foundation_invariant_reason": invariant.reason' in telemetry_block
    assert '"geometry_foundation_selected_boost_requested": selected_boost_requested' in telemetry_block
    assert '"geometry_foundation_selected_boost_allowed": selected_boost_allowed' in telemetry_block
    assert '"geometry_foundation_final_boost": bool(invariant.boost)' in telemetry_block


def _perception_state(*, obstacles=None, snakes=None, my_scale=None, raw_hazard=None, food=None):
    return PerceptionState(
        my_id=1,
        my_head=Vector2(0.0, 0.0),
        my_angle=0.0,
        my_mass=10.0,
        my_speed=20.0,
        my_radius=6.0,
        my_scale=my_scale,
        boundary_distance=3000.0,
        visible_food=list(food or []),
        visible_obstacles=list(obstacles or []),
        visible_snakes=list(snakes or []),
        raw_hazard=dict(raw_hazard or {}),
    )


def _candidate_geometry(
    *,
    heading=0.0,
    body=100.0,
    head=100.0,
    boundary=1000.0,
    trend=0.0,
    turn_cost=0.0,
):
    total = min(body, head, boundary)
    return CandidateGeometry(
        heading=heading,
        projected_body_clearance_t1=body,
        projected_body_clearance_t3=body,
        projected_body_clearance_t6=body,
        projected_body_clearance_t10=body,
        min_projected_body_clearance=body,
        projected_head_clearance_t1=head,
        projected_head_clearance_t3=head,
        projected_head_clearance_t6=head,
        projected_head_clearance_t10=head,
        min_projected_head_clearance=head,
        clearance_trend=trend,
        radar_open_distance=1000.0,
        angular_sector_blocked=False,
        open_arc_alignment_score=0.0,
        boundary_forward_distance=boundary,
        swept_min_body_clearance=body,
        swept_min_head_clearance=head,
        swept_min_boundary_clearance=boundary,
        swept_min_total_clearance=total,
        swept_clearance_trend=trend,
        swept_collision_imminent=False,
        swept_recovery_score=1.0,
        radar_open_but_swept_blocked=False,
        turn_cost=turn_cost,
        score=0.0,
        reason=None,
        current_body_clearance=body,
        current_head_clearance=head,
        current_boundary_clearance=boundary,
        current_total_clearance=total,
        current_clearance_included=True,
    )


def _trajectory_candidate(*, boost=False, heading=0.0, **overrides):
    values = {
        "heading": heading,
        "boost": boost,
        "samples": (),
        "min_body_clearance": None,
        "min_head_clearance": None,
        "min_boundary_clearance": 1000.0,
        "min_total_clearance": 1000.0,
        "clearance_trend": None,
        "collision_imminent": False,
        "survival_score": 100.0,
        "intent_score": 0.0,
        "turn_cost_score": 0.0,
        "diagnostic_score": 0.0,
        "total_score": 100.0,
        "rejection_reason": None,
    }
    values.update(overrides)
    return TrajectoryCandidate(
        **values,
    )


def _sample(frame, elapsed, x, y, *, body=100.0, head=100.0, boundary=1000.0):
    return TrajectorySample(
        frame=frame,
        elapsed=elapsed,
        x=x,
        y=y,
        heading=0.0,
        body_clearance=body,
        head_clearance=head,
        boundary_clearance=boundary,
        min_clearance=min(body, head, boundary),
    )


def _enemy_head(x, y, *, heading=0.0, wanted_heading=None, speed=100.0, radius=6.0):
    return PerceivedSnake(
        id=2,
        head=Vector2(x, y),
        mass=10.0,
        distance=math.hypot(x, y),
        radius=radius,
        heading=heading,
        wanted_heading=wanted_heading,
        speed=speed,
    )


def _geometry_decision(candidate):
    return GeometryDecision(
        heading=candidate.heading,
        boost=candidate.boost,
        reason="test",
        selected_candidate=candidate,
        top_candidates=(candidate,),
        rejected_candidates=(),
        intent_context=IntentContext(kind="survive"),
        survival_score=candidate.survival_score,
        intent_score=candidate.intent_score,
        turn_cost_score=candidate.turn_cost_score,
        total_score=candidate.total_score,
    )


def test_enemy_intent_features_derive_current_velocity_from_ang_sp():
    state = _perception_state(snakes=[_enemy_head(100.0, 0.0, heading=0.0, speed=42.0)])

    features = GeometryFoundationController.enemy_intent_features(state, state.visible_snakes[0])

    assert features["enemy_current_velocity_x"] == pytest.approx(42.0)
    assert features["enemy_current_velocity_y"] == pytest.approx(0.0)


def test_enemy_intent_features_derive_intended_velocity_from_wang_blend():
    state = _perception_state(
        snakes=[_enemy_head(100.0, 0.0, heading=0.0, wanted_heading=math.pi / 2, speed=40.0)]
    )

    features = GeometryFoundationController.enemy_intent_features(state, state.visible_snakes[0])

    expected_heading = math.pi / 2 * Config.ENEMY_WANG_BLEND
    assert features["enemy_prediction_heading"] == pytest.approx(expected_heading)
    assert features["enemy_prediction_heading"] != pytest.approx(0.0)
    assert features["enemy_prediction_heading"] != pytest.approx(math.pi / 2)
    assert features["enemy_intended_velocity_x"] == pytest.approx(math.cos(expected_heading) * 40.0)
    assert features["enemy_intended_velocity_y"] == pytest.approx(math.sin(expected_heading) * 40.0)
    assert features["enemy_turn_intent_direction"] == 1


def test_enemy_head_intercept_risk_penalizes_converging_candidate_more_than_away():
    controller = GeometryFoundationController()
    samples = (
        _sample(0, 0.0, 0.0, 0.0),
        _sample(10, 0.5, 50.0, 0.0),
    )
    converging = _perception_state(
        snakes=[_enemy_head(100.0, 0.0, heading=math.pi, speed=100.0)],
    )
    moving_away = _perception_state(
        snakes=[_enemy_head(100.0, 0.0, heading=0.0, speed=100.0)],
    )

    converging_metrics = controller._enemy_head_intercept_metrics(converging, samples, 0.0)
    away_metrics = controller._enemy_head_intercept_metrics(moving_away, samples, 0.0)

    assert converging_metrics["risk"] > 0.0
    assert converging_metrics["penalty"] > 0.0
    assert converging_metrics["intercept_count"] == 1
    assert converging_metrics["closing_count"] == 1
    assert away_metrics["risk"] < converging_metrics["risk"]
    assert away_metrics["penalty"] < converging_metrics["penalty"]


def test_pressure_escape_bucket_classifies_near_term_clearance():
    controller = GeometryFoundationController()

    assert controller._pressure_escape_bucket(-6.0, 0.0, reachable=True, enemy_head_intercept_risk=0.0) == "worsening"
    assert controller._pressure_escape_bucket(1.0, 2.0, reachable=True, enemy_head_intercept_risk=0.0) == "flat"
    assert controller._pressure_escape_bucket(8.0, 2.0, reachable=True, enemy_head_intercept_risk=0.0) == "improving"
    assert controller._pressure_escape_bucket(22.0, 20.0, reachable=True, enemy_head_intercept_risk=0.0) == "strong_escape"


def test_pressure_escape_score_prefers_strong_escape_under_danger_body_pressure():
    controller = GeometryFoundationController()
    state = _perception_state(obstacles=[PerceivedObstacle(Vector2(26.0, 0.0), 2, 26.0, 6.0)])
    flat = controller._trajectory_candidate(
        state,
        IntentContext(kind="survive"),
        _candidate_geometry(heading=0.0, body=24.0, head=100.0, trend=0.0),
        (
            _sample(0, 0.0, 0.0, 0.0, body=24.0),
            _sample(1, 0.05, 1.0, 0.0, body=25.0),
            _sample(3, 0.15, 3.0, 0.0, body=26.0),
        ),
        movement_heading=0.0,
    )
    strong = controller._trajectory_candidate(
        state,
        IntentContext(kind="survive"),
        _candidate_geometry(heading=math.pi / 2, body=24.0, head=100.0, trend=0.0),
        (
            _sample(0, 0.0, 0.0, 0.0, body=24.0),
            _sample(1, 0.05, 0.0, 1.0, body=50.0),
            _sample(3, 0.15, 0.0, 3.0, body=58.0),
        ),
        movement_heading=math.pi / 2,
    )

    assert flat.pressure_escape_bucket == "flat"
    assert strong.pressure_escape_bucket == "strong_escape"
    assert strong.total_score > flat.total_score


def test_safe_pressure_does_not_apply_pressure_escape_score():
    controller = GeometryFoundationController()
    metrics = controller._pressure_escape_metrics(
        (
            _sample(0, 0.0, 0.0, 0.0, body=100.0, head=200.0),
            _sample(1, 0.05, 1.0, 0.0, body=140.0, head=200.0),
        ),
        pressure_level="safe",
        effective_source="legacy_body",
        reachable=True,
        enemy_head_intercept_risk=0.0,
    )

    assert metrics["bucket"] == "strong_escape"
    assert metrics["score"] == 0.0


def test_safe_but_collapsing_activates_pre_caution_scoring_after_repeated_frames():
    heading = 0.0
    candidate = _candidate_geometry(heading=heading, body=100.0, head=200.0)
    controller = _FixedHeadingController(
        _SampledGeometryAnalyzer(
            [candidate],
            {heading: _samples_with_clearance_delta(heading, start_body=100.0, future_body=90.0)},
        ),
        [heading],
    )

    decisions = [
        controller.decide(_perception_state(), IntentContext(kind="survive"), observed_movement_heading=0.0)
        for _ in range(controller.PRE_CAUTION_CONSECUTIVE_FRAMES)
    ]
    decision = decisions[-1]
    telemetry = controller.telemetry(
        decision,
        controller.final_safety_invariant_check(_perception_state(), decision),
    )

    assert decision.pre_caution_squeeze_active is True
    assert decision.selected_candidate.clearance_pressure_level == "safe"
    assert decision.selected_candidate.pressure_escape_score < 0.0
    assert telemetry["geometry_foundation_clearance_pressure_level"] == "safe"
    assert telemetry["geometry_foundation_pre_caution_squeeze_active"] is True


def test_single_noisy_negative_delta_does_not_trigger_pre_caution():
    heading = 0.0
    candidate = _candidate_geometry(heading=heading, body=100.0, head=200.0)
    controller = _FixedHeadingController(
        _SampledGeometryAnalyzer(
            [candidate],
            {heading: _samples_with_clearance_delta(heading, start_body=100.0, future_body=90.0)},
        ),
        [heading],
    )

    decision = controller.decide(_perception_state(), IntentContext(kind="survive"), observed_movement_heading=0.0)

    assert decision.pre_caution_squeeze_active is False
    assert decision.pre_caution_negative_body_delta_frames == 1
    assert decision.selected_candidate.clearance_pressure_level == "safe"
    assert decision.selected_candidate.pressure_escape_score == 0.0


def test_pre_caution_penalizes_worsening_candidate_in_favor_of_reachable_improving():
    worsening = _candidate_geometry(heading=0.0, body=120.0, head=200.0)
    improving = _candidate_geometry(heading=0.2, body=100.0, head=200.0)
    controller = _FixedHeadingController(
        _SampledGeometryAnalyzer(
            [worsening, improving],
            {
                worsening.heading: _samples_with_clearance_delta(
                    worsening.heading,
                    start_body=120.0,
                    future_body=108.0,
                ),
                improving.heading: _samples_with_clearance_delta(
                    improving.heading,
                    start_body=100.0,
                    future_body=112.0,
                ),
            },
        ),
        [worsening.heading, improving.heading],
    )

    for _ in range(controller.PRE_CAUTION_CONSECUTIVE_FRAMES - 1):
        controller.decide(_perception_state(), IntentContext(kind="survive"), observed_movement_heading=0.0)
    decision = controller.decide(_perception_state(), IntentContext(kind="survive"), observed_movement_heading=0.0)

    assert decision.pre_caution_squeeze_active is True
    assert decision.heading == pytest.approx(improving.heading)
    assert decision.selected_candidate.pressure_escape_bucket == "improving"


def test_expanded_candidate_generation_activates_when_no_escape_candidates_exist():
    normal = [
        _candidate_geometry(heading=0.0, body=55.0, head=200.0),
        _candidate_geometry(heading=0.2, body=55.0, head=200.0),
    ]
    expanded = normal + [
        _candidate_geometry(heading=0.4, body=55.0, head=200.0),
        _candidate_geometry(heading=0.5, body=55.0, head=200.0),
    ]
    samples = {
        candidate.heading: _samples_with_clearance_delta(
            candidate.heading,
            start_body=55.0,
            future_body=50.0,
        )
        for candidate in expanded
    }
    controller = _ExpandableHeadingController(
        _SampledGeometryAnalyzer(expanded, samples),
        [candidate.heading for candidate in normal],
        [candidate.heading for candidate in expanded],
    )

    decision = controller.decide(_perception_state(), IntentContext(kind="survive"), observed_movement_heading=0.0)

    assert decision.escape_generation_expanded is True
    assert decision.expanded_candidate_count > decision.normal_candidate_count
    assert decision.escape_generation_reason == "caution_no_body_escape_candidates"


def test_expanded_generation_adds_open_arc_biased_headings():
    controller = GeometryFoundationController()
    center = math.radians(60)

    headings = controller._expanded_escape_headings(
        _perception_state(),
        IntentContext(kind="survive"),
        movement_heading=0.0,
        previous_selected_heading=None,
        largest_open_arc=OpenArc(center, 90.0, None, None, 8),
        normal_headings=[],
    )

    assert any(math.isclose(LiveGeometryAnalyzer.normalize_angle(heading - center), 0.0, abs_tol=1e-9) for heading in headings)
    assert any(math.isclose(LiveGeometryAnalyzer.normalize_angle(heading - (center + math.radians(20))), 0.0, abs_tol=1e-9) for heading in headings)
    assert any(math.isclose(LiveGeometryAnalyzer.normalize_angle(heading - (center - math.radians(20))), 0.0, abs_tol=1e-9) for heading in headings)


def test_expanded_strong_escape_can_win_over_normal_worsening_candidates():
    normal = [
        _candidate_geometry(heading=0.0, body=55.0, head=200.0),
        _candidate_geometry(heading=0.2, body=55.0, head=200.0),
    ]
    strong = _candidate_geometry(heading=0.45, body=55.0, head=200.0)
    expanded = normal + [strong]
    samples = {
        normal[0].heading: _samples_with_clearance_delta(normal[0].heading, start_body=55.0, future_body=48.0),
        normal[1].heading: _samples_with_clearance_delta(normal[1].heading, start_body=55.0, future_body=50.0),
        strong.heading: _samples_with_clearance_delta(strong.heading, start_body=55.0, future_body=80.0),
    }
    controller = _ExpandableHeadingController(
        _SampledGeometryAnalyzer(expanded, samples),
        [candidate.heading for candidate in normal],
        [candidate.heading for candidate in expanded],
    )

    decision = controller.decide(_perception_state(), IntentContext(kind="survive"), observed_movement_heading=0.0)

    assert decision.escape_generation_expanded is True
    assert decision.heading == pytest.approx(strong.heading)
    assert decision.selected_candidate.from_expanded_generation is True
    assert decision.selected_candidate.pressure_escape_bucket == "strong_escape"


def test_expanded_candidate_source_and_selected_telemetry_are_tracked():
    normal = [
        _candidate_geometry(heading=0.0, body=55.0, head=200.0),
        _candidate_geometry(heading=0.2, body=55.0, head=200.0),
    ]
    expanded = normal + [_candidate_geometry(heading=0.45, body=55.0, head=200.0)]
    samples = {
        normal[0].heading: _samples_with_clearance_delta(normal[0].heading, start_body=55.0, future_body=47.0),
        normal[1].heading: _samples_with_clearance_delta(normal[1].heading, start_body=55.0, future_body=48.0),
        expanded[-1].heading: _samples_with_clearance_delta(expanded[-1].heading, start_body=55.0, future_body=70.0),
    }
    controller = _ExpandableHeadingController(
        _SampledGeometryAnalyzer(expanded, samples),
        [candidate.heading for candidate in normal],
        [candidate.heading for candidate in expanded],
    )

    decision = controller.decide(_perception_state(), IntentContext(kind="survive"), observed_movement_heading=0.0)
    telemetry = controller.telemetry(
        decision,
        controller.final_safety_invariant_check(_perception_state(), decision),
    )

    assert decision.selected_candidate.candidate_source != "normal"
    assert telemetry["geometry_foundation_selected_candidate_source"] == decision.selected_candidate.candidate_source
    assert telemetry["geometry_foundation_selected_candidate_was_expanded"] is True
    assert telemetry["geometry_foundation_selected_candidate_was_open_arc"] is False
    assert telemetry["geometry_foundation_top_candidates"][0]["candidate_source"] == decision.selected_candidate.candidate_source


def test_relative_escape_classification_counts_less_bad_expanded_candidate():
    normal = [_candidate_geometry(heading=0.0, body=55.0, head=200.0)]
    relative = _candidate_geometry(heading=0.45, body=55.0, head=200.0)
    expanded = normal + [relative]
    samples = {
        normal[0].heading: _samples_with_clearance_delta(normal[0].heading, start_body=55.0, future_body=47.0),
        relative.heading: _samples_with_clearance_delta(relative.heading, start_body=55.0, future_body=53.0),
    }
    controller = _ExpandableHeadingController(
        _SampledGeometryAnalyzer(expanded, samples),
        [candidate.heading for candidate in normal],
        [candidate.heading for candidate in expanded],
    )

    decision = controller.decide(_perception_state(), IntentContext(kind="survive"), observed_movement_heading=0.0)

    assert decision.escape_generation_expanded is True
    assert decision.relative_escape_candidate_count == 1
    assert decision.expanded_escape_candidate_count == 1
    assert decision.expanded_best_relative_body_delta == pytest.approx(6.0)


def test_relative_escape_can_beat_worsening_normal_under_pre_caution():
    normal = [_candidate_geometry(heading=0.0, body=100.0, head=200.0)]
    relative = _candidate_geometry(heading=0.25, body=100.0, head=200.0)
    expanded = normal + [relative]
    samples = {
        normal[0].heading: _samples_with_clearance_delta(normal[0].heading, start_body=100.0, future_body=92.0),
        relative.heading: _samples_with_clearance_delta(relative.heading, start_body=100.0, future_body=98.0),
    }
    controller = _ExpandableHeadingController(
        _SampledGeometryAnalyzer(expanded, samples),
        [candidate.heading for candidate in normal],
        [candidate.heading for candidate in expanded],
    )

    for _ in range(controller.PRE_CAUTION_CONSECUTIVE_FRAMES - 1):
        controller.decide(_perception_state(), IntentContext(kind="survive"), observed_movement_heading=0.0)
    decision = controller.decide(_perception_state(), IntentContext(kind="survive"), observed_movement_heading=0.0)

    assert decision.pre_caution_squeeze_active is True
    assert decision.heading == pytest.approx(relative.heading)
    assert decision.selected_candidate.relative_escape is True
    assert decision.expanded_candidate_promoted is True
    assert decision.expanded_candidate_promotion_reason


def test_relative_escape_does_not_distort_safe_open_selection():
    stable = _candidate_geometry(heading=0.0, body=160.0, head=220.0)
    less_bad = _candidate_geometry(heading=0.25, body=150.0, head=220.0)
    controller = _FixedHeadingController(
        _SampledGeometryAnalyzer(
            [stable, less_bad],
            {
                stable.heading: _samples_with_clearance_delta(stable.heading, start_body=160.0, future_body=162.0),
                less_bad.heading: _samples_with_clearance_delta(less_bad.heading, start_body=150.0, future_body=148.0),
            },
        ),
        [stable.heading, less_bad.heading],
    )

    decision = controller.decide(_perception_state(), IntentContext(kind="survive"), observed_movement_heading=0.0)

    assert decision.escape_generation_expanded is False
    assert decision.heading == pytest.approx(stable.heading)
    assert decision.selected_candidate.relative_escape is False


def test_open_arc_flat_candidate_beats_worsening_normal_under_pre_caution():
    normal = [_candidate_geometry(heading=0.0, body=100.0, head=200.0)]
    open_arc = _candidate_geometry(heading=0.4, body=100.0, head=200.0)
    expanded = normal + [open_arc]
    samples = {
        normal[0].heading: _samples_with_clearance_delta(normal[0].heading, start_body=100.0, future_body=92.0),
        open_arc.heading: _samples_with_clearance_delta(open_arc.heading, start_body=100.0, future_body=100.0),
    }
    controller = _ExpandableHeadingController(
        _SampledGeometryAnalyzer(expanded, samples, open_arc=OpenArc(open_arc.heading, 90.0, None, None, 8)),
        [candidate.heading for candidate in normal],
        [candidate.heading for candidate in expanded],
    )

    for _ in range(controller.PRE_CAUTION_CONSECUTIVE_FRAMES - 1):
        controller.decide(_perception_state(), IntentContext(kind="survive"), observed_movement_heading=0.0)
    decision = controller.decide(_perception_state(), IntentContext(kind="survive"), observed_movement_heading=0.0)

    assert decision.heading == pytest.approx(open_arc.heading)
    assert decision.selected_candidate.from_open_arc_generation is True
    assert decision.open_arc_promotion_active is True
    assert decision.open_arc_promotion_reason
    assert decision.open_arc_escape_used is True


def test_open_arc_promotion_rejects_materially_worse_head_risk():
    controller = GeometryFoundationController()
    selected = _trajectory_candidate(heading=0.0, pressure_escape_bucket="worsening", near_term_body_clearance_delta=-8.0)
    open_arc = _trajectory_candidate(
        heading=0.4,
        pressure_escape_bucket="flat",
        reachable_within_horizon=True,
        enemy_head_intercept_risk=1.3,
        candidate_source="open_arc",
        from_expanded_generation=True,
        from_open_arc_generation=True,
        relative_escape=True,
        relative_body_clearance_delta=8.0,
        effective_total_clearance=100.0,
    )

    selected_after, _expanded_promotion, open_arc_promotion = controller._promote_pressure_escape_candidate(
        selected,
        [selected, open_arc],
        (selected,),
    )

    assert selected_after is selected
    assert open_arc_promotion["active"] is False
    assert open_arc_promotion["rejected_reason"] == "head_intercept_risk_materially_worse"


def test_no_safe_least_bad_uses_relative_escape_source():
    controller = GeometryFoundationController()
    normal = _trajectory_candidate(
        heading=0.0,
        min_total_clearance=-10.0,
        rejection_reason="collision_imminent",
        collision_imminent=True,
        pressure_escape_bucket="worsening",
        near_term_body_clearance_delta=-8.0,
        near_term_total_clearance_delta=-8.0,
    )
    expanded = _trajectory_candidate(
        heading=0.4,
        min_total_clearance=-10.0,
        rejection_reason="collision_imminent",
        collision_imminent=True,
        pressure_escape_bucket="worsening",
        relative_escape=True,
        relative_body_clearance_delta=6.0,
        relative_total_clearance_delta=6.0,
        candidate_source="full_circle_expanded",
        from_expanded_generation=True,
        near_term_body_clearance_delta=-2.0,
        near_term_total_clearance_delta=-2.0,
    )

    ranked, no_safe, _reason = controller._rank_candidates((normal, expanded), 0.0)

    assert no_safe is True
    assert ranked[0] is expanded
    assert ranked[0].candidate_source == "full_circle_expanded"


def test_pressure_promotion_prefers_reachable_candidate_over_unreachable_high_score():
    controller = GeometryFoundationController()
    unreachable = _trajectory_candidate(
        heading=2.4,
        total_score=1000.0,
        min_total_clearance=20.0,
        effective_total_clearance=20.0,
        effective_body_clearance=20.0,
        pressure_escape_bucket="flat",
        clearance_pressure_level="danger",
        reachable_within_horizon=False,
        turn_lag_penalty=200.0,
        turn_lag_pressure="danger",
    )
    reachable = _trajectory_candidate(
        heading=0.2,
        total_score=50.0,
        min_total_clearance=10.0,
        effective_total_clearance=10.0,
        effective_body_clearance=10.0,
        pressure_escape_bucket="flat",
        clearance_pressure_level="danger",
        reachable_within_horizon=True,
        turn_lag_penalty=0.0,
        turn_lag_pressure="safe",
    )

    selected = controller._promote_reachable_pressure_candidate(unreachable, [unreachable, reachable])

    assert selected is reachable


def test_expanded_generation_remains_off_in_open_safe_state_with_escape_candidates():
    stable = _candidate_geometry(heading=0.0, body=140.0, head=200.0)
    improving = _candidate_geometry(heading=0.2, body=130.0, head=200.0)
    controller = _FixedHeadingController(
        _SampledGeometryAnalyzer(
            [stable, improving],
            {
                stable.heading: _samples_with_clearance_delta(stable.heading, start_body=140.0, future_body=142.0),
                improving.heading: _samples_with_clearance_delta(improving.heading, start_body=130.0, future_body=150.0),
            },
        ),
        [stable.heading, improving.heading],
    )

    decision = controller.decide(_perception_state(), IntentContext(kind="survive"), observed_movement_heading=0.0)

    assert decision.selected_candidate.clearance_pressure_level == "safe"
    assert decision.pre_caution_squeeze_active is False
    assert decision.escape_generation_expanded is False


def test_no_safe_ordering_uses_escape_bucket_after_clearance_and_reachability():
    controller = GeometryFoundationController()
    weak = _trajectory_candidate(heading=0.0)
    strong = _trajectory_candidate(heading=math.pi / 2)
    weak = TrajectoryCandidate(
        **{**weak.__dict__, "min_total_clearance": -10.0, "pressure_escape_bucket": "flat"}
    )
    strong = TrajectoryCandidate(
        **{
            **strong.__dict__,
            "min_total_clearance": -10.0,
            "pressure_escape_bucket": "strong_escape",
            "near_term_body_clearance_delta": 30.0,
            "near_term_total_clearance_delta": 25.0,
        }
    )

    assert sorted([weak, strong], key=controller._least_bad_sort_key)[0] is strong


class _FixedHeadingController(GeometryFoundationController):
    def __init__(self, analyzer, headings):
        super().__init__(analyzer=analyzer)
        self._headings = headings

    def candidate_headings(self, perception_state, intent, **kwargs):
        return list(self._headings)


class _FixedGeometryAnalyzer:
    def __init__(self, candidates, open_arc=None):
        self._candidates = {
            round(candidate.heading, 10): candidate
            for candidate in candidates
        }
        self._open_arc = open_arc or OpenArc(None, 0.0, None, None, 0)

    def analyze(self, perception, candidate_headings, *, start_heading=None):
        candidates = tuple(
            self._candidates[round(heading, 10)]
            for heading in candidate_headings
            if round(heading, 10) in self._candidates
        )
        return LiveGeometryAnalysis(
            angular_sectors=(),
            radar_rays=(),
            largest_open_arc=self._open_arc,
            open_ray_fraction=1.0,
            surround_pressure=0.0,
            nearest_scale_body_clearance=None,
            nearest_scale_head_clearance=None,
            candidate_geometry=candidates,
        )

    def swept_trajectory_clearance(self, perception, heading, **kwargs):
        class _Swept:
            samples = ()

        return _Swept()


class _SampledGeometryAnalyzer(_FixedGeometryAnalyzer):
    def __init__(self, candidates, samples_by_heading, open_arc=None):
        super().__init__(candidates, open_arc=open_arc)
        self._samples_by_heading = {
            round(heading, 10): samples
            for heading, samples in samples_by_heading.items()
        }

    def swept_trajectory_clearance(self, perception, heading, **kwargs):
        samples = self._samples_by_heading.get(round(heading, 10), ())

        class _Swept:
            pass

        swept = _Swept()
        swept.samples = samples
        return swept


class _ExpandableHeadingController(GeometryFoundationController):
    def __init__(self, analyzer, normal_headings, expanded_headings):
        super().__init__(analyzer=analyzer)
        self._normal_headings = normal_headings
        self._expanded_headings = expanded_headings

    def candidate_headings(self, perception_state, intent, **kwargs):
        return list(self._expanded_headings if kwargs.get("expanded") else self._normal_headings)


def _samples_with_clearance_delta(heading, *, start_body, future_body, head=200.0, boundary=1000.0):
    return (
        TrajectorySample(
            frame=0,
            elapsed=0.0,
            x=0.0,
            y=0.0,
            heading=heading,
            body_clearance=start_body,
            head_clearance=head,
            boundary_clearance=boundary,
            min_clearance=min(start_body, head, boundary),
        ),
        TrajectorySample(
            frame=1,
            elapsed=0.05,
            x=math.cos(heading),
            y=math.sin(heading),
            heading=heading,
            body_clearance=future_body,
            head_clearance=head,
            boundary_clearance=boundary,
            min_clearance=min(future_body, head, boundary),
        ),
    )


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
    assert telemetry["geometry_foundation_effective_total_clearance"] is not None
    assert telemetry["geometry_foundation_effective_clearance_source"] is not None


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


def test_effective_clearance_uses_stricter_legacy_body_clearance():
    perception = _perception_state(
        my_scale=0.1,
        obstacles=[
            PerceivedObstacle(
                pos=Vector2(15.0, 0.0),
                source_id=2,
                distance=15.0,
                radius=20.0,
                scale=0.1,
            )
        ],
    )
    controller = GeometryFoundationController()
    candidate = controller.decide(perception, IntentContext(kind="survive")).selected_candidate

    assert candidate.current_body_clearance is not None
    assert candidate.current_body_clearance > 0.0
    assert candidate.effective_body_clearance is not None
    assert candidate.effective_body_clearance < 0.0
    assert candidate.legacy_body_clearance_used is True
    assert candidate.collision_imminent is True


def test_effective_clearance_uses_stricter_legacy_head_clearance():
    perception = _perception_state(
        my_scale=0.1,
        snakes=[
            PerceivedSnake(
                id=2,
                head=Vector2(15.0, 0.0),
                mass=10.0,
                distance=15.0,
                radius=20.0,
                heading=0.0,
                speed=10.0,
                scale=0.1,
            )
        ],
    )
    controller = GeometryFoundationController()
    candidate = controller.decide(perception, IntentContext(kind="survive")).selected_candidate

    assert candidate.current_head_clearance is not None
    assert candidate.current_head_clearance > 0.0
    assert candidate.effective_head_clearance is not None
    assert candidate.effective_head_clearance < 0.0
    assert candidate.legacy_head_clearance_used is True
    assert candidate.collision_imminent is True


def test_model_safe_raw_body_danger_overrides_effective_clearance_and_telemetry():
    perception = _perception_state(
        raw_hazard={
            "raw_hazard_active": True,
            "raw_hazard_pressure_level": "danger",
            "raw_hazard_source": "raw_body",
            "nearest_raw_enemy_body_clearance": 20.0,
            "nearest_raw_enemy_head_clearance": 180.0,
        },
    )
    controller = GeometryFoundationController()
    decision = controller.decide(perception, IntentContext(kind="food", target_x=100.0, target_y=0.0))
    invariant = controller.final_safety_invariant_check(perception, decision)
    telemetry = controller.telemetry(decision, invariant)

    assert decision.intent_context.kind == "food"
    assert decision.selected_candidate.effective_body_clearance == pytest.approx(20.0)
    assert decision.selected_candidate.effective_clearance_source == "raw_hazard_body"
    assert decision.selected_candidate.clearance_pressure_level == "danger"
    assert telemetry["geometry_foundation_raw_hazard_active"] is True
    assert telemetry["geometry_foundation_raw_hazard_pressure_level"] == "danger"
    assert telemetry["geometry_foundation_raw_hazard_source"] == "raw_body"
    assert telemetry["geometry_foundation_raw_hazard_body_clearance"] == pytest.approx(20.0)
    assert telemetry["geometry_foundation_raw_hazard_effective_clearance"] == pytest.approx(20.0)
    assert telemetry["geometry_foundation_raw_hazard_overrode_model_safe"] is True
    assert telemetry["geometry_foundation_model_safe_but_raw_danger"] is True


def test_raw_hazard_reduces_food_intent_under_pressure():
    food = FoodItem(100.0, 0.0, value=10.0)
    safe = _perception_state(food=[food])
    raw = _perception_state(
        food=[food],
        raw_hazard={
            "raw_hazard_active": True,
            "raw_hazard_pressure_level": "danger",
            "raw_hazard_source": "raw_body",
            "nearest_raw_enemy_body_clearance": 20.0,
        },
    )
    controller = GeometryFoundationController()
    intent = IntentContext(kind="food", target_x=100.0, target_y=0.0)
    candidate = _candidate_geometry(heading=0.0, body=200.0, head=200.0)

    safe_candidate = controller._trajectory_candidate(safe, intent, candidate, ())
    raw_candidate = controller._trajectory_candidate(raw, intent, candidate, ())

    assert safe_candidate.intent_score > 0.0
    assert raw_candidate.intent_score == pytest.approx(safe_candidate.intent_score * 0.2)
    assert raw_candidate.clearance_pressure_level == "danger"


def test_raw_hazard_pressure_expands_escape_generation_when_model_safe():
    perception = _perception_state(
        raw_hazard={
            "raw_hazard_active": True,
            "raw_hazard_pressure_level": "danger",
            "raw_hazard_source": "raw_body",
            "nearest_raw_enemy_body_clearance": 20.0,
        },
    )
    worsening = _candidate_geometry(heading=0.0, body=140.0, head=140.0, trend=-20.0)
    controller = _FixedHeadingController(
        _FixedGeometryAnalyzer([worsening]),
        [worsening.heading],
    )

    decision = controller.decide(perception, IntentContext(kind="survive"))

    assert decision.escape_generation_expanded is True
    assert decision.escape_generation_reason == "danger_no_body_escape_candidates"


def test_soft_danger_buffer_penalizes_near_zero_effective_clearance():
    perception = _perception_state()
    controller = GeometryFoundationController()
    tight = controller._trajectory_candidate(
        perception,
        IntentContext(kind="food", target_x=100.0, target_y=0.0),
        _candidate_geometry(heading=0.0, body=10.0, head=100.0, turn_cost=0.0),
        (),
    )
    safe = controller._trajectory_candidate(
        perception,
        IntentContext(kind="food", target_x=100.0, target_y=0.0),
        _candidate_geometry(heading=math.pi / 2, body=100.0, head=100.0, turn_cost=math.pi / 2),
        (),
    )

    assert tight.effective_body_clearance == pytest.approx(10.0)
    assert tight.clearance_pressure_level == "danger"
    assert tight.total_score < safe.total_score


def test_turn_lag_blocks_unreachable_escape_under_danger_pressure():
    perception = _perception_state()
    unreachable = _candidate_geometry(heading=math.pi / 2, body=28.0, head=100.0, trend=0.0)
    reachable = _candidate_geometry(heading=0.2, body=24.0, head=100.0, trend=0.0)
    controller = _FixedHeadingController(
        _FixedGeometryAnalyzer([unreachable, reachable]),
        [unreachable.heading, reachable.heading],
    )

    decision = controller.decide(
        perception,
        IntentContext(kind="survive"),
        observed_movement_heading=0.0,
    )

    assert decision.selected_candidate is not unreachable
    assert decision.heading == pytest.approx(reachable.heading)
    assert decision.selected_candidate.reachable_within_horizon is True
    ranked_unreachable = next(
        candidate
        for candidate in decision.top_candidates
        if math.isclose(candidate.heading, unreachable.heading)
    )
    assert ranked_unreachable.reachable_within_horizon is False
    assert ranked_unreachable.turn_lag_penalty > 0.0


def test_safe_cruising_can_still_choose_broader_unreachable_arc():
    perception = _perception_state()
    broad = _candidate_geometry(heading=math.pi / 2, body=220.0, head=220.0, trend=0.0)
    nearby = _candidate_geometry(heading=0.2, body=80.0, head=80.0, trend=0.0)
    controller = _FixedHeadingController(
        _FixedGeometryAnalyzer([broad, nearby]),
        [broad.heading, nearby.heading],
    )

    decision = controller.decide(
        perception,
        IntentContext(kind="recover"),
        observed_movement_heading=0.0,
    )

    assert decision.heading == pytest.approx(broad.heading)
    assert decision.selected_candidate.reachable_within_horizon is False
    assert decision.selected_candidate.clearance_pressure_level == "safe"


def test_no_safe_sort_uses_reachability_after_total_clearance():
    perception = _perception_state()
    unreachable = _candidate_geometry(heading=math.pi / 2, body=-10.0, head=100.0, trend=100.0)
    reachable = _candidate_geometry(heading=0.2, body=-10.0, head=100.0, trend=-100.0)
    controller = _FixedHeadingController(
        _FixedGeometryAnalyzer([unreachable, reachable]),
        [unreachable.heading, reachable.heading],
    )

    decision = controller.decide(
        perception,
        IntentContext(kind="survive"),
        observed_movement_heading=0.0,
    )

    assert decision.no_safe_candidate is True
    assert decision.least_bad_reachability_used is True
    assert decision.heading == pytest.approx(reachable.heading)


def test_danger_pressure_suppresses_nonmaterial_heading_flip():
    perception = _perception_state()
    flip = _candidate_geometry(heading=math.pi, body=28.0, head=100.0, trend=0.0)
    steady = _candidate_geometry(heading=0.2, body=20.0, head=100.0, trend=0.0)
    controller = _FixedHeadingController(
        _FixedGeometryAnalyzer([flip, steady]),
        [flip.heading, steady.heading],
    )
    controller.W_TURN_LAG_DANGER = 0.0

    decision = controller.decide(
        perception,
        IntentContext(kind="survive"),
        observed_movement_heading=0.0,
        previous_selected_heading=0.0,
    )

    assert decision.heading == pytest.approx(steady.heading)
    assert decision.heading_flip_suppressed is True
    assert decision.heading_flip_reason == "danger_pressure_heading_flip_suppressed"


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
    candidate = _trajectory_candidate(boost=True)
    decision = _geometry_decision(candidate)

    invariant = GeometryFoundationController().final_safety_invariant_check(perception, decision)

    assert invariant.boost is False
    assert invariant.boost_safety.allowed is False


def test_boost_telemetry_reports_not_requested_candidate():
    snake = Snake(1, 0, 0, 0)
    perception = BotController(snake).perception.build(snake, [snake], [])
    controller = GeometryFoundationController()
    candidate = _trajectory_candidate(boost=False)
    decision = _geometry_decision(candidate)
    invariant = controller.final_safety_invariant_check(perception, decision)

    telemetry = controller.telemetry(decision, invariant)

    assert telemetry["geometry_foundation_selected_boost_requested"] is False
    assert telemetry["geometry_foundation_selected_boost_allowed"] is False
    assert telemetry["geometry_foundation_boost_safety_reason"] is None
    assert telemetry["geometry_foundation_final_boost"] is False
    assert telemetry["geometry_foundation_boost_denied"] is False
    assert telemetry["geometry_foundation_boost_denial_reason"] is None


def test_boost_telemetry_reports_requested_boost_denied_by_safety():
    snake = Snake(1, 0, 0, 0)
    snake.mass = Config.BOOST_MIN_MASS
    perception = BotController(snake).perception.build(snake, [snake], [])
    controller = GeometryFoundationController()
    candidate = _trajectory_candidate(boost=True)
    decision = _geometry_decision(candidate)
    invariant = controller.final_safety_invariant_check(perception, decision)

    telemetry = controller.telemetry(decision, invariant)

    assert telemetry["geometry_foundation_selected_boost_requested"] is True
    assert telemetry["geometry_foundation_selected_boost_allowed"] is False
    assert telemetry["geometry_foundation_boost_safety_reason"] == "boost_mass_reserve"
    assert telemetry["geometry_foundation_final_boost"] is False
    assert telemetry["geometry_foundation_boost_denied"] is True
    assert telemetry["geometry_foundation_boost_denial_reason"] == "boost_safety_rejected"


def test_boost_telemetry_reports_requested_boost_allowed(monkeypatch):
    snake = Snake(1, 0, 0, 0)
    perception = BotController(snake).perception.build(snake, [snake], [])
    controller = GeometryFoundationController()
    monkeypatch.setattr(
        controller,
        "_boost_safety",
        lambda perception_state, heading: BoostSafetyResult(True, "none"),
    )
    candidate = _trajectory_candidate(boost=True)
    decision = _geometry_decision(candidate)
    invariant = controller.final_safety_invariant_check(perception, decision)

    telemetry = controller.telemetry(decision, invariant)

    assert telemetry["geometry_foundation_selected_boost_requested"] is True
    assert telemetry["geometry_foundation_selected_boost_allowed"] is True
    assert telemetry["geometry_foundation_boost_safety_reason"] is None
    assert telemetry["geometry_foundation_final_boost"] is True
    assert telemetry["geometry_foundation_boost_denied"] is False
    assert telemetry["geometry_foundation_boost_denial_reason"] is None
