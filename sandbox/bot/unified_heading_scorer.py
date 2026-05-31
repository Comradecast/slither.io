from __future__ import annotations

from dataclasses import dataclass
import math

from sandbox.bot.perception import PerceptionState
from sandbox.bot.strategy import Strategy


@dataclass(frozen=True)
class HeadingScore:
    heading: float
    total_score: float
    body_clearance_score: float
    head_clearance_score: float
    projected_collision_score: float
    open_space_score: float
    boundary_score: float
    turn_cost_penalty: float
    collision_chain_penalty: float
    nearest_body_clearance: float | None
    nearest_head_clearance: float | None
    collision_risk: float
    enemy_head_intercept_risk: float
    projected_body_clearance_t1: float | None = None
    projected_body_clearance_t3: float | None = None
    projected_body_clearance_t6: float | None = None
    min_projected_body_clearance: float | None = None
    projected_head_clearance_t1: float | None = None
    projected_head_clearance_t3: float | None = None
    projected_head_clearance_t6: float | None = None
    min_projected_head_clearance: float | None = None
    projected_clearance_trend: float | None = None
    trajectory_clearance_score: float = 0.0
    reason: str | None = None


@dataclass(frozen=True)
class UnifiedHeadingChoice:
    selected_heading: float
    selected_score: float
    current_heading_score: HeadingScore
    requested_heading_score: HeadingScore
    final_heading_score: HeadingScore
    best_heading_score: HeadingScore
    top_candidates: list[HeadingScore]
    candidate_count: int = 0
    heading_span: float = 0.0
    top_heading_span: float = 0.0
    unique_top_headings: int = 0
    score_spread: float = 0.0
    clearance_score_spread: float = 0.0
    turn_cost_spread: float = 0.0


class UnifiedHeadingScorer:
    """Telemetry-only continuous scorer for comparing possible headings."""

    SAMPLE_COUNT = 32
    TOP_CANDIDATE_COUNT = 3
    W_OPEN = 450.0
    W_BODY_CLEARANCE = 260.0
    W_HEAD_CLEARANCE = 180.0
    W_BOUNDARY = 160.0
    W_COLLISION_RISK = 900.0
    W_HEAD_INTERCEPT = 650.0
    W_TURN_COST = 90.0
    W_TRAJECTORY_CLEARANCE = 5000.0
    W_PROJECTED_CHAIN = 8.0
    W_TACTICAL_CHAIN = 10.0
    CLEARANCE_NORMALIZER = 180.0
    BOUNDARY_NORMALIZER = 400.0
    PROJECTED_CLEARANCE_HORIZONS = (1, 3, 6)
    PROJECTED_DT = 1.0 / 20.0

    def __init__(self, strategy: Strategy | None = None):
        self.strategy = strategy or Strategy("unified_heading_scorer")

    @staticmethod
    def _normalize_angle(angle: float) -> float:
        return (angle + math.pi) % (2 * math.pi) - math.pi

    @classmethod
    def _normalized_clearance(cls, clearance: float | None) -> float:
        if clearance is None:
            return 0.0
        return max(-2.0, min(1.0, clearance / cls.CLEARANCE_NORMALIZER))

    @classmethod
    def _normalized_boundary(cls, distance: float | None) -> float:
        if distance is None:
            return 0.0
        return max(-1.0, min(1.0, distance / cls.BOUNDARY_NORMALIZER))

    @classmethod
    def _trajectory_clearance_score(
        cls,
        min_body_clearance: float | None,
        min_head_clearance: float | None,
        clearance_trend: float | None,
    ) -> float:
        body_score = cls._normalized_clearance(min_body_clearance)
        head_score = cls._normalized_clearance(min_head_clearance)
        trend_score = cls._normalized_clearance(clearance_trend)
        return body_score * 0.55 + head_score * 0.25 + trend_score * 0.20

    @staticmethod
    def _nearest_body_clearance(perception: PerceptionState) -> float | None:
        if not perception.visible_obstacles:
            return None
        return min(
            obstacle.distance - (perception.my_radius + obstacle.radius)
            for obstacle in perception.visible_obstacles
        )

    @staticmethod
    def _nearest_head_clearance(perception: PerceptionState) -> float | None:
        if not perception.visible_snakes:
            return None
        return min(
            enemy.distance - (perception.my_radius + enemy.radius)
            for enemy in perception.visible_snakes
        )

    @staticmethod
    def _min_or_none(values: list[float | None]) -> float | None:
        finite = [value for value in values if value is not None and math.isfinite(value)]
        return min(finite) if finite else None

    @classmethod
    def _angular_span(cls, headings: list[float]) -> float:
        if len(headings) <= 1:
            return 0.0
        normalized = sorted(cls._normalize_angle(heading) for heading in headings)
        positive = sorted((heading + 2 * math.pi) % (2 * math.pi) for heading in normalized)
        gaps = [
            positive[index + 1] - positive[index]
            for index in range(len(positive) - 1)
        ]
        gaps.append(positive[0] + 2 * math.pi - positive[-1])
        return max(0.0, 2 * math.pi - max(gaps))

    def _projected_clearance(
        self,
        perception: PerceptionState,
        heading: float,
    ) -> dict[str, float | None]:
        body_clearances: list[float | None] = []
        head_clearances: list[float | None] = []
        speed = max(1.0, perception.my_speed)
        for horizon in self.PROJECTED_CLEARANCE_HORIZONS:
            elapsed = horizon * self.PROJECTED_DT
            projected_x = perception.my_head.x + math.cos(heading) * speed * elapsed
            projected_y = perception.my_head.y + math.sin(heading) * speed * elapsed

            body_clearance = None
            if perception.visible_obstacles:
                body_clearance = min(
                    math.hypot(obstacle.pos.x - projected_x, obstacle.pos.y - projected_y)
                    - (perception.my_radius + obstacle.radius)
                    for obstacle in perception.visible_obstacles
                )
            body_clearances.append(body_clearance)

            head_clearance = None
            if perception.visible_snakes:
                projected_head_clearances = []
                for enemy in perception.visible_snakes:
                    if enemy.velocity is not None:
                        enemy_x = enemy.head.x + enemy.velocity.x * elapsed
                        enemy_y = enemy.head.y + enemy.velocity.y * elapsed
                    else:
                        enemy_heading = (
                            enemy.wanted_heading
                            if enemy.wanted_heading is not None
                            else enemy.heading
                        )
                        enemy_speed = max(1.0, enemy.speed)
                        enemy_x = enemy.head.x + math.cos(enemy_heading) * enemy_speed * elapsed
                        enemy_y = enemy.head.y + math.sin(enemy_heading) * enemy_speed * elapsed
                    projected_head_clearances.append(
                        math.hypot(enemy_x - projected_x, enemy_y - projected_y)
                        - (perception.my_radius + enemy.radius)
                    )
                head_clearance = min(projected_head_clearances)
            head_clearances.append(head_clearance)

        first_clearance = self._min_or_none([body_clearances[0], head_clearances[0]])
        last_clearance = self._min_or_none([body_clearances[-1], head_clearances[-1]])
        trend = (
            last_clearance - first_clearance
            if first_clearance is not None and last_clearance is not None
            else None
        )
        return {
            "projected_body_clearance_t1": body_clearances[0],
            "projected_body_clearance_t3": body_clearances[1],
            "projected_body_clearance_t6": body_clearances[2],
            "min_projected_body_clearance": self._min_or_none(body_clearances),
            "projected_head_clearance_t1": head_clearances[0],
            "projected_head_clearance_t3": head_clearances[1],
            "projected_head_clearance_t6": head_clearances[2],
            "min_projected_head_clearance": self._min_or_none(head_clearances),
            "projected_clearance_trend": trend,
        }

    @classmethod
    def _reason(
        cls,
        *,
        body_clearance: float | None,
        head_clearance: float | None,
        collision_risk: float,
        enemy_head_intercept_risk: float,
        boundary_forward_distance: float | None,
    ) -> str | None:
        if body_clearance is not None and body_clearance < 0.0:
            return "negative_body_clearance"
        if head_clearance is not None and head_clearance < 0.0:
            return "negative_head_clearance"
        if collision_risk > 0.5:
            return "projected_collision_risk"
        if enemy_head_intercept_risk > 1.5:
            return "enemy_head_intercept_risk"
        if boundary_forward_distance is not None and boundary_forward_distance < 0.0:
            return "boundary_exhausted"
        return None

    def _candidate_headings(
        self,
        current_heading: float,
        requested_heading: float,
        final_heading: float,
    ) -> list[float]:
        candidates = [
            index * 2.0 * math.pi / self.SAMPLE_COUNT
            for index in range(self.SAMPLE_COUNT)
        ]
        candidates.extend([current_heading, requested_heading, final_heading])
        unique: dict[float, float] = {}
        for heading in candidates:
            normalized = self._normalize_angle(heading)
            unique[round(normalized, 10)] = normalized
        return list(unique.values())

    def score_heading(
        self,
        perception: PerceptionState,
        heading: float,
        *,
        current_heading: float,
        projected_collision_chain_length: int = 0,
        tactical_collision_chain_length: int = 0,
    ) -> HeadingScore:
        min_turn_radius = perception.my_radius * 2.0 + (perception.my_mass / 100.0)
        eval_result = self.strategy._evaluate_heading(
            heading,
            math.cos(heading),
            math.sin(heading),
            perception,
            min_turn_radius,
        )
        nearest_body_clearance = self._nearest_body_clearance(perception)
        nearest_head_clearance = self._nearest_head_clearance(perception)
        projected = self._projected_clearance(perception, heading)
        trajectory_clearance_score = self._trajectory_clearance_score(
            projected["min_projected_body_clearance"],
            projected["min_projected_head_clearance"],
            projected["projected_clearance_trend"],
        )
        body_clearance_score = self._normalized_clearance(nearest_body_clearance)
        head_clearance_score = self._normalized_clearance(nearest_head_clearance)
        projected_collision_score = -float(eval_result.collision_risk)
        open_space_score = float(eval_result.open_space_score)
        boundary_score = self._normalized_boundary(eval_result.boundary_forward_distance)
        turn_delta = abs(self._normalize_angle(heading - current_heading))
        turn_cost_penalty = turn_delta
        collision_chain_penalty = (
            projected_collision_chain_length * self.W_PROJECTED_CHAIN
            + tactical_collision_chain_length * self.W_TACTICAL_CHAIN
        )
        total_score = (
            open_space_score * self.W_OPEN
            + body_clearance_score * self.W_BODY_CLEARANCE
            + head_clearance_score * self.W_HEAD_CLEARANCE
            + boundary_score * self.W_BOUNDARY
            + projected_collision_score * self.W_COLLISION_RISK
            + trajectory_clearance_score * self.W_TRAJECTORY_CLEARANCE
            - float(eval_result.enemy_head_intercept_risk) * self.W_HEAD_INTERCEPT
            - turn_cost_penalty * self.W_TURN_COST
            - collision_chain_penalty
        )
        return HeadingScore(
            heading=heading,
            total_score=total_score,
            body_clearance_score=body_clearance_score,
            head_clearance_score=head_clearance_score,
            projected_collision_score=projected_collision_score,
            open_space_score=open_space_score,
            boundary_score=boundary_score,
            turn_cost_penalty=turn_cost_penalty,
            collision_chain_penalty=collision_chain_penalty,
            nearest_body_clearance=nearest_body_clearance,
            nearest_head_clearance=nearest_head_clearance,
            collision_risk=float(eval_result.collision_risk),
            enemy_head_intercept_risk=float(eval_result.enemy_head_intercept_risk),
            projected_body_clearance_t1=projected["projected_body_clearance_t1"],
            projected_body_clearance_t3=projected["projected_body_clearance_t3"],
            projected_body_clearance_t6=projected["projected_body_clearance_t6"],
            min_projected_body_clearance=projected["min_projected_body_clearance"],
            projected_head_clearance_t1=projected["projected_head_clearance_t1"],
            projected_head_clearance_t3=projected["projected_head_clearance_t3"],
            projected_head_clearance_t6=projected["projected_head_clearance_t6"],
            min_projected_head_clearance=projected["min_projected_head_clearance"],
            projected_clearance_trend=projected["projected_clearance_trend"],
            trajectory_clearance_score=trajectory_clearance_score,
            reason=self._reason(
                body_clearance=nearest_body_clearance,
                head_clearance=nearest_head_clearance,
                collision_risk=float(eval_result.collision_risk),
                enemy_head_intercept_risk=float(eval_result.enemy_head_intercept_risk),
                boundary_forward_distance=eval_result.boundary_forward_distance,
            ),
        )

    def choose(
        self,
        perception: PerceptionState,
        *,
        current_heading: float,
        requested_heading: float,
        final_heading: float,
        projected_collision_chain_length: int = 0,
        tactical_collision_chain_length: int = 0,
    ) -> UnifiedHeadingChoice:
        scores = [
            self.score_heading(
                perception,
                heading,
                current_heading=current_heading,
                projected_collision_chain_length=projected_collision_chain_length,
                tactical_collision_chain_length=tactical_collision_chain_length,
            )
            for heading in self._candidate_headings(
                current_heading,
                requested_heading,
                final_heading,
            )
        ]
        scores.sort(key=lambda score: (-score.total_score, score.turn_cost_penalty, score.heading))
        all_scores = scores[:]
        current_score = self.score_heading(
            perception,
            self._normalize_angle(current_heading),
            current_heading=current_heading,
            projected_collision_chain_length=projected_collision_chain_length,
            tactical_collision_chain_length=tactical_collision_chain_length,
        )
        requested_score = self.score_heading(
            perception,
            self._normalize_angle(requested_heading),
            current_heading=current_heading,
            projected_collision_chain_length=projected_collision_chain_length,
            tactical_collision_chain_length=tactical_collision_chain_length,
        )
        final_score = self.score_heading(
            perception,
            self._normalize_angle(final_heading),
            current_heading=current_heading,
            projected_collision_chain_length=projected_collision_chain_length,
            tactical_collision_chain_length=tactical_collision_chain_length,
        )
        best_score = scores[0]
        score_values = [score.total_score for score in all_scores]
        clearance_values = [score.trajectory_clearance_score for score in all_scores]
        turn_values = [score.turn_cost_penalty for score in all_scores]
        top_headings = [score.heading for score in scores[: self.TOP_CANDIDATE_COUNT]]
        return UnifiedHeadingChoice(
            selected_heading=best_score.heading,
            selected_score=best_score.total_score,
            current_heading_score=current_score,
            requested_heading_score=requested_score,
            final_heading_score=final_score,
            best_heading_score=best_score,
            top_candidates=scores[: self.TOP_CANDIDATE_COUNT],
            candidate_count=len(all_scores),
            heading_span=self._angular_span([score.heading for score in all_scores]),
            top_heading_span=self._angular_span(top_headings),
            unique_top_headings=len({round(self._normalize_angle(heading), 10) for heading in top_headings}),
            score_spread=max(score_values) - min(score_values) if score_values else 0.0,
            clearance_score_spread=(
                max(clearance_values) - min(clearance_values)
                if clearance_values
                else 0.0
            ),
            turn_cost_spread=max(turn_values) - min(turn_values) if turn_values else 0.0,
        )
