from __future__ import annotations

from dataclasses import dataclass
import math

from sandbox.bot.live_geometry import CandidateGeometry, LiveGeometryAnalyzer
from sandbox.config import Config


PRESSURE_RANK = {"safe": 0, "caution": 1, "danger": 2, "collision": 3}


@dataclass(frozen=True)
class SurvivalCandidate:
    heading: float
    source: str
    reachable: bool
    turn_lag: float
    min_raw_body_clearance: float | None
    min_raw_head_clearance: float | None
    min_perceived_body_clearance: float | None
    min_perceived_head_clearance: float | None
    min_boundary_clearance: float | None
    min_selected_clearance: float | None
    open_space_score: float
    trap_risk_score: float
    head_intercept_risk: float
    collision_imminent: bool
    rejection_reason: str | None
    food_score: float
    score: float
    geometry: CandidateGeometry


@dataclass(frozen=True)
class SurvivalDecision:
    heading: float
    boost: bool
    selected: SurvivalCandidate
    candidates: tuple[SurvivalCandidate, ...]
    top_candidates: tuple[SurvivalCandidate, ...]
    pressure_level: str
    panic_mode: bool
    open_space_heading: float | None
    raw_hazard_active: bool
    raw_hazard_pressure_level: str
    model_safe_but_raw_danger: bool
    nearest_raw_body_clearance: float | None
    nearest_raw_head_clearance: float | None
    nearest_perceived_body_clearance: float | None
    nearest_perceived_head_clearance: float | None
    food_score_applied: float
    boost_reason: str


class SurvivalKernel:
    """Deterministic survival-first live heading authority."""

    NORMAL_CANDIDATES = 48
    PRESSURE_CANDIDATES = 96
    PANIC_CANDIDATES = 144
    TOP_CANDIDATES = 5
    REACHABILITY_SECONDS = 0.5
    BODY_DANGER_CLEARANCE = 30.0
    HEAD_DANGER_CLEARANCE = 50.0
    BOUNDARY_DANGER_CLEARANCE = 40.0
    COMFORT_CLEARANCE = 180.0
    FOOD_WEIGHT = 18.0

    def __init__(self, analyzer: LiveGeometryAnalyzer | None = None):
        self.analyzer = analyzer or LiveGeometryAnalyzer()

    def decide(
        self,
        perception_state,
        *,
        observed_movement_heading: float | None = None,
        previous_selected_heading: float | None = None,
    ) -> SurvivalDecision:
        raw = getattr(perception_state, "raw_hazard", {}) or {}
        raw_pressure = self._raw_pressure_level(raw)
        raw_active = self._raw_hazard_active(raw)
        model_pressure = self._model_pressure_level(perception_state)
        pressure = self._stronger_pressure(model_pressure, raw_pressure)
        model_safe_but_raw_danger = model_pressure == "safe" and raw_pressure != "safe"
        start_heading = self._movement_heading_or_current(perception_state, observed_movement_heading)

        headings = self.candidate_headings(
            perception_state,
            pressure_level=pressure,
            start_heading=start_heading,
            previous_selected_heading=previous_selected_heading,
            minimum_count=self.PRESSURE_CANDIDATES if pressure != "safe" else self.NORMAL_CANDIDATES,
        )
        analysis = self.analyzer.analyze(perception_state, headings, start_heading=start_heading)
        candidates = self._candidates(
            perception_state,
            analysis.candidate_geometry,
            start_heading=start_heading,
            pressure_level=pressure,
            raw=raw,
            raw_active=raw_active,
        )
        safe_candidates = [candidate for candidate in candidates if candidate.rejection_reason is None]
        panic_mode = False
        if not safe_candidates:
            panic_mode = True
            panic_headings = self.candidate_headings(
                perception_state,
                pressure_level="collision",
                start_heading=start_heading,
                previous_selected_heading=previous_selected_heading,
                minimum_count=self.PANIC_CANDIDATES,
                base_open_heading=analysis.largest_open_arc.center_heading,
            )
            panic_analysis = self.analyzer.analyze(
                perception_state,
                panic_headings,
                start_heading=start_heading,
            )
            candidates = self._candidates(
                perception_state,
                panic_analysis.candidate_geometry,
                start_heading=start_heading,
                pressure_level="collision",
                raw=raw,
                raw_active=raw_active,
            )
            safe_candidates = [
                candidate for candidate in candidates if candidate.rejection_reason is None
            ]
            analysis = panic_analysis

        ranked_pool = safe_candidates or list(candidates)
        selected = max(ranked_pool, key=self._selection_key)
        top = tuple(sorted(candidates, key=self._selection_key, reverse=True)[: self.TOP_CANDIDATES])
        return SurvivalDecision(
            heading=selected.heading,
            boost=False,
            selected=selected,
            candidates=tuple(candidates),
            top_candidates=top,
            pressure_level=pressure,
            panic_mode=panic_mode,
            open_space_heading=analysis.largest_open_arc.center_heading,
            raw_hazard_active=raw_active,
            raw_hazard_pressure_level=raw_pressure,
            model_safe_but_raw_danger=model_safe_but_raw_danger,
            nearest_raw_body_clearance=self._raw_body_clearance(raw),
            nearest_raw_head_clearance=self._raw_head_clearance(raw),
            nearest_perceived_body_clearance=self._nearest_body_clearance(perception_state),
            nearest_perceived_head_clearance=self._nearest_head_clearance(perception_state),
            food_score_applied=selected.food_score,
            boost_reason="disabled_survival_first",
        )

    def candidate_headings(
        self,
        perception_state,
        *,
        pressure_level: str,
        start_heading: float,
        previous_selected_heading: float | None,
        minimum_count: int,
        base_open_heading: float | None = None,
    ) -> tuple[float, ...]:
        headings: list[float] = [
            self._normalize(index * math.tau / minimum_count)
            for index in range(minimum_count)
        ]
        headings.extend([perception_state.my_angle, start_heading])
        if isinstance(previous_selected_heading, (int, float)):
            headings.append(float(previous_selected_heading))

        nearest = self._nearest_hazard_angle(perception_state)
        if nearest is not None:
            away = self._normalize(nearest + math.pi)
            headings.extend([away, self._normalize(away + math.pi / 2), self._normalize(away - math.pi / 2)])

        quick_analysis = self.analyzer.analyze(perception_state, headings, start_heading=start_heading)
        open_heading = base_open_heading or quick_analysis.largest_open_arc.center_heading
        if open_heading is not None:
            headings.extend([
                open_heading,
                self._normalize(open_heading + math.radians(12.0)),
                self._normalize(open_heading - math.radians(12.0)),
            ])
        if quick_analysis.radar_rays:
            best_ray = max(quick_analysis.radar_rays, key=lambda ray: ray.open_distance)
            headings.append(best_ray.heading)

        return tuple(LiveGeometryAnalyzer._unique_headings(headings))

    def telemetry(self, decision: SurvivalDecision) -> dict[str, object]:
        candidates = decision.candidates
        rejected_count = sum(1 for candidate in candidates if candidate.rejection_reason is not None)
        reachable_count = sum(1 for candidate in candidates if candidate.reachable)
        safe_count = len(candidates) - rejected_count
        selected = decision.selected
        return {
            "survival_kernel_enabled": True,
            "survival_kernel_selected": True,
            "survival_selected_heading": decision.heading,
            "survival_selected_source": selected.source,
            "survival_selected_reachable": selected.reachable,
            "survival_selected_rejection_reason": selected.rejection_reason,
            "survival_pressure_level": decision.pressure_level,
            "survival_candidate_count": len(candidates),
            "survival_reachable_candidate_count": reachable_count,
            "survival_rejected_candidate_count": rejected_count,
            "survival_safe_candidate_count": safe_count,
            "survival_panic_mode": decision.panic_mode,
            "survival_open_space_heading": decision.open_space_heading,
            "survival_raw_hazard_active": decision.raw_hazard_active,
            "survival_raw_hazard_pressure_level": decision.raw_hazard_pressure_level,
            "survival_model_safe_but_raw_danger": decision.model_safe_but_raw_danger,
            "survival_raw_body_clearance": decision.nearest_raw_body_clearance,
            "survival_raw_head_clearance": decision.nearest_raw_head_clearance,
            "survival_nearest_raw_body_clearance": decision.nearest_raw_body_clearance,
            "survival_nearest_raw_head_clearance": decision.nearest_raw_head_clearance,
            "survival_nearest_perceived_body_clearance": decision.nearest_perceived_body_clearance,
            "survival_nearest_perceived_head_clearance": decision.nearest_perceived_head_clearance,
            "survival_min_selected_clearance": selected.min_selected_clearance,
            "survival_selected_open_space_score": selected.open_space_score,
            "survival_selected_trap_risk": selected.trap_risk_score,
            "survival_selected_head_intercept_risk": selected.head_intercept_risk,
            "survival_food_score_applied": decision.food_score_applied,
            "survival_legacy_bypassed": True,
            "survival_boost_requested": False,
            "survival_boost_allowed": False,
            "survival_final_boost": False,
            "survival_boost_reason": decision.boost_reason,
            "survival_top_candidates": [
                self.compact_candidate(candidate) for candidate in decision.top_candidates
            ],
        }

    @staticmethod
    def compact_candidate(candidate: SurvivalCandidate) -> dict[str, object]:
        return {
            "heading": candidate.heading,
            "source": candidate.source,
            "reachable": candidate.reachable,
            "rejection_reason": candidate.rejection_reason,
            "min_clearance": candidate.min_selected_clearance,
            "body_clearance": candidate.min_perceived_body_clearance,
            "head_clearance": candidate.min_perceived_head_clearance,
            "boundary_clearance": candidate.min_boundary_clearance,
            "open_space_score": candidate.open_space_score,
            "trap_risk_score": candidate.trap_risk_score,
            "head_intercept_risk": candidate.head_intercept_risk,
            "food_score": candidate.food_score,
            "score": candidate.score,
        }

    def _candidates(
        self,
        perception_state,
        geometries: tuple[CandidateGeometry, ...],
        *,
        start_heading: float,
        pressure_level: str,
        raw: dict[str, object],
        raw_active: bool,
    ) -> tuple[SurvivalCandidate, ...]:
        return tuple(
            self._candidate(
                perception_state,
                geometry,
                start_heading=start_heading,
                pressure_level=pressure_level,
                raw=raw,
                raw_active=raw_active,
            )
            for geometry in geometries
        )

    def _candidate(
        self,
        perception_state,
        geometry: CandidateGeometry,
        *,
        start_heading: float,
        pressure_level: str,
        raw: dict[str, object],
        raw_active: bool,
    ) -> SurvivalCandidate:
        delta = abs(self._normalize(geometry.heading - start_heading))
        max_turn = self._max_reachable_turn(pressure_level)
        reachable = delta <= max_turn
        turn_lag = max(0.0, delta - max_turn)
        raw_body = self._raw_body_clearance(raw)
        raw_head = self._raw_head_clearance(raw)
        perceived_body = geometry.swept_min_body_clearance
        perceived_head = geometry.swept_min_head_clearance
        boundary = geometry.swept_min_boundary_clearance
        min_clearance = self._min_finite([raw_body, raw_head, perceived_body, perceived_head, boundary])
        open_space = self._open_space_score(geometry)
        trap_risk = self._trap_risk(geometry, perception_state)
        head_risk = self._head_intercept_risk(geometry, perception_state)
        rejection = self._rejection_reason(
            geometry,
            reachable=reachable,
            pressure_level=pressure_level,
            raw_body=raw_body,
            raw_head=raw_head,
            perceived_body=perceived_body,
            perceived_head=perceived_head,
            boundary=boundary,
            head_risk=head_risk,
        )
        food_score = self._food_score(
            perception_state,
            geometry.heading,
            pressure_level=pressure_level,
            raw_active=raw_active,
            min_clearance=min_clearance,
            open_space=open_space,
        )
        score = self._score(
            min_clearance=min_clearance,
            perceived_body=perceived_body,
            perceived_head=perceived_head,
            boundary=boundary,
            reachable=reachable,
            turn_lag=turn_lag,
            open_space=open_space,
            trap_risk=trap_risk,
            head_risk=head_risk,
            food_score=food_score,
            rejection=rejection,
            clearance_trend=geometry.swept_clearance_trend,
        )
        return SurvivalCandidate(
            heading=geometry.heading,
            source=self._candidate_source(geometry),
            reachable=reachable,
            turn_lag=turn_lag,
            min_raw_body_clearance=raw_body,
            min_raw_head_clearance=raw_head,
            min_perceived_body_clearance=perceived_body,
            min_perceived_head_clearance=perceived_head,
            min_boundary_clearance=boundary,
            min_selected_clearance=min_clearance,
            open_space_score=open_space,
            trap_risk_score=trap_risk,
            head_intercept_risk=head_risk,
            collision_imminent=geometry.swept_collision_imminent,
            rejection_reason=rejection,
            food_score=food_score,
            score=score,
            geometry=geometry,
        )

    def _rejection_reason(
        self,
        geometry: CandidateGeometry,
        *,
        reachable: bool,
        pressure_level: str,
        raw_body: float | None,
        raw_head: float | None,
        perceived_body: float | None,
        perceived_head: float | None,
        boundary: float | None,
        head_risk: float,
    ) -> str | None:
        if geometry.swept_collision_imminent:
            return "collision_imminent"
        if self._less_than(perceived_body, 0.0) or self._less_than(raw_body, 0.0):
            return "body_collision"
        if self._less_than(perceived_head, 0.0) or self._less_than(raw_head, 0.0):
            return "head_collision"
        if self._less_than(boundary, 0.0):
            return "boundary_collision"
        if self._less_than(boundary, self.BOUNDARY_DANGER_CLEARANCE):
            return "boundary_danger"
        if head_risk >= 1.0:
            return "head_intercept_risk"
        if pressure_level != "safe" and not reachable:
            return "unreachable_under_pressure"
        return None

    def _score(
        self,
        *,
        min_clearance: float | None,
        perceived_body: float | None,
        perceived_head: float | None,
        boundary: float | None,
        reachable: bool,
        turn_lag: float,
        open_space: float,
        trap_risk: float,
        head_risk: float,
        food_score: float,
        rejection: str | None,
        clearance_trend: float | None,
    ) -> float:
        clearance = self._finite_or_default(min_clearance, -250.0)
        body = self._finite_or_default(perceived_body, clearance)
        head = self._finite_or_default(perceived_head, clearance)
        wall = self._finite_or_default(boundary, clearance)
        trend = self._finite_or_default(clearance_trend, 0.0)
        score = (
            clearance * 18.0
            + body * 5.0
            + head * 8.0
            + wall * 2.0
            + open_space * 600.0
            + trend * 35.0
            + food_score
            - trap_risk * 900.0
            - head_risk * 1200.0
            - turn_lag * 700.0
        )
        if reachable:
            score += 250.0
        if rejection is not None:
            score -= 10000.0
        return score

    def _selection_key(self, candidate: SurvivalCandidate) -> tuple[float, float, float, float, float, float, float]:
        clearance = self._finite_or_default(candidate.min_selected_clearance, -9999.0)
        if candidate.rejection_reason is not None:
            return (
                0.0,
                1.0 if candidate.reachable else 0.0,
                clearance,
                -candidate.head_intercept_risk,
                -candidate.trap_risk_score,
                candidate.score,
                candidate.open_space_score,
            )
        return (
            1.0,
            1.0 if candidate.reachable else 0.0,
            1.0 if clearance >= self.COMFORT_CLEARANCE else 0.0,
            -candidate.head_intercept_risk,
            -candidate.trap_risk_score,
            candidate.score,
            clearance,
        )

    def _food_score(
        self,
        perception_state,
        heading: float,
        *,
        pressure_level: str,
        raw_active: bool,
        min_clearance: float | None,
        open_space: float,
    ) -> float:
        if pressure_level != "safe" or raw_active:
            return 0.0
        if self._finite_or_default(min_clearance, -9999.0) < self.COMFORT_CLEARANCE:
            return 0.0
        if open_space < 0.35:
            return 0.0
        if not perception_state.visible_food:
            return 0.0
        food = perception_state.visible_food[0]
        food_heading = math.atan2(
            food.pos.y - perception_state.my_head.y,
            food.pos.x - perception_state.my_head.x,
        )
        alignment = max(0.0, 1.0 - abs(self._normalize(heading - food_heading)) / math.pi)
        return alignment * min(self.FOOD_WEIGHT, max(1.0, food.value) * 4.0)

    def _head_intercept_risk(self, geometry: CandidateGeometry, perception_state) -> float:
        candidate_heading = geometry.heading
        risk = 0.0
        for enemy in perception_state.visible_snakes:
            if enemy.distance <= 0.0:
                continue
            to_enemy = math.atan2(
                enemy.head.y - perception_state.my_head.y,
                enemy.head.x - perception_state.my_head.x,
            )
            enemy_to_me = self._normalize(to_enemy + math.pi)
            enemy_heading = enemy.wanted_heading if enemy.wanted_heading is not None else enemy.heading
            my_aligned = abs(self._normalize(candidate_heading - to_enemy))
            enemy_aligned = abs(self._normalize(enemy_heading - enemy_to_me))
            closing = enemy.velocity is None or (
                enemy.velocity.x * (perception_state.my_head.x - enemy.head.x)
                + enemy.velocity.y * (perception_state.my_head.y - enemy.head.y)
                > 0.0
            )
            if closing and my_aligned < math.radians(35.0) and enemy_aligned < math.radians(55.0):
                proximity = max(0.0, 1.0 - enemy.distance / 450.0)
                risk = max(risk, 1.0 + proximity)
        return risk

    @staticmethod
    def _trap_risk(geometry: CandidateGeometry, perception_state) -> float:
        surround = max(0.0, 1.0 - geometry.open_arc_alignment_score)
        boundary = 0.0
        if geometry.swept_min_boundary_clearance is not None:
            boundary = max(0.0, 1.0 - geometry.swept_min_boundary_clearance / 300.0)
        encircled = 0.5 if getattr(perception_state, "encircled", False) else 0.0
        return min(2.0, surround * 0.6 + boundary + encircled)

    @staticmethod
    def _open_space_score(geometry: CandidateGeometry) -> float:
        radar = 0.0 if geometry.radar_open_distance is None else min(1.0, geometry.radar_open_distance / LiveGeometryAnalyzer.RADAR_DISTANCE)
        arc = max(0.0, min(1.0, geometry.open_arc_alignment_score))
        boundary = 0.0 if geometry.boundary_forward_distance is None else min(1.0, geometry.boundary_forward_distance / 1200.0)
        return max(0.0, min(1.0, radar * 0.45 + arc * 0.35 + boundary * 0.2))

    def _nearest_hazard_angle(self, perception_state) -> float | None:
        nearest = None
        nearest_distance = None
        for item in list(perception_state.visible_obstacles) + list(perception_state.visible_snakes):
            pos = item.pos if hasattr(item, "pos") else item.head
            distance = perception_state.my_head.distance_to(pos)
            if nearest_distance is None or distance < nearest_distance:
                nearest_distance = distance
                nearest = math.atan2(pos.y - perception_state.my_head.y, pos.x - perception_state.my_head.x)
        return nearest

    @staticmethod
    def _candidate_source(geometry: CandidateGeometry) -> str:
        if geometry.open_arc_alignment_score >= 0.95:
            return "open_arc"
        if geometry.radar_open_distance == LiveGeometryAnalyzer.RADAR_DISTANCE:
            return "full_sweep_open"
        return "full_sweep"

    @classmethod
    def _model_pressure_level(cls, perception_state) -> str:
        return cls._clearance_pressure(
            cls._nearest_body_clearance(perception_state),
            cls._nearest_head_clearance(perception_state),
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

    @classmethod
    def _clearance_pressure(cls, body: float | None, head: float | None) -> str:
        if cls._less_than(body, 0.0) or cls._less_than(head, 0.0):
            return "collision"
        if cls._less_or_equal(body, cls.BODY_DANGER_CLEARANCE) or cls._less_or_equal(head, cls.HEAD_DANGER_CLEARANCE):
            return "danger"
        if cls._less_or_equal(body, 80.0) or cls._less_or_equal(head, 100.0):
            return "caution"
        return "safe"

    @staticmethod
    def _raw_hazard_active(raw: dict[str, object]) -> bool:
        if not raw:
            return True
        return (
            raw.get("raw_hazard_active") is True
            or raw.get("active") is True
            or raw.get("raw_hazard_uncertainty") is True
            or raw.get("uncertainty") is True
            or (raw.get("raw_hazard_pressure_level") or raw.get("pressure_level")) in {"caution", "danger", "collision"}
        )

    @staticmethod
    def _raw_pressure_level(raw: dict[str, object]) -> str:
        if not raw:
            return "caution"
        pressure = raw.get("raw_hazard_pressure_level") or raw.get("pressure_level")
        return pressure if pressure in PRESSURE_RANK else "safe"

    @staticmethod
    def _raw_body_clearance(raw: dict[str, object]) -> float | None:
        return SurvivalKernel._first_number(raw, "nearest_raw_enemy_body_clearance", "body_clearance")

    @staticmethod
    def _raw_head_clearance(raw: dict[str, object]) -> float | None:
        return SurvivalKernel._first_number(raw, "nearest_raw_enemy_head_clearance", "head_clearance")

    @staticmethod
    def _first_number(raw: dict[str, object], *keys: str) -> float | None:
        for key in keys:
            value = raw.get(key)
            if isinstance(value, (int, float)) and math.isfinite(float(value)):
                return float(value)
        return None

    @staticmethod
    def _stronger_pressure(left: str, right: str) -> str:
        return left if PRESSURE_RANK.get(left, 0) >= PRESSURE_RANK.get(right, 0) else right

    @classmethod
    def _max_reachable_turn(cls, pressure_level: str) -> float:
        horizon = cls.REACHABILITY_SECONDS if pressure_level == "safe" else cls.REACHABILITY_SECONDS * 0.7
        return Config.BASE_TURN_RATE * horizon

    @staticmethod
    def _movement_heading_or_current(perception_state, movement_heading: float | None) -> float:
        if isinstance(movement_heading, (int, float)) and math.isfinite(float(movement_heading)):
            return SurvivalKernel._normalize(float(movement_heading))
        return perception_state.my_angle

    @staticmethod
    def _min_finite(values: list[float | None]) -> float | None:
        finite = [float(value) for value in values if isinstance(value, (int, float)) and math.isfinite(float(value))]
        return min(finite) if finite else None

    @staticmethod
    def _finite_or_default(value: float | None, default: float) -> float:
        return float(value) if isinstance(value, (int, float)) and math.isfinite(float(value)) else default

    @staticmethod
    def _less_than(value: float | None, threshold: float) -> bool:
        return isinstance(value, (int, float)) and value < threshold

    @staticmethod
    def _less_or_equal(value: float | None, threshold: float) -> bool:
        return isinstance(value, (int, float)) and value <= threshold

    @staticmethod
    def _normalize(angle: float) -> float:
        return LiveGeometryAnalyzer.normalize_angle(angle)
