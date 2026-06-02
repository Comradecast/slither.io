import math

import pytest

from sandbox.bot.live_geometry import LiveGeometryAnalyzer, LiveGeometryController
from sandbox.bot.perception import (
    PerceivedObstacle,
    PerceivedSnake,
    PerceptionState,
)
from sandbox.vector import Vector2


def _state(*, obstacles=None, snakes=None, my_scale=None, my_angle=0.0, my_speed=20.0):
    return PerceptionState(
        my_id=1,
        my_head=Vector2(0.0, 0.0),
        my_angle=my_angle,
        my_mass=10.0,
        my_speed=my_speed,
        my_radius=6.0,
        my_scale=my_scale,
        boundary_distance=3000.0,
        visible_obstacles=list(obstacles or []),
        visible_snakes=list(snakes or []),
    )


def _body(x, y, *, radius=6.0, scale=None, snake_id=2):
    return PerceivedObstacle(
        pos=Vector2(x, y),
        source_id=snake_id,
        distance=math.hypot(x, y),
        radius=radius,
        scale=scale,
    )


def _head(x, y, *, radius=6.0, scale=None, snake_id=2, heading=0.0, wanted_heading=None, speed=10.0):
    return PerceivedSnake(
        id=snake_id,
        head=Vector2(x, y),
        mass=10.0,
        distance=math.hypot(x, y),
        radius=radius,
        heading=heading,
        wanted_heading=wanted_heading,
        speed=speed,
        scale=scale,
    )


def test_scale_aware_width_uses_scale_when_available_and_falls_back():
    analyzer = LiveGeometryAnalyzer()

    scaled_radius = analyzer.scale_radius(scale=2.0, fallback_radius=6.0)
    fallback_radius = analyzer.scale_radius(scale=None, fallback_radius=6.0)

    assert scaled_radius == pytest.approx(29.0)
    assert scaled_radius > fallback_radius
    assert fallback_radius == pytest.approx(6.0)


def test_head_disk_derives_current_velocity_from_heading_and_speed():
    analyzer = LiveGeometryAnalyzer()
    state = _state(snakes=[_head(100.0, 0.0, heading=0.0, speed=42.0)])

    head = analyzer.head_disks(state)[0]

    assert head.current_velocity_x == pytest.approx(42.0)
    assert head.current_velocity_y == pytest.approx(0.0)


def test_head_disk_derives_intended_velocity_from_wang_blend():
    analyzer = LiveGeometryAnalyzer()
    state = _state(snakes=[_head(100.0, 0.0, heading=0.0, wanted_heading=math.pi / 2, speed=40.0)])

    head = analyzer.head_disks(state)[0]

    assert head.prediction_heading == pytest.approx(math.pi / 2 * 0.3)
    assert head.prediction_heading != pytest.approx(0.0)
    assert head.prediction_heading != pytest.approx(math.pi / 2)
    assert head.intended_velocity_x == pytest.approx(math.cos(math.pi / 2 * 0.3) * 40.0)
    assert head.intended_velocity_y == pytest.approx(math.sin(math.pi / 2 * 0.3) * 40.0)


def test_angular_occupancy_blocks_forward_but_not_behind_sector():
    analyzer = LiveGeometryAnalyzer()
    analysis = analyzer.analyze(_state(obstacles=[_body(100.0, 0.0)]), [0.0, math.pi])

    forward = analysis.angular_sectors[analyzer._sector_index(0.0)]
    behind = analysis.angular_sectors[analyzer._sector_index(math.pi)]

    assert forward.blocked is True
    assert forward.nearest_kind == "body"
    assert behind.blocked is False


def test_angular_occupancy_retains_nearest_blocker_per_sector():
    analyzer = LiveGeometryAnalyzer()
    analysis = analyzer.analyze(
        _state(obstacles=[_body(200.0, 0.0, snake_id=2), _body(100.0, 0.0, snake_id=3)]),
        [0.0],
    )

    forward = analysis.angular_sectors[analyzer._sector_index(0.0)]

    assert forward.nearest_distance == pytest.approx(100.0)
    assert forward.nearest_snake_id == 3


def test_largest_open_arc_and_open_fraction_shrink_when_surrounded():
    analyzer = LiveGeometryAnalyzer()
    sparse = analyzer.analyze(_state(obstacles=[_body(100.0, 0.0)]), [0.0])
    surrounded_obstacles = [
        _body(math.cos(index * math.tau / 8) * 120.0, math.sin(index * math.tau / 8) * 120.0)
        for index in range(8)
    ]
    surrounded = analyzer.analyze(_state(obstacles=surrounded_obstacles), [0.0])

    assert sparse.largest_open_arc.width_degrees > surrounded.largest_open_arc.width_degrees
    assert sparse.open_ray_fraction > surrounded.open_ray_fraction
    assert surrounded.surround_pressure > sparse.surround_pressure


def test_radar_scan_reports_shorter_open_distance_toward_body_than_away():
    analyzer = LiveGeometryAnalyzer()
    analysis = analyzer.analyze(_state(obstacles=[_body(200.0, 0.0)]), [0.0, math.pi])

    toward = min(analysis.radar_rays, key=lambda ray: abs(ray.heading))
    away = min(
        analysis.radar_rays,
        key=lambda ray: abs(LiveGeometryAnalyzer.normalize_angle(ray.heading - math.pi)),
    )

    assert toward.blocked is True
    assert toward.open_distance < away.open_distance


def test_candidate_geometry_is_heading_specific_and_improves_away_from_body():
    analyzer = LiveGeometryAnalyzer()
    perception = _state(obstacles=[_body(30.0, 0.0)])

    toward = analyzer.candidate_geometry(perception, 0.0)
    away = analyzer.candidate_geometry(perception, math.pi)

    assert away.min_projected_body_clearance > toward.min_projected_body_clearance
    assert toward.projected_body_clearance_t10 < toward.projected_body_clearance_t1


def test_swept_trajectory_honors_turn_rate_instead_of_instant_reversal():
    analyzer = LiveGeometryAnalyzer()
    perception = _state(obstacles=[_body(30.0, 0.0)])

    reversal = analyzer.swept_trajectory_clearance(perception, math.pi)

    assert reversal.samples[0].frame == 0
    assert reversal.samples[1].x > 0.0
    assert reversal.samples[-1].heading != pytest.approx(math.pi)
    assert reversal.min_body_clearance < 30.0


def test_swept_trajectory_can_start_from_observed_movement_heading():
    analyzer = LiveGeometryAnalyzer()
    perception = _state(my_angle=math.pi / 2, obstacles=[_body(30.0, 0.0)])

    movement_based = analyzer.swept_trajectory_clearance(
        perception,
        math.pi,
        start_heading=0.0,
    )

    assert movement_based.samples[0].heading == pytest.approx(0.0)
    assert movement_based.samples[1].x > 0.0
    assert movement_based.samples[-1].heading != pytest.approx(math.pi)


def test_swept_trajectory_includes_current_t0_clearance():
    analyzer = LiveGeometryAnalyzer()
    perception = _state(obstacles=[_body(-12.0, 0.0)], my_speed=200.0)

    away = analyzer.swept_trajectory_clearance(perception, 0.0)

    assert away.samples[0].frame == 0
    assert away.samples[0].elapsed == 0.0
    assert away.current_clearance_included is True
    assert away.current_body_clearance == pytest.approx(away.samples[0].body_clearance)
    assert away.min_total_clearance == pytest.approx(away.current_total_clearance)
    assert away.collision_imminent is True


def test_current_negative_body_clearance_marks_candidate_collision_imminent():
    analyzer = LiveGeometryAnalyzer()
    perception = _state(obstacles=[_body(12.0, 0.0)], my_speed=200.0)

    away = analyzer.candidate_geometry(perception, math.pi)

    assert away.current_body_clearance is not None
    assert away.current_body_clearance < 0.0
    assert away.swept_collision_imminent is True
    assert away.reason == "negative_swept_body_clearance"


def test_near_zero_positive_clearance_receives_danger_penalty():
    analyzer = LiveGeometryAnalyzer()
    tight = analyzer.candidate_geometry(_state(obstacles=[_body(15.0, 0.0)]), math.pi / 2)
    clear = analyzer.candidate_geometry(_state(obstacles=[_body(150.0, 0.0)]), math.pi / 2)

    assert tight.current_body_clearance is not None
    assert 0.0 < tight.current_body_clearance < analyzer.BODY_DANGER_CLEARANCE
    assert clear.current_body_clearance is not None
    assert clear.current_body_clearance > analyzer.BODY_DANGER_CLEARANCE
    assert tight.score < clear.score


def test_body_capsules_block_between_sampled_body_points():
    analyzer = LiveGeometryAnalyzer()
    perception = _state(
        obstacles=[
            _body(100.0, 40.0, radius=8.0, snake_id=2),
            _body(100.0, -40.0, radius=8.0, snake_id=2),
        ],
        my_speed=300.0,
    )

    forward = analyzer.candidate_geometry(perception, 0.0)

    assert forward.swept_min_body_clearance < 0.0
    assert forward.reason == "negative_swept_body_clearance"


def test_swept_clearance_dominates_radar_open_distance_when_path_is_blocked_late():
    analyzer = LiveGeometryAnalyzer()
    perception = _state(obstacles=[_body(90.0, 13.0)], my_speed=300.0)

    forward = analyzer.candidate_geometry(perception, 0.0)
    turning = analyzer.candidate_geometry(perception, math.pi / 2)

    assert forward.radar_open_distance == pytest.approx(analyzer.RADAR_DISTANCE)
    assert forward.radar_open_but_swept_blocked is True
    assert turning.swept_min_total_clearance > forward.swept_min_total_clearance
    assert turning.score > forward.score


def test_candidate_geometry_includes_head_projection_and_does_not_share_clearance():
    analyzer = LiveGeometryAnalyzer()
    perception = _state(snakes=[_head(40.0, 0.0)])

    toward = analyzer.candidate_geometry(perception, 0.0)
    side = analyzer.candidate_geometry(perception, math.pi / 2)

    assert toward.min_projected_head_clearance != side.min_projected_head_clearance


def test_live_geometry_controller_records_comparison_telemetry():
    controller = LiveGeometryController()
    telemetry = controller.telemetry(
        _state(obstacles=[_body(80.0, 0.0)]),
        requested_heading=0.0,
        legacy_final_heading=math.pi / 2,
        unified_selected_heading=math.pi,
    )

    assert telemetry["geometry_controller_authority_enabled"] is False
    assert telemetry["geometry_selected_heading"] is not None
    assert telemetry["geometry_agrees_with_legacy_final"] in {True, False}
    assert telemetry["geometry_score_delta_vs_legacy_final"] is not None
    assert telemetry["geometry_swept_selected_min_clearance"] is not None
    assert telemetry["geometry_swept_score_delta_vs_legacy"] is not None
    assert telemetry["geometry_radar_clearance_disagreement"] in {True, False}
    assert len(telemetry["geometry_top_candidates"]) == 3
    assert "radar_open_distance" in telemetry["geometry_top_candidates"][0]
    assert "swept_min_total_clearance" in telemetry["geometry_top_candidates"][0]
