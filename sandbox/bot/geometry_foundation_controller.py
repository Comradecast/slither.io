from __future__ import annotations

from dataclasses import dataclass, replace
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
    effective_body_clearance: float | None = None
    effective_head_clearance: float | None = None
    effective_boundary_clearance: float | None = None
    effective_total_clearance: float | None = None
    clearance_model_delta: float | None = None
    legacy_body_clearance_used: bool = False
    legacy_head_clearance_used: bool = False
    effective_clearance_source: str | None = None
    clearance_pressure_level: str = "safe"
    observed_movement_heading: float | None = None
    turn_limited_heading: float | None = None
    effective_command_heading: float | None = None
    heading_error_from_observed: float | None = None
    heading_error_from_current: float | None = None
    max_reachable_turn: float | None = None
    reachable_within_horizon: bool | None = None
    turn_lag_penalty: float = 0.0
    turn_lag_pressure: str | None = None
    enemy_head_intercept_risk: float = 0.0
    enemy_head_intercept_penalty: float = 0.0
    enemy_head_intercept_count: int = 0
    enemy_head_closing_count: int = 0
    max_enemy_turn_intent_angle: float = 0.0
    enemy_prediction_source: str | None = None
    pressure_escape_bucket: str = "flat"
    pressure_escape_score: float = 0.0
    near_term_body_clearance_delta: float | None = None
    near_term_total_clearance_delta: float | None = None
    relative_body_clearance_delta: float | None = None
    relative_total_clearance_delta: float | None = None
    relative_body_delta_vs_best_normal: float | None = None
    relative_total_delta_vs_best_normal: float | None = None
    relative_escape: bool = False
    candidate_source: str = "normal"
    from_expanded_generation: bool = False
    from_open_arc_generation: bool = False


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
    observed_movement_heading: float | None = None
    previous_selected_heading: float | None = None
    reachable_candidate_count: int = 0
    max_reachable_turn: float | None = None
    reachability_limited: bool = False
    least_bad_reachability_used: bool = False
    heading_flip_suppressed: bool = False
    heading_flip_reason: str | None = None
    selected_heading_delta: float | None = None
    pre_caution_squeeze_active: bool = False
    pre_caution_squeeze_reason: str | None = None
    pre_caution_negative_body_delta_frames: int = 0
    pre_caution_negative_total_delta_frames: int = 0
    clearance_collapse_rate: float | None = None
    escape_generation_expanded: bool = False
    escape_generation_reason: str | None = None
    normal_candidate_count: int = 0
    expanded_candidate_count: int = 0
    open_arc_candidate_count: int = 0
    normal_escape_candidate_count: int = 0
    expanded_escape_candidate_count: int = 0
    open_arc_escape_candidate_count: int = 0
    normal_strong_escape_candidate_count: int = 0
    expanded_strong_escape_candidate_count: int = 0
    open_arc_strong_escape_candidate_count: int = 0
    relative_escape_candidate_count: int = 0
    selected_relative_escape: bool = False
    expanded_best_bucket: str | None = None
    expanded_best_near_term_body_delta: float | None = None
    expanded_best_near_term_total_delta: float | None = None
    expanded_best_relative_body_delta: float | None = None
    expanded_best_relative_total_delta: float | None = None
    best_normal_bucket: str | None = None
    best_normal_near_term_body_delta: float | None = None
    best_normal_near_term_total_delta: float | None = None
    open_arc_candidate_bucket: str | None = None
    open_arc_candidate_score: float | None = None
    open_arc_candidate_near_term_body_delta: float | None = None
    open_arc_candidate_near_term_total_delta: float | None = None
    open_arc_candidate_relative_body_delta: float | None = None
    open_arc_candidate_relative_total_delta: float | None = None
    open_arc_promotion_active: bool = False
    open_arc_promotion_reason: str | None = None
    open_arc_promoted_heading: float | None = None
    open_arc_promotion_rejected_reason: str | None = None
    expanded_candidate_promoted: bool = False
    expanded_candidate_promotion_reason: str | None = None
    expanded_candidate_promotion_rejected_reason: str | None = None
    expanded_promoted_heading: float | None = None
    no_safe_relative_escape_used: bool = False
    no_safe_selected_candidate_source: str | None = None
    open_arc_escape_heading: float | None = None
    open_arc_escape_used: bool = False
    raw_hazard: dict[str, object] | None = None
    model_clearance_pressure_level: str = "safe"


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
    BODY_CAUTION_CLEARANCE = 60.0
    HEAD_CAUTION_CLEARANCE = 80.0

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
    REACHABILITY_HORIZON_SAMPLES = 3
    HEADING_FLIP_SUPPRESS_THRESHOLD = math.pi / 2
    HEADING_FLIP_MATERIAL_CLEARANCE_DELTA = 30.0
    W_TURN_LAG_SAFE = 45.0
    W_TURN_LAG_CAUTION = 900.0
    W_TURN_LAG_DANGER = 2600.0
    W_TURN_LAG_COLLISION = 4200.0
    W_ENEMY_HEAD_INTERCEPT = 1800.0
    W_PRESSURE_ESCAPE_CAUTION = 950.0
    W_PRESSURE_ESCAPE_DANGER = 2600.0
    W_PRESSURE_ESCAPE_COLLISION = 3400.0
    NEAR_TERM_FLAT_DELTA = 4.0
    NEAR_TERM_STRONG_ESCAPE_DELTA = 18.0
    PRE_CAUTION_NEGATIVE_BODY_DELTA = -4.0
    PRE_CAUTION_NEGATIVE_TOTAL_DELTA = -4.0
    PRE_CAUTION_CONSECUTIVE_FRAMES = 3
    PRE_CAUTION_EFFECTIVE_TOTAL_MAX = 400.0
    PRE_CAUTION_EFFECTIVE_TOTAL_MIN = 40.0
    ENEMY_INTENT_LOOKAHEAD_TIME = 0.5
    ENEMY_INTENT_SAFETY_MARGIN = 18.0
    ENEMY_TURN_UNCERTAINTY_MARGIN = 28.0

    def __init__(
        self,
        analyzer: LiveGeometryAnalyzer | None = None,
        strategy: Strategy | None = None,
    ):
        self.analyzer = analyzer or LiveGeometryAnalyzer()
        self.strategy = strategy or Strategy("geometry_foundation_invariant")
        self._pre_caution_negative_body_delta_frames = 0
        self._pre_caution_negative_total_delta_frames = 0

    def derive_intent_context(self, perception_state) -> IntentContext:
        if self._raw_hazard_active(perception_state):
            return IntentContext(kind="survive", reason="raw_hazard_pressure")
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

    def decide(
        self,
        perception_state,
        intent: IntentContext | None = None,
        *,
        observed_movement_heading: float | None = None,
        previous_selected_heading: float | None = None,
    ) -> GeometryDecision:
        intent = intent or self.derive_intent_context(perception_state)
        model_pressure = self._model_clearance_pressure_level(perception_state)
        movement_heading = self._movement_heading_or_current(
            perception_state,
            observed_movement_heading,
        )
        pre_pressure = self._current_clearance_pressure_level(perception_state)
        headings = self.candidate_headings(
            perception_state,
            intent,
            movement_heading=movement_heading,
            pressure_level=pre_pressure,
        )
        analysis = self.analyzer.analyze(
            perception_state,
            headings,
            start_heading=movement_heading,
        )
        candidates = self._trajectory_candidates(
            perception_state,
            intent,
            analysis.candidate_geometry,
            movement_heading=movement_heading,
            observed_movement_heading=observed_movement_heading,
            scoring_pressure_level=pre_pressure,
        )
        if not candidates:
            fallback = self._empty_candidate(perception_state)
            candidates = (fallback,)

        normal_candidates = candidates
        normal_candidate_count = len(normal_candidates)
        normal_ranked, normal_no_safe, _normal_emergency = self._rank_candidates(
            normal_candidates,
            movement_heading,
        )
        pre_caution = self._pre_caution_squeeze_context(
            pre_pressure,
            normal_ranked[0],
            normal_candidates,
        )
        scoring_pressure_level = "caution" if pre_caution["active"] else pre_pressure
        if pre_caution["active"]:
            candidates = self._trajectory_candidates(
                perception_state,
                intent,
                analysis.candidate_geometry,
                movement_heading=movement_heading,
                observed_movement_heading=observed_movement_heading,
                scoring_pressure_level=scoring_pressure_level,
            pre_caution_squeeze_active=True,
            )
            if not candidates:
                candidates = normal_candidates

        escape_generation_expanded = False
        escape_generation_reason = None
        expanded_candidate_count = len(candidates)
        open_arc_candidate_count = 0
        normal_escape_candidate_count = 0
        expanded_escape_candidate_count = 0
        open_arc_escape_candidate_count = 0
        normal_strong_escape_candidate_count = 0
        expanded_strong_escape_candidate_count = 0
        open_arc_strong_escape_candidate_count = 0
        open_arc_escape_heading = analysis.largest_open_arc.center_heading
        open_arc_escape_used = False
        expanded_promotion = {
            "active": False,
            "reason": None,
            "rejected_reason": None,
            "heading": None,
        }
        open_arc_promotion = {
            "active": False,
            "reason": None,
            "rejected_reason": None,
            "heading": None,
        }
        if self._should_expand_escape_generation(
            candidates,
            pre_caution_active=bool(pre_caution["active"]),
            pressure_level=scoring_pressure_level,
        ):
            escape_generation_expanded = True
            escape_generation_reason = self._escape_generation_reason(
                candidates,
                pre_caution_active=bool(pre_caution["active"]),
                pressure_level=scoring_pressure_level,
            )
            expanded_headings = self.candidate_headings(
                perception_state,
                intent,
                movement_heading=movement_heading,
                pressure_level=scoring_pressure_level,
                previous_selected_heading=previous_selected_heading,
                expanded=True,
                base_analysis=analysis,
            )
            expanded_analysis = self.analyzer.analyze(
                perception_state,
                expanded_headings,
                start_heading=movement_heading,
            )
            expanded_normalized = {
                round(LiveGeometryAnalyzer.normalize_angle(heading), 10)
                for heading in headings
            }
            candidates = self._trajectory_candidates(
                perception_state,
                intent,
                expanded_analysis.candidate_geometry,
                movement_heading=movement_heading,
                observed_movement_heading=observed_movement_heading,
                scoring_pressure_level=scoring_pressure_level,
                pre_caution_squeeze_active=bool(pre_caution["active"]),
                normal_heading_keys=expanded_normalized,
                open_arc_heading=expanded_analysis.largest_open_arc.center_heading,
                previous_selected_heading=previous_selected_heading,
            )
            candidates = self._annotate_relative_escape_candidates(candidates, normal_candidates)
            expanded_candidate_count = len(candidates)
            if expanded_analysis.largest_open_arc.center_heading is not None:
                open_arc_escape_heading = expanded_analysis.largest_open_arc.center_heading
        else:
            candidates = self._annotate_relative_escape_candidates(candidates, normal_candidates)

        normal_candidates = tuple(candidate for candidate in candidates if not candidate.from_expanded_generation)
        normal_escape_candidate_count = self._useful_escape_candidate_count(normal_candidates)
        normal_strong_escape_candidate_count = self._strong_escape_candidate_count(normal_candidates)
        expanded_candidates = tuple(candidate for candidate in candidates if candidate.from_expanded_generation)
        open_arc_candidates = tuple(candidate for candidate in candidates if candidate.from_open_arc_generation)
        open_arc_candidate_count = len(open_arc_candidates)
        expanded_escape_candidate_count = self._useful_escape_candidate_count(expanded_candidates)
        expanded_strong_escape_candidate_count = self._strong_escape_candidate_count(expanded_candidates)
        open_arc_escape_candidate_count = self._useful_escape_candidate_count(open_arc_candidates)
        open_arc_strong_escape_candidate_count = self._strong_escape_candidate_count(open_arc_candidates)
        relative_escape_candidate_count = self._relative_escape_candidate_count(candidates)

        ranked, no_safe_candidate, emergency_selection_reason = self._rank_candidates(
            candidates,
            movement_heading,
        )
        selected = ranked[0]
        pressure_active = bool(pre_caution["active"]) or scoring_pressure_level in {"caution", "danger", "collision"}
        if pressure_active and not no_safe_candidate:
            selected, expanded_promotion, open_arc_promotion = self._promote_pressure_escape_candidate(
                selected,
                ranked,
                normal_candidates,
            )
            if selected is not ranked[0]:
                ranked = [selected] + [candidate for candidate in ranked if candidate is not selected]
        open_arc_escape_used = open_arc_promotion["active"] is True
        selected, flip_suppressed, flip_reason = self._suppress_heading_flip(
            selected,
            ranked,
            previous_selected_heading,
        )
        if pressure_active and not no_safe_candidate:
            reachable_selected = self._promote_reachable_pressure_candidate(selected, ranked)
            if reachable_selected is not selected:
                selected = reachable_selected
                ranked = [selected] + [candidate for candidate in ranked if candidate is not selected]
        summaries = self._candidate_summaries(candidates, normal_candidates)
        rejected = tuple(candidate for candidate in candidates if candidate.rejection_reason)
        reachable_candidate_count = sum(
            1 for candidate in candidates if candidate.reachable_within_horizon is True
        )
        selected_heading_delta = (
            abs(LiveGeometryAnalyzer.normalize_angle(selected.heading - previous_selected_heading))
            if isinstance(previous_selected_heading, (int, float))
            else None
        )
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
            observed_movement_heading=observed_movement_heading,
            previous_selected_heading=previous_selected_heading,
            reachable_candidate_count=reachable_candidate_count,
            max_reachable_turn=self._max_reachable_turn(),
            reachability_limited=any(candidate.reachable_within_horizon is False for candidate in candidates),
            least_bad_reachability_used=no_safe_candidate,
            heading_flip_suppressed=flip_suppressed,
            heading_flip_reason=flip_reason,
            selected_heading_delta=selected_heading_delta,
            pre_caution_squeeze_active=bool(pre_caution["active"]),
            pre_caution_squeeze_reason=pre_caution["reason"],
            pre_caution_negative_body_delta_frames=int(pre_caution["body_frames"]),
            pre_caution_negative_total_delta_frames=int(pre_caution["total_frames"]),
            clearance_collapse_rate=pre_caution["collapse_rate"],
            escape_generation_expanded=escape_generation_expanded,
            escape_generation_reason=escape_generation_reason,
            normal_candidate_count=normal_candidate_count,
            expanded_candidate_count=expanded_candidate_count,
            open_arc_candidate_count=open_arc_candidate_count,
            normal_escape_candidate_count=normal_escape_candidate_count,
            expanded_escape_candidate_count=expanded_escape_candidate_count,
            open_arc_escape_candidate_count=open_arc_escape_candidate_count,
            normal_strong_escape_candidate_count=normal_strong_escape_candidate_count,
            expanded_strong_escape_candidate_count=expanded_strong_escape_candidate_count,
            open_arc_strong_escape_candidate_count=open_arc_strong_escape_candidate_count,
            relative_escape_candidate_count=relative_escape_candidate_count,
            selected_relative_escape=selected.relative_escape,
            expanded_best_bucket=summaries["expanded_best_bucket"],
            expanded_best_near_term_body_delta=summaries["expanded_best_near_term_body_delta"],
            expanded_best_near_term_total_delta=summaries["expanded_best_near_term_total_delta"],
            expanded_best_relative_body_delta=summaries["expanded_best_relative_body_delta"],
            expanded_best_relative_total_delta=summaries["expanded_best_relative_total_delta"],
            best_normal_bucket=summaries["best_normal_bucket"],
            best_normal_near_term_body_delta=summaries["best_normal_near_term_body_delta"],
            best_normal_near_term_total_delta=summaries["best_normal_near_term_total_delta"],
            open_arc_candidate_bucket=summaries["open_arc_candidate_bucket"],
            open_arc_candidate_score=summaries["open_arc_candidate_score"],
            open_arc_candidate_near_term_body_delta=summaries["open_arc_candidate_near_term_body_delta"],
            open_arc_candidate_near_term_total_delta=summaries["open_arc_candidate_near_term_total_delta"],
            open_arc_candidate_relative_body_delta=summaries["open_arc_candidate_relative_body_delta"],
            open_arc_candidate_relative_total_delta=summaries["open_arc_candidate_relative_total_delta"],
            open_arc_promotion_active=open_arc_promotion["active"] is True,
            open_arc_promotion_reason=open_arc_promotion["reason"],
            open_arc_promoted_heading=open_arc_promotion["heading"],
            open_arc_promotion_rejected_reason=open_arc_promotion["rejected_reason"],
            expanded_candidate_promoted=expanded_promotion["active"] is True,
            expanded_candidate_promotion_reason=expanded_promotion["reason"],
            expanded_candidate_promotion_rejected_reason=expanded_promotion["rejected_reason"],
            expanded_promoted_heading=expanded_promotion["heading"],
            no_safe_relative_escape_used=no_safe_candidate and selected.relative_escape,
            no_safe_selected_candidate_source=selected.candidate_source if no_safe_candidate else None,
            open_arc_escape_heading=open_arc_escape_heading,
            open_arc_escape_used=open_arc_escape_used,
            raw_hazard=dict(getattr(perception_state, "raw_hazard", {}) or {}),
            model_clearance_pressure_level=model_pressure,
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

    def candidate_headings(
        self,
        perception_state,
        intent: IntentContext,
        *,
        movement_heading: float | None = None,
        pressure_level: str = "safe",
        previous_selected_heading: float | None = None,
        expanded: bool = False,
        base_analysis: object | None = None,
    ) -> list[float]:
        headings = [
            index * math.tau / self.SAMPLE_COUNT
            for index in range(self.SAMPLE_COUNT)
        ]
        headings.append(perception_state.my_angle)
        start_heading = self._movement_heading_or_current(perception_state, movement_heading)
        headings.append(start_heading)
        if pressure_level in {"caution", "danger", "collision"}:
            turn_step = LiveGeometryAnalyzer.MAX_TURN_RADIANS_PER_SAMPLE
            max_turn = self._max_reachable_turn()
            for delta in (-turn_step, turn_step, -2.0 * turn_step, 2.0 * turn_step, -max_turn, max_turn):
                headings.append(LiveGeometryAnalyzer.normalize_angle(start_heading + delta))
                headings.append(LiveGeometryAnalyzer.normalize_angle(perception_state.my_angle + delta))
        if intent.target_x is not None and intent.target_y is not None:
            headings.append(math.atan2(
                intent.target_y - perception_state.my_head.y,
                intent.target_x - perception_state.my_head.x,
            ))
        if perception_state.boundary_distance < self.BOUNDARY_LOW_CLEARANCE * 2:
            headings.append(math.atan2(-perception_state.my_head.y, -perception_state.my_head.x))

        base_analysis = base_analysis or self.analyzer.analyze(
            perception_state,
            headings,
            start_heading=start_heading,
        )
        if base_analysis.largest_open_arc.center_heading is not None:
            headings.append(base_analysis.largest_open_arc.center_heading)
        if base_analysis.candidate_geometry:
            best_swept = max(
                base_analysis.candidate_geometry,
                key=lambda candidate: self._finite_or_default(candidate.swept_min_total_clearance, -9999.0),
            )
            headings.append(best_swept.heading)
        if expanded:
            headings.extend(self._expanded_escape_headings(
                perception_state,
                intent,
                movement_heading=start_heading,
                previous_selected_heading=previous_selected_heading,
                largest_open_arc=base_analysis.largest_open_arc,
                normal_headings=headings,
            ))
        return LiveGeometryAnalyzer._unique_headings(headings)

    def telemetry(
        self,
        decision: GeometryDecision,
        invariant: SafetyInvariantResult,
        *,
        legacy_telemetry: dict[str, object] | None = None,
        observed_movement_heading: float | None = None,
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
        selected_boost_requested = bool(selected.boost)
        selected_survived_invariant = invariant.selected_candidate is selected
        boost_safety_reason = None
        if (
            selected_boost_requested
            and selected_survived_invariant
            and invariant.boost_safety.reason != "none"
        ):
            boost_safety_reason = invariant.boost_safety.reason
        selected_boost_allowed = bool(
            selected_boost_requested
            and selected_survived_invariant
            and invariant.boost_safety.allowed
        )
        boost_denied = selected_boost_requested and not invariant.boost
        boost_denial_reason = None
        if boost_denied:
            if not selected_survived_invariant:
                boost_denial_reason = "invariant_override"
            elif not invariant.boost_safety.allowed:
                boost_denial_reason = "boost_safety_rejected"
            else:
                boost_denial_reason = "no_boost_requested"
        body_escape_candidate_count = sum(
            1
            for candidate in decision.top_candidates
            if candidate.pressure_escape_bucket in {"improving", "strong_escape"}
            or candidate.relative_escape
        )
        strong_escape_candidate_count = sum(
            1
            for candidate in decision.top_candidates
            if candidate.pressure_escape_bucket == "strong_escape"
        )
        raw_hazard = decision.raw_hazard or {}
        raw_body = self._raw_hazard_body_clearance(raw_hazard)
        raw_head = self._raw_hazard_head_clearance(raw_hazard)
        raw_effective = self._strictest_source({
            "raw_hazard_body": raw_body,
            "raw_hazard_head": raw_head,
        })[1]
        raw_pressure = self._raw_hazard_pressure_level(raw_hazard)
        raw_active = self._raw_hazard_active_dict(raw_hazard)
        raw_overrode_safe = decision.model_clearance_pressure_level == "safe" and raw_pressure in {
            "caution",
            "danger",
            "collision",
        }
        model_safe_but_raw_danger = (
            decision.model_clearance_pressure_level == "safe"
            and raw_pressure in {"danger", "collision"}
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
            "geometry_foundation_effective_body_clearance": selected.effective_body_clearance,
            "geometry_foundation_effective_head_clearance": selected.effective_head_clearance,
            "geometry_foundation_effective_boundary_clearance": selected.effective_boundary_clearance,
            "geometry_foundation_effective_total_clearance": selected.effective_total_clearance,
            "geometry_foundation_clearance_model_delta": selected.clearance_model_delta,
            "geometry_foundation_legacy_body_clearance_used": selected.legacy_body_clearance_used,
            "geometry_foundation_legacy_head_clearance_used": selected.legacy_head_clearance_used,
            "geometry_foundation_effective_clearance_source": selected.effective_clearance_source,
            "geometry_foundation_clearance_pressure_level": selected.clearance_pressure_level,
            "geometry_foundation_raw_hazard_active": raw_active,
            "geometry_foundation_raw_hazard_pressure_level": raw_pressure,
            "geometry_foundation_raw_hazard_source": raw_hazard.get("raw_hazard_source") or raw_hazard.get("source"),
            "geometry_foundation_raw_hazard_body_clearance": raw_body,
            "geometry_foundation_raw_hazard_head_clearance": raw_head,
            "geometry_foundation_raw_hazard_effective_clearance": raw_effective,
            "geometry_foundation_raw_hazard_overrode_model_safe": raw_overrode_safe,
            "geometry_foundation_model_safe_but_raw_danger": model_safe_but_raw_danger,
            "geometry_foundation_pre_caution_squeeze_active": decision.pre_caution_squeeze_active,
            "geometry_foundation_pre_caution_squeeze_reason": decision.pre_caution_squeeze_reason,
            "geometry_foundation_pre_caution_negative_body_delta_frames": decision.pre_caution_negative_body_delta_frames,
            "geometry_foundation_pre_caution_negative_total_delta_frames": decision.pre_caution_negative_total_delta_frames,
            "geometry_foundation_clearance_collapse_rate": decision.clearance_collapse_rate,
            "geometry_foundation_escape_generation_expanded": decision.escape_generation_expanded,
            "geometry_foundation_escape_generation_reason": decision.escape_generation_reason,
            "geometry_foundation_selected_candidate_source": selected.candidate_source,
            "geometry_foundation_selected_candidate_was_expanded": selected.from_expanded_generation,
            "geometry_foundation_selected_candidate_was_open_arc": selected.from_open_arc_generation,
            "geometry_foundation_normal_candidate_count": decision.normal_candidate_count,
            "geometry_foundation_expanded_candidate_count": decision.expanded_candidate_count,
            "geometry_foundation_open_arc_candidate_count": decision.open_arc_candidate_count,
            "geometry_foundation_normal_escape_candidate_count": decision.normal_escape_candidate_count,
            "geometry_foundation_expanded_escape_candidate_count": decision.expanded_escape_candidate_count,
            "geometry_foundation_open_arc_escape_candidate_count": decision.open_arc_escape_candidate_count,
            "geometry_foundation_normal_strong_escape_candidate_count": decision.normal_strong_escape_candidate_count,
            "geometry_foundation_expanded_strong_escape_candidate_count": decision.expanded_strong_escape_candidate_count,
            "geometry_foundation_open_arc_strong_escape_candidate_count": decision.open_arc_strong_escape_candidate_count,
            "geometry_foundation_relative_escape_candidate_count": decision.relative_escape_candidate_count,
            "geometry_foundation_selected_relative_escape": decision.selected_relative_escape,
            "geometry_foundation_expanded_best_bucket": decision.expanded_best_bucket,
            "geometry_foundation_expanded_best_near_term_body_delta": decision.expanded_best_near_term_body_delta,
            "geometry_foundation_expanded_best_near_term_total_delta": decision.expanded_best_near_term_total_delta,
            "geometry_foundation_expanded_best_relative_body_delta": decision.expanded_best_relative_body_delta,
            "geometry_foundation_expanded_best_relative_total_delta": decision.expanded_best_relative_total_delta,
            "geometry_foundation_best_normal_bucket": decision.best_normal_bucket,
            "geometry_foundation_best_normal_near_term_body_delta": decision.best_normal_near_term_body_delta,
            "geometry_foundation_best_normal_near_term_total_delta": decision.best_normal_near_term_total_delta,
            "geometry_foundation_open_arc_candidate_bucket": decision.open_arc_candidate_bucket,
            "geometry_foundation_open_arc_candidate_score": decision.open_arc_candidate_score,
            "geometry_foundation_open_arc_candidate_near_term_body_delta": decision.open_arc_candidate_near_term_body_delta,
            "geometry_foundation_open_arc_candidate_near_term_total_delta": decision.open_arc_candidate_near_term_total_delta,
            "geometry_foundation_open_arc_candidate_relative_body_delta": decision.open_arc_candidate_relative_body_delta,
            "geometry_foundation_open_arc_candidate_relative_total_delta": decision.open_arc_candidate_relative_total_delta,
            "geometry_foundation_open_arc_promotion_active": decision.open_arc_promotion_active,
            "geometry_foundation_open_arc_promotion_reason": decision.open_arc_promotion_reason,
            "geometry_foundation_open_arc_promoted_heading": decision.open_arc_promoted_heading,
            "geometry_foundation_open_arc_promotion_rejected_reason": decision.open_arc_promotion_rejected_reason,
            "geometry_foundation_expanded_candidate_promoted": decision.expanded_candidate_promoted,
            "geometry_foundation_expanded_candidate_promotion_reason": decision.expanded_candidate_promotion_reason,
            "geometry_foundation_expanded_candidate_promotion_rejected_reason": decision.expanded_candidate_promotion_rejected_reason,
            "geometry_foundation_expanded_promoted_heading": decision.expanded_promoted_heading,
            "geometry_foundation_no_safe_relative_escape_used": decision.no_safe_relative_escape_used,
            "geometry_foundation_no_safe_selected_candidate_source": decision.no_safe_selected_candidate_source,
            "geometry_foundation_open_arc_escape_heading": decision.open_arc_escape_heading,
            "geometry_foundation_open_arc_escape_used": decision.open_arc_escape_used,
            "geometry_foundation_no_safe_candidate": decision.no_safe_candidate,
            "geometry_foundation_emergency_selection_reason": decision.emergency_selection_reason,
            "geometry_foundation_observed_movement_heading": observed_movement_heading,
            "geometry_foundation_selected_vs_observed_heading_error": self._heading_error(
                decision.heading,
                observed_movement_heading,
            ),
            "geometry_foundation_selected_heading_reachable": self._selected_heading_reachable(
                decision.heading,
                observed_movement_heading,
            ),
            "geometry_foundation_turn_lag_pressure": self._turn_lag_pressure(
                decision.heading,
                observed_movement_heading,
            ),
            "geometry_foundation_turn_limited_heading": selected.turn_limited_heading,
            "geometry_foundation_effective_command_heading": selected.effective_command_heading,
            "geometry_foundation_heading_error_from_observed": selected.heading_error_from_observed,
            "geometry_foundation_heading_error_from_current": selected.heading_error_from_current,
            "geometry_foundation_max_reachable_turn": selected.max_reachable_turn,
            "geometry_foundation_reachable_within_horizon": selected.reachable_within_horizon,
            "geometry_foundation_turn_lag_penalty": selected.turn_lag_penalty,
            "geometry_foundation_enemy_intent_enabled": True,
            "geometry_foundation_enemy_wang_blend": Config.ENEMY_WANG_BLEND,
            "geometry_foundation_enemy_head_intercept_risk": selected.enemy_head_intercept_risk,
            "geometry_foundation_enemy_head_intercept_penalty": selected.enemy_head_intercept_penalty,
            "geometry_foundation_enemy_head_intercept_count": selected.enemy_head_intercept_count,
            "geometry_foundation_enemy_head_closing_count": selected.enemy_head_closing_count,
            "geometry_foundation_max_enemy_turn_intent_angle": selected.max_enemy_turn_intent_angle,
            "geometry_foundation_enemy_prediction_source": selected.enemy_prediction_source,
            "geometry_foundation_pressure_escape_bucket": selected.pressure_escape_bucket,
            "geometry_foundation_selected_escape_bucket": selected.pressure_escape_bucket,
            "geometry_foundation_pressure_escape_score": selected.pressure_escape_score,
            "geometry_foundation_near_term_body_clearance_delta": selected.near_term_body_clearance_delta,
            "geometry_foundation_near_term_total_clearance_delta": selected.near_term_total_clearance_delta,
            "geometry_foundation_body_escape_candidate_count": body_escape_candidate_count,
            "geometry_foundation_strong_escape_candidate_count": strong_escape_candidate_count,
            "geometry_foundation_reachable_candidate_count": decision.reachable_candidate_count,
            "geometry_foundation_reachability_limited": decision.reachability_limited,
            "geometry_foundation_least_bad_reachability_used": decision.least_bad_reachability_used,
            "geometry_foundation_previous_selected_heading": decision.previous_selected_heading,
            "geometry_foundation_selected_heading_delta": decision.selected_heading_delta,
            "geometry_foundation_heading_flip_suppressed": decision.heading_flip_suppressed,
            "geometry_foundation_heading_flip_reason": decision.heading_flip_reason,
            "geometry_foundation_top_candidates": [
                self.compact_candidate(candidate)
                for candidate in decision.top_candidates
            ],
            "geometry_foundation_rejected_count": len(decision.rejected_candidates),
            "geometry_foundation_post_invariant_heading": invariant.heading,
            "geometry_foundation_invariant_overridden": invariant.overridden,
            "geometry_foundation_invariant_reason": invariant.reason,
            "geometry_foundation_fallback_materially_safer": invariant.fallback_materially_safer,
            "geometry_foundation_selected_boost_requested": selected_boost_requested,
            "geometry_foundation_selected_boost_allowed": selected_boost_allowed,
            "geometry_foundation_boost_safety_reason": boost_safety_reason,
            "geometry_foundation_final_boost": bool(invariant.boost),
            "geometry_foundation_boost_denied": boost_denied,
            "geometry_foundation_boost_denial_reason": boost_denial_reason,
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
            "effective_body_clearance": candidate.effective_body_clearance,
            "effective_head_clearance": candidate.effective_head_clearance,
            "effective_boundary_clearance": candidate.effective_boundary_clearance,
            "effective_total_clearance": candidate.effective_total_clearance,
            "clearance_model_delta": candidate.clearance_model_delta,
            "legacy_body_clearance_used": candidate.legacy_body_clearance_used,
            "legacy_head_clearance_used": candidate.legacy_head_clearance_used,
            "effective_clearance_source": candidate.effective_clearance_source,
            "clearance_pressure_level": candidate.clearance_pressure_level,
            "observed_movement_heading": candidate.observed_movement_heading,
            "turn_limited_heading": candidate.turn_limited_heading,
            "effective_command_heading": candidate.effective_command_heading,
            "heading_error_from_observed": candidate.heading_error_from_observed,
            "heading_error_from_current": candidate.heading_error_from_current,
            "max_reachable_turn": candidate.max_reachable_turn,
            "reachable_within_horizon": candidate.reachable_within_horizon,
            "turn_lag_penalty": candidate.turn_lag_penalty,
            "turn_lag_pressure": candidate.turn_lag_pressure,
            "survival_score": candidate.survival_score,
            "intent_score": candidate.intent_score,
            "turn_cost_score": candidate.turn_cost_score,
            "total_score": candidate.total_score,
            "rejection_reason": candidate.rejection_reason,
            "enemy_head_intercept_risk": candidate.enemy_head_intercept_risk,
            "enemy_head_intercept_penalty": candidate.enemy_head_intercept_penalty,
            "enemy_head_intercept_count": candidate.enemy_head_intercept_count,
            "enemy_head_closing_count": candidate.enemy_head_closing_count,
            "max_enemy_turn_intent_angle": candidate.max_enemy_turn_intent_angle,
            "enemy_prediction_source": candidate.enemy_prediction_source,
            "pressure_escape_bucket": candidate.pressure_escape_bucket,
            "pressure_escape_score": candidate.pressure_escape_score,
            "near_term_body_clearance_delta": candidate.near_term_body_clearance_delta,
            "near_term_total_clearance_delta": candidate.near_term_total_clearance_delta,
            "relative_body_clearance_delta": candidate.relative_body_clearance_delta,
            "relative_total_clearance_delta": candidate.relative_total_clearance_delta,
            "relative_escape": candidate.relative_escape,
            "candidate_source": candidate.candidate_source,
            "candidate_was_expanded": candidate.from_expanded_generation,
            "candidate_was_open_arc": candidate.from_open_arc_generation,
            "from_expanded_generation": candidate.from_expanded_generation,
        }

    def _trajectory_candidates(
        self,
        perception_state,
        intent: IntentContext,
        candidate_geometry: tuple[CandidateGeometry, ...],
        *,
        movement_heading: float | None,
        observed_movement_heading: float | None,
        scoring_pressure_level: str,
        pre_caution_squeeze_active: bool = False,
        normal_heading_keys: set[float] | None = None,
        open_arc_heading: float | None = None,
        previous_selected_heading: float | None = None,
    ) -> tuple[TrajectoryCandidate, ...]:
        return tuple(
            self._trajectory_candidate(
                perception_state,
                intent,
                candidate,
                self.analyzer.swept_trajectory_clearance(
                    perception_state,
                    candidate.heading,
                    start_heading=movement_heading,
                ).samples,
                movement_heading=movement_heading,
                observed_movement_heading=observed_movement_heading,
                scoring_pressure_level=scoring_pressure_level,
                pre_caution_squeeze_active=pre_caution_squeeze_active,
                candidate_source=self._candidate_source(
                    candidate.heading,
                    normal_heading_keys=normal_heading_keys,
                    open_arc_heading=open_arc_heading,
                    movement_heading=movement_heading,
                    current_heading=perception_state.my_angle,
                    previous_selected_heading=previous_selected_heading,
                ),
            )
            for candidate in candidate_geometry
        )

    def _rank_candidates(
        self,
        candidates: tuple[TrajectoryCandidate, ...],
        movement_heading: float,
    ) -> tuple[list[TrajectoryCandidate], bool, str | None]:
        no_safe_candidate = all(candidate.rejection_reason is not None for candidate in candidates)
        if no_safe_candidate:
            return (
                sorted(candidates, key=self._least_bad_sort_key),
                True,
                "all_candidates_collision_imminent",
            )
        return (
            sorted(
                candidates,
                key=lambda item: (
                    item.rejection_reason is not None,
                    -item.total_score,
                    -self._finite_or_default(item.min_total_clearance, -9999.0),
                    item.reachable_within_horizon is False,
                    item.turn_lag_penalty,
                    -self._pressure_escape_bucket_rank(item.pressure_escape_bucket),
                    -self._finite_or_default(item.near_term_body_clearance_delta, -9999.0),
                    abs(LiveGeometryAnalyzer.normalize_angle(item.heading - movement_heading)),
                ),
            ),
            False,
            None,
        )

    @staticmethod
    def _heading_close(left: float | None, right: float | None, tolerance_degrees: float) -> bool:
        if not isinstance(left, (int, float)) or not isinstance(right, (int, float)):
            return False
        return abs(LiveGeometryAnalyzer.normalize_angle(float(left) - float(right))) <= math.radians(tolerance_degrees)

    def _promote_reachable_pressure_candidate(
        self,
        selected: TrajectoryCandidate,
        ranked: list[TrajectoryCandidate],
    ) -> TrajectoryCandidate:
        if selected.reachable_within_horizon is not False:
            return selected
        selected_total = self._finite_or_default(selected.effective_total_clearance, -9999.0)
        for candidate in ranked:
            if candidate is selected:
                continue
            if candidate.rejection_reason is not None:
                continue
            if candidate.reachable_within_horizon is not True:
                continue
            if candidate.collision_imminent and not selected.collision_imminent:
                continue
            candidate_total = self._finite_or_default(candidate.effective_total_clearance, -9999.0)
            if candidate_total < selected_total - self.HEADING_FLIP_MATERIAL_CLEARANCE_DELTA:
                continue
            return candidate
        return selected

    def _candidate_source(
        self,
        heading: float,
        *,
        normal_heading_keys: set[float] | None,
        open_arc_heading: float | None,
        movement_heading: float | None,
        current_heading: float | None,
        previous_selected_heading: float | None,
    ) -> str:
        key = round(LiveGeometryAnalyzer.normalize_angle(heading), 10)
        if normal_heading_keys is None or key in normal_heading_keys:
            return "normal"
        if self._heading_close(heading, open_arc_heading, 45.0):
            return "open_arc"
        if self._heading_close(heading, movement_heading, 90.0):
            return "movement_heading_offset"
        if self._heading_close(heading, current_heading, 90.0):
            return "current_heading_offset"
        if self._heading_close(heading, previous_selected_heading, 90.0):
            return "previous_heading_offset"
        return "full_circle_expanded"

    def _annotate_relative_escape_candidates(
        self,
        candidates: tuple[TrajectoryCandidate, ...],
        normal_candidates: tuple[TrajectoryCandidate, ...],
    ) -> tuple[TrajectoryCandidate, ...]:
        best_normal = self._best_relative_baseline(normal_candidates)
        if best_normal is None:
            return candidates
        normal_body = self._finite_or_none(best_normal.near_term_body_clearance_delta)
        normal_total = self._finite_or_none(best_normal.near_term_total_clearance_delta)
        annotated = []
        for candidate in candidates:
            body_delta = self._finite_or_none(candidate.near_term_body_clearance_delta)
            total_delta = self._finite_or_none(candidate.near_term_total_clearance_delta)
            relative_body = self._relative_delta(body_delta, normal_body)
            relative_total = self._relative_delta(total_delta, normal_total)
            relative_escape = self._is_relative_escape(
                candidate,
                relative_body_delta=relative_body,
                relative_total_delta=relative_total,
            )
            annotated.append(replace(
                candidate,
                relative_body_clearance_delta=relative_body,
                relative_total_clearance_delta=relative_total,
                relative_body_delta_vs_best_normal=relative_body,
                relative_total_delta_vs_best_normal=relative_total,
                relative_escape=relative_escape,
            ))
        return tuple(annotated)

    @classmethod
    def _best_relative_baseline(cls, candidates: tuple[TrajectoryCandidate, ...]) -> TrajectoryCandidate | None:
        if not candidates:
            return None
        return max(
            candidates,
            key=lambda candidate: (
                cls._pressure_escape_bucket_rank(candidate.pressure_escape_bucket),
                cls._finite_or_default(candidate.near_term_body_clearance_delta, -9999.0),
                cls._finite_or_default(candidate.near_term_total_clearance_delta, -9999.0),
                cls._finite_or_default(candidate.effective_total_clearance, -9999.0),
            ),
        )

    @staticmethod
    def _finite_or_none(value: object) -> float | None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        number = float(value)
        return number if math.isfinite(number) else None

    @staticmethod
    def _relative_delta(candidate_delta: float | None, baseline_delta: float | None) -> float | None:
        if candidate_delta is None or baseline_delta is None:
            return None
        return candidate_delta - baseline_delta

    def _is_relative_escape(
        self,
        candidate: TrajectoryCandidate,
        *,
        relative_body_delta: float | None,
        relative_total_delta: float | None,
    ) -> bool:
        if candidate.pressure_escape_bucket in {"improving", "strong_escape"}:
            return False
        if candidate.reachable_within_horizon is False:
            return False
        if candidate.enemy_head_intercept_risk >= 1.2:
            return False
        body_delta = self._finite_or_default(candidate.near_term_body_clearance_delta, 0.0)
        total_delta = self._finite_or_default(candidate.near_term_total_clearance_delta, 0.0)
        if body_delta >= self.NEAR_TERM_FLAT_DELTA or total_delta >= self.NEAR_TERM_FLAT_DELTA:
            return False
        best_relative = max(
            self._finite_or_default(relative_body_delta, -9999.0),
            self._finite_or_default(relative_total_delta, -9999.0),
        )
        return best_relative >= self.NEAR_TERM_FLAT_DELTA

    @classmethod
    def _useful_escape_candidate_count(cls, candidates: tuple[TrajectoryCandidate, ...]) -> int:
        return sum(
            1
            for candidate in candidates
            if candidate.pressure_escape_bucket in {"improving", "strong_escape"}
            or candidate.relative_escape
        )

    @staticmethod
    def _relative_escape_candidate_count(candidates: tuple[TrajectoryCandidate, ...]) -> int:
        return sum(1 for candidate in candidates if candidate.relative_escape)

    def _promote_pressure_escape_candidate(
        self,
        selected: TrajectoryCandidate,
        ranked: list[TrajectoryCandidate],
        normal_candidates: tuple[TrajectoryCandidate, ...],
    ) -> tuple[TrajectoryCandidate, dict[str, object], dict[str, object]]:
        expanded_promotion = {"active": False, "reason": None, "rejected_reason": None, "heading": None}
        open_arc_promotion = {"active": False, "reason": None, "rejected_reason": None, "heading": None}
        if self._useful_escape_candidate_count(normal_candidates) > 0:
            return selected, expanded_promotion, open_arc_promotion
        best_normal = self._best_relative_baseline(normal_candidates) or selected
        expanded = [
            candidate
            for candidate in ranked
            if candidate.from_expanded_generation
            and self._candidate_can_promote(candidate, selected, best_normal)
        ]
        open_arc = [candidate for candidate in expanded if candidate.from_open_arc_generation]
        if open_arc:
            candidate = max(open_arc, key=self._promotion_sort_key)
            open_arc_promotion.update({
                "active": True,
                "reason": "reachable_open_arc_beats_worsening_normal",
                "heading": candidate.heading,
            })
            return candidate, expanded_promotion, open_arc_promotion
        rejected_open_arc = [candidate for candidate in ranked if candidate.from_open_arc_generation]
        if rejected_open_arc:
            open_arc_promotion["rejected_reason"] = self._promotion_rejected_reason(
                max(rejected_open_arc, key=self._promotion_sort_key),
                selected,
                best_normal,
            )
        if expanded:
            candidate = max(expanded, key=self._promotion_sort_key)
            expanded_promotion.update({
                "active": True,
                "reason": "expanded_relative_escape_beats_worsening_normal",
                "heading": candidate.heading,
            })
            return candidate, expanded_promotion, open_arc_promotion
        rejected_expanded = [candidate for candidate in ranked if candidate.from_expanded_generation]
        if rejected_expanded:
            expanded_promotion["rejected_reason"] = self._promotion_rejected_reason(
                max(rejected_expanded, key=self._promotion_sort_key),
                selected,
                best_normal,
            )
        return selected, expanded_promotion, open_arc_promotion

    def _candidate_can_promote(
        self,
        candidate: TrajectoryCandidate,
        selected: TrajectoryCandidate,
        best_normal: TrajectoryCandidate,
    ) -> bool:
        if candidate.rejection_reason is not None and selected.rejection_reason is None:
            return False
        if candidate.collision_imminent and not selected.collision_imminent:
            return False
        if candidate.reachable_within_horizon is False:
            return False
        if self._promotion_rejected_reason(candidate, selected, best_normal) is not None:
            return False
        return (
            candidate.pressure_escape_bucket in {"flat", "improving", "strong_escape"}
            or candidate.relative_escape
        )

    def _promotion_rejected_reason(
        self,
        candidate: TrajectoryCandidate,
        selected: TrajectoryCandidate,
        best_normal: TrajectoryCandidate,
    ) -> str | None:
        if candidate.enemy_head_intercept_risk > max(selected.enemy_head_intercept_risk, best_normal.enemy_head_intercept_risk) + 0.75:
            return "head_intercept_risk_materially_worse"
        candidate_total = self._finite_or_default(candidate.effective_total_clearance, -9999.0)
        baseline_total = max(
            self._finite_or_default(selected.effective_total_clearance, -9999.0),
            self._finite_or_default(best_normal.effective_total_clearance, -9999.0),
        )
        if candidate_total < baseline_total - 80.0:
            return "effective_total_clearance_catastrophically_lower"
        if candidate.turn_lag_penalty > max(selected.turn_lag_penalty, best_normal.turn_lag_penalty) + self.W_TURN_LAG_CAUTION:
            return "turn_lag_extreme"
        if candidate.collision_imminent and not (selected.collision_imminent and best_normal.collision_imminent):
            return "collision_imminent_candidate"
        return None

    def _promotion_sort_key(self, candidate: TrajectoryCandidate) -> tuple[float, float, float, float, float, float]:
        return (
            1.0 if candidate.from_open_arc_generation else 0.0,
            1.0 if candidate.relative_escape else 0.0,
            self._pressure_escape_bucket_rank(candidate.pressure_escape_bucket),
            self._finite_or_default(candidate.relative_body_clearance_delta, -9999.0),
            self._finite_or_default(candidate.relative_total_clearance_delta, -9999.0),
            self._finite_or_default(candidate.effective_total_clearance, -9999.0),
        )

    def _candidate_summaries(
        self,
        candidates: tuple[TrajectoryCandidate, ...],
        normal_candidates: tuple[TrajectoryCandidate, ...],
    ) -> dict[str, object]:
        best_normal = self._best_relative_baseline(normal_candidates)
        expanded = [candidate for candidate in candidates if candidate.from_expanded_generation]
        open_arc = [candidate for candidate in candidates if candidate.from_open_arc_generation]
        expanded_best = max(expanded, key=self._promotion_sort_key) if expanded else None
        open_arc_best = max(open_arc, key=self._promotion_sort_key) if open_arc else None
        return {
            "expanded_best_bucket": expanded_best.pressure_escape_bucket if expanded_best else None,
            "expanded_best_near_term_body_delta": expanded_best.near_term_body_clearance_delta if expanded_best else None,
            "expanded_best_near_term_total_delta": expanded_best.near_term_total_clearance_delta if expanded_best else None,
            "expanded_best_relative_body_delta": expanded_best.relative_body_clearance_delta if expanded_best else None,
            "expanded_best_relative_total_delta": expanded_best.relative_total_clearance_delta if expanded_best else None,
            "best_normal_bucket": best_normal.pressure_escape_bucket if best_normal else None,
            "best_normal_near_term_body_delta": best_normal.near_term_body_clearance_delta if best_normal else None,
            "best_normal_near_term_total_delta": best_normal.near_term_total_clearance_delta if best_normal else None,
            "open_arc_candidate_bucket": open_arc_best.pressure_escape_bucket if open_arc_best else None,
            "open_arc_candidate_score": open_arc_best.total_score if open_arc_best else None,
            "open_arc_candidate_near_term_body_delta": open_arc_best.near_term_body_clearance_delta if open_arc_best else None,
            "open_arc_candidate_near_term_total_delta": open_arc_best.near_term_total_clearance_delta if open_arc_best else None,
            "open_arc_candidate_relative_body_delta": open_arc_best.relative_body_clearance_delta if open_arc_best else None,
            "open_arc_candidate_relative_total_delta": open_arc_best.relative_total_clearance_delta if open_arc_best else None,
        }

    def _trajectory_candidate(
        self,
        perception_state,
        intent: IntentContext,
        candidate: CandidateGeometry,
        samples: tuple[TrajectorySample, ...],
        *,
        movement_heading: float | None = None,
        observed_movement_heading: float | None = None,
        scoring_pressure_level: str | None = None,
        pre_caution_squeeze_active: bool = False,
        candidate_source: str = "normal",
    ) -> TrajectoryCandidate:
        min_total = candidate.swept_min_total_clearance
        min_body = candidate.swept_min_body_clearance
        min_head = candidate.swept_min_head_clearance
        min_boundary = candidate.swept_min_boundary_clearance
        effective = self._effective_clearance(perception_state, candidate)
        min_total = effective["total"]
        min_body = effective["body"]
        min_head = effective["head"]
        min_boundary = effective["boundary"]
        collision_imminent = (
            candidate.swept_collision_imminent
            or self._less_than(min_body, 0.0)
            or self._less_than(min_head, 0.0)
            or self._less_than(min_total, 0.0)
        )
        trend = candidate.swept_clearance_trend
        rejection_reason = self._rejection_reason(perception_state, candidate, effective, collision_imminent)
        survival_score = (
            self._normalized_clearance(min_total) * self.W_TOTAL_CLEARANCE
            + self._normalized_clearance(min_body) * self.W_BODY_CLEARANCE
            + self._normalized_clearance(min_head) * self.W_HEAD_CLEARANCE
            + self._normalized_boundary(min_boundary) * self.W_BOUNDARY_CLEARANCE
            + self._normalized_clearance(trend) * self.W_CLEARANCE_TREND
        )
        survival_score -= self._danger_buffer_penalty(min_body, min_head, min_total)
        if collision_imminent:
            survival_score -= self.COLLISION_PENALTY
        if self._less_than(min_total, -perception_state.my_radius):
            survival_score -= self.DEEP_NEGATIVE_PENALTY
        public_pressure_level = self._clearance_pressure_level(min_body, min_head)
        active_pressure_level = self._stronger_pressure_level(
            public_pressure_level,
            scoring_pressure_level,
        )
        reachability = self._reachability_metrics(
            perception_state,
            candidate.heading,
            movement_heading,
            active_pressure_level,
        )
        survival_score -= reachability["turn_lag_penalty"]
        enemy_intent = self._enemy_head_intercept_metrics(perception_state, samples, candidate.heading)
        survival_score -= enemy_intent["penalty"]
        pressure_bucket = self._pressure_escape_metrics(
            samples,
            pressure_level=active_pressure_level,
            effective_source=effective["source"],
            reachable=reachability["reachable"],
            enemy_head_intercept_risk=enemy_intent["risk"],
        )
        survival_score += pressure_bucket["score"]
        intent_score = self._intent_score(perception_state, intent, candidate)
        if active_pressure_level in {"caution", "danger", "collision"} and (
            self._body_pressure_source(effective["source"])
            or self._raw_hazard_active(perception_state)
        ):
            intent_score *= 0.2
        turn_cost_score = -abs(
            LiveGeometryAnalyzer.normalize_angle(candidate.heading - reachability["movement_heading"])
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
            collision_imminent=collision_imminent,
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
            effective_body_clearance=min_body,
            effective_head_clearance=min_head,
            effective_boundary_clearance=min_boundary,
            effective_total_clearance=min_total,
            clearance_model_delta=effective["delta"],
            legacy_body_clearance_used=bool(effective["legacy_body_used"]),
            legacy_head_clearance_used=bool(effective["legacy_head_used"]),
            effective_clearance_source=effective["source"],
            clearance_pressure_level=public_pressure_level,
            observed_movement_heading=observed_movement_heading,
            turn_limited_heading=reachability["turn_limited_heading"],
            effective_command_heading=reachability["turn_limited_heading"],
            heading_error_from_observed=(
                reachability["heading_error_from_movement"]
                if isinstance(observed_movement_heading, (int, float))
                else None
            ),
            heading_error_from_current=reachability["heading_error_from_current"],
            max_reachable_turn=reachability["max_reachable_turn"],
            reachable_within_horizon=reachability["reachable"],
            turn_lag_penalty=reachability["turn_lag_penalty"],
            turn_lag_pressure=reachability["turn_lag_pressure"],
            enemy_head_intercept_risk=enemy_intent["risk"],
            enemy_head_intercept_penalty=enemy_intent["penalty"],
            enemy_head_intercept_count=enemy_intent["intercept_count"],
            enemy_head_closing_count=enemy_intent["closing_count"],
            max_enemy_turn_intent_angle=enemy_intent["max_turn_intent_angle"],
            enemy_prediction_source=enemy_intent["prediction_source"],
            pressure_escape_bucket=pressure_bucket["bucket"],
            pressure_escape_score=pressure_bucket["score"],
            near_term_body_clearance_delta=pressure_bucket["body_delta"],
            near_term_total_clearance_delta=pressure_bucket["total_delta"],
            candidate_source=candidate_source,
            from_expanded_generation=candidate_source != "normal",
            from_open_arc_generation=candidate_source == "open_arc",
        )

    @classmethod
    def enemy_intent_features(cls, perception_state, enemy) -> dict[str, object]:
        speed = max(0.0, float(enemy.speed))
        heading = LiveGeometryAnalyzer.normalize_angle(float(enemy.heading))
        wanted_heading = heading if enemy.wanted_heading is None else float(enemy.wanted_heading)
        turn_delta = LiveGeometryAnalyzer.normalize_angle(wanted_heading - heading)
        prediction_heading = LiveGeometryAnalyzer.normalize_angle(
            heading + turn_delta * Config.ENEMY_WANG_BLEND
        )
        current_velocity_x = math.cos(heading) * speed
        current_velocity_y = math.sin(heading) * speed
        intended_velocity_x = math.cos(prediction_heading) * speed
        intended_velocity_y = math.sin(prediction_heading) * speed
        self_velocity_x = math.cos(perception_state.my_angle) * max(0.0, perception_state.my_speed)
        self_velocity_y = math.sin(perception_state.my_angle) * max(0.0, perception_state.my_speed)
        relative_velocity_x = intended_velocity_x - self_velocity_x
        relative_velocity_y = intended_velocity_y - self_velocity_y
        relative_speed = math.hypot(relative_velocity_x, relative_velocity_y)
        danger_radius = (
            perception_state.my_radius
            + enemy.radius
            + cls.ENEMY_INTENT_SAFETY_MARGIN
            + relative_speed * cls.ENEMY_INTENT_LOOKAHEAD_TIME
            + abs(turn_delta) * cls.ENEMY_TURN_UNCERTAINTY_MARGIN
        )
        return {
            "enemy_current_velocity_x": current_velocity_x,
            "enemy_current_velocity_y": current_velocity_y,
            "enemy_intended_velocity_x": intended_velocity_x,
            "enemy_intended_velocity_y": intended_velocity_y,
            "enemy_turn_intent_angle": abs(turn_delta),
            "enemy_turn_intent_direction": 0 if turn_delta == 0.0 else (1 if turn_delta > 0.0 else -1),
            "enemy_prediction_heading": prediction_heading,
            "enemy_relative_speed_to_self": relative_speed,
            "enemy_head_dynamic_danger_radius": danger_radius,
            "enemy_prediction_source": "ang_wang_speed",
        }

    def _enemy_head_intercept_metrics(
        self,
        perception_state,
        samples: tuple[TrajectorySample, ...],
        candidate_heading: float,
    ) -> dict[str, object]:
        if not perception_state.visible_snakes or not samples:
            return {
                "risk": 0.0,
                "penalty": 0.0,
                "intercept_count": 0,
                "closing_count": 0,
                "max_turn_intent_angle": 0.0,
                "prediction_source": None,
            }
        max_risk = 0.0
        intercept_count = 0
        closing_count = 0
        max_turn_intent_angle = 0.0
        for enemy in perception_state.visible_snakes:
            features = self.enemy_intent_features(perception_state, enemy)
            max_turn_intent_angle = max(
                max_turn_intent_angle,
                float(features["enemy_turn_intent_angle"]),
            )
            enemy_vx = float(features["enemy_intended_velocity_x"])
            enemy_vy = float(features["enemy_intended_velocity_y"])
            danger_radius = float(features["enemy_head_dynamic_danger_radius"])
            initial_rel_x = enemy.head.x - perception_state.my_head.x
            initial_rel_y = enemy.head.y - perception_state.my_head.y
            self_vx = math.cos(candidate_heading) * max(0.0, perception_state.my_speed)
            self_vy = math.sin(candidate_heading) * max(0.0, perception_state.my_speed)
            relative_vx = enemy_vx - self_vx
            relative_vy = enemy_vy - self_vy
            closing = initial_rel_x * relative_vx + initial_rel_y * relative_vy < 0.0
            if closing:
                closing_count += 1
            enemy_risk = 0.0
            for sample in samples:
                enemy_x = enemy.head.x + enemy_vx * sample.elapsed
                enemy_y = enemy.head.y + enemy_vy * sample.elapsed
                clearance = math.hypot(enemy_x - sample.x, enemy_y - sample.y) - danger_radius
                if clearance < 0.0:
                    enemy_risk = max(enemy_risk, min(3.0, -clearance / max(1.0, danger_radius)))
            if enemy_risk > 0.0:
                enemy_risk *= 1.35 if closing else 0.35
                intercept_count += 1
                max_risk = max(max_risk, enemy_risk)
        return {
            "risk": max_risk,
            "penalty": max_risk * self.W_ENEMY_HEAD_INTERCEPT,
            "intercept_count": intercept_count,
            "closing_count": closing_count,
            "max_turn_intent_angle": max_turn_intent_angle,
            "prediction_source": "ang_wang_speed",
        }

    def _pressure_escape_metrics(
        self,
        samples: tuple[TrajectorySample, ...],
        *,
        pressure_level: str,
        effective_source: object,
        reachable: bool | None,
        enemy_head_intercept_risk: float,
    ) -> dict[str, object]:
        body_delta = self._near_term_delta(samples, "body_clearance")
        total_delta = self._near_term_delta(samples, "min_clearance")
        bucket = self._pressure_escape_bucket(
            body_delta,
            total_delta,
            reachable=reachable,
            enemy_head_intercept_risk=enemy_head_intercept_risk,
        )
        score = 0.0
        if pressure_level in {"caution", "danger", "collision"} and self._body_pressure_source(effective_source):
            bucket_value = {
                "worsening": -1.2,
                "flat": -0.25,
                "improving": 0.55,
                "strong_escape": 1.15,
            }[bucket]
            pressure_weight = {
                "caution": self.W_PRESSURE_ESCAPE_CAUTION,
                "danger": self.W_PRESSURE_ESCAPE_DANGER,
                "collision": self.W_PRESSURE_ESCAPE_COLLISION,
            }.get(pressure_level, 0.0)
            score = bucket_value * pressure_weight
            if pressure_level in {"danger", "collision"} and bucket in {"flat", "worsening"}:
                score -= pressure_weight * 0.75
        return {
            "bucket": bucket,
            "score": score,
            "body_delta": body_delta,
            "total_delta": total_delta,
        }

    def _pre_caution_squeeze_context(
        self,
        pressure_level: str,
        selected: TrajectoryCandidate,
        candidates: tuple[TrajectoryCandidate, ...],
    ) -> dict[str, object]:
        if pressure_level != "safe":
            self._pre_caution_negative_body_delta_frames = 0
            self._pre_caution_negative_total_delta_frames = 0
            return {
                "active": False,
                "reason": None,
                "body_frames": 0,
                "total_frames": 0,
                "collapse_rate": None,
            }
        body_delta = selected.near_term_body_clearance_delta
        total_delta = selected.near_term_total_clearance_delta
        if self._less_or_equal(body_delta, self.PRE_CAUTION_NEGATIVE_BODY_DELTA):
            self._pre_caution_negative_body_delta_frames += 1
        else:
            self._pre_caution_negative_body_delta_frames = 0
        if self._less_or_equal(total_delta, self.PRE_CAUTION_NEGATIVE_TOTAL_DELTA):
            self._pre_caution_negative_total_delta_frames += 1
        else:
            self._pre_caution_negative_total_delta_frames = 0

        collapse_values = [
            float(value)
            for value in (body_delta, total_delta)
            if isinstance(value, (int, float)) and math.isfinite(float(value))
        ]
        collapse_rate = min(collapse_values) if collapse_values else None
        effective_total = selected.effective_total_clearance
        body_escape_count = self._body_escape_candidate_count(candidates)
        strong_escape_count = self._strong_escape_candidate_count(candidates)
        active = (
            self._pre_caution_negative_body_delta_frames >= self.PRE_CAUTION_CONSECUTIVE_FRAMES
            and isinstance(effective_total, (int, float))
            and self.PRE_CAUTION_EFFECTIVE_TOTAL_MIN <= effective_total <= self.PRE_CAUTION_EFFECTIVE_TOTAL_MAX
            and (
                selected.pressure_escape_bucket == "worsening"
                or body_escape_count == 0
                or strong_escape_count == 0
            )
        )
        reason = None
        if active:
            reason = "safe_body_clearance_collapsing"
            if body_escape_count == 0:
                reason = "safe_body_clearance_collapsing_no_escape_candidates"
            elif strong_escape_count == 0:
                reason = "safe_body_clearance_collapsing_no_strong_escape"
        return {
            "active": active,
            "reason": reason,
            "body_frames": self._pre_caution_negative_body_delta_frames,
            "total_frames": self._pre_caution_negative_total_delta_frames,
            "collapse_rate": collapse_rate,
        }

    def _should_expand_escape_generation(
        self,
        candidates: tuple[TrajectoryCandidate, ...],
        *,
        pre_caution_active: bool,
        pressure_level: str,
    ) -> bool:
        if not candidates:
            return False
        under_pressure = pre_caution_active or pressure_level in {"caution", "danger", "collision"}
        if not under_pressure:
            under_pressure = any(
                candidate.clearance_pressure_level in {"caution", "danger", "collision"}
                for candidate in candidates
            )
        if not under_pressure:
            return False
        body_escape_count = self._body_escape_candidate_count(candidates)
        strong_escape_count = self._strong_escape_candidate_count(candidates)
        all_flat_or_worse = all(
            candidate.pressure_escape_bucket in {"worsening", "flat"}
            for candidate in candidates
        )
        return body_escape_count == 0 or strong_escape_count == 0 or all_flat_or_worse

    def _escape_generation_reason(
        self,
        candidates: tuple[TrajectoryCandidate, ...],
        *,
        pre_caution_active: bool,
        pressure_level: str,
    ) -> str:
        body_escape_count = self._body_escape_candidate_count(candidates)
        strong_escape_count = self._strong_escape_candidate_count(candidates)
        if pre_caution_active:
            return "pre_caution_squeeze"
        candidate_pressure = self._strongest_candidate_pressure(candidates)
        effective_pressure = self._stronger_pressure_level(pressure_level, candidate_pressure)
        if body_escape_count == 0:
            return f"{effective_pressure}_no_body_escape_candidates"
        if strong_escape_count == 0:
            return f"{effective_pressure}_no_strong_escape_candidates"
        return f"{effective_pressure}_flat_or_worsening_candidates"

    @classmethod
    def _strongest_candidate_pressure(cls, candidates: tuple[TrajectoryCandidate, ...]) -> str:
        strongest = "safe"
        for candidate in candidates:
            strongest = cls._stronger_pressure_level(strongest, candidate.clearance_pressure_level)
        return strongest

    @classmethod
    def _body_escape_candidate_count(cls, candidates: tuple[TrajectoryCandidate, ...]) -> int:
        return sum(
            1
            for candidate in candidates
            if candidate.pressure_escape_bucket in {"improving", "strong_escape"}
        )

    @classmethod
    def _strong_escape_candidate_count(cls, candidates: tuple[TrajectoryCandidate, ...]) -> int:
        return sum(
            1
            for candidate in candidates
            if candidate.pressure_escape_bucket == "strong_escape"
        )

    def _expanded_escape_headings(
        self,
        perception_state,
        intent: IntentContext,
        *,
        movement_heading: float,
        previous_selected_heading: float | None,
        largest_open_arc,
        normal_headings: list[float],
    ) -> list[float]:
        headings = list(normal_headings)
        offsets = [
            math.radians(degrees)
            for degrees in (10, 20, 30, 45, 60, 90)
        ]
        centers = [movement_heading, perception_state.my_angle]
        if isinstance(previous_selected_heading, (int, float)):
            centers.append(float(previous_selected_heading))
        if intent.target_x is not None and intent.target_y is not None:
            centers.append(math.atan2(
                intent.target_y - perception_state.my_head.y,
                intent.target_x - perception_state.my_head.x,
            ))
        for center in centers:
            headings.append(center)
            for offset in offsets:
                headings.append(LiveGeometryAnalyzer.normalize_angle(center + offset))
                headings.append(LiveGeometryAnalyzer.normalize_angle(center - offset))

        if largest_open_arc.center_heading is not None:
            headings.append(largest_open_arc.center_heading)
            for degrees in (10, 20, 30, 45):
                offset = math.radians(degrees)
                headings.append(LiveGeometryAnalyzer.normalize_angle(largest_open_arc.center_heading + offset))
                headings.append(LiveGeometryAnalyzer.normalize_angle(largest_open_arc.center_heading - offset))

        body_pressure_heading = self._nearest_body_pressure_heading(perception_state)
        if body_pressure_heading is not None:
            away = LiveGeometryAnalyzer.normalize_angle(body_pressure_heading + math.pi)
            headings.append(away)
            for degrees in (10, 20, 30, 45):
                offset = math.radians(degrees)
                headings.append(LiveGeometryAnalyzer.normalize_angle(away + offset))
                headings.append(LiveGeometryAnalyzer.normalize_angle(away - offset))

        headings.extend(index * math.tau / (self.SAMPLE_COUNT * 2) for index in range(self.SAMPLE_COUNT * 2))
        return headings

    @staticmethod
    def _nearest_body_pressure_heading(perception_state) -> float | None:
        if not perception_state.visible_obstacles:
            return None
        nearest = min(
            perception_state.visible_obstacles,
            key=lambda obstacle: obstacle.distance - (perception_state.my_radius + obstacle.radius),
        )
        return math.atan2(
            nearest.pos.y - perception_state.my_head.y,
            nearest.pos.x - perception_state.my_head.x,
        )

    @classmethod
    def _pressure_escape_bucket(
        cls,
        body_delta: float | None,
        total_delta: float | None,
        *,
        reachable: bool | None,
        enemy_head_intercept_risk: float,
    ) -> str:
        deltas = [
            float(value)
            for value in (body_delta, total_delta)
            if isinstance(value, (int, float)) and math.isfinite(float(value))
        ]
        if not deltas:
            return "flat"
        near_term = min(deltas)
        best = max(deltas)
        if near_term < -cls.NEAR_TERM_FLAT_DELTA:
            return "worsening"
        if (
            reachable is True
            and near_term >= cls.NEAR_TERM_STRONG_ESCAPE_DELTA
            and enemy_head_intercept_risk < 0.5
        ):
            return "strong_escape"
        if best > cls.NEAR_TERM_FLAT_DELTA:
            return "improving"
        return "flat"

    @staticmethod
    def _near_term_delta(samples: tuple[TrajectorySample, ...], attr: str) -> float | None:
        if len(samples) < 2:
            return None
        current = getattr(samples[0], attr)
        if not isinstance(current, (int, float)):
            return None
        future_values = [
            getattr(sample, attr)
            for sample in samples[1:3]
            if isinstance(getattr(sample, attr), (int, float))
        ]
        if not future_values:
            return None
        return max(future_values) - float(current)

    @staticmethod
    def _body_pressure_source(source: object) -> bool:
        return isinstance(source, str) and "body" in source

    @staticmethod
    def _stronger_pressure_level(left: str | None, right: str | None) -> str:
        ranks = {
            "safe": 0,
            "caution": 1,
            "danger": 2,
            "collision": 3,
        }
        left_level = left if left in ranks else "safe"
        right_level = right if right in ranks else "safe"
        return left_level if ranks[left_level] >= ranks[right_level] else right_level

    @staticmethod
    def _pressure_escape_bucket_rank(bucket: str) -> int:
        return {
            "worsening": 0,
            "flat": 1,
            "improving": 2,
            "strong_escape": 3,
        }.get(bucket, 1)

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

    def _rejection_reason(
        self,
        perception_state,
        candidate: CandidateGeometry,
        effective: dict[str, object],
        collision_imminent: bool,
    ) -> str | None:
        body_clearance = effective["body"]
        head_clearance = effective["head"]
        total_clearance = effective["total"]
        boundary_clearance = effective["boundary"]
        if collision_imminent:
            return "collision_imminent"
        if self._less_than(total_clearance, -perception_state.my_radius):
            return "deep_negative_effective_clearance"
        if self._less_than(boundary_clearance, 0.0):
            return "boundary_suicide"
        return None

    def _least_bad_sort_key(self, candidate: TrajectoryCandidate) -> tuple[float, float, float, float, float, float, float, float, float, float, float, float, float]:
        return (
            -self._finite_or_default(candidate.min_total_clearance, -9999.0),
            candidate.reachable_within_horizon is False,
            candidate.turn_lag_penalty,
            -self._pressure_escape_bucket_rank(candidate.pressure_escape_bucket),
            -(1.0 if candidate.relative_escape else 0.0),
            -self._finite_or_default(candidate.relative_body_clearance_delta, -9999.0),
            -self._finite_or_default(candidate.relative_total_clearance_delta, -9999.0),
            -self._finite_or_default(candidate.near_term_body_clearance_delta, -9999.0),
            -self._finite_or_default(candidate.near_term_total_clearance_delta, -9999.0),
            -self._finite_or_default(candidate.clearance_trend, -9999.0),
            -self._finite_or_default(candidate.min_body_clearance, -9999.0),
            -self._finite_or_default(candidate.min_head_clearance, -9999.0),
            -candidate.turn_cost_score,
        )

    def _suppress_heading_flip(
        self,
        selected: TrajectoryCandidate,
        ranked: list[TrajectoryCandidate],
        previous_selected_heading: float | None,
    ) -> tuple[TrajectoryCandidate, bool, str | None]:
        if not isinstance(previous_selected_heading, (int, float)):
            return selected, False, None
        if selected.clearance_pressure_level not in {"danger", "collision"}:
            return selected, False, None
        selected_delta = abs(
            LiveGeometryAnalyzer.normalize_angle(selected.heading - previous_selected_heading)
        )
        if selected_delta < self.HEADING_FLIP_SUPPRESS_THRESHOLD:
            return selected, False, None
        selected_clearance = self._finite_or_default(selected.min_total_clearance, -9999.0)
        for candidate in ranked:
            if candidate is selected:
                continue
            if selected.rejection_reason is None and candidate.rejection_reason is not None:
                continue
            delta = abs(LiveGeometryAnalyzer.normalize_angle(candidate.heading - previous_selected_heading))
            if delta >= self.HEADING_FLIP_SUPPRESS_THRESHOLD:
                continue
            candidate_clearance = self._finite_or_default(candidate.min_total_clearance, -9999.0)
            if candidate_clearance < selected_clearance - self.HEADING_FLIP_MATERIAL_CLEARANCE_DELTA:
                continue
            if (
                candidate.reachable_within_horizon is False
                and selected.reachable_within_horizon is True
            ):
                continue
            return candidate, True, "danger_pressure_heading_flip_suppressed"
        return selected, False, None

    def _reachability_metrics(
        self,
        perception_state,
        target_heading: float,
        movement_heading: float | None,
        pressure_level: str,
    ) -> dict[str, object]:
        start_heading = self._movement_heading_or_current(perception_state, movement_heading)
        max_turn = self._max_reachable_turn()
        delta = LiveGeometryAnalyzer.normalize_angle(target_heading - start_heading)
        clamped_delta = max(-max_turn, min(max_turn, delta))
        error_from_movement = abs(delta)
        error_from_current = abs(
            LiveGeometryAnalyzer.normalize_angle(target_heading - perception_state.my_angle)
        )
        reachable = error_from_movement <= max_turn
        excess_turn = max(0.0, error_from_movement - max_turn)
        pressure_weight = {
            "collision": self.W_TURN_LAG_COLLISION,
            "danger": self.W_TURN_LAG_DANGER,
            "caution": self.W_TURN_LAG_CAUTION,
            "safe": self.W_TURN_LAG_SAFE,
        }.get(pressure_level, self.W_TURN_LAG_SAFE)
        return {
            "movement_heading": start_heading,
            "turn_limited_heading": LiveGeometryAnalyzer.normalize_angle(start_heading + clamped_delta),
            "heading_error_from_movement": error_from_movement,
            "heading_error_from_current": error_from_current,
            "max_reachable_turn": max_turn,
            "reachable": reachable,
            "turn_lag_penalty": excess_turn * pressure_weight,
            "turn_lag_pressure": self._turn_lag_pressure(target_heading, start_heading),
        }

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

    @classmethod
    def _max_reachable_turn(cls) -> float:
        return LiveGeometryAnalyzer.MAX_TURN_RADIANS_PER_SAMPLE * cls.REACHABILITY_HORIZON_SAMPLES

    @staticmethod
    def _movement_heading_or_current(perception_state, movement_heading: float | None) -> float:
        if isinstance(movement_heading, (int, float)) and math.isfinite(float(movement_heading)):
            return LiveGeometryAnalyzer.normalize_angle(float(movement_heading))
        return perception_state.my_angle

    def _current_clearance_pressure_level(self, perception_state) -> str:
        return self._stronger_pressure_level(
            self._model_clearance_pressure_level(perception_state),
            self._raw_hazard_pressure_level(getattr(perception_state, "raw_hazard", {}) or {}),
        )

    def _model_clearance_pressure_level(self, perception_state) -> str:
        return self._clearance_pressure_level(
            self._nearest_body_clearance(perception_state),
            self._nearest_head_clearance(perception_state),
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
            effective_boundary_clearance=perception_state.boundary_distance,
            effective_total_clearance=perception_state.boundary_distance,
        )

    @classmethod
    def _effective_clearance(cls, perception_state, candidate: CandidateGeometry) -> dict[str, object]:
        legacy_body = cls._nearest_body_clearance(perception_state)
        legacy_head = cls._nearest_head_clearance(perception_state)
        raw_hazard = getattr(perception_state, "raw_hazard", {}) or {}
        body_values = {
            "legacy_body": legacy_body,
            "raw_hazard_body": cls._raw_hazard_body_clearance(raw_hazard),
            "current_scale_body": candidate.current_body_clearance,
            "swept_body": candidate.swept_min_body_clearance,
        }
        head_values = {
            "legacy_head": legacy_head,
            "raw_hazard_head": cls._raw_hazard_head_clearance(raw_hazard),
            "current_scale_head": candidate.current_head_clearance,
            "swept_head": candidate.swept_min_head_clearance,
        }
        boundary_values = {
            "current_boundary": candidate.current_boundary_clearance,
            "swept_boundary": candidate.swept_min_boundary_clearance,
        }
        body_source, body = cls._strictest_source(body_values)
        head_source, head = cls._strictest_source(head_values)
        boundary_source, boundary = cls._strictest_source(boundary_values)
        total_source, total = cls._strictest_source({
            "effective_body": body,
            "effective_head": head,
            "effective_boundary": boundary,
        })
        swept_total = candidate.swept_min_total_clearance
        delta = (
            total - swept_total
            if isinstance(total, (int, float)) and isinstance(swept_total, (int, float))
            else None
        )
        source = total_source
        if total_source == "effective_body":
            source = body_source
        elif total_source == "effective_head":
            source = head_source
        elif total_source == "effective_boundary":
            source = boundary_source
        return {
            "body": body,
            "head": head,
            "boundary": boundary,
            "total": total,
            "delta": delta,
            "legacy_body_used": body_source == "legacy_body",
            "legacy_head_used": head_source == "legacy_head",
            "source": source,
        }

    @classmethod
    def _raw_hazard_active(cls, perception_state) -> bool:
        return cls._raw_hazard_active_dict(getattr(perception_state, "raw_hazard", {}) or {})

    @staticmethod
    def _raw_hazard_active_dict(raw_hazard: dict[str, object]) -> bool:
        if raw_hazard.get("raw_hazard_active") is True or raw_hazard.get("active") is True:
            return True
        if raw_hazard.get("raw_hazard_uncertainty") is True or raw_hazard.get("uncertainty") is True:
            return True
        return (raw_hazard.get("raw_hazard_pressure_level") or raw_hazard.get("pressure_level")) in {
            "caution",
            "danger",
            "collision",
        }

    @staticmethod
    def _raw_hazard_pressure_level(raw_hazard: dict[str, object]) -> str:
        pressure = raw_hazard.get("raw_hazard_pressure_level") or raw_hazard.get("pressure_level")
        return pressure if pressure in {"safe", "caution", "danger", "collision"} else "safe"

    @staticmethod
    def _raw_hazard_body_clearance(raw_hazard: dict[str, object]) -> float | None:
        for key in ("nearest_raw_enemy_body_clearance", "body_clearance"):
            value = raw_hazard.get(key)
            if isinstance(value, (int, float)) and math.isfinite(float(value)):
                return float(value)
        return None

    @staticmethod
    def _raw_hazard_head_clearance(raw_hazard: dict[str, object]) -> float | None:
        for key in ("nearest_raw_enemy_head_clearance", "head_clearance"):
            value = raw_hazard.get(key)
            if isinstance(value, (int, float)) and math.isfinite(float(value)):
                return float(value)
        return None

    @staticmethod
    def _strictest_source(values: dict[str, float | None]) -> tuple[str | None, float | None]:
        finite = [
            (source, float(value))
            for source, value in values.items()
            if isinstance(value, (int, float)) and math.isfinite(float(value))
        ]
        if not finite:
            return None, None
        return min(finite, key=lambda item: item[1])

    @classmethod
    def _clearance_pressure_level(
        cls,
        body_clearance: float | None,
        head_clearance: float | None,
    ) -> str:
        if cls._less_than(body_clearance, 0.0) or cls._less_than(head_clearance, 0.0):
            return "collision"
        if cls._less_or_equal(body_clearance, cls.BODY_DANGER_CLEARANCE) or cls._less_or_equal(
            head_clearance,
            cls.HEAD_DANGER_CLEARANCE,
        ):
            return "danger"
        if cls._less_or_equal(body_clearance, cls.BODY_CAUTION_CLEARANCE) or cls._less_or_equal(
            head_clearance,
            cls.HEAD_CAUTION_CLEARANCE,
        ):
            return "caution"
        return "safe"

    @staticmethod
    def _less_than(value: float | None, threshold: float) -> bool:
        return isinstance(value, (int, float)) and value < threshold

    @staticmethod
    def _less_or_equal(value: float | None, threshold: float) -> bool:
        return isinstance(value, (int, float)) and value <= threshold

    @staticmethod
    def _heading_error(selected_heading: float, observed_heading: float | None) -> float | None:
        if not isinstance(observed_heading, (int, float)):
            return None
        return abs(LiveGeometryAnalyzer.normalize_angle(selected_heading - float(observed_heading)))

    @classmethod
    def _selected_heading_reachable(
        cls,
        selected_heading: float,
        observed_heading: float | None,
    ) -> bool | None:
        error = cls._heading_error(selected_heading, observed_heading)
        if error is None:
            return None
        return error <= LiveGeometryAnalyzer.MAX_TURN_RADIANS_PER_SAMPLE * 2.0

    @classmethod
    def _turn_lag_pressure(
        cls,
        selected_heading: float,
        observed_heading: float | None,
    ) -> str | None:
        error = cls._heading_error(selected_heading, observed_heading)
        if error is None:
            return None
        if error >= math.pi / 2:
            return "danger"
        if error >= math.pi / 4:
            return "caution"
        return "safe"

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
