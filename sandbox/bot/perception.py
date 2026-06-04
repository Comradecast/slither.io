from __future__ import annotations
import math
from dataclasses import dataclass, field
from sandbox.vector import Vector2
from sandbox.config import Config

@dataclass
class PerceivedFood:
    pos: Vector2
    value: float
    distance: float
    angle_diff: float
    in_front: bool

@dataclass
class PerceivedSnake:
    id: int
    head: Vector2
    mass: float
    distance: float
    radius: float
    kill_zone_radius: float = 0.0
    encircling: bool = False
    approach_vector: Vector2 = field(default_factory=lambda: Vector2(0.0, 0.0))
    speed: float = Config.BASE_SPEED
    boosting: bool = False
    heading: float = 0.0
    wanted_heading: float | None = None
    velocity: Vector2 | None = None
    scale: float | None = None
    persistent_frames: int = 1
    missing_frames: int = 0
    reacquired: bool = False

@dataclass
class PerceivedThreat:
    pos: Vector2
    source_id: int
    distance: float
    score: float
    angle_diff: float
    in_forward_cone: bool
    radius: float
    segment_index: int | None = None
    velocity: Vector2 | None = None
    persistent_frames: int = 1
    missing_frames: int = 0
    reacquired: bool = False


@dataclass
class PerceivedObstacle:
    pos: Vector2
    source_id: int
    distance: float
    radius: float
    scale: float | None = None
    segment_index: int | None = None


@dataclass
class RecentThreatTrack:
    pos: Vector2
    source_id: int
    segment_index: int | None
    distance: float
    velocity: Vector2 | None
    persistent_frames: int
    missing_frames: int
    reacquired: bool = False


@dataclass
class TrackMemory:
    pos: Vector2
    velocity: Vector2 | None = None
    persistent_frames: int = 1
    missing_frames: int = 0
    reacquired: bool = False

@dataclass
class PerceptionState:
    """The bot's perception of the world."""
    my_id: int
    my_head: Vector2
    my_angle: float
    my_mass: float
    my_speed: float
    my_radius: float
    boundary_distance: float
    my_scale: float | None = None
    visible_food: list[PerceivedFood] = field(default_factory=list)
    visible_snakes: list[PerceivedSnake] = field(default_factory=list)
    nearest_threat: PerceivedThreat | None = None
    highest_threat: PerceivedThreat | None = None
    visible_threats: list[PerceivedThreat] = field(default_factory=list)
    visible_obstacles: list[PerceivedObstacle] = field(default_factory=list)
    active_threat_count: int = 0
    encircled: bool = False
    recent_missing_threats: list[RecentThreatTrack] = field(default_factory=list)
    persistent_threat_count: int = 0
    reacquired_threat_count: int = 0
    recent_missing_threat_count: int = 0
    closing_threat_count: int = 0
    diagnostics: dict[str, object] = field(default_factory=dict)
    raw_hazard: dict[str, object] = field(default_factory=dict)


class Perception:
    """Builds a PerceptionState from raw game state."""
    
    FORWARD_CONE_ANGLE = math.pi / 3  # 60 degrees left or right
    TRACK_MEMORY_TTL_FRAMES = 3
    PERSISTENT_THREAT_FRAMES = 2
    
    def __init__(self, vision_radius: float | None = None):
        self.vision_radius = Config.AI_VISION_RADIUS if vision_radius is None else vision_radius
        self._snake_memory: dict[int, TrackMemory] = {}
        self._threat_memory: dict[tuple[int, int | None], TrackMemory] = {}

    def build(
        self,
        my_snake,
        snakes: list,
        food_items: list,
        raw_hazard: dict[str, object] | None = None,
    ) -> PerceptionState:
        # Distance to boundary from head
        dist_to_center = my_snake.pos.length()
        boundary_distance = Config.WORLD_RADIUS - dist_to_center

        visible_food = []
        for f in food_items:
            dist = my_snake.pos.distance_to(f.pos)
            if dist <= self.vision_radius:
                angle_to_food = math.atan2(f.pos.y - my_snake.pos.y, f.pos.x - my_snake.pos.x)
                angle_diff = self._normalize_angle(angle_to_food - my_snake.angle)
                visible_food.append(PerceivedFood(
                    pos=f.pos.copy(),
                    value=f.value,
                    distance=dist,
                    angle_diff=angle_diff,
                    in_front=abs(angle_diff) <= math.pi / 2,
                ))
                
        # Sort food by distance
        visible_food.sort(key=lambda x: x.distance)

        visible_snakes = []
        threats = []
        obstacles = []
        observed_snakes: set[int] = set()
        raw_enemy_count = 0
        filtered_enemy_count = 0
        enemy_with_body_count = 0
        body_segment_count = 0
        filtered_body_segment_count = 0
        nearest_enemy_head_distance = None
        nearest_enemy_head_snake_id = None
        nearest_enemy_body_distance = None
        nearest_enemy_body_snake_id = None
        
        for s in snakes:
            if s.id == my_snake.id:
                continue
            raw_enemy_count += 1
            if not s.alive:
                filtered_enemy_count += 1
                continue
                
            dist_to_head = my_snake.pos.distance_to(s.pos)
            enemy_radius = Config.get_radius(s.mass)
            if nearest_enemy_head_distance is None or dist_to_head < nearest_enemy_head_distance:
                nearest_enemy_head_distance = dist_to_head
                nearest_enemy_head_snake_id = s.id
            segments = getattr(s, "segments", [])
            if segments:
                enemy_with_body_count += 1
            if dist_to_head <= self.vision_radius:
                snake_memory = self._update_track(
                    self._snake_memory,
                    s.id,
                    s.pos,
                )
                observed_snakes.add(s.id)
                enemy_speed = getattr(s, "speed", Config.BASE_SPEED)
                enemy_heading = getattr(s, "angle", 0.0)
                enemy_wanted_heading = getattr(s, "target_angle", getattr(s, "wang", None))
                velocity = snake_memory.velocity or Vector2(
                    math.cos(enemy_heading) * enemy_speed,
                    math.sin(enemy_heading) * enemy_speed,
                )
                to_me_x = my_snake.pos.x - s.pos.x
                to_me_y = my_snake.pos.y - s.pos.y
                to_me_distance = math.hypot(to_me_x, to_me_y)
                if to_me_distance > 0.0:
                    unit_to_me = Vector2(to_me_x / to_me_distance, to_me_y / to_me_distance)
                    closing_speed = max(0.0, velocity.x * unit_to_me.x + velocity.y * unit_to_me.y)
                    approach_vector = Vector2(unit_to_me.x * closing_speed, unit_to_me.y * closing_speed)
                else:
                    approach_vector = Vector2(0.0, 0.0)
                kill_zone_radius = enemy_radius + enemy_speed * 0.5
                encircling = self._is_encircling(
                    my_snake.pos,
                    s.pos,
                    enemy_heading,
                    enemy_wanted_heading,
                    enemy_speed,
                    kill_zone_radius,
                )
                visible_snakes.append(PerceivedSnake(
                    id=s.id, 
                    head=s.pos.copy(), 
                    mass=s.mass, 
                    distance=dist_to_head, 
                    radius=enemy_radius,
                    kill_zone_radius=kill_zone_radius,
                    encircling=encircling,
                    approach_vector=approach_vector,
                    speed=enemy_speed,
                    boosting=getattr(s, "boosting", False),
                    heading=enemy_heading,
                    wanted_heading=enemy_wanted_heading,
                    velocity=snake_memory.velocity,
                    scale=getattr(s, "scale", None),
                    persistent_frames=snake_memory.persistent_frames,
                    missing_frames=snake_memory.missing_frames,
                    reacquired=snake_memory.reacquired,
                ))
                angle_to_threat = math.atan2(s.pos.y - my_snake.pos.y, s.pos.x - my_snake.pos.x)
                angle_diff = self._normalize_angle(angle_to_threat - my_snake.angle)
                in_forward_cone = abs(angle_diff) < self.FORWARD_CONE_ANGLE
                score = (self.vision_radius - dist_to_head) * (2.0 if in_forward_cone else 1.0)
                if encircling:
                    score *= 1.5
                threats.append(PerceivedThreat(
                    pos=s.pos.copy(),
                    source_id=s.id,
                    distance=dist_to_head,
                    score=score,
                    angle_diff=angle_diff,
                    in_forward_cone=in_forward_cone,
                    radius=enemy_radius,
                    segment_index=None,
                    velocity=snake_memory.velocity,
                    persistent_frames=snake_memory.persistent_frames,
                    missing_frames=snake_memory.missing_frames,
                    reacquired=snake_memory.reacquired,
                ))
                
            for i, segment in enumerate(segments):
                dist = my_snake.pos.distance_to(segment)
                if nearest_enemy_body_distance is None or dist < nearest_enemy_body_distance:
                    nearest_enemy_body_distance = dist
                    nearest_enemy_body_snake_id = s.id
                if dist > self.vision_radius:
                    filtered_body_segment_count += 1
                    continue
                sample_stride = max(1, int(dist / max(1.0, Config.get_radius(my_snake.mass) * 4.0)))
                if i % sample_stride != 0:
                    filtered_body_segment_count += 1
                    continue
                body_segment_count += 1
                obstacles.append(PerceivedObstacle(
                    pos=segment.copy(),
                    source_id=s.id,
                    distance=dist,
                    radius=enemy_radius,
                    scale=getattr(s, "scale", None),
                    segment_index=i,
                ))
                    
        self._age_missing_tracks(self._snake_memory, observed_snakes)

        # Sort threats by score descending (highest score first)
        threats.sort(key=lambda x: x.score, reverse=True)
        obstacles.sort(key=lambda x: x.distance)
        
        highest_threat = threats[0] if threats else None
        
        # Sort by distance for nearest_threat
        threats_by_dist = sorted(threats, key=lambda x: x.distance)
        nearest_threat = threats_by_dist[0] if threats_by_dist else None
        recent_missing_threats = self._recent_missing_threats(my_snake)
        persistent_threat_count = sum(
            1
            for threat in threats
            if threat.persistent_frames >= self.PERSISTENT_THREAT_FRAMES
        )
        reacquired_threat_count = sum(1 for threat in threats if threat.reacquired)
        closing_threat_count = sum(
            1
            for threat in threats
            if self._is_closing_track(my_snake.pos, threat.pos, threat.velocity)
        )
        active_threat_count = sum(
            1
            for snake in visible_snakes
            if snake.distance <= snake.kill_zone_radius * 3.0
        )
        encircled = self._is_encircled(my_snake.pos, obstacles, boundary_distance)
        diagnostics = {
            "perception_raw_enemy_count": raw_enemy_count,
            "perception_processed_enemy_count": len(visible_snakes),
            "perception_enemy_with_body_count": enemy_with_body_count,
            "perception_body_segment_count": body_segment_count,
            "perception_threat_candidate_count": len(threats),
            "perception_active_threat_count": active_threat_count,
            "perception_filtered_enemy_count": filtered_enemy_count + max(0, raw_enemy_count - filtered_enemy_count - len(visible_snakes)),
            "perception_filtered_body_segment_count": filtered_body_segment_count,
            "perception_nearest_enemy_head_distance": nearest_enemy_head_distance,
            "perception_nearest_enemy_body_distance": nearest_enemy_body_distance,
            "perception_nearest_enemy_body_snake_id": nearest_enemy_body_snake_id,
            "perception_nearest_enemy_head_snake_id": nearest_enemy_head_snake_id,
        }

        return PerceptionState(
            my_id=my_snake.id,
            my_head=my_snake.pos.copy(),
            my_angle=my_snake.angle,
            my_mass=my_snake.mass,
            my_speed=my_snake.speed,
            my_radius=Config.get_radius(my_snake.mass),
            my_scale=getattr(my_snake, "scale", None),
            boundary_distance=boundary_distance,
            visible_food=visible_food,
            visible_snakes=visible_snakes,
            nearest_threat=nearest_threat,
            highest_threat=highest_threat,
            visible_threats=threats,
            visible_obstacles=obstacles,
            active_threat_count=active_threat_count,
            encircled=encircled,
            recent_missing_threats=recent_missing_threats,
            persistent_threat_count=persistent_threat_count,
            reacquired_threat_count=reacquired_threat_count,
            recent_missing_threat_count=len(recent_missing_threats),
            closing_threat_count=closing_threat_count,
            diagnostics=diagnostics,
            raw_hazard=dict(raw_hazard or {}),
        )

    def _is_encircled(
        self,
        head: Vector2,
        obstacles: list[PerceivedObstacle],
        boundary_distance: float,
    ) -> bool:
        open_rays = 0
        for index in range(8):
            heading = index * math.tau / 8.0
            ray_dx = math.cos(heading)
            ray_dy = math.sin(heading)
            first_hit = self._boundary_distance_along_ray(head, ray_dx, ray_dy)
            for obstacle in obstacles:
                tx = obstacle.pos.x - head.x
                ty = obstacle.pos.y - head.y
                along = tx * ray_dx + ty * ray_dy
                if along <= 0.0 or along >= first_hit:
                    continue
                lateral = abs(-tx * ray_dy + ty * ray_dx)
                if lateral <= obstacle.radius:
                    first_hit = along
            if first_hit > 1500.0:
                open_rays += 1
        return open_rays < 3 and boundary_distance > 0.0

    @staticmethod
    def _boundary_distance_along_ray(head: Vector2, ray_dx: float, ray_dy: float) -> float:
        projection = head.x * ray_dx + head.y * ray_dy
        distance_from_center_sq = head.x * head.x + head.y * head.y
        radius_sq = Config.WORLD_RADIUS * Config.WORLD_RADIUS
        discriminant = projection * projection + radius_sq - distance_from_center_sq
        if discriminant <= 0.0:
            return 0.0
        return max(0.0, -projection + math.sqrt(discriminant))

    @staticmethod
    def _is_encircling(
        my_head: Vector2,
        enemy_head: Vector2,
        enemy_heading: float,
        enemy_wanted_heading: float | None,
        enemy_speed: float,
        kill_zone_radius: float,
    ) -> bool:
        wanted_heading = enemy_heading if enemy_wanted_heading is None else enemy_wanted_heading
        turn_delta = abs(Perception._normalize_angle(wanted_heading - enemy_heading))
        if turn_delta < math.radians(20.0):
            return False
        to_me_x = my_head.x - enemy_head.x
        to_me_y = my_head.y - enemy_head.y
        distance = math.hypot(to_me_x, to_me_y)
        if distance > kill_zone_radius * 3.0:
            return False
        forward_x = math.cos(enemy_heading)
        forward_y = math.sin(enemy_heading)
        lateral = abs(-to_me_x * forward_y + to_me_y * forward_x)
        return lateral <= max(kill_zone_radius, enemy_speed)

    @staticmethod
    def _update_track(
        memory: dict,
        key,
        pos: Vector2,
    ) -> TrackMemory:
        previous = memory.get(key)
        if previous is None:
            updated = TrackMemory(pos=pos.copy())
        else:
            updated = TrackMemory(
                pos=pos.copy(),
                velocity=Vector2(
                    pos.x - previous.pos.x,
                    pos.y - previous.pos.y,
                ),
                persistent_frames=previous.persistent_frames + 1,
                missing_frames=0,
                reacquired=previous.missing_frames > 0,
            )
        memory[key] = updated
        return updated

    @classmethod
    def _age_missing_tracks(cls, memory: dict, observed_keys: set) -> None:
        for key in list(memory.keys()):
            if key in observed_keys:
                continue
            track = memory[key]
            track.missing_frames += 1
            if track.missing_frames > cls.TRACK_MEMORY_TTL_FRAMES:
                del memory[key]

    def _recent_missing_threats(self, my_snake) -> list[RecentThreatTrack]:
        tracks = []
        for (source_id, segment_index), track in self._threat_memory.items():
            if track.missing_frames <= 0:
                continue
            tracks.append(RecentThreatTrack(
                pos=track.pos.copy(),
                source_id=source_id,
                segment_index=segment_index,
                distance=my_snake.pos.distance_to(track.pos),
                velocity=track.velocity,
                persistent_frames=track.persistent_frames,
                missing_frames=track.missing_frames,
            ))
        tracks.sort(
            key=lambda track: (
                track.missing_frames,
                track.distance,
                track.source_id,
                -1 if track.segment_index is None else track.segment_index,
            )
        )
        return tracks

    @staticmethod
    def _is_closing_track(head: Vector2, pos: Vector2, velocity: Vector2 | None) -> bool:
        if velocity is None:
            return False
        to_head_x = head.x - pos.x
        to_head_y = head.y - pos.y
        return velocity.x * to_head_x + velocity.y * to_head_y > 0.0

    @staticmethod
    def _normalize_angle(angle: float) -> float:
        return (angle + math.pi) % (2 * math.pi) - math.pi
