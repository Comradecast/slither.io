from __future__ import annotations

from dataclasses import dataclass
import math

from sandbox.bot.perception import Perception
from sandbox.bot.safety_gate import SafetyGate
from sandbox.bot.steering import Steering
from sandbox.bot.strategy import Strategy, StrategyMode, StrategyResult
from sandbox.bot.geometry_foundation_controller import GeometryFoundationController
from sandbox.bot.live_geometry import LiveGeometryController
from sandbox.bot.survival_kernel import SurvivalKernel
from sandbox.bot.unified_heading_scorer import HeadingScore, UnifiedHeadingScorer
from sandbox.config import Config
from sandbox.logging_.game_logger import GameLogger
from sandbox.logging_.metrics import MetricsTracker
from sandbox.vector import Vector2


@dataclass
class BotAction:
    target_angle: float
    boost: bool


class BotController:
    """Orchestrates the bot's decision pipeline."""

    ESCAPE_BOOST_REASONS = {
        "Pressure escape",
        "Anti-coil escape",
        "Circle squeeze counter",
    }
    ESCAPE_BOOST_THREAT_COUNT = 16
    ESCAPE_BOOST_CLOSING_COUNT = 8
    ESCAPE_BOOST_MAX_THREAT_COUNT = 24
    ESCAPE_BOOST_MAX_CLOSING_COUNT = 10
    ESCAPE_BOOST_MAX_RECENT_MISSING_COUNT = 8
    ESCAPE_BOOST_DENSE_MIN_SNAKES = 2
    ESCAPE_BOOST_DENSE_MAX_CORRIDOR_THREATS = 3
    ESCAPE_BOOST_DENSE_OPEN_SPACE_MIN = 0.2
    ESCAPE_BOOST_MASS_BUFFER = 60.0
    ESCAPE_BOOST_BURST_FRAMES = 4
    ESCAPE_BOOST_COOLDOWN_FRAMES = 12
    SHADOW_ABORT_PROJECTED_CHAIN_FRAMES = 12
    SHADOW_ABORT_HIGH_RISK_PROJECTED_CHAIN_FRAMES = 3
    SHADOW_ABORT_CLEARANCE_THRESHOLD = 0.0
    SHADOW_ABORT_RISK_THRESHOLD = 1.0
    SHADOW_ABORT_COOLDOWN_FRAMES = 30
    UNIFIED_SCORER_EMERGENCY_SCORE_MARGIN = 50.0
    UNIFIED_SCORER_NEGATIVE_CLEARANCE_SCORE_MARGIN = 20.0
    UNIFIED_SCORER_MIN_PROJECTED_CLEARANCE_IMPROVEMENT = 1.5

    def __init__(self, snake, logger: GameLogger | None = None, metrics: MetricsTracker | None = None):
        self.snake = snake
        self.logger = logger
        self.metrics = metrics
        self.perception = Perception()
        self.strategy = Strategy()
        self.steering = Steering()
        self.safety_gate = SafetyGate()
        self.unified_heading_scorer = UnifiedHeadingScorer()
        self.live_geometry_controller = LiveGeometryController()
        self.geometry_foundation_controller = GeometryFoundationController()
        self.survival_kernel = SurvivalKernel()
        self.last_decision: dict | None = None
        self._previous_head_position: Vector2 | None = None
        self._previous_geometry_heading: float | None = None
        self._escape_boost_frames = 0
        self._escape_boost_cooldown = 0
        self._projected_collision_chain_length = 0
        self._tactical_collision_chain_length = 0
        self._shadow_abort_cooldown_remaining = 0
        self._unified_scorer_override_frames_count = 0

    def update(
        self,
        snakes: list,
        food_items: list,
        tick: int = 0,
        raw_hazard: dict[str, object] | None = None,
    ) -> BotAction:
        if not self.snake.alive:
            return BotAction(target_angle=self.snake.angle, boost=False)

        perception_state = self.perception.build(
            self.snake,
            snakes,
            food_items,
            raw_hazard=raw_hazard,
        )
        if Config.SURVIVAL_KERNEL_ENABLED:
            return self._update_survival_kernel(perception_state, tick=tick)
        if Config.GEOMETRY_FOUNDATION_CONTROLLER_ENABLED:
            return self._update_geometry_foundation(perception_state, tick=tick)

        strategy_result = self.strategy.decide(perception_state)
        shadow_abort_active = False
        shadow_abort_reason = None
        shadow_abort_source = strategy_result
        if (
            self._shadow_abort_cooldown_remaining > 0
            and strategy_result.mode == StrategyMode.SHADOW_TARGET
        ):
            shadow_abort_active = True
            shadow_abort_reason = "cooldown"
            strategy_result = self._shadow_abort_recovery_result(
                perception_state,
                shadow_abort_reason,
            )
        steering_result = self.steering.compute(strategy_result, perception_state)

        shadow_id = (
            strategy_result.shadow_target_id
            if strategy_result.mode == StrategyMode.SHADOW_TARGET
            else None
        )
        requested_boost = strategy_result.request_boost
        if not requested_boost:
            requested_boost = self._should_request_escape_boost(
                strategy_result,
                perception_state,
                steering_result.heading,
            )
        safe_heading, safe_boost, gate_overridden, gate_reason = self.safety_gate.filter_action(
            perception_state,
            steering_result.heading,
            requested_boost,
            boost_max_turn_delta=math.pi / 2 if requested_boost else math.pi / 3,
            shadow_target_id=shadow_id,
        )
        action = BotAction(target_angle=safe_heading, boost=safe_boost)
        self._update_escape_boost_state(action.boost, requested_boost)
        self._update_collision_chain_state(gate_reason)
        gate_telemetry = dict(getattr(self.safety_gate, "last_telemetry", {}) or {})
        gate_telemetry["projected_collision_chain_length"] = self._projected_collision_chain_length
        gate_telemetry["tactical_collision_chain_length"] = self._tactical_collision_chain_length
        gate_telemetry["shadow_abort_projected_chain_threshold"] = (
            self.SHADOW_ABORT_PROJECTED_CHAIN_FRAMES
        )
        gate_telemetry["shadow_abort_high_risk_projected_chain_threshold"] = (
            self.SHADOW_ABORT_HIGH_RISK_PROJECTED_CHAIN_FRAMES
        )
        gate_telemetry["shadow_abort_trigger_chain_length"] = None
        abort_reason = self._shadow_abort_reason(strategy_result, gate_telemetry)
        if abort_reason is not None:
            shadow_abort_active = True
            shadow_abort_reason = abort_reason
            self._shadow_abort_cooldown_remaining = self.SHADOW_ABORT_COOLDOWN_FRAMES
            gate_telemetry["shadow_abort_trigger_chain_length"] = (
                self._projected_collision_chain_length
            )
            strategy_result = self._shadow_abort_recovery_result(
                perception_state,
                shadow_abort_reason,
            )
        gate_telemetry["shadow_abort_active"] = shadow_abort_active
        gate_telemetry["shadow_abort_reason"] = shadow_abort_reason
        gate_telemetry["shadow_abort_cooldown_remaining"] = (
            self._shadow_abort_cooldown_remaining
        )
        scorer_telemetry = self._unified_scorer_telemetry(
            perception_state,
            requested_heading=steering_result.heading,
            final_heading=action.target_angle,
            projected_collision_chain_length=self._projected_collision_chain_length,
            tactical_collision_chain_length=self._tactical_collision_chain_length,
            gate_telemetry=gate_telemetry,
            safety_gate_reason=gate_reason,
        )
        if scorer_telemetry["unified_scorer_override_active"]:
            action = BotAction(
                target_angle=scorer_telemetry["unified_scorer_applied_heading"],
                boost=action.boost,
            )
        geometry_telemetry = self.live_geometry_controller.telemetry(
            perception_state,
            requested_heading=steering_result.heading,
            legacy_final_heading=action.target_angle,
            unified_selected_heading=scorer_telemetry.get("unified_scorer_selected_heading"),
            requested_boost=requested_boost,
        )
        self.last_decision = {
            "strategy_mode": strategy_result.mode.value,
            "defensive_reason": strategy_result.defensive_reason,
            "target_position": {
                "x": strategy_result.target_pos.x,
                "y": strategy_result.target_pos.y,
            } if strategy_result.target_pos else None,
            "requested_heading": steering_result.heading,
            "final_heading": action.target_angle,
            "requested_boost": requested_boost,
            "final_boost": action.boost,
            "shadow_target_id": shadow_abort_source.shadow_target_id,
            "shadow_distance_error": shadow_abort_source.shadow_distance_error,
            "shadow_target_heading": shadow_abort_source.shadow_target_heading,
            "shadow_target_boosting": shadow_abort_source.shadow_target_boosting,
            "shadow_requested_boost": shadow_abort_source.shadow_requested_boost,
            "safety_gate_overridden": gate_overridden,
            "safety_gate_reason": gate_reason,
            "active_threat_count": perception_state.active_threat_count,
            "visible_food_count": len(perception_state.visible_food),
            "visible_snake_count": len(perception_state.visible_snakes),
            "closing_threat_count": perception_state.closing_threat_count,
            "persistent_threat_count": perception_state.persistent_threat_count,
            "recent_missing_threat_count": perception_state.recent_missing_threat_count,
            "reacquired_threat_count": perception_state.reacquired_threat_count,
        }
        self.last_decision.update(perception_state.diagnostics)
        self.last_decision.update(gate_telemetry)
        self.last_decision.update(scorer_telemetry)
        self.last_decision.update(geometry_telemetry)

        if self.logger:
            nearest_food_dist = perception_state.visible_food[0].distance if perception_state.visible_food else None

            t_dist = None
            t_score = None
            t_pos_x = None
            t_pos_y = None
            if perception_state.nearest_threat:
                t_dist = perception_state.nearest_threat.distance
                t_score = perception_state.nearest_threat.score
                t_pos_x = perception_state.nearest_threat.pos.x
                t_pos_y = perception_state.nearest_threat.pos.y

            h_score = None
            h_dist = None
            h_angle = None
            h_cone = None
            if perception_state.highest_threat:
                h_score = perception_state.highest_threat.score
                h_dist = perception_state.highest_threat.distance
                h_angle = perception_state.highest_threat.angle_diff
                h_cone = perception_state.highest_threat.in_forward_cone

            self.logger.log_decision(
                tick=tick,
                snake_id=self.snake.id,
                pos_x=self.snake.pos.x,
                pos_y=self.snake.pos.y,
                mass=self.snake.mass,
                heading=self.snake.angle,
                strategy_mode=strategy_result.mode.value,
                target_pos_x=strategy_result.target_pos.x if strategy_result.target_pos else None,
                target_pos_y=strategy_result.target_pos.y if strategy_result.target_pos else None,
                steering_heading=steering_result.heading,
                final_heading=action.target_angle,
                boost=action.boost,
                safety_gate_overridden=gate_overridden,
                safety_gate_reason=gate_reason,
                nearest_food_distance=nearest_food_dist,
                boundary_distance=perception_state.boundary_distance,
                nearest_threat_distance=t_dist,
                nearest_threat_score=t_score,
                nearest_threat_position_x=t_pos_x,
                nearest_threat_position_y=t_pos_y,
                highest_threat_score=h_score,
                highest_threat_distance=h_dist,
                highest_threat_angle=h_angle,
                highest_threat_in_forward_cone=h_cone,
                defensive_reason=strategy_result.defensive_reason,
                active_threat_count=perception_state.active_threat_count,
            )

        if self.metrics:
            self.metrics.record_decision()

        self.snake.target_angle = action.target_angle
        self.snake.boosting = action.boost
        if self._shadow_abort_cooldown_remaining > 0 and abort_reason is None:
            self._shadow_abort_cooldown_remaining -= 1
        return action

    def _update_survival_kernel(self, perception_state, tick: int = 0) -> BotAction:
        observed_movement_heading = self._observed_movement_heading(perception_state)
        decision = self.survival_kernel.decide(
            perception_state,
            observed_movement_heading=observed_movement_heading,
            previous_selected_heading=self._previous_geometry_heading,
        )
        action = BotAction(target_angle=decision.heading, boost=decision.boost)
        telemetry = self.survival_kernel.telemetry(decision)
        self.last_decision = {
            "controller_architecture": "survival_kernel",
            "strategy_mode": "survival_first",
            "defensive_reason": decision.selected.rejection_reason or decision.pressure_level,
            "target_position": None,
            "requested_heading": decision.heading,
            "final_heading": action.target_angle,
            "requested_boost": False,
            "final_boost": action.boost,
            "safety_gate_overridden": False,
            "safety_gate_reason": "survival_kernel_authority",
            "active_threat_count": perception_state.active_threat_count,
            "visible_food_count": len(perception_state.visible_food),
            "visible_snake_count": len(perception_state.visible_snakes),
            "closing_threat_count": perception_state.closing_threat_count,
            "persistent_threat_count": perception_state.persistent_threat_count,
            "recent_missing_threat_count": perception_state.recent_missing_threat_count,
            "reacquired_threat_count": perception_state.reacquired_threat_count,
            "shadow_target_id": None,
            "shadow_distance_error": None,
            "shadow_target_heading": None,
            "shadow_target_boosting": None,
            "shadow_requested_boost": False,
        }
        self.last_decision.update(perception_state.diagnostics)
        self.last_decision.update(telemetry)

        if self.logger:
            nearest_food_dist = perception_state.visible_food[0].distance if perception_state.visible_food else None
            self.logger.log_decision(
                tick=tick,
                snake_id=self.snake.id,
                pos_x=self.snake.pos.x,
                pos_y=self.snake.pos.y,
                mass=self.snake.mass,
                heading=self.snake.angle,
                strategy_mode="survival_kernel",
                target_pos_x=None,
                target_pos_y=None,
                steering_heading=decision.heading,
                final_heading=action.target_angle,
                boost=action.boost,
                safety_gate_overridden=False,
                safety_gate_reason="survival_kernel_authority",
                nearest_food_distance=nearest_food_dist,
                boundary_distance=perception_state.boundary_distance,
                nearest_threat_distance=perception_state.nearest_threat.distance if perception_state.nearest_threat else None,
                nearest_threat_score=perception_state.nearest_threat.score if perception_state.nearest_threat else None,
                nearest_threat_position_x=perception_state.nearest_threat.pos.x if perception_state.nearest_threat else None,
                nearest_threat_position_y=perception_state.nearest_threat.pos.y if perception_state.nearest_threat else None,
                highest_threat_score=perception_state.highest_threat.score if perception_state.highest_threat else None,
                highest_threat_distance=perception_state.highest_threat.distance if perception_state.highest_threat else None,
                highest_threat_angle=perception_state.highest_threat.angle_diff if perception_state.highest_threat else None,
                highest_threat_in_forward_cone=perception_state.highest_threat.in_forward_cone if perception_state.highest_threat else None,
                defensive_reason=decision.pressure_level,
                active_threat_count=perception_state.active_threat_count,
            )

        if self.metrics:
            self.metrics.record_decision()

        self.snake.target_angle = action.target_angle
        self.snake.boosting = action.boost
        self._previous_head_position = perception_state.my_head.copy()
        self._previous_geometry_heading = action.target_angle
        return action

    def _update_geometry_foundation(self, perception_state, tick: int = 0) -> BotAction:
        observed_movement_heading = self._observed_movement_heading(perception_state)
        intent = self.geometry_foundation_controller.derive_intent_context(perception_state)
        geometry_decision = self.geometry_foundation_controller.decide(
            perception_state,
            intent,
            observed_movement_heading=observed_movement_heading,
            previous_selected_heading=self._previous_geometry_heading,
        )
        invariant = self.geometry_foundation_controller.final_safety_invariant_check(
            perception_state,
            geometry_decision,
        )
        action = BotAction(target_angle=invariant.heading, boost=invariant.boost)
        self._update_escape_boost_state(action.boost, geometry_decision.boost)
        legacy_telemetry = (
            self._legacy_controller_comparison(perception_state)
            if Config.LEGACY_CONTROLLER_TELEMETRY_ENABLED
            else {}
        )
        foundation_telemetry = self.geometry_foundation_controller.telemetry(
            geometry_decision,
            invariant,
            legacy_telemetry=legacy_telemetry,
            observed_movement_heading=observed_movement_heading,
        )
        self.last_decision = {
            "controller_architecture": "geometry_foundation",
            "strategy_mode": legacy_telemetry.get("legacy_strategy_mode"),
            "defensive_reason": legacy_telemetry.get("legacy_defensive_reason"),
            "target_position": legacy_telemetry.get("legacy_target_position"),
            "requested_heading": geometry_decision.heading,
            "final_heading": action.target_angle,
            "requested_boost": geometry_decision.boost,
            "final_boost": action.boost,
            "safety_gate_overridden": invariant.overridden,
            "safety_gate_reason": invariant.reason or "none",
            "active_threat_count": perception_state.active_threat_count,
            "visible_food_count": len(perception_state.visible_food),
            "visible_snake_count": len(perception_state.visible_snakes),
            "closing_threat_count": perception_state.closing_threat_count,
            "persistent_threat_count": perception_state.persistent_threat_count,
            "recent_missing_threat_count": perception_state.recent_missing_threat_count,
            "reacquired_threat_count": perception_state.reacquired_threat_count,
            "shadow_target_id": legacy_telemetry.get("shadow_target_id"),
            "shadow_distance_error": legacy_telemetry.get("shadow_distance_error"),
            "shadow_target_heading": legacy_telemetry.get("shadow_target_heading"),
            "shadow_target_boosting": legacy_telemetry.get("shadow_target_boosting"),
            "shadow_requested_boost": legacy_telemetry.get("shadow_requested_boost"),
        }
        self.last_decision.update(perception_state.diagnostics)
        self.last_decision.update(legacy_telemetry)
        self.last_decision.update(foundation_telemetry)

        if self.logger:
            nearest_food_dist = perception_state.visible_food[0].distance if perception_state.visible_food else None
            self.logger.log_decision(
                tick=tick,
                snake_id=self.snake.id,
                pos_x=self.snake.pos.x,
                pos_y=self.snake.pos.y,
                mass=self.snake.mass,
                heading=self.snake.angle,
                strategy_mode="geometry_foundation",
                target_pos_x=intent.target_x,
                target_pos_y=intent.target_y,
                steering_heading=geometry_decision.heading,
                final_heading=action.target_angle,
                boost=action.boost,
                safety_gate_overridden=invariant.overridden,
                safety_gate_reason=invariant.reason or "none",
                nearest_food_distance=nearest_food_dist,
                boundary_distance=perception_state.boundary_distance,
                nearest_threat_distance=perception_state.nearest_threat.distance if perception_state.nearest_threat else None,
                nearest_threat_score=perception_state.nearest_threat.score if perception_state.nearest_threat else None,
                nearest_threat_position_x=perception_state.nearest_threat.pos.x if perception_state.nearest_threat else None,
                nearest_threat_position_y=perception_state.nearest_threat.pos.y if perception_state.nearest_threat else None,
                highest_threat_score=perception_state.highest_threat.score if perception_state.highest_threat else None,
                highest_threat_distance=perception_state.highest_threat.distance if perception_state.highest_threat else None,
                highest_threat_angle=perception_state.highest_threat.angle_diff if perception_state.highest_threat else None,
                highest_threat_in_forward_cone=perception_state.highest_threat.in_forward_cone if perception_state.highest_threat else None,
                defensive_reason=intent.reason,
                active_threat_count=perception_state.active_threat_count,
            )

        if self.metrics:
            self.metrics.record_decision()

        self.snake.target_angle = action.target_angle
        self.snake.boosting = action.boost
        self._previous_head_position = perception_state.my_head.copy()
        self._previous_geometry_heading = action.target_angle
        return action

    def _observed_movement_heading(self, perception_state) -> float | None:
        previous = self._previous_head_position
        if previous is None:
            return None
        dx = perception_state.my_head.x - previous.x
        dy = perception_state.my_head.y - previous.y
        if dx == 0.0 and dy == 0.0:
            return None
        return math.atan2(dy, dx)

    def _legacy_controller_comparison(self, perception_state) -> dict[str, object]:
        strategy_result = self.strategy.decide(perception_state)
        steering_result = self.steering.compute(strategy_result, perception_state)
        shadow_id = (
            strategy_result.shadow_target_id
            if strategy_result.mode == StrategyMode.SHADOW_TARGET
            else None
        )
        requested_boost = strategy_result.request_boost
        if not requested_boost:
            requested_boost = self._should_request_escape_boost(
                strategy_result,
                perception_state,
                steering_result.heading,
            )
        safe_heading, safe_boost, gate_overridden, gate_reason = self.safety_gate.filter_action(
            perception_state,
            steering_result.heading,
            requested_boost,
            boost_max_turn_delta=math.pi / 2 if requested_boost else math.pi / 3,
            shadow_target_id=shadow_id,
        )
        self._update_collision_chain_state(gate_reason)
        gate_telemetry = dict(getattr(self.safety_gate, "last_telemetry", {}) or {})
        gate_telemetry["projected_collision_chain_length"] = self._projected_collision_chain_length
        gate_telemetry["tactical_collision_chain_length"] = self._tactical_collision_chain_length
        gate_telemetry["shadow_abort_projected_chain_threshold"] = (
            self.SHADOW_ABORT_PROJECTED_CHAIN_FRAMES
        )
        gate_telemetry["shadow_abort_high_risk_projected_chain_threshold"] = (
            self.SHADOW_ABORT_HIGH_RISK_PROJECTED_CHAIN_FRAMES
        )
        gate_telemetry["shadow_abort_trigger_chain_length"] = None
        abort_reason = self._shadow_abort_reason(strategy_result, gate_telemetry)
        if abort_reason is not None:
            self._shadow_abort_cooldown_remaining = self.SHADOW_ABORT_COOLDOWN_FRAMES
            gate_telemetry["shadow_abort_trigger_chain_length"] = (
                self._projected_collision_chain_length
            )
        gate_telemetry["shadow_abort_active"] = abort_reason is not None
        gate_telemetry["shadow_abort_reason"] = abort_reason
        gate_telemetry["shadow_abort_cooldown_remaining"] = self._shadow_abort_cooldown_remaining
        scorer_telemetry = self._unified_scorer_telemetry(
            perception_state,
            requested_heading=steering_result.heading,
            final_heading=safe_heading,
            projected_collision_chain_length=self._projected_collision_chain_length,
            tactical_collision_chain_length=self._tactical_collision_chain_length,
            gate_telemetry=gate_telemetry,
            safety_gate_reason=gate_reason,
        )
        geometry_telemetry = self.live_geometry_controller.telemetry(
            perception_state,
            requested_heading=steering_result.heading,
            legacy_final_heading=safe_heading,
            unified_selected_heading=scorer_telemetry.get("unified_scorer_selected_heading"),
            requested_boost=requested_boost,
        )
        return {
            "legacy_controller_enabled_for_telemetry": True,
            "legacy_strategy_mode": strategy_result.mode.value,
            "legacy_defensive_reason": strategy_result.defensive_reason,
            "legacy_target_position": {
                "x": strategy_result.target_pos.x,
                "y": strategy_result.target_pos.y,
            } if strategy_result.target_pos else None,
            "legacy_requested_heading": steering_result.heading,
            "legacy_final_heading": safe_heading,
            "legacy_requested_boost": requested_boost,
            "legacy_final_boost": safe_boost,
            "legacy_safety_gate_reason": gate_reason,
            "legacy_safety_gate_overridden": gate_overridden,
            "legacy_geometry_selected_score": geometry_telemetry.get("geometry_selected_score"),
            "legacy_would_have_died_score": gate_telemetry.get("requested_heading_risk"),
            "shadow_target_id": strategy_result.shadow_target_id,
            "shadow_distance_error": strategy_result.shadow_distance_error,
            "shadow_target_heading": strategy_result.shadow_target_heading,
            "shadow_target_boosting": strategy_result.shadow_target_boosting,
            "shadow_requested_boost": strategy_result.shadow_requested_boost,
            **gate_telemetry,
            **scorer_telemetry,
            **geometry_telemetry,
        }

    def _should_request_escape_boost(
        self,
        strategy_result: StrategyResult,
        perception_state,
        requested_heading: float,
    ) -> bool:
        if self._escape_boost_cooldown > 0:
            return False
        if self._escape_boost_frames >= self.ESCAPE_BOOST_BURST_FRAMES:
            return False
        strategy_boost_requested = strategy_result.use_boost
        if (
            not strategy_boost_requested
            and strategy_result.defensive_reason not in self.ESCAPE_BOOST_REASONS
        ):
            return False
        if perception_state.my_mass <= (
            Config.BOOST_MIN_MASS
            + Config.BOOST_MASS_COST
            + self.ESCAPE_BOOST_MASS_BUFFER
        ):
            return False
        if not strategy_boost_requested and (
            perception_state.active_threat_count < self.ESCAPE_BOOST_THREAT_COUNT
            and perception_state.persistent_threat_count < self.ESCAPE_BOOST_THREAT_COUNT
            and perception_state.closing_threat_count < self.ESCAPE_BOOST_CLOSING_COUNT
        ):
            return False
        if (
            perception_state.active_threat_count > self.ESCAPE_BOOST_MAX_THREAT_COUNT
            or perception_state.persistent_threat_count > self.ESCAPE_BOOST_MAX_THREAT_COUNT
            or perception_state.closing_threat_count > self.ESCAPE_BOOST_MAX_CLOSING_COUNT
            or perception_state.recent_missing_threat_count > self.ESCAPE_BOOST_MAX_RECENT_MISSING_COUNT
        ):
            return False

        turn_delta = abs(
            (requested_heading - perception_state.my_angle + math.pi) % (2 * math.pi)
            - math.pi
        )
        if turn_delta > math.pi / 2:
            return False

        min_turn_radius = perception_state.my_radius * 2.0 + (perception_state.my_mass / 100.0)
        eval_result = self.safety_gate.strategy._evaluate_heading(
            requested_heading,
            math.cos(requested_heading),
            math.sin(requested_heading),
            perception_state,
            min_turn_radius,
        )
        corridor_density = self.safety_gate.strategy._heading_corridor_density(
            requested_heading,
            perception_state,
        )
        return (
            corridor_density <= self.ESCAPE_BOOST_DENSE_MAX_CORRIDOR_THREATS
            and eval_result.open_space_score >= self.ESCAPE_BOOST_DENSE_OPEN_SPACE_MIN
            and eval_result.collision_risk <= 0.5
            and eval_result.enemy_head_intercept_risk <= 1.5
        )

    def _update_escape_boost_state(self, final_boost: bool, requested_boost: bool) -> None:
        if final_boost:
            self._escape_boost_frames += 1
            return

        if self._escape_boost_frames > 0:
            self._escape_boost_cooldown = self.ESCAPE_BOOST_COOLDOWN_FRAMES
            self._escape_boost_frames = 0
        elif self._escape_boost_cooldown > 0:
            self._escape_boost_cooldown -= 1

    def _update_collision_chain_state(self, gate_reason: str) -> None:
        if gate_reason == "projected_collision":
            self._projected_collision_chain_length += 1
        else:
            self._projected_collision_chain_length = 0

        if gate_reason in {"tactical_lookahead_collision", "boost_tactical_lookahead_collision"}:
            self._tactical_collision_chain_length += 1
        else:
            self._tactical_collision_chain_length = 0

    def _shadow_abort_recovery_result(
        self,
        perception_state,
        reason: str,
    ) -> StrategyResult:
        recovery_plan = (
            self.strategy.select_recovery_heading(perception_state)
            if hasattr(self.strategy, "select_recovery_heading")
            else None
        )
        if recovery_plan is not None:
            return StrategyResult(
                mode=StrategyMode.RECOVER_AFTER_PRESSURE,
                target_pos=recovery_plan.target,
                defensive_reason=f"Shadow abort: {reason}",
                best_escape_heading=recovery_plan.heading,
                escape_open_space_score=recovery_plan.open_space_score,
            )
        target = Vector2(
            perception_state.my_head.x + math.cos(perception_state.my_angle) * 120.0,
            perception_state.my_head.y + math.sin(perception_state.my_angle) * 120.0,
        )
        return StrategyResult(
            mode=StrategyMode.RECOVER_AFTER_PRESSURE,
            target_pos=target,
            defensive_reason=f"Shadow abort: {reason}",
        )

    def _shadow_abort_reason(
        self,
        strategy_result: StrategyResult,
        gate_telemetry: dict[str, object],
    ) -> str | None:
        if strategy_result.mode != StrategyMode.SHADOW_TARGET:
            return None
        chain_length = gate_telemetry.get("projected_collision_chain_length")
        if not isinstance(chain_length, int):
            return None

        final_risk = gate_telemetry.get("final_heading_risk")
        if (
            chain_length >= self.SHADOW_ABORT_HIGH_RISK_PROJECTED_CHAIN_FRAMES
            and isinstance(final_risk, (int, float))
            and final_risk >= self.SHADOW_ABORT_RISK_THRESHOLD
        ):
            return "projected_chain_final_risk"

        if chain_length < self.SHADOW_ABORT_PROJECTED_CHAIN_FRAMES:
            return None

        body_clearance = gate_telemetry.get("nearest_body_clearance")
        if (
            isinstance(body_clearance, (int, float))
            and body_clearance < self.SHADOW_ABORT_CLEARANCE_THRESHOLD
        ):
            return "projected_chain_negative_body_clearance"

        head_clearance = gate_telemetry.get("nearest_head_clearance")
        if (
            isinstance(head_clearance, (int, float))
            and head_clearance < self.SHADOW_ABORT_CLEARANCE_THRESHOLD
        ):
            return "projected_chain_negative_head_clearance"

        if (
            isinstance(final_risk, (int, float))
            and final_risk >= self.SHADOW_ABORT_RISK_THRESHOLD
        ):
            return "projected_chain_final_risk"

        return None

    @staticmethod
    def _compact_heading_score(score: HeadingScore) -> dict[str, object]:
        return {
            "heading": score.heading,
            "total_score": score.total_score,
            "body_clearance_score": score.body_clearance_score,
            "head_clearance_score": score.head_clearance_score,
            "projected_collision_score": score.projected_collision_score,
            "open_space_score": score.open_space_score,
            "boundary_score": score.boundary_score,
            "turn_cost_penalty": score.turn_cost_penalty,
            "collision_chain_penalty": score.collision_chain_penalty,
            "nearest_body_clearance": score.nearest_body_clearance,
            "nearest_head_clearance": score.nearest_head_clearance,
            "min_projected_body_clearance": score.min_projected_body_clearance,
            "min_projected_head_clearance": score.min_projected_head_clearance,
            "trajectory_clearance_score": score.trajectory_clearance_score,
            "collision_risk": score.collision_risk,
            "enemy_head_intercept_risk": score.enemy_head_intercept_risk,
            "reason": score.reason,
        }

    def _unified_scorer_telemetry(
        self,
        perception_state,
        *,
        requested_heading: float,
        final_heading: float,
        projected_collision_chain_length: int,
        tactical_collision_chain_length: int,
        gate_telemetry: dict[str, object],
        safety_gate_reason: str,
    ) -> dict[str, object]:
        choice = self.unified_heading_scorer.choose(
            perception_state,
            current_heading=perception_state.my_angle,
            requested_heading=requested_heading,
            final_heading=final_heading,
            projected_collision_chain_length=projected_collision_chain_length,
            tactical_collision_chain_length=tactical_collision_chain_length,
        )
        score_delta = choice.selected_score - choice.final_heading_score.total_score
        projected_body_clearance_improvement = self._projected_body_clearance_improvement(
            choice.best_heading_score,
            choice.final_heading_score,
        )
        override_reason = self._unified_scorer_emergency_reason(
            projected_collision_chain_length=projected_collision_chain_length,
            tactical_collision_chain_length=tactical_collision_chain_length,
            gate_telemetry=gate_telemetry,
            safety_gate_reason=safety_gate_reason,
        )
        generic_override_active = (
            override_reason is not None
            and score_delta > self.UNIFIED_SCORER_EMERGENCY_SCORE_MARGIN
        )
        negative_clearance_override_active = self._negative_clearance_override_active(
            gate_telemetry=gate_telemetry,
            choice=choice,
            score_delta=score_delta,
            projected_body_clearance_improvement=projected_body_clearance_improvement,
        )
        override_active = generic_override_active or negative_clearance_override_active
        applied_override_reason = (
            "negative_body_clearance_projected_improvement"
            if negative_clearance_override_active and not generic_override_active
            else override_reason
        )
        if override_active:
            self._unified_scorer_override_frames_count += 1
        else:
            self._unified_scorer_override_frames_count = 0
        applied_heading = choice.selected_heading if override_active else final_heading
        agrees_with_final = (
            abs(
                (
                    choice.selected_heading
                    - final_heading
                    + math.pi
                )
                % (2 * math.pi)
                - math.pi
            )
            <= math.radians(5.0)
        )
        return {
            "unified_scorer_selected_heading": choice.selected_heading,
            "unified_scorer_selected_score": choice.selected_score,
            "unified_scorer_current_score": choice.current_heading_score.total_score,
            "unified_scorer_requested_score": choice.requested_heading_score.total_score,
            "unified_scorer_final_score": choice.final_heading_score.total_score,
            "unified_scorer_agrees_with_final": agrees_with_final,
            "unified_scorer_best_reason": choice.best_heading_score.reason,
            "unified_scorer_top_candidates": [
                self._compact_heading_score(score)
                for score in choice.top_candidates
            ],
            "unified_scorer_candidate_count": choice.candidate_count,
            "unified_scorer_heading_span": choice.heading_span,
            "unified_scorer_top_heading_span": choice.top_heading_span,
            "unified_scorer_unique_top_headings": choice.unique_top_headings,
            "unified_scorer_score_spread": choice.score_spread,
            "unified_scorer_clearance_score_spread": choice.clearance_score_spread,
            "unified_scorer_turn_cost_spread": choice.turn_cost_spread,
            "unified_scorer_override_active": override_active,
            "unified_scorer_override_reason": applied_override_reason if override_active else None,
            "unified_scorer_score_delta": score_delta,
            "unified_scorer_original_final_heading": final_heading,
            "unified_scorer_applied_heading": applied_heading,
            "unified_scorer_override_frames_count": self._unified_scorer_override_frames_count,
            "unified_scorer_negative_clearance_override_active": negative_clearance_override_active,
            "unified_scorer_projected_body_clearance_improvement": projected_body_clearance_improvement,
            "unified_scorer_negative_clearance_score_margin": self.UNIFIED_SCORER_NEGATIVE_CLEARANCE_SCORE_MARGIN,
            "unified_scorer_min_projected_clearance_improvement": self.UNIFIED_SCORER_MIN_PROJECTED_CLEARANCE_IMPROVEMENT,
        }

    @staticmethod
    def _projected_body_clearance_improvement(
        selected_score: HeadingScore,
        final_score: HeadingScore,
    ) -> float | None:
        selected_clearance = selected_score.min_projected_body_clearance
        final_clearance = final_score.min_projected_body_clearance
        if not isinstance(selected_clearance, (int, float)):
            return None
        if not isinstance(final_clearance, (int, float)):
            return None
        return selected_clearance - final_clearance

    def _negative_clearance_override_active(
        self,
        *,
        gate_telemetry: dict[str, object],
        choice,
        score_delta: float,
        projected_body_clearance_improvement: float | None,
    ) -> bool:
        body_clearance = gate_telemetry.get("nearest_body_clearance")
        if not isinstance(body_clearance, (int, float)) or body_clearance >= 0.0:
            return False
        if choice.best_heading_score.reason != "negative_body_clearance":
            return False
        if score_delta < self.UNIFIED_SCORER_NEGATIVE_CLEARANCE_SCORE_MARGIN:
            return False
        if not isinstance(projected_body_clearance_improvement, (int, float)):
            return False
        return (
            projected_body_clearance_improvement
            >= self.UNIFIED_SCORER_MIN_PROJECTED_CLEARANCE_IMPROVEMENT
        )

    def _unified_scorer_emergency_reason(
        self,
        *,
        projected_collision_chain_length: int,
        tactical_collision_chain_length: int,
        gate_telemetry: dict[str, object],
        safety_gate_reason: str,
    ) -> str | None:
        body_clearance = gate_telemetry.get("nearest_body_clearance")
        if isinstance(body_clearance, (int, float)) and body_clearance < 0.0:
            return "negative_body_clearance"

        head_clearance = gate_telemetry.get("nearest_head_clearance")
        if isinstance(head_clearance, (int, float)) and head_clearance < 0.0:
            return "negative_head_clearance"

        final_risk = gate_telemetry.get("final_heading_risk")
        if isinstance(final_risk, (int, float)) and final_risk >= 1.0:
            return "final_heading_risk"

        if projected_collision_chain_length >= 3:
            return "projected_chain"

        if tactical_collision_chain_length >= 3:
            return "tactical_chain"

        if gate_telemetry.get("shadow_abort_active") is True:
            return "shadow_abort_active"

        if safety_gate_reason == "projected_collision":
            return "safety_gate_projected_collision"

        if safety_gate_reason == "tactical_lookahead_collision":
            return "safety_gate_tactical_collision"

        return None
