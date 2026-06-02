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
class BodyCapsule:
    snake_id: int | None
    ax: float
    ay: float
    bx: float
    by: float
    radius: float
    kind: str = "body"


@dataclass(frozen=True)
class HeadDisk:
    snake_id: int | None
    x: float
    y: float
    radius: float
    heading: float
    wanted_heading: float | None
    speed: float
    velocity_x: float | None = None
    velocity_y: float | None = None
    current_velocity_x: float | None = None
    current_velocity_y: float | None = None
    intended_velocity_x: float | None = None
    intended_velocity_y: float | None = None
    turn_intent_angle: float = 0.0
    turn_intent_direction: int = 0
    prediction_heading: float | None = None
    kind: str = "head"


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
class TrajectorySample:
    frame: int
    elapsed: float
    x: float
    y: float
    heading: float
    body_clearance: float | None
    head_clearance: float | None
    boundary_clearance: float | None
    min_clearance: float | None


@dataclass(frozen=True)
class SweptTrajectoryClearance:
    heading: float
    samples: tuple[TrajectorySample, ...]
    min_body_clearance: float | None
    min_head_clearance: float | None
    min_boundary_clearance: float | None
    min_total_clearance: float | None
    clearance_trend: float | None
    recovery_score: float
    collision_imminent: bool
    current_body_clearance: float | None = None
    current_head_clearance: float | None = None
    current_boundary_clearance: float | None = None
    current_total_clearance: float | None = None
    current_clearance_included: bool = False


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
    swept_min_body_clearance: float | None
    swept_min_head_clearance: float | None
    swept_min_boundary_clearance: float | None
    swept_min_total_clearance: float | None
    swept_clearance_trend: float | None
    swept_collision_imminent: bool
    swept_recovery_score: float
    radar_open_but_swept_blocked: bool
    turn_cost: float
    score: float
    reason: str | None
    current_body_clearance: float | None = None
    current_head_clearance: float | None = None
    current_boundary_clearance: float | None = None
    current_total_clearance: float | None = None
    current_clearance_included: bool = False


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
    BODY_SAFETY_BUFFER = 2.0
    HEAD_SAFETY_BUFFER = 2.0
    BOUNDARY_SAFETY_BUFFER = 0.0
    BODY_DANGER_CLEARANCE = 30.0
    HEAD_DANGER_CLEARANCE = 50.0
    TOTAL_DANGER_CLEARANCE = 30.0
    MAX_TURN_RADIANS_PER_SAMPLE = Config.BASE_TURN_RATE * PROJECTED_DT
    W_SWEPT_TOTAL_CLEARANCE = 1000.0
    W_SWEPT_BODY_CLEARANCE = 700.0
    W_SWEPT_HEAD_CLEARANCE = 500.0
    W_SWEPT_TREND = 250.0
    W_RADAR_OPEN = 40.0
    W_OPEN_ARC = 40.0
    W_BOUNDARY = 160.0
    W_TURN_COST = 35.0
    COLLISION_IMMINENT_PENALTY = 2000.0
    DANGER_BUFFER_PENALTY_PER_UNIT = 55.0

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

    def body_capsules(self, perception: PerceptionState) -> tuple[BodyCapsule, ...]:
        player_radius = self.player_radius(perception)
        grouped: dict[int | None, list[tuple[int | None, float, float, float]]] = {}
        for obstacle in perception.visible_obstacles:
            radius = (
                player_radius
                + self.scale_radius(
                    scale=obstacle.scale,
                    fallback_radius=obstacle.radius,
                    multiplier=self.BODY_RADIUS_MULTIPLIER,
                )
                + self.BODY_SAFETY_BUFFER
            )
            grouped.setdefault(obstacle.source_id, []).append((
                obstacle.segment_index,
                obstacle.pos.x,
                obstacle.pos.y,
                radius,
            ))

        capsules: list[BodyCapsule] = []
        for snake_id, points in grouped.items():
            if all(segment_index is not None for segment_index, *_ in points):
                points = sorted(points, key=lambda point: point[0])
            for _segment_index, x, y, radius in points:
                capsules.append(BodyCapsule(snake_id, x, y, x, y, radius))
            for first, second in zip(points, points[1:]):
                _first_segment, ax, ay, first_radius = first
                _second_segment, bx, by, second_radius = second
                capsules.append(BodyCapsule(
                    snake_id,
                    ax,
                    ay,
                    bx,
                    by,
                    max(first_radius, second_radius),
                ))
        return tuple(capsules)

    def head_disks(self, perception: PerceptionState) -> tuple[HeadDisk, ...]:
        player_radius = self.player_radius(perception)
        heads: list[HeadDisk] = []
        for enemy in perception.visible_snakes:
            radius = (
                player_radius
                + self.scale_radius(
                    scale=enemy.scale,
                    fallback_radius=enemy.radius,
                    multiplier=self.HEAD_RADIUS_MULTIPLIER,
                )
                + self.HEAD_SAFETY_BUFFER
            )
            velocity_x = enemy.velocity.x if enemy.velocity is not None else None
            velocity_y = enemy.velocity.y if enemy.velocity is not None else None
            speed = max(1.0, enemy.speed)
            current_velocity_x = math.cos(enemy.heading) * speed
            current_velocity_y = math.sin(enemy.heading) * speed
            wanted_heading = enemy.heading if enemy.wanted_heading is None else enemy.wanted_heading
            turn_delta = self.normalize_angle(wanted_heading - enemy.heading)
            prediction_heading = self.normalize_angle(
                enemy.heading + turn_delta * Config.ENEMY_WANG_BLEND
            )
            intended_velocity_x = math.cos(prediction_heading) * speed
            intended_velocity_y = math.sin(prediction_heading) * speed
            heads.append(HeadDisk(
                snake_id=enemy.id,
                x=enemy.head.x,
                y=enemy.head.y,
                radius=radius,
                heading=enemy.heading,
                wanted_heading=enemy.wanted_heading,
                speed=speed,
                velocity_x=velocity_x,
                velocity_y=velocity_y,
                current_velocity_x=current_velocity_x,
                current_velocity_y=current_velocity_y,
                intended_velocity_x=intended_velocity_x,
                intended_velocity_y=intended_velocity_y,
                turn_intent_angle=abs(turn_delta),
                turn_intent_direction=0 if turn_delta == 0.0 else (1 if turn_delta > 0.0 else -1),
                prediction_heading=prediction_heading,
            ))
        return tuple(heads)

    def analyze(
        self,
        perception: PerceptionState,
        candidate_headings: list[float] | tuple[float, ...],
        *,
        start_heading: float | None = None,
    ) -> LiveGeometryAnalysis:
        obstacles = self.geometry_obstacles(perception)
        body_capsules = self.body_capsules(perception)
        head_disks = self.head_disks(perception)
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
                body_capsules=body_capsules,
                head_disks=head_disks,
                start_heading=start_heading,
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
        body_capsules: tuple[BodyCapsule, ...] | None = None,
        head_disks: tuple[HeadDisk, ...] | None = None,
        start_heading: float | None = None,
    ) -> CandidateGeometry:
        obstacles = self.geometry_obstacles(perception) if obstacles is None else obstacles
        sectors = self._angular_sectors(obstacles) if sectors is None else sectors
        radar_rays = self._radar_scan(perception, obstacles) if radar_rays is None else radar_rays
        largest_open_arc = self._largest_open_arc(sectors) if largest_open_arc is None else largest_open_arc
        body_capsules = self.body_capsules(perception) if body_capsules is None else body_capsules
        head_disks = self.head_disks(perception) if head_disks is None else head_disks
        swept = self.swept_trajectory_clearance(
            perception,
            heading,
            body_capsules=body_capsules,
            head_disks=head_disks,
            start_heading=start_heading,
        )
        projected = self._projected_clearance_from_swept(swept)
        radar_ray = self._nearest_radar_ray(heading, radar_rays)
        sector = sectors[self._sector_index(heading)] if sectors else None
        boundary_forward_distance = self._boundary_distance_along_ray(
            perception,
            math.cos(heading),
            math.sin(heading),
        )
        open_arc_alignment_score = self._open_arc_alignment(heading, largest_open_arc)
        movement_heading = perception.my_angle if start_heading is None else self.normalize_angle(start_heading)
        turn_cost = abs(self.normalize_angle(heading - movement_heading))
        body_clearance = swept.min_body_clearance
        head_clearance = swept.min_head_clearance
        total_clearance = swept.min_total_clearance
        boundary_clearance = swept.min_boundary_clearance
        radar_open_but_swept_blocked = (
            radar_ray is not None
            and radar_ray.open_distance >= self.RADAR_DISTANCE * 0.75
            and swept.collision_imminent
        )
        score = (
            self._normalized_clearance(total_clearance) * self.W_SWEPT_TOTAL_CLEARANCE
            + self._normalized_clearance(body_clearance) * self.W_SWEPT_BODY_CLEARANCE
            + self._normalized_clearance(head_clearance) * self.W_SWEPT_HEAD_CLEARANCE
            + self._normalized_clearance(swept.clearance_trend) * self.W_SWEPT_TREND
            + self._normalized_distance(radar_ray.open_distance if radar_ray else None) * self.W_RADAR_OPEN
            + open_arc_alignment_score * self.W_OPEN_ARC
            + self._normalized_boundary(boundary_clearance) * self.W_BOUNDARY
            - turn_cost * self.W_TURN_COST
        )
        score -= self._danger_buffer_penalty(body_clearance, head_clearance, total_clearance)
        if swept.collision_imminent:
            score -= self.COLLISION_IMMINENT_PENALTY
        reason = None
        if swept.collision_imminent:
            reason = "swept_collision_imminent"
        if body_clearance is not None and body_clearance < 0.0:
            reason = "negative_swept_body_clearance"
        elif head_clearance is not None and head_clearance < 0.0:
            reason = "negative_swept_head_clearance"
        elif boundary_clearance is not None and boundary_clearance < 0.0:
            reason = "negative_swept_boundary_clearance"
        elif radar_open_but_swept_blocked:
            reason = "radar_open_but_swept_blocked"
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
            swept_min_body_clearance=swept.min_body_clearance,
            swept_min_head_clearance=swept.min_head_clearance,
            swept_min_boundary_clearance=swept.min_boundary_clearance,
            swept_min_total_clearance=swept.min_total_clearance,
            swept_clearance_trend=swept.clearance_trend,
            swept_collision_imminent=swept.collision_imminent,
            swept_recovery_score=swept.recovery_score,
            radar_open_but_swept_blocked=radar_open_but_swept_blocked,
            turn_cost=turn_cost,
            score=score,
            reason=reason,
            current_body_clearance=swept.current_body_clearance,
            current_head_clearance=swept.current_head_clearance,
            current_boundary_clearance=swept.current_boundary_clearance,
            current_total_clearance=swept.current_total_clearance,
            current_clearance_included=swept.current_clearance_included,
        )

    def swept_trajectory_clearance(
        self,
        perception: PerceptionState,
        heading: float,
        *,
        body_capsules: tuple[BodyCapsule, ...] | None = None,
        head_disks: tuple[HeadDisk, ...] | None = None,
        start_heading: float | None = None,
    ) -> SweptTrajectoryClearance:
        body_capsules = self.body_capsules(perception) if body_capsules is None else body_capsules
        head_disks = self.head_disks(perception) if head_disks is None else head_disks
        body_clearances: list[float | None] = []
        head_clearances: list[float | None] = []
        boundary_clearances: list[float | None] = []
        min_clearances: list[float | None] = []
        samples: list[TrajectorySample] = []
        speed = max(1.0, perception.my_speed)
        x = perception.my_head.x
        y = perception.my_head.y
        current_heading = (
            perception.my_angle
            if start_heading is None
            else self.normalize_angle(float(start_heading))
        )
        horizon_set = set(self.PROJECTED_CLEARANCE_HORIZONS)
        max_horizon = max(self.PROJECTED_CLEARANCE_HORIZONS)
        target_heading = self.normalize_angle(heading)

        current_sample = self._trajectory_sample(
            perception,
            frame=0,
            elapsed=0.0,
            x=x,
            y=y,
            heading=current_heading,
            body_capsules=body_capsules,
            head_disks=head_disks,
        )
        body_clearances.append(current_sample.body_clearance)
        head_clearances.append(current_sample.head_clearance)
        boundary_clearances.append(current_sample.boundary_clearance)
        min_clearances.append(current_sample.min_clearance)
        samples.append(current_sample)

        for frame in range(1, max_horizon + 1):
            delta = self.normalize_angle(target_heading - current_heading)
            clamped_delta = max(
                -self.MAX_TURN_RADIANS_PER_SAMPLE,
                min(self.MAX_TURN_RADIANS_PER_SAMPLE, delta),
            )
            current_heading = self.normalize_angle(current_heading + clamped_delta)
            x += math.cos(current_heading) * speed * self.PROJECTED_DT
            y += math.sin(current_heading) * speed * self.PROJECTED_DT
            elapsed = frame * self.PROJECTED_DT
            if frame not in horizon_set:
                continue
            sample = self._trajectory_sample(
                perception,
                frame=frame,
                elapsed=elapsed,
                x=x,
                y=y,
                heading=current_heading,
                body_capsules=body_capsules,
                head_disks=head_disks,
            )
            body_clearances.append(sample.body_clearance)
            head_clearances.append(sample.head_clearance)
            boundary_clearances.append(sample.boundary_clearance)
            min_clearances.append(sample.min_clearance)
            samples.append(sample)

        first_clearance = min_clearances[0] if min_clearances else None
        last_clearance = min_clearances[-1] if min_clearances else None
        clearance_trend = (
            last_clearance - first_clearance
            if first_clearance is not None and last_clearance is not None
            else None
        )
        min_total_clearance = self._min_or_none(min_clearances)
        recovery_score = (
            self._normalized_clearance(min_total_clearance)
            + 0.5 * self._normalized_clearance(clearance_trend)
        )
        collision_imminent = any(
            value is not None and value < 0.0
            for value in min_clearances
        )
        return SweptTrajectoryClearance(
            heading=target_heading,
            samples=tuple(samples),
            min_body_clearance=self._min_or_none(body_clearances),
            min_head_clearance=self._min_or_none(head_clearances),
            min_boundary_clearance=self._min_or_none(boundary_clearances),
            min_total_clearance=min_total_clearance,
            clearance_trend=clearance_trend,
            recovery_score=recovery_score,
            collision_imminent=collision_imminent,
            current_body_clearance=current_sample.body_clearance,
            current_head_clearance=current_sample.head_clearance,
            current_boundary_clearance=current_sample.boundary_clearance,
            current_total_clearance=current_sample.min_clearance,
            current_clearance_included=True,
        )

    def _trajectory_sample(
        self,
        perception: PerceptionState,
        *,
        frame: int,
        elapsed: float,
        x: float,
        y: float,
        heading: float,
        body_capsules: tuple[BodyCapsule, ...],
        head_disks: tuple[HeadDisk, ...],
    ) -> TrajectorySample:
        body_clearance = self.nearest_clearance_to_body_capsules(x, y, body_capsules)
        head_clearance = self.nearest_clearance_to_projected_heads(x, y, head_disks, elapsed)
        boundary_clearance = (
            Config.WORLD_RADIUS
            - math.hypot(x, y)
            - self.player_radius(perception)
            - self.BOUNDARY_SAFETY_BUFFER
        )
        min_clearance = self._min_or_none([
            body_clearance,
            head_clearance,
            boundary_clearance,
        ])
        return TrajectorySample(
            frame=frame,
            elapsed=elapsed,
            x=x,
            y=y,
            heading=heading,
            body_clearance=body_clearance,
            head_clearance=head_clearance,
            boundary_clearance=boundary_clearance,
            min_clearance=min_clearance,
        )

    def _projected_clearance_from_swept(
        self,
        swept: SweptTrajectoryClearance,
    ) -> dict[str, float | None]:
        future_samples = [sample for sample in swept.samples if sample.frame > 0]
        body_clearances = [sample.body_clearance for sample in future_samples]
        head_clearances = [sample.head_clearance for sample in future_samples]
        while len(body_clearances) < 4:
            body_clearances.append(None)
        while len(head_clearances) < 4:
            head_clearances.append(None)
        return {
            "projected_body_clearance_t1": body_clearances[0],
            "projected_body_clearance_t3": body_clearances[1],
            "projected_body_clearance_t6": body_clearances[2],
            "projected_body_clearance_t10": body_clearances[3],
            "min_projected_body_clearance": swept.min_body_clearance,
            "projected_head_clearance_t1": head_clearances[0],
            "projected_head_clearance_t3": head_clearances[1],
            "projected_head_clearance_t6": head_clearances[2],
            "projected_head_clearance_t10": head_clearances[3],
            "min_projected_head_clearance": swept.min_head_clearance,
            "clearance_trend": swept.clearance_trend,
        }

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

    @staticmethod
    def distance_point_to_segment(
        px: float,
        py: float,
        ax: float,
        ay: float,
        bx: float,
        by: float,
    ) -> float:
        dx = bx - ax
        dy = by - ay
        segment_len_sq = dx * dx + dy * dy
        if segment_len_sq <= 0.0:
            return math.hypot(px - ax, py - ay)
        t = ((px - ax) * dx + (py - ay) * dy) / segment_len_sq
        t = max(0.0, min(1.0, t))
        closest_x = ax + t * dx
        closest_y = ay + t * dy
        return math.hypot(px - closest_x, py - closest_y)

    @classmethod
    def distance_point_to_capsule_clearance(
        cls,
        px: float,
        py: float,
        capsule: BodyCapsule,
    ) -> float:
        return (
            cls.distance_point_to_segment(px, py, capsule.ax, capsule.ay, capsule.bx, capsule.by)
            - capsule.radius
        )

    @classmethod
    def nearest_clearance_to_body_capsules(
        cls,
        px: float,
        py: float,
        capsules: tuple[BodyCapsule, ...],
    ) -> float | None:
        values = [
            cls.distance_point_to_capsule_clearance(px, py, capsule)
            for capsule in capsules
        ]
        return min(values) if values else None

    @staticmethod
    def nearest_clearance_to_projected_heads(
        px: float,
        py: float,
        heads: tuple[HeadDisk, ...],
        elapsed: float,
    ) -> float | None:
        values = []
        for head in heads:
            if head.intended_velocity_x is not None and head.intended_velocity_y is not None:
                head_x = head.x + head.intended_velocity_x * elapsed
                head_y = head.y + head.intended_velocity_y * elapsed
            elif head.velocity_x is not None and head.velocity_y is not None:
                head_x = head.x + head.velocity_x * elapsed
                head_y = head.y + head.velocity_y * elapsed
            else:
                heading = head.wanted_heading if head.wanted_heading is not None else head.heading
                head_x = head.x + math.cos(heading) * head.speed * elapsed
                head_y = head.y + math.sin(heading) * head.speed * elapsed
            values.append(math.hypot(head_x - px, head_y - py) - head.radius)
        return min(values) if values else None

    def _projected_clearance(
        self,
        perception: PerceptionState,
        heading: float,
    ) -> dict[str, float | None]:
        swept = self.swept_trajectory_clearance(perception, heading)
        return self._projected_clearance_from_swept(swept)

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
            "swept_min_body_clearance": candidate.swept_min_body_clearance,
            "swept_min_head_clearance": candidate.swept_min_head_clearance,
            "swept_min_boundary_clearance": candidate.swept_min_boundary_clearance,
            "swept_min_total_clearance": candidate.swept_min_total_clearance,
            "swept_clearance_trend": candidate.swept_clearance_trend,
            "swept_collision_imminent": candidate.swept_collision_imminent,
            "swept_recovery_score": candidate.swept_recovery_score,
            "radar_open_but_swept_blocked": candidate.radar_open_but_swept_blocked,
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
        swept_score_delta = choice.selected_score - choice.legacy_final_candidate.score
        radar_clearance_disagreement = any(
            candidate.radar_open_but_swept_blocked
            for candidate in analysis.candidate_geometry
        )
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
            "geometry_swept_selected_min_clearance": choice.selected_candidate.swept_min_total_clearance,
            "geometry_swept_selected_body_clearance": choice.selected_candidate.swept_min_body_clearance,
            "geometry_swept_selected_head_clearance": choice.selected_candidate.swept_min_head_clearance,
            "geometry_swept_selected_boundary_clearance": choice.selected_candidate.swept_min_boundary_clearance,
            "geometry_swept_selected_clearance_trend": choice.selected_candidate.swept_clearance_trend,
            "geometry_swept_selected_collision_imminent": choice.selected_candidate.swept_collision_imminent,
            "geometry_swept_legacy_min_clearance": choice.legacy_final_candidate.swept_min_total_clearance,
            "geometry_swept_legacy_clearance_trend": choice.legacy_final_candidate.swept_clearance_trend,
            "geometry_swept_score_delta_vs_legacy": swept_score_delta,
            "geometry_radar_clearance_disagreement": radar_clearance_disagreement,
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
