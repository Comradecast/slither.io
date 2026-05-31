from __future__ import annotations

from dataclasses import dataclass
import math

from sandbox.bot.perception import PerceptionState
from sandbox.config import Config


@dataclass
class EvalResult:
    collision_risk: float = 0.0
    open_space_score: float = 1.0
    enemy_head_intercept_risk: float = 0.0
    boundary_forward_distance: float | None = None
    enemy_head_intercept_time: float | None = None
    enemy_head_intercept_distance: float | None = None
    collision_threat_distance: float | None = None
    collision_threat_angle_deg: float | None = None
    collision_corridor_density: int = 0
    collision_forward_cone: bool = False
    collision_lateral_offset: float | None = None
    threat_receding: bool | None = None
    threat_persistent_frames: int | None = None
    threat_confidence: float | None = None
    enemy_intercept_heading_delta_deg: float | None = None


class HeadingSafetyEvaluator:
    def __init__(self, strategy):
        self.strategy = strategy

    def evaluate_heading(
        self,
        requested_angle: float,
        ray_dx: float,
        ray_dy: float,
        perception: PerceptionState,
        min_turn_radius: float,
        shadow_target_id: int | None = None,
    ) -> EvalResult:
        strategy = self.strategy
        res = EvalResult()

        max_projection_distance = perception.my_speed * max(strategy.ENEMY_PROJECTION_SAMPLE_TIMES)
        max_dist = max(perception.my_radius * 10, min_turn_radius * 2.0, max_projection_distance)
        res.collision_corridor_density = strategy._threat_corridor_density_for_heading(
            requested_angle,
            perception,
        )
        heavy_threat_pressure = strategy._has_heavy_threat_pressure(perception)

        # 1. Check body obstacles
        for obstacle in perception.visible_obstacles:
            tx = obstacle.pos.x - perception.my_head.x
            ty = obstacle.pos.y - perception.my_head.y

            t = tx * ray_dx + ty * ray_dy
            if 0 < t < max_dist:
                perp_dist = abs(-tx * ray_dy + ty * ray_dx)
                envelope = perception.my_radius + obstacle.radius

                if perp_dist < envelope:
                    center_ratio = 1.0 - (perp_dist / max(1.0, envelope))
                    receding = None
                    confidence = center_ratio
                    close_hit = t <= min_turn_radius * strategy.THREAT_CORRIDOR_CLOSE_DISTANCE_FACTOR
                    center_hit = center_ratio >= strategy.THREAT_CORRIDOR_HARD_CENTER_RATIO
                    persistent_or_closing = False
                    dense_corridor = (
                        heavy_threat_pressure
                        or res.collision_corridor_density >= strategy.DENSE_CORRIDOR_THREAT_COUNT
                    )
                    hard_collision = (
                        close_hit
                        or center_hit
                        or (
                            persistent_or_closing
                            and confidence >= strategy.THREAT_CORRIDOR_HARD_CENTER_RATIO
                        )
                    )
                    if receding is True and not (close_hit or center_hit):
                        hard_collision = False
                    risk = 1.0 if hard_collision else strategy.THREAT_CORRIDOR_SOFT_RISK
                    if dense_corridor and not hard_collision:
                        risk = max(risk, strategy.THREAT_CORRIDOR_SOFT_RISK)
                    if risk > res.collision_risk:
                        res.collision_risk = risk
                        res.collision_threat_distance = t
                        res.collision_threat_angle_deg = math.degrees(
                            strategy._normalize_angle(math.atan2(ty, tx) - requested_angle)
                        )
                        res.collision_lateral_offset = perp_dist
                        res.collision_forward_cone = abs(
                            strategy._normalize_angle(math.atan2(ty, tx) - perception.my_angle)
                        ) <= strategy.THREAT_CORRIDOR_DENSITY_HALF_ANGLE
                        res.threat_receding = receding
                        res.threat_persistent_frames = None
                        res.threat_confidence = confidence

        # 2. Check projected enemy head intercepts
        for enemy in perception.visible_snakes:
            if shadow_target_id is not None and enemy.id == shadow_target_id:
                continue
            envelope = perception.my_radius + enemy.radius
            enemy_speed = getattr(enemy, "speed", Config.BASE_SPEED)
            enemy_heading = getattr(enemy, "heading", 0.0)
            enemy_wanted_heading = getattr(enemy, "wanted_heading", None)
            intercept_projection_head = None
            if (
                getattr(enemy, "persistent_frames", 1) >= strategy.THREAT_CORRIDOR_PERSISTENCE_FRAMES
                or strategy._velocity_toward_point(
                    getattr(enemy, "velocity", None),
                    enemy.head,
                    perception.my_head,
                )
                > 0.0
            ):
                intercept_projection_head = perception.my_head
            projected_positions = strategy.project_enemy_positions(
                enemy.head,
                enemy_speed,
                enemy_heading,
                wanted_heading=enemy_wanted_heading,
                my_head=intercept_projection_head,
            )

            for enemy_time, projected_head in projected_positions:
                ex = projected_head.x - perception.my_head.x
                ey = projected_head.y - perception.my_head.y
                t = ex * ray_dx + ey * ray_dy
                if 0 < t < max_dist:
                    perp_dist = abs(-ex * ray_dy + ey * ray_dx)
                    my_time = t / max(1.0, perception.my_speed)
                    time_delta = abs(my_time - enemy_time)

                    if perp_dist < envelope and time_delta < strategy.THREAT_INTERCEPT_SOFT_TIME_DELTA:
                        heading_to_crossing = math.atan2(
                            perception.my_head.y - projected_head.y,
                            perception.my_head.x - projected_head.x,
                        )
                        heading_delta = abs(
                            strategy._normalize_angle(heading_to_crossing - enemy_heading)
                        )
                        committed_to_lane = (
                            heading_delta <= strategy.THREAT_INTERCEPT_COMMIT_HEADING_DELTA
                        )
                        hard_intercept = committed_to_lane and (
                            time_delta <= strategy.THREAT_INTERCEPT_HARD_TIME_DELTA
                            or heading_delta <= math.radians(60.0)
                        )
                        risk = 2.0 if hard_intercept else 0.0
                        if (
                            risk <= res.enemy_head_intercept_risk
                            and res.enemy_head_intercept_distance is not None
                        ):
                            continue
                        res.enemy_head_intercept_risk = risk
                        res.enemy_head_intercept_time = enemy_time
                        res.enemy_head_intercept_distance = t
                        res.enemy_intercept_heading_delta_deg = math.degrees(heading_delta)
                        if hard_intercept:
                            break

            if res.enemy_head_intercept_risk > 1.5:
                break

        # 3. Check heading-aware boundary space
        boundary_forward_distance = strategy.boundary_distance_along_ray(
            perception.my_head,
            ray_dx,
            ray_dy,
        )
        res.boundary_forward_distance = boundary_forward_distance
        if boundary_forward_distance < min_turn_radius:
            res.open_space_score = 0.1

        return res
