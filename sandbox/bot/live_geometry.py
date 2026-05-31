from __future__ import annotations

from dataclasses import dataclass
import math

from sandbox.bot.perception import PerceptionState
from sandbox.bot.safety_gate import BoostSafetyResult, is_boost_safe
from sandbox.bot.strategy import Strategy
from sandbox.config import Config


@dataclass(frozen=True)
class GeometryObstacle:
    kind: str
    snake_id: int | None
    x: float
    y: float
    radius: float
    distance: float
    angle: float


@dataclass(frozen=True)
class AngularSector:
    index: int
    center_angle: float
    blocked: bool
    nearest_distance: float | None
    nearest_kind: str | None
    nearest_snake_id: int | None


@dataclass(frozen=True)
class RadarRay:
    heading: float
    first_collision_distance: float | None
    first_collision_kind: str | None
    open_distance: float
    blocked: bool


@dataclass(frozen=True)
class OpenArc:
    center_heading: float | None
    width_degrees: float
    start_heading: float | None
    end_heading: float | None
    open_sector_count: int


@dataclass(frozen=True)
class CandidateGeometry:
    heading: float
    projected_body_clearance_t1: float | None
    projected_body_clearance_t3: float | None
    projected_body_clearance_t6: float | None
    projected_body_clearance_t10: float | None
    min_projected_body_clearance: float | None
    projected_head_clearance_t1: float | None
    projected_head_clearance_t3: float | None
    projected_head_clearance_t6: float | None
    projected_head_clearance_t10: float | None
    min_projected_head_clearance: float | None
    clearance_trend: float | None
    radar_open_distance: float | None
    angular_sector_blocked: bool
    open_arc_alignment_score: float
    boundary_forward_distance: float | None
    turn_cost: float
    score: float
    reason: str | None


@dataclass(frozen=True)
class LiveGeometryAnalysis:
    angular_sectors: tuple[AngularSector, ...]
    radar_rays: tuple[RadarRay, ...]
    largest_open_arc: OpenArc
    open_ray_fraction: float
    surround_pressure: float
    nearest_scale_body_clearance: float | None
    nearest_scale_head_clearance: float | None
    candidate_geometry: tuple[CandidateGeometry, ...]


@dataclass(frozen=True)
class LiveGeometryChoice:
    selected_heading: float
    selected_score: float
    selected_reason: str | None
    selected_candidate: CandidateGeometry
    legacy_final_candidate: CandidateGeometry
    top_candidates: tuple[CandidateGeometry, ...]
    analysis: LiveGeometryAnalysis


class LiveGeometryAnalyzer:
    """Geometry-first telemetry analyzer for survivable heading candidates."""

    SECTOR_COUNT = 32
    RADAR_DISTANCE = 1400.0
    RADAR_SAMPLE_COUNT = 32
    PROJECTED_CLEARANCE_HORIZONS = (1, 3, 6, 10)
    PROJECTED_DT = 1.0 / 20.0
    SCALE_WIDTH_FACTOR = 29.0
    HEAD_RADIUS_MULTIPLIER = 1.0
    BODY_RADIUS_MULTIPLIER = 1.0
    CLEARANCE_NORMALIZER = 220.0
    BOUNDARY_NORMALIZER = 600.0
    W_BODY_CLEARANCE = 360.0
    W_HEAD_CLEARANCE = 260.0
    W_RADAR_OPEN = 220.0
    W_OPEN_ARC = 180.0
    W_BOUNDARY = 120.0
    W_TURN_COST = 80.0

    @staticmethod
    def normalize_angle(angle: float) -> float:
        return (angle + math.pi) % (2 * math.pi) - math.pi

    @classmethod
    def scale_radius(
        cls,
        *,
        scale: float | None,
        fallback_radius: float,
        multiplier: float = 1.0,
    ) -> float:
        if isinstance(scale, (int, float)) and math.isfinite(float(scale)) and scale > 0.0:
            return float(scale) * cls.SCALE_WIDTH_FACTOR * 0.5 * multiplier
        return fallback_radius * multiplier

    @classmethod
    def player_radius(cls, perception: PerceptionState) -> float:
        return cls.scale_radius(
            scale=perception.my_scale,
            fallback_radius=perception.my_radius,
        )

    @classmethod
    def _normalized_clearance(cls, clearance: float | None) -> float:
        if clearance is None:
            return 0.0
        return max(-2.0, min(1.0, clearance / cls.CLEARANCE_NORMALIZER))

    @classmethod
    def _normalized_distance(cls, distance: float | None) -> float:
        if distance is None:
            return 0.0
        return max(0.0, min(1.0, distance / cls.RADAR_DISTANCE))

    @classmethod
    def _normalized_boundary(cls, distance: float | None) -> float:
        if distance is None:
            return 0.0
        return max(-1.0, min(1.0, distance / cls.BOUNDARY_NORMALIZER))

    @staticmethod
    def _min_or_none(values: list[float | None]) -> float | None:
        finite = [value for value in values if value is not None and math.isfinite(value)]
        return min(finite) if finite else None

    def geometry_obstacles(self, perception: PerceptionState) -> tuple[GeometryObstacle, ...]:
        obstacles: list[GeometryObstacle] = []
        player_radius = self.player_radius(perception)
        for obstacle in perception.visible_obstacles:
            radius = self.scale_radius(
                scale=obstacle.scale,
                fallback_radius=obstacle.radius,
                multiplier=self.BODY_RADIUS_MULTIPLIER,
            )
            dx = obstacle.pos.x - perception.my_head.x
            dy = obstacle.pos.y - perception.my_head.y
            distance = math.hypot(dx, dy)
            obstacles.append(GeometryObstacle(
                kind="body",
                snake_id=obstacle.source_id,
                x=obstacle.pos.x,
                y=obstacle.pos.y,
                radius=radius + player_radius,
                distance=distance,
                angle=math.atan2(dy, dx),
            ))
        for enemy in perception.visible_snakes:
            radius = self.scale_radius(
                scale=enemy.scale,
                fallback_radius=enemy.radius,
                multiplier=self.HEAD_RADIUS_MULTIPLIER,
            )
            dx = enemy.head.x - perception.my_head.x
            dy = enemy.head.y - perception.my_head.y
            distance = math.hypot(dx, dy)
            obstacles.append(GeometryObstacle(
                kind="head",
                snake_id=enemy.id,
                x=enemy.head.x,
                y=enemy.head.y,
                radius=radius + player_radius,
                distance=distance,
                angle=math.atan2(dy, dx),
            ))
        return tuple(obstacles)

    def analyze(
        self,
        perception: PerceptionState,
        candidate_headings: list[float] | tuple[float, ...],
    ) -> LiveGeometryAnalysis:
        obstacles = self.geometry_obstacles(perception)
        sectors = self._angular_sectors(obstacles)
        radar_rays = self._radar_scan(perception, obstacles)
        largest_open_arc = self._largest_open_arc(sectors)
        open_count = sum(1 for ray in radar_rays if not ray.blocked)
        open_ray_fraction = open_count / len(radar_rays) if radar_rays else 0.0
        nearest_scale_body_clearance = self._nearest_clearance(obstacles, "body")
        nearest_scale_head_clearance = self._nearest_clearance(obstacles, "head")
        candidate_geometry = tuple(
            self.candidate_geometry(
                perception,
                heading,
                obstacles=obstacles,
                sectors=sectors,
                radar_rays=radar_rays,
                largest_open_arc=largest_open_arc,
            )
            for heading in self._unique_headings(candidate_headings)
        )
        return LiveGeometryAnalysis(
            angular_sectors=sectors,
            radar_rays=radar_rays,
            largest_open_arc=largest_open_arc,
            open_ray_fraction=open_ray_fraction,
            surround_pressure=1.0 - open_ray_fraction,
            nearest_scale_body_clearance=nearest_scale_body_clearance,
            nearest_scale_head_clearance=nearest_scale_head_clearance,
            candidate_geometry=candidate_geometry,
        )

    def _angular_sectors(self, obstacles: tuple[GeometryObstacle, ...]) -> tuple[AngularSector, ...]:
        nearest: list[GeometryObstacle | None] = [None] * self.SECTOR_COUNT
        sector_width = math.tau / self.SECTOR_COUNT
        for obstacle in obstacles:
            if obstacle.distance <= 0.0:
                span = math.pi
            else:
                span = math.asin(max(0.0, min(1.0, obstacle.radius / obstacle.distance)))
            center = self._sector_index(obstacle.angle)
            radius_bins = max(0, math.ceil(span / sector_width))
            for offset in range(-radius_bins, radius_bins + 1):
                index = (center + offset) % self.SECTOR_COUNT
                current = nearest[index]
                if current is None or obstacle.distance < current.distance:
                    nearest[index] = obstacle
        return tuple(
            AngularSector(
                index=index,
                center_angle=self.normalize_angle(index * math.tau / self.SECTOR_COUNT),
                blocked=nearest[index] is not None,
                nearest_distance=nearest[index].distance if nearest[index] else None,
                nearest_kind=nearest[index].kind if nearest[index] else None,
                nearest_snake_id=nearest[index].snake_id if nearest[index] else None,
            )
            for index in range(self.SECTOR_COUNT)
        )

    def _largest_open_arc(self, sectors: tuple[AngularSector, ...]) -> OpenArc:
        if not sectors:
            return OpenArc(None, 0.0, None, None, 0)
        open_flags = [not sector.blocked for sector in sectors]
        if all(open_flags):
            return OpenArc(0.0, 360.0, -math.pi, math.pi, len(sectors))
        if not any(open_flags):
            return OpenArc(None, 0.0, None, None, 0)
        doubled = open_flags + open_flags
        best_start = 0
        best_len = 0
        current_start = 0
        current_len = 0
        for index, is_open in enumerate(doubled):
            if is_open:
                if current_len == 0:
                    current_start = index
                current_len += 1
                if current_len > best_len and current_len <= len(sectors):
                    best_start = current_start
                    best_len = current_len
            else:
                current_len = 0
        start_index = best_start % len(sectors)
        end_index = (best_start + best_len - 1) % len(sectors)
        sector_width = math.tau / len(sectors)
        start_heading = self.normalize_angle(sectors[start_index].center_angle - sector_width / 2)
        end_heading = self.normalize_angle(sectors[end_index].center_angle + sector_width / 2)
        center_heading = self.normalize_angle(
            sectors[start_index].center_angle + (best_len - 1) * sector_width / 2
        )
        return OpenArc(
            center_heading=center_heading,
            width_degrees=math.degrees(best_len * sector_width),
            start_heading=start_heading,
            end_heading=end_heading,
            open_sector_count=best_len,
        )

    def _radar_scan(
        self,
        perception: PerceptionState,
        obstacles: tuple[GeometryObstacle, ...],
    ) -> tuple[RadarRay, ...]:
        rays = []
        for index in range(self.RADAR_SAMPLE_COUNT):
            heading = self.normalize_angle(index * math.tau / self.RADAR_SAMPLE_COUNT)
            distance, kind = self._first_collision_along_heading(
                perception,
                obstacles,
                heading,
            )
            open_distance = self.RADAR_DISTANCE if distance is None else min(distance, self.RADAR_DISTANCE)
            rays.append(RadarRay(
                heading=heading,
                first_collision_distance=distance,
                first_collision_kind=kind,
                open_distance=open_distance,
                blocked=distance is not None and distance <= self.RADAR_DISTANCE,
            ))
        return tuple(rays)

    def _first_collision_along_heading(
        self,
        perception: PerceptionState,
        obstacles: tuple[GeometryObstacle, ...],
        heading: float,
    ) -> tuple[float | None, str | None]:
        ray_dx = math.cos(heading)
        ray_dy = math.sin(heading)
        first_distance: float | None = None
        first_kind: str | None = None
        for obstacle in obstacles:
            rel_x = obstacle.x - perception.my_head.x
            rel_y = obstacle.y - perception.my_head.y
            along = rel_x * ray_dx + rel_y * ray_dy
            if along <= 0.0:
                continue
            lateral_sq = rel_x * rel_x + rel_y * rel_y - along * along
            radius_sq = obstacle.radius * obstacle.radius
            if lateral_sq > radius_sq:
                continue
            hit_distance = max(0.0, along - math.sqrt(max(0.0, radius_sq - lateral_sq)))
            if first_distance is None or hit_distance < first_distance:
                first_distance = hit_distance
                first_kind = obstacle.kind
        boundary_distance = self._boundary_distance_along_ray(perception, ray_dx, ray_dy)
        if boundary_distance is not None and (
            first_distance is None or boundary_distance < first_distance
        ):
            first_distance = boundary_distance
            first_kind = "boundary"
        return first_distance, first_kind

    def candidate_geometry(
        self,
        perception: PerceptionState,
        heading: float,
        *,
        obstacles: tuple[GeometryObstacle, ...] | None = None,
        sectors: tuple[AngularSector, ...] | None = None,
        radar_rays: tuple[RadarRay, ...] | None = None,
        largest_open_arc: OpenArc | None = None,
    ) -> CandidateGeometry:
        obstacles = self.geometry_obstacles(perception) if obstacles is None else obstacles
        sectors = self._angular_sectors(obstacles) if sectors is None else sectors
        radar_rays = self._radar_scan(perception, obstacles) if radar_rays is None else radar_rays
        largest_open_arc = self._largest_open_arc(sectors) if largest_open_arc is None else largest_open_arc
        projected = self._projected_clearance(perception, heading)
        radar_ray = self._nearest_radar_ray(heading, radar_rays)
        sector = sectors[self._sector_index(heading)] if sectors else None
        boundary_forward_distance = self._boundary_distance_along_ray(
            perception,
            math.cos(heading),
            math.sin(heading),
        )
        open_arc_alignment_score = self._open_arc_alignment(heading, largest_open_arc)
        turn_cost = abs(self.normalize_angle(heading - perception.my_angle))
        body_clearance = projected["min_projected_body_clearance"]
        head_clearance = projected["min_projected_head_clearance"]
        score = (
            self._normalized_clearance(body_clearance) * self.W_BODY_CLEARANCE
            + self._normalized_clearance(head_clearance) * self.W_HEAD_CLEARANCE
            + self._normalized_distance(radar_ray.open_distance if radar_ray else None) * self.W_RADAR_OPEN
            + open_arc_alignment_score * self.W_OPEN_ARC
            + self._normalized_boundary(boundary_forward_distance) * self.W_BOUNDARY
            - turn_cost * self.W_TURN_COST
        )
        reason = None
        if body_clearance is not None and body_clearance < 0.0:
            reason = "negative_scale_body_clearance"
        elif head_clearance is not None and head_clearance < 0.0:
            reason = "negative_scale_head_clearance"
        elif radar_ray is not None and radar_ray.blocked:
            reason = f"radar_{radar_ray.first_collision_kind}"
        elif sector is not None and sector.blocked:
            reason = "angular_sector_blocked"
        return CandidateGeometry(
            heading=self.normalize_angle(heading),
            projected_body_clearance_t1=projected["projected_body_clearance_t1"],
            projected_body_clearance_t3=projected["projected_body_clearance_t3"],
            projected_body_clearance_t6=projected["projected_body_clearance_t6"],
            projected_body_clearance_t10=projected["projected_body_clearance_t10"],
            min_projected_body_clearance=body_clearance,
            projected_head_clearance_t1=projected["projected_head_clearance_t1"],
            projected_head_clearance_t3=projected["projected_head_clearance_t3"],
            projected_head_clearance_t6=projected["projected_head_clearance_t6"],
            projected_head_clearance_t10=projected["projected_head_clearance_t10"],
            min_projected_head_clearance=head_clearance,
            clearance_trend=projected["clearance_trend"],
            radar_open_distance=radar_ray.open_distance if radar_ray else None,
            angular_sector_blocked=sector.blocked if sector else False,
            open_arc_alignment_score=open_arc_alignment_score,
            boundary_forward_distance=boundary_forward_distance,
            turn_cost=turn_cost,
            score=score,
            reason=reason,
        )

    def _projected_clearance(
        self,
        perception: PerceptionState,
        heading: float,
    ) -> dict[str, float | None]:
        player_radius = self.player_radius(perception)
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
                    - (
                        player_radius
                        + self.scale_radius(
                            scale=obstacle.scale,
                            fallback_radius=obstacle.radius,
                            multiplier=self.BODY_RADIUS_MULTIPLIER,
                        )
                    )
                    for obstacle in perception.visible_obstacles
                )
            body_clearances.append(body_clearance)
            head_clearance = None
            if perception.visible_snakes:
                values = []
                for enemy in perception.visible_snakes:
                    if enemy.velocity is not None:
                        enemy_x = enemy.head.x + enemy.velocity.x * elapsed
                        enemy_y = enemy.head.y + enemy.velocity.y * elapsed
                    else:
                        enemy_heading = enemy.wanted_heading if enemy.wanted_heading is not None else enemy.heading
                        enemy_speed = max(1.0, enemy.speed)
                        enemy_x = enemy.head.x + math.cos(enemy_heading) * enemy_speed * elapsed
                        enemy_y = enemy.head.y + math.sin(enemy_heading) * enemy_speed * elapsed
                    values.append(
                        math.hypot(enemy_x - projected_x, enemy_y - projected_y)
                        - (
                            player_radius
                            + self.scale_radius(
                                scale=enemy.scale,
                                fallback_radius=enemy.radius,
                                multiplier=self.HEAD_RADIUS_MULTIPLIER,
                            )
                        )
                    )
                head_clearance = min(values)
            head_clearances.append(head_clearance)
        first_clearance = self._min_or_none([body_clearances[0], head_clearances[0]])
        last_clearance = self._min_or_none([body_clearances[-1], head_clearances[-1]])
        return {
            "projected_body_clearance_t1": body_clearances[0],
            "projected_body_clearance_t3": body_clearances[1],
            "projected_body_clearance_t6": body_clearances[2],
            "projected_body_clearance_t10": body_clearances[3],
            "min_projected_body_clearance": self._min_or_none(body_clearances),
            "projected_head_clearance_t1": head_clearances[0],
            "projected_head_clearance_t3": head_clearances[1],
            "projected_head_clearance_t6": head_clearances[2],
            "projected_head_clearance_t10": head_clearances[3],
            "min_projected_head_clearance": self._min_or_none(head_clearances),
            "clearance_trend": (
                last_clearance - first_clearance
                if first_clearance is not None and last_clearance is not None
                else None
            ),
        }

    def _nearest_clearance(
        self,
        obstacles: tuple[GeometryObstacle, ...],
        kind: str,
    ) -> float | None:
        values = [
            obstacle.distance - obstacle.radius
            for obstacle in obstacles
            if obstacle.kind == kind
        ]
        return min(values) if values else None

    def _sector_index(self, heading: float) -> int:
        normalized = (self.normalize_angle(heading) + math.tau) % math.tau
        return int(round(normalized / math.tau * self.SECTOR_COUNT)) % self.SECTOR_COUNT

    @staticmethod
    def _unique_headings(headings: list[float] | tuple[float, ...]) -> list[float]:
        unique: dict[float, float] = {}
        for heading in headings:
            if not isinstance(heading, (int, float)) or not math.isfinite(float(heading)):
                continue
            normalized = LiveGeometryAnalyzer.normalize_angle(float(heading))
            unique[round(normalized, 10)] = normalized
        return list(unique.values())

    @staticmethod
    def _nearest_radar_ray(heading: float, rays: tuple[RadarRay, ...]) -> RadarRay | None:
        if not rays:
            return None
        return min(
            rays,
            key=lambda ray: abs(LiveGeometryAnalyzer.normalize_angle(ray.heading - heading)),
        )

    @staticmethod
    def _open_arc_alignment(heading: float, open_arc: OpenArc) -> float:
        if open_arc.center_heading is None or open_arc.width_degrees <= 0.0:
            return 0.0
        half_width = math.radians(open_arc.width_degrees) / 2.0
        if half_width <= 0.0:
            return 0.0
        distance = abs(LiveGeometryAnalyzer.normalize_angle(heading - open_arc.center_heading))
        return max(0.0, 1.0 - distance / half_width)

    @staticmethod
    def _boundary_distance_along_ray(
        perception: PerceptionState,
        ray_dx: float,
        ray_dy: float,
    ) -> float | None:
        projection = perception.my_head.x * ray_dx + perception.my_head.y * ray_dy
        distance_from_center_sq = perception.my_head.x * perception.my_head.x + perception.my_head.y * perception.my_head.y
        radius_sq = Config.WORLD_RADIUS * Config.WORLD_RADIUS
        discriminant = projection * projection + radius_sq - distance_from_center_sq
        if discriminant <= 0.0:
            return 0.0
        return max(0.0, -projection + math.sqrt(discriminant))


class LiveGeometryController:
    """Telemetry-only geometry scorer for comparison against legacy control."""

    SAMPLE_COUNT = 32
    TOP_CANDIDATE_COUNT = 3

    def __init__(self, analyzer: LiveGeometryAnalyzer | None = None):
        self.analyzer = analyzer or LiveGeometryAnalyzer()
        self.strategy = Strategy("live_geometry_controller")

    def choose(
        self,
        perception: PerceptionState,
        *,
        requested_heading: float,
        legacy_final_heading: float,
        unified_selected_heading: float | None = None,
    ) -> LiveGeometryChoice:
        headings = self._candidate_headings(
            perception,
            requested_heading=requested_heading,
            legacy_final_heading=legacy_final_heading,
            unified_selected_heading=unified_selected_heading,
        )
        analysis = self.analyzer.analyze(perception, headings)
        candidates = sorted(
            analysis.candidate_geometry,
            key=lambda candidate: (-candidate.score, candidate.turn_cost, candidate.heading),
        )
        selected = candidates[0]
        legacy_final = self.analyzer.candidate_geometry(
            perception,
            legacy_final_heading,
            obstacles=self.analyzer.geometry_obstacles(perception),
        )
        return LiveGeometryChoice(
            selected_heading=selected.heading,
            selected_score=selected.score,
            selected_reason=selected.reason,
            selected_candidate=selected,
            legacy_final_candidate=legacy_final,
            top_candidates=tuple(candidates[: self.TOP_CANDIDATE_COUNT]),
            analysis=analysis,
        )

    def _candidate_headings(
        self,
        perception: PerceptionState,
        *,
        requested_heading: float,
        legacy_final_heading: float,
        unified_selected_heading: float | None,
    ) -> list[float]:
        headings = [
            index * math.tau / self.SAMPLE_COUNT
            for index in range(self.SAMPLE_COUNT)
        ]
        headings.extend([
            perception.my_angle,
            requested_heading,
            legacy_final_heading,
        ])
        if unified_selected_heading is not None:
            headings.append(unified_selected_heading)
        base_analysis = self.analyzer.analyze(perception, headings)
        if base_analysis.largest_open_arc.center_heading is not None:
            headings.append(base_analysis.largest_open_arc.center_heading)
        if base_analysis.radar_rays:
            best_ray = max(base_analysis.radar_rays, key=lambda ray: ray.open_distance)
            headings.append(best_ray.heading)
        return LiveGeometryAnalyzer._unique_headings(headings)

    @staticmethod
    def compact_candidate(candidate: CandidateGeometry) -> dict[str, object]:
        return {
            "heading": candidate.heading,
            "score": candidate.score,
            "reason": candidate.reason,
            "min_projected_body_clearance": candidate.min_projected_body_clearance,
            "min_projected_head_clearance": candidate.min_projected_head_clearance,
            "clearance_trend": candidate.clearance_trend,
            "radar_open_distance": candidate.radar_open_distance,
            "angular_sector_blocked": candidate.angular_sector_blocked,
            "open_arc_alignment_score": candidate.open_arc_alignment_score,
            "boundary_forward_distance": candidate.boundary_forward_distance,
            "turn_cost": candidate.turn_cost,
        }

    def telemetry(
        self,
        perception: PerceptionState,
        *,
        requested_heading: float,
        legacy_final_heading: float,
        unified_selected_heading: float | None = None,
        requested_boost: bool = False,
    ) -> dict[str, object]:
        choice = self.choose(
            perception,
            requested_heading=requested_heading,
            legacy_final_heading=legacy_final_heading,
            unified_selected_heading=unified_selected_heading,
        )
        analysis = choice.analysis
        selected_boost_allowed = self._selected_boost_allowed(
            perception,
            choice.selected_heading,
            requested_boost=requested_boost,
        )
        legacy_delta = choice.selected_score - choice.legacy_final_candidate.score
        agrees = abs(
            LiveGeometryAnalyzer.normalize_angle(
                choice.selected_heading - legacy_final_heading
            )
        ) <= math.radians(5.0)
        sectors = analysis.angular_sectors
        blocked_sector_count = sum(1 for sector in sectors if sector.blocked)
        return {
            "legacy_requested_heading": requested_heading,
            "legacy_final_heading": legacy_final_heading,
            "geometry_controller_authority_enabled": False,
            "geometry_selected_heading": choice.selected_heading,
            "geometry_selected_score": choice.selected_score,
            "geometry_agrees_with_legacy_final": agrees,
            "geometry_score_delta_vs_legacy_final": legacy_delta,
            "geometry_selected_reason": choice.selected_reason,
            "geometry_top_candidates": [
                self.compact_candidate(candidate)
                for candidate in choice.top_candidates
            ],
            "nearest_scale_body_clearance": analysis.nearest_scale_body_clearance,
            "nearest_scale_head_clearance": analysis.nearest_scale_head_clearance,
            "scale_body_clearance_delta_vs_current": self._delta(
                analysis.nearest_scale_body_clearance,
                self._current_body_clearance(perception),
            ),
            "scale_head_clearance_delta_vs_current": self._delta(
                analysis.nearest_scale_head_clearance,
                self._current_head_clearance(perception),
            ),
            "geometry_open_sector_count": len(sectors) - blocked_sector_count,
            "geometry_blocked_sector_count": blocked_sector_count,
            "geometry_open_fraction": analysis.open_ray_fraction,
            "geometry_surround_pressure": analysis.surround_pressure,
            "geometry_largest_open_arc_deg": analysis.largest_open_arc.width_degrees,
            "geometry_largest_open_arc_center": analysis.largest_open_arc.center_heading,
            "geometry_current_heading_in_open_arc": self._heading_in_open_arc(
                perception.my_angle,
                analysis.largest_open_arc,
            ),
            "geometry_requested_heading_in_open_arc": self._heading_in_open_arc(
                requested_heading,
                analysis.largest_open_arc,
            ),
            "geometry_final_heading_in_open_arc": self._heading_in_open_arc(
                legacy_final_heading,
                analysis.largest_open_arc,
            ),
            "geometry_radar_open_distance_selected": choice.selected_candidate.radar_open_distance,
            "geometry_radar_open_distance_requested": self._candidate_open_distance(
                analysis,
                requested_heading,
            ),
            "geometry_radar_open_distance_final": self._candidate_open_distance(
                analysis,
                legacy_final_heading,
            ),
            "geometry_radar_best_heading": self._best_radar_heading(analysis),
            "geometry_radar_best_open_distance": self._best_radar_distance(analysis),
            "geometry_selected_boost_allowed": selected_boost_allowed.allowed,
            "geometry_selected_boost_reason": selected_boost_allowed.reason,
        }

    @staticmethod
    def _delta(new: float | None, old: float | None) -> float | None:
        if isinstance(new, (int, float)) and isinstance(old, (int, float)):
            return new - old
        return None

    @staticmethod
    def _current_body_clearance(perception: PerceptionState) -> float | None:
        if not perception.visible_obstacles:
            return None
        return min(
            obstacle.distance - (perception.my_radius + obstacle.radius)
            for obstacle in perception.visible_obstacles
        )

    @staticmethod
    def _current_head_clearance(perception: PerceptionState) -> float | None:
        if not perception.visible_snakes:
            return None
        return min(
            enemy.distance - (perception.my_radius + enemy.radius)
            for enemy in perception.visible_snakes
        )

    @staticmethod
    def _heading_in_open_arc(heading: float, open_arc: OpenArc) -> bool | None:
        if open_arc.center_heading is None or open_arc.width_degrees <= 0.0:
            return None
        half_width = math.radians(open_arc.width_degrees) / 2.0
        return abs(LiveGeometryAnalyzer.normalize_angle(heading - open_arc.center_heading)) <= half_width

    @staticmethod
    def _candidate_open_distance(
        analysis: LiveGeometryAnalysis,
        heading: float,
    ) -> float | None:
        candidate = min(
            analysis.candidate_geometry,
            key=lambda item: abs(LiveGeometryAnalyzer.normalize_angle(item.heading - heading)),
            default=None,
        )
        return candidate.radar_open_distance if candidate is not None else None

    @staticmethod
    def _best_radar_heading(analysis: LiveGeometryAnalysis) -> float | None:
        if not analysis.radar_rays:
            return None
        return max(analysis.radar_rays, key=lambda ray: ray.open_distance).heading

    @staticmethod
    def _best_radar_distance(analysis: LiveGeometryAnalysis) -> float | None:
        if not analysis.radar_rays:
            return None
        return max(ray.open_distance for ray in analysis.radar_rays)

    def _selected_boost_allowed(
        self,
        perception: PerceptionState,
        selected_heading: float,
        *,
        requested_boost: bool,
    ) -> BoostSafetyResult:
        if not requested_boost:
            return BoostSafetyResult(False, "not_requested")
        min_turn_radius = perception.my_radius * 2.0 + (perception.my_mass / 100.0)
        eval_result = self.strategy._evaluate_heading(
            selected_heading,
            math.cos(selected_heading),
            math.sin(selected_heading),
            perception,
            min_turn_radius,
        )
        return is_boost_safe(perception, selected_heading, eval_result, min_turn_radius)
