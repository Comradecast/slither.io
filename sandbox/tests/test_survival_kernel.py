import math

import pytest

from sandbox.bot.live_geometry import CandidateGeometry, LiveGeometryAnalysis, OpenArc
from sandbox.bot.perception import PerceivedFood, PerceivedObstacle, PerceivedSnake, PerceptionState
from sandbox.bot.survival_kernel import SurvivalKernel
from sandbox.config import Config
from sandbox.vector import Vector2


class FakeAnalyzer:
    def __init__(self, batches):
        self.batches = list(batches)
        self.calls = 0

    def analyze(self, perception, headings, *, start_heading=None):
        self.calls += 1
        batch = self.batches[min(self.calls - 1, len(self.batches) - 1)]
        return LiveGeometryAnalysis(
            angular_sectors=(),
            radar_rays=(),
            largest_open_arc=OpenArc(0.0, 180.0, -math.pi / 2, math.pi / 2, 16),
            open_ray_fraction=1.0,
            surround_pressure=0.0,
            nearest_scale_body_clearance=None,
            nearest_scale_head_clearance=None,
            candidate_geometry=tuple(batch),
        )


def _candidate(
    heading,
    *,
    body=220.0,
    head=220.0,
    boundary=1000.0,
    open_space=1.0,
    collision=False,
    trend=0.0,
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
        radar_open_distance=open_space * 1400.0,
        angular_sector_blocked=False,
        open_arc_alignment_score=open_space,
        boundary_forward_distance=boundary,
        swept_min_body_clearance=body,
        swept_min_head_clearance=head,
        swept_min_boundary_clearance=boundary,
        swept_min_total_clearance=total,
        swept_clearance_trend=trend,
        swept_collision_imminent=collision,
        swept_recovery_score=1.0,
        radar_open_but_swept_blocked=False,
        turn_cost=abs(heading),
        score=0.0,
        reason=None,
        current_body_clearance=body,
        current_head_clearance=head,
        current_boundary_clearance=boundary,
        current_total_clearance=total,
        current_clearance_included=True,
    )


_DEFAULT_RAW = {"raw_hazard_pressure_level": "safe", "raw_hazard_active": False}


def _perception(*, raw_hazard=_DEFAULT_RAW, food=None, boundary=3000.0, snakes=None, obstacles=None):
    return PerceptionState(
        my_id=1,
        my_head=Vector2(0.0, 0.0),
        my_angle=0.0,
        my_mass=30.0,
        my_speed=150.0,
        my_radius=6.0,
        boundary_distance=boundary,
        visible_food=list(food or []),
        visible_snakes=list(snakes or []),
        visible_obstacles=list(obstacles or []),
        raw_hazard=dict(raw_hazard),
    )


def test_reachable_safe_candidate_beats_unreachable_high_score_candidate_under_pressure():
    kernel = SurvivalKernel(FakeAnalyzer([[
        _candidate(0.0, body=180.0, open_space=0.5),
        _candidate(math.pi, body=400.0, open_space=1.0),
    ]]))
    decision = kernel.decide(
        _perception(raw_hazard={"raw_hazard_active": True, "raw_hazard_pressure_level": "danger"}),
        observed_movement_heading=0.0,
    )

    assert decision.heading == pytest.approx(0.0)
    assert decision.selected.reachable is True


def test_raw_body_danger_makes_pressure_non_safe_when_model_safe():
    kernel = SurvivalKernel(FakeAnalyzer([[_candidate(0.0)]]))
    decision = kernel.decide(_perception(raw_hazard={
        "raw_hazard_active": True,
        "raw_hazard_pressure_level": "danger",
        "nearest_raw_enemy_body_clearance": 20.0,
    }))

    assert decision.pressure_level == "danger"
    assert decision.model_safe_but_raw_danger is True
    assert decision.nearest_raw_body_clearance == pytest.approx(20.0)


def test_raw_head_danger_makes_pressure_non_safe():
    kernel = SurvivalKernel(FakeAnalyzer([[_candidate(0.0)]]))
    decision = kernel.decide(_perception(raw_hazard={
        "raw_hazard_active": True,
        "raw_hazard_pressure_level": "danger",
        "nearest_raw_enemy_head_clearance": 30.0,
    }))

    assert decision.pressure_level == "danger"
    assert decision.nearest_raw_head_clearance == pytest.approx(30.0)


def test_missing_raw_data_while_playable_is_conservative():
    kernel = SurvivalKernel(FakeAnalyzer([[_candidate(0.0)]]))
    decision = kernel.decide(_perception(raw_hazard={}))

    assert decision.pressure_level == "caution"
    assert decision.raw_hazard_active is True


def test_food_is_ignored_under_pressure():
    food = [PerceivedFood(Vector2(100.0, 0.0), 10.0, 100.0, 0.0, True)]
    kernel = SurvivalKernel(FakeAnalyzer([[_candidate(0.0)]]))
    decision = kernel.decide(_perception(
        raw_hazard={"raw_hazard_active": True, "raw_hazard_pressure_level": "danger"},
        food=food,
    ))

    assert decision.food_score_applied == 0.0


def test_food_can_influence_heading_only_when_open_and_safe():
    food = [PerceivedFood(Vector2(0.0, 100.0), 10.0, 100.0, math.pi / 2, True)]
    kernel = SurvivalKernel(FakeAnalyzer([[
        _candidate(0.0, body=260.0, head=260.0, open_space=1.0),
        _candidate(math.pi / 2, body=260.0, head=260.0, open_space=1.0),
    ]]))
    decision = kernel.decide(_perception(food=food))

    assert decision.heading == pytest.approx(math.pi / 2)
    assert decision.food_score_applied > 0.0


def test_boundary_danger_rejects_wall_facing_candidate():
    kernel = SurvivalKernel(FakeAnalyzer([[
        _candidate(0.0, boundary=10.0),
        _candidate(math.pi / 2, boundary=600.0),
    ]]))
    decision = kernel.decide(_perception())

    assert decision.heading == pytest.approx(math.pi / 2)
    assert any(c.rejection_reason == "boundary_danger" for c in decision.candidates)


def test_enemy_head_intercept_rejects_converging_head_on_candidate():
    enemy = PerceivedSnake(
        id=2,
        head=Vector2(120.0, 0.0),
        mass=10.0,
        distance=120.0,
        radius=6.0,
        heading=math.pi,
        speed=150.0,
    )
    kernel = SurvivalKernel(FakeAnalyzer([[
        _candidate(0.0, head=220.0),
        _candidate(math.pi / 2, head=220.0),
    ]]))
    decision = kernel.decide(_perception(snakes=[enemy]))

    assert decision.heading == pytest.approx(math.pi / 2)
    assert any(c.rejection_reason == "head_intercept_risk" for c in decision.candidates)


def test_expanded_panic_sweep_runs_when_all_normal_candidates_fail():
    kernel = SurvivalKernel(FakeAnalyzer([
        [_candidate(0.0, collision=True), _candidate(1.0, collision=True)],
        [_candidate(0.0, collision=True), _candidate(1.0, collision=True)],
        [_candidate(0.0, collision=True), _candidate(2.0, body=10.0, head=10.0)],
    ]))
    decision = kernel.decide(_perception())

    assert decision.panic_mode is True
    assert kernel.analyzer.calls >= 2


def test_least_bad_selection_chooses_maximum_clearance_when_all_bad():
    kernel = SurvivalKernel(FakeAnalyzer([[
        _candidate(0.0, body=-5.0, head=10.0),
        _candidate(1.0, body=-1.0, head=20.0),
    ]]))
    decision = kernel.decide(_perception())

    assert decision.heading == pytest.approx(1.0)


def test_boost_remains_false_by_default():
    kernel = SurvivalKernel(FakeAnalyzer([[_candidate(0.0)]]))
    decision = kernel.decide(_perception())

    assert decision.boost is False
    assert kernel.telemetry(decision)["survival_final_boost"] is False


def test_legacy_systems_cannot_override_survival_selected_heading():
    kernel = SurvivalKernel(FakeAnalyzer([[_candidate(1.25, body=300.0)]]))
    decision = kernel.decide(_perception())
    telemetry = kernel.telemetry(decision)

    assert decision.heading == pytest.approx(1.25)
    assert telemetry["survival_legacy_bypassed"] is True


def test_dense_candidate_generation_counts_by_pressure():
    kernel = SurvivalKernel()
    perception = _perception()

    assert len(kernel.candidate_headings(
        perception,
        pressure_level="safe",
        start_heading=0.0,
        previous_selected_heading=None,
        minimum_count=kernel.NORMAL_CANDIDATES,
    )) >= 48
    assert len(kernel.candidate_headings(
        perception,
        pressure_level="danger",
        start_heading=0.0,
        previous_selected_heading=None,
        minimum_count=kernel.PRESSURE_CANDIDATES,
    )) >= 96
    assert len(kernel.candidate_headings(
        perception,
        pressure_level="collision",
        start_heading=0.0,
        previous_selected_heading=None,
        minimum_count=kernel.PANIC_CANDIDATES,
    )) >= 144
