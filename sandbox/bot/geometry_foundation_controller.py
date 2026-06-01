from __future__ import annotations

from dataclasses import dataclass
import math

from sandbox.bot.live_geometry import (
    CandidateGeometry,
    LiveGeometryAnalyzer,
    TrajectorySample,
)
from sandbox.bot.safety_gate import BoostSafetyResult, is_boost_safe
from sandbox.bot.strategy import Strategy
from sandbox.config import Config


@dataclass(frozen=True)
class IntentContext:
    kind: str
    target_x: float | None = None
    target_y: float | None = None
    reason: str | None = None


@dataclass(frozen=True)
class TrajectoryCandidate:
    heading: float
    boost: bool
    samples: tuple[TrajectorySample, ...]
    min_body_clearance: float | None
    min_head_clearance: float | None
    min_boundary_clearance: float | None
    min_total_clearance: float | None
    clearance_trend: float | None
    collision_imminent: bool
    survival_score: float
    intent_score: float
    turn_cost_score: float
    diagnostic_score: float
    total_score: float
    rejection_reason: str | None
    current_body_clearance: float | None = None
    current_head_clearance: float | None = None
    current_boundary_clearance: float | None = None
    current_total_clearance: float | None = None
    current_clearance_included: bool = False


@dataclass(frozen=True)
class GeometryDecision:
    heading: float
    boost: bool
    reason: str
    selected_candidate: TrajectoryCandidate
    top_candidates: tuple[TrajectoryCandidate, ...]
    rejected_candidates: tuple[TrajectoryCandidate, ...]
    intent_context: IntentContext
    survival_score: float
    intent_score: float
    turn_cost_score: float
    total_score: float
    no_safe_candidate: bool = False
    emergency_selection_reason: str | None = None


@dataclass(frozen=True)
class SafetyInvariantResult:
    heading: float
    boost: bool
    overridden: bool
    reason: str | None
    fallback_materially_safer: bool
    boost_safety: BoostSafetyResult
    selected_candidate: TrajectoryCandidate


class GeometryFoundationController:
    """Active geometry-first heading controller.

    StrategyMode, shadow_target, recover_after_pressure, and late SafetyGate
    rescue are legacy comparison signals only when this controller is enabled.
    """

    SAMPLE_COUNT = 48
    TOP_CANDIDATE_COUNT = 5
    LOW_CLEARANCE = 80.0
    SAFE_CLEARANCE = 140.0
    BOUNDARY_LOW_CLEARANCE = 220.0
    MATERIAL_CLEARANCE_DELTA = 5.0
    BODY_DANGER_CLEARANCE = 30.0
    HEAD_DANGER_CLEARANCE = 50.0
    TOTAL_DANGER_CLEARANCE = 30.0

    W_TOTAL_CLEARANCE = 1200.0
    W_BODY_CLEARANCE = 800.0
    W_HEAD_CLEARANCE = 600.0
    W_BOUNDARY_CLEARANCE = 320.0
    W_CLEARANCE_TREND = 300.0
    W_INTENT = 180.0
    W_TURN_COST = 55.0
    W_DIAGNOSTIC = 20.0
    COLLISION_PENALTY = 8000.0
    DEEP_NEGATIVE_PENALTY = 4000.0
    DANGER_BUFFER_PENALTY_PER_UNIT = 90.0

    def __init__(
        self,
        analyzer: LiveGeometryAnalyzer | None = None,
        strategy: Strategy | None = None,
    ):
        self.analyzer = analyzer or LiveGeometryAnalyzer()
        self.strategy = strategy or Strategy("geometry_foundation_invariant")

    def derive_intent_context(self, perception_state) -> IntentContext:
        body_clearance = self._nearest_body_clearance(perception_state)
        head_clearance = self._nearest_head_clearance(perception_state)
        if perception_state.boundary_distance < self.BOUNDARY_LOW_CLEARANCE:
            return IntentContext(
                kind="boundary",
                target_x=0.0,
                target_y=0.0,
                reason="boundary_clearance_low",
            )
        if (
            perception_state.active_threat_count > 0
            or perception_state.visible_obstacles
            or self._less_than(body_clearance, self.LOW_CLEARANCE)
            or self._less_than(head_clearance, self.LOW_CLEARANCE)
        ):
            return IntentContext(kind="survive", reason="threat_or_clearance_pressure")
        if perception_state.visible_food:
            food = perception_state.visible_food[0]
            return IntentContext(
                kind="food",
                target_x=food.pos.x,
                target_y=food.pos.y,
                reason="geometry_safe_food_visible",
            )
        return IntentContext(kind="recover", reason="default_clearance_recovery")

    def decide(self, perception_state, intent: IntentContext | None = None) -> GeometryDecision:
        intent = intent or self.derive_intent_context(perception_state)
        headings = self.candidate_headings(perception_state, intent)
        analysis = self.analyzer.analyze(perception_state, headings)
        samples_by_heading = {
            round(candidate.heading, 10): self.analyzer.swept_trajectory_clearance(
                perception_state,
                candidate.heading,
            ).samples
            for candidate in analysis.candidate_geometry
        }
        candidates = tuple(
            self._trajectory_candidate(
                perception_state,
                intent,
                candidate,
                samples_by_heading.get(round(candidate.heading, 10), ()),
            )
            for candidate in analysis.candidate_geometry
        )
        if not candidates:
            fallback = self._empty_candidate(perception_state)
            candidates = (fallback,)

        no_safe_candidate = all(candidate.rejection_reason is not None for candidate in candidates)
        if no_safe_candidate:
            ranked = sorted(candidates, key=self._least_bad_sort_key)
            emergency_selection_reason = "all_candidates_collision_imminent"
        else:
            ranked = sorted(
                candidates,
                key=lambda item: (
                    item.rejection_reason is not None,
                    -item.total_score,
                    -self._finite_or_default(item.min_total_clearance, -9999.0),
                    abs(LiveGeometryAnalyzer.normalize_angle(item.heading - perception_state.my_angle)),
                ),
            )
            emergency_selection_reason = None
        selected = ranked[0]
        rejected = tuple(candidate for candidate in candidates if candidate.rejection_reason)
        return GeometryDecision(
            heading=selected.heading,
            boost=selected.boost,
            reason=selected.rejection_reason or intent.reason or intent.kind,
            selected_candidate=selected,
            top_candidates=tuple(ranked[: self.TOP_CANDIDATE_COUNT]),
            rejected_candidates=rejected,
            intent_context=intent,
            survival_score=selected.survival_score,
            intent_score=selected.intent_score,
            turn_cost_score=selected.turn_cost_score,
            total_score=selected.total_score,
            no_safe_candidate=no_safe_candidate,
            emergency_selection_reason=emergency_selection_reason,
        )

    def final_safety_invariant_check(
        self,
        perception_state,
        decision: GeometryDecision,
    ) -> SafetyInvariantResult:
        selected = decision.selected_candidate
        fallback = self._best_materially_safer_candidate(selected, decision.top_candidates)
        overridden = fallback is not selected
        reason = None
        materially_safer = False
        final_candidate = selected
        if fallback is not selected:
            final_candidate = fallback
            materially_safer = True
            reason = selected.rejection_reason or "swept_fallback_materially_safer"
        elif decision.no_safe_candidate:
            reason = decision.emergency_selection_reason or "all_candidates_collision_imminent"

        boost_safety = self._boost_safety(perception_state, final_candidate.heading)
        final_boost = final_candidate.boost and boost_safety.allowed
        if final_candidate.boost and not boost_safety.allowed:
            reason = boost_safety.reason

        return SafetyInvariantResult(
            heading=final_candidate.heading,
            boost=final_boost,
            overridden=overridden,
            reason=reason,
            fallback_materially_safer=materially_safer,
            boost_safety=boost_safety,
            selected_candidate=final_candidate,
        )

    def candidate_headings(self, perception_state, intent: IntentContext) -> list[float]:
        headings = [
            index * math.tau / self.SAMPLE_COUNT
            for index in range(self.SAMPLE_COUNT)
        ]
        headings.append(perception_state.my_angle)
        if intent.target_x is not None and intent.target_y is not None:
            headings.append(math.atan2(
                intent.target_y - perception_state.my_head.y,
                intent.target_x - perception_state.my_head.x,
            ))
        if perception_state.boundary_distance < self.BOUNDARY_LOW_CLEARANCE * 2:
            headings.append(math.atan2(-perception_state.my_head.y, -perception_state.my_head.x))

        base_analysis = self.analyzer.analyze(perception_state, headings)
        if base_analysis.largest_open_arc.center_heading is not None:
            headings.append(base_analysis.largest_open_arc.center_heading)
        if base_analysis.candidate_geometry:
            best_swept = max(
                base_analysis.candidate_geometry,
                key=lambda candidate: self._finite_or_default(candidate.swept_min_total_clearance, -9999.0),
            )
            headings.append(best_swept.heading)
        return LiveGeometryAnalyzer._unique_headings(headings)

    def telemetry(
        self,
        decision: GeometryDecision,
        invariant: SafetyInvariantResult,
        *,
        legacy_telemetry: dict[str, object] | None = None,
    ) -> dict[str, object]:
        selected = decision.selected_candidate
        legacy_telemetry = legacy_telemetry or {}
        legacy_final = legacy_telemetry.get("legacy_final_heading")
        heading_delta = None
        if isinstance(legacy_final, (int, float)):
            heading_delta = abs(
                LiveGeometryAnalyzer.normalize_angle(decision.heading - float(legacy_final))
            )
        legacy_score = legacy_telemetry.get("legacy_geometry_selected_score")
        score_delta = (
            decision.total_score - legacy_score
            if isinstance(legacy_score, (int, float))
            else None
        )
        return {
            "controller_architecture": "geometry_foundation",
            "geometry_foundation_enabled": True,
            "geometry_foundation_selected_heading": decision.heading,
            "geometry_foundation_selected_score": decision.total_score,
            "geometry_foundation_selected_reason": decision.reason,
            "geometry_foundation_survival_score": decision.survival_score,
            "geometry_foundation_intent_score": decision.intent_score,
            "geometry_foundation_turn_cost_score": decision.turn_cost_score,
            "geometry_foundation_min_body_clearance": selected.min_body_clearance,
            "geometry_foundation_min_head_clearance": selected.min_head_clearance,
            "geometry_foundation_min_boundary_clearance": selected.min_boundary_clearance,
            "geometry_foundation_min_total_clearance": selected.min_total_clearance,
            "geometry_foundation_clearance_trend": selected.clearance_trend,
            "geometry_foundation_collision_imminent": selected.collision_imminent,
            "geometry_foundation_current_body_clearance": selected.current_body_clearance,
            "geometry_foundation_current_head_clearance": selected.current_head_clearance,
            "geometry_foundation_current_boundary_clearance": selected.current_boundary_clearance,
            "geometry_foundation_current_total_clearance": selected.current_total_clearance,
            "geometry_foundation_current_clearance_included": selected.current_clearance_included,
            "geometry_foundation_no_safe_candidate": decision.no_safe_candidate,
            "geometry_foundation_emergency_selection_reason": decision.emergency_selection_reason,
            "geometry_foundation_selected_vs_observed_heading_error": None,
            "geometry_foundation_selected_heading_reachable": None,
            "geometry_foundation_top_candidates": [
                self.compact_candidate(candidate)
                for candidate in decision.top_candidates
            ],
            "geometry_foundation_rejected_count": len(decision.rejected_candidates),
            "geometry_foundation_post_invariant_heading": invariant.heading,
            "geometry_foundation_invariant_overridden": invariant.overridden,
            "geometry_foundation_invariant_reason": invariant.reason,
            "geometry_foundation_fallback_materially_safer": invariant.fallback_materially_safer,
            "geometry_foundation_intent_kind": decision.intent_context.kind,
            "geometry_foundation_intent_reason": decision.intent_context.reason,
            "legacy_controller_enabled_for_telemetry": bool(legacy_telemetry),
            "geometry_vs_legacy_heading_delta": heading_delta,
            "geometry_vs_legacy_score_delta": score_delta,
        }

    @staticmethod
    def compact_candidate(candidate: TrajectoryCandidate) -> dict[str, object]:
        return {
            "heading": candidate.heading,
            "boost": candidate.boost,
            "min_body_clearance": candidate.min_body_clearance,
            "min_head_clearance": candidate.min_head_clearance,
            "min_boundary_clearance": candidate.min_boundary_clearance,
            "min_total_clearance": candidate.min_total_clearance,
            "clearance_trend": candidate.clearance_trend,
            "collision_imminent": candidate.collision_imminent,
            "current_body_clearance": candidate.current_body_clearance,
            "current_head_clearance": candidate.current_head_clearance,
            "current_boundary_clearance": candidate.current_boundary_clearance,
            "current_total_clearance": candidate.current_total_clearance,
            "current_clearance_included": candidate.current_clearance_included,
            "survival_score": candidate.survival_score,
            "intent_score": candidate.intent_score,
            "turn_cost_score": candidate.turn_cost_score,
            "total_score": candidate.total_score,
            "rejection_reason": candidate.rejection_reason,
        }

    def _trajectory_candidate(
        self,
        perception_state,
        intent: IntentContext,
        candidate: CandidateGeometry,
        samples: tuple[TrajectorySample, ...],
    ) -> TrajectoryCandidate:
        min_total = candidate.swept_min_total_clearance
        min_body = candidate.swept_min_body_clearance
        min_head = candidate.swept_min_head_clearance
        min_boundary = candidate.swept_min_boundary_clearance
        trend = candidate.swept_clearance_trend
        rejection_reason = self._rejection_reason(perception_state, candidate)
        survival_score = (
            self._normalized_clearance(min_total) * self.W_TOTAL_CLEARANCE
            + self._normalized_clearance(min_body) * self.W_BODY_CLEARANCE
            + self._normalized_clearance(min_head) * self.W_HEAD_CLEARANCE
            + self._normalized_boundary(min_boundary) * self.W_BOUNDARY_CLEARANCE
            + self._normalized_clearance(trend) * self.W_CLEARANCE_TREND
        )
        survival_score -= self._danger_buffer_penalty(min_body, min_head, min_total)
        if candidate.swept_collision_imminent:
            survival_score -= self.COLLISION_PENALTY
        if self._less_than(min_total, -perception_state.my_radius):
            survival_score -= self.DEEP_NEGATIVE_PENALTY
        intent_score = self._intent_score(perception_state, intent, candidate)
        turn_cost_score = -abs(
            LiveGeometryAnalyzer.normalize_angle(candidate.heading - perception_state.my_angle)
        ) * self.W_TURN_COST
        diagnostic_score = (
            candidate.open_arc_alignment_score * self.W_DIAGNOSTIC
            + self._normalized_radar(candidate.radar_open_distance) * self.W_DIAGNOSTIC
        )
        total_score = survival_score + intent_score + turn_cost_score + diagnostic_score
        return TrajectoryCandidate(
            heading=candidate.heading,
            boost=False,
            samples=samples,
            min_body_clearance=min_body,
            min_head_clearance=min_head,
            min_boundary_clearance=min_boundary,
            min_total_clearance=min_total,
            clearance_trend=trend,
            collision_imminent=candidate.swept_collision_imminent,
            survival_score=survival_score,
            intent_score=intent_score,
            turn_cost_score=turn_cost_score,
            diagnostic_score=diagnostic_score,
            total_score=total_score,
            rejection_reason=rejection_reason,
            current_body_clearance=candidate.current_body_clearance,
            current_head_clearance=candidate.current_head_clearance,
            current_boundary_clearance=candidate.current_boundary_clearance,
            current_total_clearance=candidate.current_total_clearance,
            current_clearance_included=candidate.current_clearance_included,
        )

    def _intent_score(self, perception_state, intent: IntentContext, candidate: CandidateGeometry) -> float:
        if intent.kind in {"survive", "recover"}:
            return self._normalized_clearance(candidate.swept_clearance_trend) * self.W_INTENT
        if intent.kind == "boundary":
            return self._normalized_boundary(candidate.swept_min_boundary_clearance) * self.W_INTENT
        if intent.kind == "food" and intent.target_x is not None and intent.target_y is not None:
            if not self._safe_for_intent(candidate):
                return 0.0
            target_heading = math.atan2(
                intent.target_y - perception_state.my_head.y,
                intent.target_x - perception_state.my_head.x,
            )
            alignment = max(
                0.0,
                1.0 - abs(
                    LiveGeometryAnalyzer.normalize_angle(candidate.heading - target_heading)
                ) / math.pi,
            )
            return alignment * self.W_INTENT
        return 0.0

    def _rejection_reason(self, perception_state, candidate: CandidateGeometry) -> str | None:
        if candidate.swept_collision_imminent:
            return "collision_imminent"
        if self._less_than(candidate.swept_min_total_clearance, -perception_state.my_radius):
            return "deep_negative_swept_clearance"
        if self._less_than(candidate.swept_min_boundary_clearance, 0.0):
            return "boundary_suicide"
        return None

    def _least_bad_sort_key(self, candidate: TrajectoryCandidate) -> tuple[float, float, float, float, float]:
        return (
            -self._finite_or_default(candidate.min_total_clearance, -9999.0),
            -self._finite_or_default(candidate.clearance_trend, -9999.0),
            -self._finite_or_default(candidate.min_body_clearance, -9999.0),
            -self._finite_or_default(candidate.min_head_clearance, -9999.0),
            -candidate.turn_cost_score,
        )

    def _best_materially_safer_candidate(
        self,
        selected: TrajectoryCandidate,
        candidates: tuple[TrajectoryCandidate, ...],
    ) -> TrajectoryCandidate:
        if not selected.rejection_reason:
            return selected
        viable = [
            candidate
            for candidate in candidates
            if candidate.rejection_reason is None
            and self._clearance_delta(candidate, selected) >= self.MATERIAL_CLEARANCE_DELTA
        ]
        if not viable:
            return selected
        return max(viable, key=lambda candidate: candidate.total_score)

    @staticmethod
    def _clearance_delta(candidate: TrajectoryCandidate, selected: TrajectoryCandidate) -> float:
        candidate_clearance = GeometryFoundationController._finite_or_default(
            candidate.min_total_clearance,
            -9999.0,
        )
        selected_clearance = GeometryFoundationController._finite_or_default(
            selected.min_total_clearance,
            -9999.0,
        )
        return candidate_clearance - selected_clearance

    def _boost_safety(self, perception_state, heading: float) -> BoostSafetyResult:
        min_turn_radius = perception_state.my_radius * 2.0 + (perception_state.my_mass / 100.0)
        eval_result = self.strategy._evaluate_heading(
            heading,
            math.cos(heading),
            math.sin(heading),
            perception_state,
            min_turn_radius,
        )
        return is_boost_safe(perception_state, heading, eval_result, min_turn_radius)

    @staticmethod
    def _safe_for_intent(candidate: CandidateGeometry) -> bool:
        return (
            not candidate.swept_collision_imminent
            and GeometryFoundationController._finite_or_default(
                candidate.swept_min_total_clearance,
                9999.0,
            ) >= GeometryFoundationController.SAFE_CLEARANCE
        )

    @staticmethod
    def _nearest_body_clearance(perception_state) -> float | None:
        if not perception_state.visible_obstacles:
            return None
        return min(
            obstacle.distance - (perception_state.my_radius + obstacle.radius)
            for obstacle in perception_state.visible_obstacles
        )

    @staticmethod
    def _nearest_head_clearance(perception_state) -> float | None:
        if not perception_state.visible_snakes:
            return None
        return min(
            enemy.distance - (perception_state.my_radius + enemy.radius)
            for enemy in perception_state.visible_snakes
        )

    @staticmethod
    def _empty_candidate(perception_state) -> TrajectoryCandidate:
        return TrajectoryCandidate(
            heading=perception_state.my_angle,
            boost=False,
            samples=(),
            min_body_clearance=None,
            min_head_clearance=None,
            min_boundary_clearance=perception_state.boundary_distance,
            min_total_clearance=perception_state.boundary_distance,
            clearance_trend=None,
            collision_imminent=False,
            survival_score=0.0,
            intent_score=0.0,
            turn_cost_score=0.0,
            diagnostic_score=0.0,
            total_score=0.0,
            rejection_reason=None,
        )

    @staticmethod
    def _less_than(value: float | None, threshold: float) -> bool:
        return isinstance(value, (int, float)) and value < threshold

    @staticmethod
    def _finite_or_default(value: float | None, default: float) -> float:
        if isinstance(value, (int, float)) and math.isfinite(float(value)):
            return float(value)
        return default

    @staticmethod
    def _normalized_clearance(value: float | None) -> float:
        if value is None:
            return 0.0
        return max(-3.0, min(1.5, value / 220.0))

    @staticmethod
    def _normalized_boundary(value: float | None) -> float:
        if value is None:
            return 0.0
        return max(-2.0, min(1.5, value / 600.0))

    @staticmethod
    def _normalized_radar(value: float | None) -> float:
        if value is None:
            return 0.0
        return max(0.0, min(1.0, value / LiveGeometryAnalyzer.RADAR_DISTANCE))

    @classmethod
    def _danger_buffer_penalty(
        cls,
        body_clearance: float | None,
        head_clearance: float | None,
        total_clearance: float | None,
    ) -> float:
        penalty = 0.0
        if body_clearance is not None and body_clearance < cls.BODY_DANGER_CLEARANCE:
            penalty += (cls.BODY_DANGER_CLEARANCE - body_clearance) * cls.DANGER_BUFFER_PENALTY_PER_UNIT
        if head_clearance is not None and head_clearance < cls.HEAD_DANGER_CLEARANCE:
            penalty += (cls.HEAD_DANGER_CLEARANCE - head_clearance) * cls.DANGER_BUFFER_PENALTY_PER_UNIT
        if total_clearance is not None and total_clearance < cls.TOTAL_DANGER_CLEARANCE:
            penalty += (cls.TOTAL_DANGER_CLEARANCE - total_clearance) * cls.DANGER_BUFFER_PENALTY_PER_UNIT
        return penalty
