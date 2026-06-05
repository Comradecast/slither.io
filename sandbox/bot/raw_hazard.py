from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from sandbox.config import Config


BODY_CAUTION_CLEARANCE = 60.0
HEAD_CAUTION_CLEARANCE = 80.0
BODY_DANGER_CLEARANCE = 30.0
HEAD_DANGER_CLEARANCE = 50.0
FALLBACK_ENEMY_RADIUS = 48.0
FALLBACK_SAFETY_MARGIN = 20.0


@dataclass(frozen=True)
class RawHazard:
    raw_enemy_count: int | None = None
    raw_enemy_head_count: int | None = None
    raw_enemy_body_point_count: int | None = None
    nearest_raw_enemy_head_distance: float | None = None
    nearest_raw_enemy_body_distance: float | None = None
    nearest_raw_enemy_head_clearance: float | None = None
    nearest_raw_enemy_body_clearance: float | None = None
    raw_hazard_pressure_level: str = "safe"
    raw_hazard_source: str | None = None
    raw_hazard_uncertainty: bool = False

    @property
    def active(self) -> bool:
        return self.raw_hazard_uncertainty or self.raw_hazard_pressure_level in {
            "caution",
            "danger",
            "collision",
        }

    @property
    def effective_clearance(self) -> float | None:
        values = [
            value
            for value in (
                self.nearest_raw_enemy_body_clearance,
                self.nearest_raw_enemy_head_clearance,
            )
            if isinstance(value, (int, float)) and math.isfinite(float(value))
        ]
        return min(values) if values else None

    def as_dict(self) -> dict[str, object]:
        return {
            "raw_enemy_count": self.raw_enemy_count,
            "raw_enemy_head_count": self.raw_enemy_head_count,
            "raw_enemy_body_point_count": self.raw_enemy_body_point_count,
            "nearest_raw_enemy_head_distance": self.nearest_raw_enemy_head_distance,
            "nearest_raw_enemy_body_distance": self.nearest_raw_enemy_body_distance,
            "nearest_raw_enemy_head_clearance": self.nearest_raw_enemy_head_clearance,
            "nearest_raw_enemy_body_clearance": self.nearest_raw_enemy_body_clearance,
            "body_clearance": self.nearest_raw_enemy_body_clearance,
            "head_clearance": self.nearest_raw_enemy_head_clearance,
            "raw_hazard_pressure_level": self.raw_hazard_pressure_level,
            "pressure_level": self.raw_hazard_pressure_level,
            "raw_hazard_source": self.raw_hazard_source,
            "source": self.raw_hazard_source,
            "raw_hazard_uncertainty": self.raw_hazard_uncertainty,
            "uncertainty": self.raw_hazard_uncertainty,
            "raw_hazard_effective_clearance": self.effective_clearance,
            "effective_clearance": self.effective_clearance,
            "raw_hazard_active": self.active,
            "active": self.active,
        }


def finite_number(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def raw_hazard_from_browser_state(data: dict[str, object], *, map_radius: float) -> RawHazard:
    my_snake = data.get("my_snake") if isinstance(data.get("my_snake"), dict) else None
    snakes = data.get("snakes") if isinstance(data.get("snakes"), list) else None
    playable = my_snake is not None and data.get("my_snake_present") is not False
    if not playable:
        return RawHazard(raw_hazard_source="not_playable")

    self_radius = _snake_radius(my_snake)
    raw_enemy_count = _first_int(data.get("browser_raw_enemy_snake_count"), len(snakes) if snakes is not None else None)
    raw_enemy_head_count = _first_int(data.get("browser_raw_enemy_head_count"), raw_enemy_count)
    raw_body_points = _first_int(data.get("browser_raw_enemy_trail_point_count"), _trail_point_count(snakes))
    head_distance = finite_number(data.get("browser_nearest_raw_enemy_head_distance"))
    body_distance = finite_number(data.get("browser_nearest_raw_enemy_body_distance"))
    nearest_head_radius = FALLBACK_ENEMY_RADIUS
    nearest_body_radius = FALLBACK_ENEMY_RADIUS

    if (head_distance is None or body_distance is None) and snakes is not None:
        computed = _nearest_from_snakes(my_snake, snakes, map_radius=map_radius)
        if head_distance is None:
            head_distance = computed["head_distance"]
            nearest_head_radius = computed["head_radius"] or nearest_head_radius
        if body_distance is None:
            body_distance = computed["body_distance"]
            nearest_body_radius = computed["body_radius"] or nearest_body_radius

    head_clearance = _clearance(head_distance, self_radius, nearest_head_radius)
    body_clearance = _clearance(body_distance, self_radius, nearest_body_radius)
    uncertainty = snakes is None and raw_enemy_count is None
    pressure, source = _pressure(body_clearance, head_clearance, uncertainty)
    return RawHazard(
        raw_enemy_count=raw_enemy_count,
        raw_enemy_head_count=raw_enemy_head_count,
        raw_enemy_body_point_count=raw_body_points,
        nearest_raw_enemy_head_distance=head_distance,
        nearest_raw_enemy_body_distance=body_distance,
        nearest_raw_enemy_head_clearance=head_clearance,
        nearest_raw_enemy_body_clearance=body_clearance,
        raw_hazard_pressure_level=pressure,
        raw_hazard_source=source,
        raw_hazard_uncertainty=uncertainty,
    )


def raw_hazard_from_simulation(
    my_snake: object,
    snakes: list[object],
    *,
    map_radius: float = Config.WORLD_RADIUS,
) -> RawHazard:
    """Build raw-hazard diagnostics from the complete deterministic sandbox state."""
    my_x = finite_number(getattr(getattr(my_snake, "pos", None), "x", None))
    my_y = finite_number(getattr(getattr(my_snake, "pos", None), "y", None))
    if my_x is None or my_y is None:
        return RawHazard(raw_hazard_source="simulation_uncertain", raw_hazard_uncertainty=True)

    self_radius = Config.get_radius(float(getattr(my_snake, "mass", 10.0)))
    best_head = None
    best_body = None
    best_head_radius = None
    best_body_radius = None
    enemy_count = 0
    body_point_count = 0

    for snake in snakes:
        if snake is my_snake or getattr(snake, "alive", True) is False:
            continue
        enemy_count += 1
        radius = Config.get_radius(float(getattr(snake, "mass", 10.0)))
        pos = getattr(snake, "pos", None)
        x = finite_number(getattr(pos, "x", None))
        y = finite_number(getattr(pos, "y", None))
        if x is not None and y is not None:
            distance = math.hypot(x - my_x, y - my_y)
            if distance <= map_radius and (best_head is None or distance < best_head):
                best_head = distance
                best_head_radius = radius

        for point in getattr(snake, "segments", []) or []:
            px = finite_number(getattr(point, "x", None))
            py = finite_number(getattr(point, "y", None))
            if px is None or py is None:
                continue
            body_point_count += 1
            distance = math.hypot(px - my_x, py - my_y)
            if distance <= map_radius and (best_body is None or distance < best_body):
                best_body = distance
                best_body_radius = radius

    head_clearance = _clearance(best_head, self_radius, best_head_radius or FALLBACK_ENEMY_RADIUS)
    body_clearance = _clearance(best_body, self_radius, best_body_radius or FALLBACK_ENEMY_RADIUS)
    pressure, source = _pressure(body_clearance, head_clearance, False)
    return RawHazard(
        raw_enemy_count=enemy_count,
        raw_enemy_head_count=enemy_count,
        raw_enemy_body_point_count=body_point_count,
        nearest_raw_enemy_head_distance=best_head,
        nearest_raw_enemy_body_distance=best_body,
        nearest_raw_enemy_head_clearance=head_clearance,
        nearest_raw_enemy_body_clearance=body_clearance,
        raw_hazard_pressure_level=pressure,
        raw_hazard_source=source or "simulation",
        raw_hazard_uncertainty=False,
    )


def _first_int(*values: object) -> int | None:
    for value in values:
        number = finite_number(value)
        if number is not None:
            return max(0, int(number))
    return None


def _snake_radius(snake: dict[str, object]) -> float:
    mass = finite_number(snake.get("mass"))
    if mass is not None:
        return Config.get_radius(mass)
    scale = finite_number(snake.get("sc"))
    if scale is not None:
        return max(FALLBACK_ENEMY_RADIUS, scale * Config.BASE_RADIUS)
    return FALLBACK_ENEMY_RADIUS


def _trail_point_count(snakes: list[object] | None) -> int | None:
    if snakes is None:
        return None
    count = 0
    for snake in snakes:
        if isinstance(snake, dict) and isinstance(snake.get("trail"), list):
            count += len(snake["trail"])
    return count


def _nearest_from_snakes(
    my_snake: dict[str, object],
    snakes: list[object],
    *,
    map_radius: float,
) -> dict[str, float | None]:
    my_x = finite_number(my_snake.get("x"))
    my_y = finite_number(my_snake.get("y"))
    if my_x is None or my_y is None:
        return {"head_distance": None, "body_distance": None, "head_radius": None, "body_radius": None}
    best_head = None
    best_body = None
    best_head_radius = None
    best_body_radius = None
    for snake in snakes:
        if not isinstance(snake, dict) or snake.get("dead") is True:
            continue
        radius = _snake_radius(snake)
        x = finite_number(snake.get("x"))
        y = finite_number(snake.get("y"))
        if x is not None and y is not None:
            dist = math.hypot(x - my_x, y - my_y)
            if best_head is None or dist < best_head:
                best_head = dist
                best_head_radius = radius
        trail = snake.get("trail")
        if isinstance(trail, list):
            for point in trail:
                if not isinstance(point, dict):
                    continue
                px = finite_number(point.get("x"))
                py = finite_number(point.get("y"))
                if px is None or py is None:
                    continue
                dist = math.hypot(px - my_x, py - my_y)
                if best_body is None or dist < best_body:
                    best_body = dist
                    best_body_radius = radius
    return {
        "head_distance": best_head,
        "body_distance": best_body,
        "head_radius": best_head_radius,
        "body_radius": best_body_radius,
    }


def _clearance(distance: float | None, self_radius: float, enemy_radius: float) -> float | None:
    if distance is None:
        return None
    return distance - self_radius - enemy_radius - FALLBACK_SAFETY_MARGIN


def _pressure(
    body_clearance: float | None,
    head_clearance: float | None,
    uncertainty: bool,
) -> tuple[str, str | None]:
    if uncertainty:
        return "caution", "raw_visibility_uncertain"
    if body_clearance is not None and body_clearance < 0.0:
        return "collision", "raw_body"
    if head_clearance is not None and head_clearance < 0.0:
        return "collision", "raw_head"
    if body_clearance is not None and body_clearance <= BODY_DANGER_CLEARANCE:
        return "danger", "raw_body"
    if head_clearance is not None and head_clearance <= HEAD_DANGER_CLEARANCE:
        return "danger", "raw_head"
    if body_clearance is not None and body_clearance <= BODY_CAUTION_CLEARANCE:
        return "caution", "raw_body"
    if head_clearance is not None and head_clearance <= HEAD_CAUTION_CLEARANCE:
        return "caution", "raw_head"
    return "safe", None
