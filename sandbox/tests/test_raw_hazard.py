from sandbox.bot.raw_hazard import raw_hazard_from_browser_state, raw_hazard_from_simulation
from sandbox.snake import Snake
from sandbox.vector import Vector2


def _raw_frame(*, snakes=None, extra=None):
    frame = {
        "my_snake": {"id": 1, "x": 0.0, "y": 0.0, "mass": 10.0},
        "snakes": list(snakes or []),
    }
    if extra:
        frame.update(extra)
    return frame


def test_raw_nearby_enemy_body_creates_hazard_with_empty_perception():
    hazard = raw_hazard_from_browser_state(
        _raw_frame(
            snakes=[
                {
                    "id": 2,
                    "x": 500.0,
                    "y": 0.0,
                    "mass": 10.0,
                    "trail": [{"x": 55.0, "y": 0.0}],
                }
            ],
        ),
        map_radius=21600.0,
    )

    assert hazard.active is True
    assert hazard.raw_hazard_pressure_level in {"danger", "collision"}
    assert hazard.raw_hazard_source == "raw_body"
    assert hazard.nearest_raw_enemy_body_clearance is not None
    assert hazard.nearest_raw_enemy_body_clearance <= 30.0


def test_raw_nearby_enemy_head_creates_hazard():
    hazard = raw_hazard_from_browser_state(
        _raw_frame(
            snakes=[
                {
                    "id": 2,
                    "x": 70.0,
                    "y": 0.0,
                    "mass": 10.0,
                    "trail": [{"x": 500.0, "y": 0.0}],
                }
            ],
        ),
        map_radius=21600.0,
    )

    assert hazard.active is True
    assert hazard.raw_hazard_pressure_level in {"danger", "collision"}
    assert hazard.raw_hazard_source == "raw_head"
    assert hazard.nearest_raw_enemy_head_clearance is not None
    assert hazard.nearest_raw_enemy_head_clearance <= 50.0


def test_missing_raw_data_while_playable_marks_uncertainty_without_collision():
    hazard = raw_hazard_from_browser_state(
        {
            "my_snake": {"id": 1, "x": 0.0, "y": 0.0, "mass": 10.0},
        },
        map_radius=21600.0,
    )

    payload = hazard.as_dict()
    assert payload["raw_hazard_active"] is True
    assert payload["raw_hazard_uncertainty"] is True
    assert payload["raw_hazard_pressure_level"] == "caution"
    assert payload["raw_hazard_effective_clearance"] is None


def test_simulation_raw_hazard_uses_complete_sandbox_visibility():
    me = Snake(1, 0.0, 0.0)
    far_enemy = Snake(2, 500.0, 0.0)
    near_enemy = Snake(3, 140.0, 0.0)
    near_enemy.segments = [Vector2(45.0, 0.0)]

    safe = raw_hazard_from_simulation(me, [me, far_enemy]).as_dict()
    danger = raw_hazard_from_simulation(me, [me, near_enemy]).as_dict()

    assert safe["raw_hazard_active"] is False
    assert safe["raw_hazard_pressure_level"] == "safe"
    assert safe["raw_hazard_uncertainty"] is False
    assert danger["raw_hazard_active"] is True
    assert danger["raw_hazard_source"] == "raw_body"
