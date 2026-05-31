import math
from dataclasses import dataclass

from sandbox.bot.perception import PerceptionState
from sandbox.bot.steering import Steering
from sandbox.bot.strategy import Strategy
from sandbox.config import Config


@dataclass(frozen=True)
class BoostSafetyResult:
    allowed: bool
    reason: str = "none"


@dataclass(frozen=True)
class TacticalPathResult:
    safe: bool
    min_clearance: float
    collision_count: int
    closing_count: int
    boundary_forward_distance: float


def _normalize_angle(angle: float) -> float:
    return (angle + math.pi) % (2 * math.pi) - math.pi


def is_boost_safe(
    perception_state: PerceptionState,
    requested_angle: float,
    eval_result,
    min_turn_radius: float,
    max_turn_delta: float = math.pi / 3,
) -> BoostSafetyResult:
    boosted_turn_safety_distance = min_turn_radius * Config.BOOST_SPEED_MULTIPLIER
    turn_delta = abs(_normalize_angle(requested_angle - perception_state.my_angle))

    if eval_result.collision_risk > 0.5:
        return BoostSafetyResult(False, "boost_collision_risk")
    if eval_result.enemy_head_intercept_risk > 1.5:
        return BoostSafetyResult(False, "boost_enemy_intercept_risk")
    if (
        eval_result.boundary_forward_distance is not None
        and eval_result.boundary_forward_distance < boosted_turn_safety_distance
    ):
        return BoostSafetyResult(False, "boost_boundary_too_close")
    if turn_delta > max_turn_delta:
        return BoostSafetyResult(False, "boost_turn_too_sharp")
    if perception_state.my_mass <= Config.BOOST_MIN_MASS + Config.BOOST_MASS_COST:
        return BoostSafetyResult(False, "boost_mass_reserve")

    return BoostSafetyResult(True, "none")


class SafetyGate:
    HEADING_SAMPLES = tuple(index * math.pi / 32 for index in range(64))
    LOOKAHEAD_STEPS = 18
    LOOKAHEAD_DT = 1.0 / 20.0
    LOOKAHEAD_COLLISION_MARGIN = 2.0
    LOOKAHEAD_BOUNDARY_MARGIN = 24.0
    LOOKAHEAD_TURN_MASS_FACTOR = 1800.0
    LOOKAHEAD_THREAT_DISTANCE = 320.0
    LOOKAHEAD_MAX_THREATS = 80
    LOOKAHEAD_MAX_OBSTACLES = 40

    def __init__(self):
        self.strategy = Strategy("safety_first")
        self.steering = Steering()
        self._last_override_heading: float | None = None
        self.last_telemetry: dict[str, object] = {}

    @classmethod
    def _max_turn_per_step(cls, perception_state: PerceptionState) -> float:
        mass_factor = 1.0 + max(0.0, perception_state.my_mass - Config.INITIAL_MASS) / cls.LOOKAHEAD_TURN_MASS_FACTOR
        return Config.BASE_TURN_RATE * cls.LOOKAHEAD_DT / mass_factor

    def _project_tactical_path(
        self,
        perception_state: PerceptionState,
        requested_angle: float,
        boosted: bool,
        shadow_target_id: int | None = None,
    ) -> TacticalPathResult:
        x = perception_state.my_head.x
        y = perception_state.my_head.y
        heading = perception_state.my_angle
        speed = max(1.0, perception_state.my_speed)
        if boosted:
            speed *= Config.BOOST_SPEED_MULTIPLIER

        max_turn = self._max_turn_per_step(perception_state)
        min_clearance = float("inf")
        collision_count = 0
        closing_count = 0
        min_boundary = self.strategy.boundary_distance_along_heading(
            perception_state.my_head,
            heading,
        )
        nearby_obstacles = [
            obstacle
            for obstacle in perception_state.visible_obstacles
            if obstacle.distance <= self.LOOKAHEAD_THREAT_DISTANCE
        ]
        nearby_obstacles.sort(key=lambda obstacle: obstacle.distance)
        nearby_obstacles = nearby_obstacles[: self.LOOKAHEAD_MAX_OBSTACLES]

        for step in range(1, self.LOOKAHEAD_STEPS + 1):
            turn_delta = _normalize_angle(requested_angle - heading)
            heading += max(-max_turn, min(max_turn, turn_delta))
            x += math.cos(heading) * speed * self.LOOKAHEAD_DT
            y += math.sin(heading) * speed * self.LOOKAHEAD_DT

            boundary_space = Config.WORLD_RADIUS - math.hypot(x, y)
            min_boundary = min(min_boundary, boundary_space)
            if boundary_space < perception_state.my_radius + self.LOOKAHEAD_BOUNDARY_MARGIN:
                collision_count += 1

            for obstacle in nearby_obstacles:
                tx = obstacle.pos.x
                ty = obstacle.pos.y
                clearance = math.hypot(tx - x, ty - y) - (
                    perception_state.my_radius
                    + obstacle.radius
                    + self.LOOKAHEAD_COLLISION_MARGIN
                )
                min_clearance = min(min_clearance, clearance)
                if clearance < -perception_state.my_radius:
                    collision_count += 1

            for enemy in perception_state.visible_snakes:
                if shadow_target_id is not None and enemy.id == shadow_target_id:
                    continue  # head-intercept check exempted for locked shadow target; body segments remain dangerous
                enemy_speed = max(1.0, getattr(enemy, "speed", Config.BASE_SPEED))
                enemy_heading = enemy.wanted_heading if enemy.wanted_heading is not None else enemy.heading
                if enemy.velocity is not None:
                    elapsed = step * self.LOOKAHEAD_DT
                    ex = enemy.head.x + enemy.velocity.x * elapsed
                    ey = enemy.head.y + enemy.velocity.y * elapsed
                else:
                    elapsed = step * self.LOOKAHEAD_DT
                    ex = enemy.head.x + math.cos(enemy_heading) * enemy_speed * elapsed
                    ey = enemy.head.y + math.sin(enemy_heading) * enemy_speed * elapsed
                clearance = math.hypot(ex - x, ey - y) - (
                    perception_state.my_radius
                    + enemy.radius
                    + self.LOOKAHEAD_COLLISION_MARGIN
                )
                min_clearance = min(min_clearance, clearance)
                if clearance < -perception_state.my_radius:
                    collision_count += 2
                    closing_count += 1

        if min_clearance == float("inf"):
            min_clearance = Config.AI_VISION_RADIUS

        return TacticalPathResult(
            safe=collision_count == 0,
            min_clearance=min_clearance,
            collision_count=collision_count,
            closing_count=closing_count,
            boundary_forward_distance=min_boundary,
        )

    @staticmethod
    def _finite_or_none(value: float | int | None) -> float | None:
        if value is None:
            return None
        return float(value) if math.isfinite(float(value)) else None

    @staticmethod
    def _body_clearance(perception_state: PerceptionState) -> float | None:
        if not perception_state.visible_obstacles:
            return None
        return min(
            obstacle.distance - (perception_state.my_radius + obstacle.radius)
            for obstacle in perception_state.visible_obstacles
        )

    @staticmethod
    def _head_clearance(perception_state: PerceptionState) -> float | None:
        if not perception_state.visible_snakes:
            return None
        return min(
            enemy.distance - (perception_state.my_radius + enemy.radius)
            for enemy in perception_state.visible_snakes
        )

    @classmethod
    def _risk_score(cls, eval_result, path_result: TacticalPathResult) -> float:
        boundary_risk = (
            1.0
            if eval_result.open_space_score < 0.15
            or (
                eval_result.boundary_forward_distance is not None
                and eval_result.boundary_forward_distance <= 0.0
            )
            else 0.0
        )
        tactical_risk = 1.0 if path_result.collision_count > 0 else 0.0
        return max(
            float(eval_result.collision_risk),
            float(eval_result.enemy_head_intercept_risk),
            boundary_risk,
            tactical_risk,
        )

    def _heading_quality(
        self,
        eval_result,
        path_result: TacticalPathResult,
        perception_state: PerceptionState,
    ) -> dict[str, object]:
        nearest_body_clearance = self._body_clearance(perception_state)
        nearest_head_clearance = self._head_clearance(perception_state)
        tactical_risk = 1.0 if path_result.collision_count > 0 else 0.0
        risk_score = self._risk_score(eval_result, path_result)
        body_clearance = (
            path_result.min_clearance
            if path_result.min_clearance != Config.AI_VISION_RADIUS
            else nearest_body_clearance
        )
        return {
            "collision_risk": eval_result.collision_risk,
            "collision_threat_distance": eval_result.collision_threat_distance,
            "collision_lateral_offset": eval_result.collision_lateral_offset,
            "enemy_head_intercept_risk": eval_result.enemy_head_intercept_risk,
            "enemy_head_intercept_time": eval_result.enemy_head_intercept_time,
            "enemy_head_intercept_distance": eval_result.enemy_head_intercept_distance,
            "tactical_lookahead_risk": tactical_risk,
            "nearest_body_clearance": nearest_body_clearance,
            "nearest_head_clearance": nearest_head_clearance,
            "body_clearance": body_clearance,
            "min_clearance": path_result.min_clearance,
            "collision_count": path_result.collision_count,
            "boundary_forward_distance": path_result.boundary_forward_distance,
            "open_space_score": eval_result.open_space_score,
            "quality_score": -risk_score,
        }

    def _evaluate_heading_quality(
        self,
        perception_state: PerceptionState,
        heading: float,
        min_turn_radius: float,
        shadow_target_id: int | None = None,
    ) -> tuple[object, TacticalPathResult, dict[str, object]]:
        eval_result = self.strategy._evaluate_heading(
            heading,
            math.cos(heading),
            math.sin(heading),
            perception_state,
            min_turn_radius,
            shadow_target_id=shadow_target_id,
        )
        path_result = self._project_tactical_path(
            perception_state,
            heading,
            boosted=False,
            shadow_target_id=shadow_target_id,
        )
        return eval_result, path_result, self._heading_quality(
            eval_result,
            path_result,
            perception_state,
        )

    def _fallback_quality(
        self,
        *,
        requested_angle: float,
        fallback_heading: float,
        reason: str,
        requested_quality: dict[str, object],
        fallback_quality: dict[str, object],
    ) -> dict[str, object]:
        requested_risk = float(requested_quality.get("quality_score", 0.0)) * -1.0
        fallback_risk = float(fallback_quality.get("quality_score", 0.0)) * -1.0
        requested_body_clearance = requested_quality.get("nearest_body_clearance")
        fallback_body_clearance = fallback_quality.get("nearest_body_clearance")
        requested_min_clearance = requested_quality.get("min_clearance")
        fallback_min_clearance = fallback_quality.get("min_clearance")
        requested_collision_count = int(requested_quality.get("collision_count") or 0)
        fallback_collision_count = int(fallback_quality.get("collision_count") or 0)
        body_delta = (
            fallback_body_clearance - requested_body_clearance
            if isinstance(fallback_body_clearance, (int, float))
            and isinstance(requested_body_clearance, (int, float))
            else None
        )
        min_clearance_delta = (
            fallback_min_clearance - requested_min_clearance
            if isinstance(fallback_min_clearance, (int, float))
            and isinstance(requested_min_clearance, (int, float))
            else None
        )
        risk_delta = requested_risk - fallback_risk
        collision_count_delta = requested_collision_count - fallback_collision_count
        materially_safer = (
            risk_delta > 0.25
            or collision_count_delta > 0
            or (min_clearance_delta is not None and min_clearance_delta > 5.0)
            or (body_delta is not None and body_delta > 5.0)
        )
        return {
            "requested_heading": requested_angle,
            "fallback_heading": fallback_heading,
            "reason": reason,
            "requested_risk": requested_risk,
            "fallback_risk": fallback_risk,
            "risk_delta": risk_delta,
            "materially_safer": materially_safer,
            "better_than_requested": risk_delta > 0.0 or collision_count_delta > 0,
            "body_clearance_delta": body_delta,
            "min_clearance_delta": min_clearance_delta,
            "collision_risk_delta": (
                float(requested_quality.get("collision_risk") or 0.0)
                - float(fallback_quality.get("collision_risk") or 0.0)
            ),
            "collision_count_delta": collision_count_delta,
            "quality_score_delta": (
                float(fallback_quality.get("quality_score") or 0.0)
                - float(requested_quality.get("quality_score") or 0.0)
            ),
        }

    def _telemetry(
        self,
        *,
        requested_quality: dict[str, object],
        final_quality: dict[str, object],
        fallback_quality: dict[str, object] | None = None,
    ) -> dict[str, object]:
        return {
            "requested_heading_quality": requested_quality,
            "final_heading_quality": final_quality,
            "safetygate_fallback_quality": fallback_quality,
            "nearest_body_clearance": requested_quality.get("nearest_body_clearance"),
            "nearest_head_clearance": requested_quality.get("nearest_head_clearance"),
            "requested_heading_risk": -float(requested_quality.get("quality_score") or 0.0),
            "final_heading_risk": -float(final_quality.get("quality_score") or 0.0),
            "fallback_materially_safer": (
                fallback_quality.get("materially_safer")
                if isinstance(fallback_quality, dict)
                else None
            ),
        }

    def _select_safe_heading(self, perception_state: PerceptionState, min_turn_radius: float) -> float:
        plans: list[tuple[float, float, float]] = []
        center_heading = math.atan2(-perception_state.my_head.y, -perception_state.my_head.x)
        for heading in self.HEADING_SAMPLES:
            ray_dx = math.cos(heading)
            ray_dy = math.sin(heading)
            eval_result = self.strategy._evaluate_heading(
                heading,
                ray_dx,
                ray_dy,
                perception_state,
                min_turn_radius,
            )
            path_result = self._project_tactical_path(
                perception_state,
                heading,
                boosted=False,
            )
            density = self.strategy._heading_corridor_density(heading, perception_state)
            closing_density = self.strategy._heading_closing_threat_density(heading, perception_state)
            receding_density = self.strategy._heading_receding_threat_density(heading, perception_state)
            flow_density = max(0, density - receding_density)
            turn_delta = abs(_normalize_angle(heading - perception_state.my_angle))
            continuity_bonus = 0.0
            if self._last_override_heading is not None:
                continuity_bonus = max(
                    0.0,
                    math.pi - abs(_normalize_angle(heading - self._last_override_heading)),
                ) * 180.0
            score = (
                eval_result.open_space_score * 1000.0
                + min(eval_result.boundary_forward_distance or 0.0, 300.0) * 0.1
                + max(0.0, math.pi - abs(_normalize_angle(heading - center_heading))) * 120.0
                + continuity_bonus
                + max(-60.0, min(path_result.min_clearance, 120.0)) * 8.0
                + receding_density * 120.0
                - flow_density * 95.0
                - closing_density * 240.0
                - path_result.collision_count * 2200.0
                - path_result.closing_count * 800.0
                - turn_delta * 120.0
            )
            if eval_result.collision_risk > 0.5:
                score -= 10000.0
            if eval_result.enemy_head_intercept_risk > 1.5:
                score -= 9000.0
            if eval_result.open_space_score < 0.15:
                score -= 5000.0
            plans.append((-score, turn_delta, heading))

        plans.sort()
        if plans:
            return plans[0][2]

        strategy_result = self.strategy.decide(perception_state)
        steering_result = self.steering.compute(strategy_result, perception_state)
        return steering_result.heading

    def filter_action(
        self,
        perception_state: PerceptionState,
        requested_angle: float,
        requested_boost: bool,
        boost_max_turn_delta: float = math.pi / 3,
        shadow_target_id: int | None = None,
    ) -> tuple[float, bool, bool, str]:
        min_turn_radius = perception_state.my_radius * 2.0 + (perception_state.my_mass / 100.0)

        eval_result, path_result, requested_quality = self._evaluate_heading_quality(
            perception_state,
            requested_angle,
            min_turn_radius,
            shadow_target_id=shadow_target_id,
        )
        final_quality = requested_quality
        fallback_quality = None

        is_unsafe = False
        reason = ""
        if eval_result.collision_risk > 0.5:
            is_unsafe = True
            reason = "projected_collision"
        elif eval_result.open_space_score < 0.15:
            is_unsafe = True
            reason = "boundary_too_close"
        elif eval_result.enemy_head_intercept_risk > 1.5 and shadow_target_id is None:
            is_unsafe = True
            reason = "enemy_head_intercept"
        elif not path_result.safe:
            is_unsafe = True
            reason = "tactical_lookahead_collision"

        if is_unsafe:
            if reason == "boundary_too_close":
                safe_heading = math.atan2(
                    -perception_state.my_head.y,
                    -perception_state.my_head.x,
                )
                _, _, final_quality = self._evaluate_heading_quality(
                    perception_state,
                    safe_heading,
                    min_turn_radius,
                    shadow_target_id=shadow_target_id,
                )
                fallback_quality = self._fallback_quality(
                    requested_angle=requested_angle,
                    fallback_heading=safe_heading,
                    reason=reason,
                    requested_quality=requested_quality,
                    fallback_quality=final_quality,
                )
                self.last_telemetry = self._telemetry(
                    requested_quality=requested_quality,
                    final_quality=final_quality,
                    fallback_quality=fallback_quality,
                )
                self._last_override_heading = safe_heading
                return safe_heading, False, True, reason
            safe_heading = self._select_safe_heading(perception_state, min_turn_radius)
            _, _, final_quality = self._evaluate_heading_quality(
                perception_state,
                safe_heading,
                min_turn_radius,
                shadow_target_id=shadow_target_id,
            )
            fallback_quality = self._fallback_quality(
                requested_angle=requested_angle,
                fallback_heading=safe_heading,
                reason=reason,
                requested_quality=requested_quality,
                fallback_quality=final_quality,
            )
            self.last_telemetry = self._telemetry(
                requested_quality=requested_quality,
                final_quality=final_quality,
                fallback_quality=fallback_quality,
            )
            self._last_override_heading = safe_heading
            return safe_heading, False, True, reason

        if requested_boost:
            boost_safety = is_boost_safe(
                perception_state,
                requested_angle,
                eval_result,
                min_turn_radius,
                boost_max_turn_delta,
            )
            if not boost_safety.allowed:
                self.last_telemetry = self._telemetry(
                    requested_quality=requested_quality,
                    final_quality=final_quality,
                )
                return requested_angle, False, False, boost_safety.reason
            boosted_path_result = self._project_tactical_path(
                perception_state,
                requested_angle,
                boosted=True,
                shadow_target_id=shadow_target_id,
            )
            if not boosted_path_result.safe:
                self.last_telemetry = self._telemetry(
                    requested_quality=requested_quality,
                    final_quality=final_quality,
                )
                return requested_angle, False, False, "boost_tactical_lookahead_collision"

        self._last_override_heading = None
        self.last_telemetry = self._telemetry(
            requested_quality=requested_quality,
            final_quality=final_quality,
        )
        return requested_angle, requested_boost, False, "none"
