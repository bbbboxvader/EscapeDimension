"""Escape Dimension simulation. No graphics dependency: run tests headlessly."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from math import hypot, ceil, sin, cos, atan2, pi
import json
from pathlib import Path
from visuals import (KNIFE_FRAME_ENDS, KNIFE_IMPACT_TIME, direction_index,
                     torso_angle, deform_upper_point, PATIENT_EYE_HEIGHT,
                     PATIENT_SIDE_DEAD_ZONE, patient_look_target, ease_patient_look)
from navigation import Navigator
from hazards import GravityLock, LaserBeam, ObservationWindow, Seam
from space import turn_point,turn_box,gravity_frame

WIDTH, HEIGHT = 1280, 800
LEFT, RIGHT, BOTTOM, TOP = 76.0, 1204.0, 154.0, 666.0
GRAVITY = 880.0
JUMP_HEIGHT = 50.0
JUMP_SPEED = (2*GRAVITY*JUMP_HEIGHT)**.5
ENEMY_JUMP_SPEED = 420.0
PLAYER_HALF = 22.0
PLAYER_HP = 3
ENEMY_MAGAZINE = 36
ENEMY_RELOAD_TIME = 2.0
GUARD_SIGHT = 540.0
SIGHT_HALF_ANGLE = pi/7
MAX_GRENADES = 4
BOSS_SHIFT_COOLDOWN = 7.0
KNIFE_THROW_COOLDOWN = .8
ROLL_DURATION = .24
ROLL_COOLDOWN = .85
ROLL_SPEED = 640.
DEATH_DURATION = .8
ENEMY_BULLET_SPEED = 320.0
BLAST_RADIUS = 148.0
MIN_LETHAL_FALL = 80.0
RECALL_SPEED = 1500.0
RECALL_CATCH = 110.0
FALL_TIERS = (500.0, 700.0, 900.0)
PATROL_SPEED = 70.0
PATROL_RANGE = 170.0
SEARCH_TIME = 4.0
FIRE_WINDUP = .45
FIRE_INTERVAL = .085
GRENADE_VOLLEY = 6
VOLLEY_INTERVAL = .3
VOLLEY_RELOAD = 3.5
SPRING_HEIGHT = 480.0
SPRING_SPEED = (2*GRAVITY*SPRING_HEIGHT)**.5
SPRING_HALF = 30.0
SUPPLY_HALF = 31.0
TOWER_DECK = 16.0
PORTAL_LIFE = .7
COMBO_WINDOW = 2.5
KILL_SCORE = 100
ASSASSIN_BONUS = 150
BOSS_SCORE = 1000
BOSS_KINDS = ('midboss', 'finalboss')


def clamp(value, low, high):
    return max(low, min(high, value))


def unit(dx, dy):
    length = hypot(dx, dy)
    return (dx / length, dy / length) if length > 0.00001 else (1.0, 0.0)


def segment_box(x1, y1, x2, y2, box, padding=0.0):
    """Time of first contact of a segment with an expanded AABB, or None."""
    left, bottom, right, top = box
    enter, leave = 0.0, 1.0
    for origin, delta, low, high in ((x1, x2-x1, left-padding, right+padding),
                                    (y1, y2-y1, bottom-padding, top+padding)):
        if abs(delta) < 1e-9:
            if origin < low or origin > high:
                return None
        else:
            a, b = (low-origin)/delta, (high-origin)/delta
            if a > b:
                a, b = b, a
            enter, leave = max(enter, a), min(leave, b)
            if enter > leave:
                return None
    return enter


@dataclass
class Actor:
    x: float
    y: float
    kind: str = "player"
    vy: float = 0.0
    alive: bool = True
    timer: float = 1.8
    aim_x: float = 0.0
    aim_y: float = 0.0
    winding: bool = False
    facing: int = 0
    moving: bool = False
    walk_distance: float = 0.0
    death_elapsed: float = 0.0
    route: list = field(default_factory=list)
    nav_left: float = 0.0
    nav_revision: int = -1
    nav_goal: tuple = (0.0,0.0)
    hp: int = 1
    max_hp: int = 1
    alerted: bool = True
    attack_cycle: int = 0
    phase: int = 1
    hurt_left: float = 0.0
    burst_left: int = 0
    burst_total: int = 0
    burst_delay: float = 0.0
    burst_angle: float = 0.0
    body_turn: int = 0
    look_angle: float | None = None
    ammo: int = ENEMY_MAGAZINE
    reload_left: float = 0.0
    grenade_left: float = 1.1
    sees_player: bool = False
    fall: float = 0.0
    home_x: float | None = None
    home_y: float | None = None
    patrol_dir: int = 1
    patrol_index: int = 0
    patrol_stuck: float = 0.0
    last_seen: tuple | None = None
    search_left: float = 0.0

    def __post_init__(self):
        if self.max_hp == 1:
            self.hp = self.max_hp = {'player': PLAYER_HP, 'midboss': 18, 'finalboss': 36}.get(self.kind, 2)
        if self.look_angle is None:
            self.look_angle = self.facing*pi/4

    @property
    def half_width(self):
        return 32 if self.kind == 'finalboss' else 26 if self.kind == 'midboss' else 15

    @property
    def head_height(self):
        return 92 if self.kind == 'finalboss' else 74 if self.kind == 'midboss' else 48

    @property
    def box(self):
        # y is the foot anchor plus 22px. Include the sprite's head and torso.
        if not self.body_turn:
            half=self.half_width
            return self.x-half,self.y-22,self.x+half,self.y+self.head_height
        a,b,c,d=turn_box((-self.half_width,-22,self.half_width,self.head_height),-self.body_turn)
        return self.x+a,self.y+b,self.x+c,self.y+d


@dataclass
class Crate:
    x: float
    y: float
    vx: float = 0.0
    vy: float = 0.0
    held: bool = False
    hit_actors: set = field(default_factory=set)
    fall_distance: float = 0.0

    @property
    def box(self):
        return self.x-23, self.y-23, self.x+23, self.y+23


@dataclass
class ThrownKnife:
    x: float
    y: float
    vx: float = 0.0
    vy: float = 0.0
    fall_distance: float = 0.0
    hit_actors: set = field(default_factory=set)
    direct: bool = False
    returning: bool = False
    path: list = field(default_factory=list)

    @property
    def box(self):return self.x-9,self.y-9,self.x+9,self.y+9


@dataclass
class KnifeAction:
    kind: str
    direction: tuple[float, float]
    elapsed: float = 0.


@dataclass
class Bullet:
    x: float
    y: float
    vx: float
    vy: float
    owner: str
    life: float = 3.0
    style: str = 'normal'


@dataclass
class Grenade:
    x: float
    y: float
    vx: float
    vy: float
    fuse: float = 1.6
    radius: float = BLAST_RADIUS
    age: float = 0.0
    flight_time: float = 1.0
    source: Actor | None = None
    redirected: bool = False
    redirect_count: int = 0


@dataclass
class Blast:
    x: float
    y: float
    radius: float
    life: float = .55


@dataclass
class Fragment:
    x: float
    y: float
    vx: float
    vy: float
    life: float = .8
    glass: bool = False


class Game:
    def __init__(self, level_path=None):
        level_path = level_path or Path(__file__).with_name("levels.json")
        self.levels = json.loads(Path(level_path).read_text(encoding="utf-8"))["rooms"]
        self.bounds = (LEFT, BOTTOM, RIGHT, TOP)
        self.state = "title"
        self.age = 20
        self.room_index = 0
        self.mode = 2
        self.awakened = False
        self.view_turn = 0
        self._local_depth = 0
        self._combat_bounds = None
        self.knife_owned = True
        self.entry_knife = True
        self.knives = []
        self.bomb_clock = 2.2
        self.player = Actor(160.0, self.bottom+PLAYER_HALF)
        self.enemies = []
        self.crates = []
        self.bullets = []
        self.grenades = []
        self.blasts = []
        self.fragments = []
        self.command_window = None
        self.lasers = []
        self.laser_clock = 1.0
        self.laser_cycle = 0
        self.obstacles = []
        self.seams = []
        self.phases = []
        self.towers = []
        self.springs = []
        self.gravity_lock = None
        self.boss_shift_left = BOSS_SHIFT_COOLDOWN
        self.boss_shift = None
        self.pending_shift = None
        self.shift_warning = 0.
        self.reinforced = set()
        self.destroyed_cover = 0
        self.supplies = []
        self.grenade_stock = self.entry_grenades = 0
        self.effects = []
        self.events = []
        self.history = deque()
        self.selected = 0
        self.world_time = 0.0
        self.time_left = 0.0
        self.time_frozen = False
        self.knife_throws = 0
        self.knife_action = None
        self.player_look_pitch = 0.
        self.knife_throw_left = 0.0
        self.melee_left = 0.0
        self.roll_left = self.roll_cooldown = 0.
        self.roll_direction = (1.,0.)
        self.kills = 0
        self.total_deaths = 0
        self.streak = 0
        self.clear = False
        self.elapsed = 0.0
        self.hint = ""
        self.hint_left = 0.0
        self.last_age_cost = 0
        self.grace = 0.0
        self.score = self.entry_score = 0
        self.combo = self.best_combo = 0
        self.combo_left = 0.0
        self.assassinations = 0
        self.popups = []
        self.last_rewind = None
        self.death_cause = 'hits'
        self._nav_signature = None
        self._navigator = None
        self._nav_cache = {}
        self._nav_revision = 0
        self._tick_id = 0
        self._nav_layout_key = None
        self._nav_layout = None

    @property
    def room(self):
        return self.levels[self.room_index]

    @property
    def left(self): return self.bounds[0]

    @property
    def bottom(self): return self.bounds[1]

    @property
    def right(self): return self.bounds[2]

    @property
    def top(self): return self.bounds[3]

    def movement_bounds(self,actor=None):
        if self.command_window is not None and (actor is None or actor.kind=='player'):
            return self._combat_bounds
        return self.bounds

    def transform_scene(self,turns):
        """Temporary local gravity coordinates; never change authored level data."""
        point=lambda x,y:turn_point(x,y,turns)
        self.bounds=turn_box(self.bounds,turns)
        if self._combat_bounds:self._combat_bounds=turn_box(self._combat_bounds,turns)
        for a in [self.player]+self.enemies:
            a.x,a.y=point(a.x,a.y);a.aim_x,a.aim_y=point(a.aim_x,a.aim_y)
            a.facing=(a.facing-2*turns)%8;a.body_turn=(a.body_turn-turns)%4
            a.look_angle-=turns*pi/2
            a.burst_angle-=turns*pi/2
            a.route=[point(*p) for p in a.route]
        for collection in (self.crates,self.knives,self.bullets,self.grenades,self.fragments):
            for obj in collection:
                obj.x,obj.y=point(obj.x,obj.y);obj.vx,obj.vy=point(obj.vx,obj.vy)
        for b in self.blasts:b.x,b.y=point(b.x,b.y)
        if self.knife_action:
            self.knife_action.direction=point(*self.knife_action.direction)
        self.obstacles=[turn_box(r,turns) for r in self.obstacles]
        self.reinforced={turn_box(r,turns) for r in self.reinforced}
        self.supplies=[point(*p) for p in self.supplies]
        for seam in self.seams:
            seam.box=turn_box(seam.box,turns)
        self.phases=[turn_box(r,turns) for r in self.phases]
        self.springs=[point(*s) for s in self.springs]
        if self.gravity_lock:
            lock=self.gravity_lock
            lock.gate=turn_box(lock.gate,turns)
            lock.home=point(*lock.home)
            lock.plate=point(*lock.plate)
        self.effects=[[*point(x,y),life,kind] for x,y,life,kind in self.effects]
        for knife in self.knives:knife.path=[point(*q) for q in knife.path]
        self.popups=[[*point(x,y),text,life,kind] for x,y,text,life,kind in self.popups]
        self.history=deque((t,*point(x,y)) for t,x,y in self.history)
        if self.command_window:self.command_window.box=turn_box(self.command_window.box,turns)
        for laser in self.lasers:
            laser.x1,laser.y1=point(laser.x1,laser.y1);laser.x2,laser.y2=point(laser.x2,laser.y2)
        room=dict(self.room)
        for key in ('arena',):
            if key in room:room[key]=turn_box(room[key],turns)
        self.levels=list(self.levels);self.levels[self.room_index]=room
        self._nav_layout_key=None

    def rotate_view(self,step):
        if self.state!='playing' or self.mode!=4:return False
        if not self.awakened:
            self.message('6챕터를 클리어하면 공간 회전이 각성합니다');return False
        self.turn_room(1 if step>0 else -1)
        self.message(f'각성 회전 {self.view_turn*90}° / 2D로 바꾸면 화면 아래로 낙하',3)
        return True

    def turn_room(self, step):
        self.view_turn=(self.view_turn+step)%4
        for actor in [self.player]+self.enemies:actor.body_turn=self.view_turn;actor.fall=0
        for bomb in self.grenades:
            # Preserve the screen heading while the room turns around the bomb.
            bomb.vx,bomb.vy=turn_point(bomb.vx,bomb.vy,-step)
            bomb.redirected=True;bomb.redirect_count+=1
        for obj in self.crates+self.knives:obj.fall_distance=0
        self.stabilize_rotation()
        self.events.append('rotate')

    @gravity_frame
    def stabilize_rotation(self):
        for actor in [self.player]+[e for e in self.enemies if e.kind!='finalboss']:
            self.move_actor(actor,0,0,0)
            for box in self.movement_solids():
                if self.overlap(actor.box,box):
                    choices=[(abs(actor.box[2]-box[0]),box[0]-actor.half_width,actor.y),
                             (abs(box[2]-actor.box[0]),box[2]+actor.half_width,actor.y),
                             (abs(actor.box[3]-box[1]),actor.x,box[1]-actor.head_height),
                             (abs(box[3]-actor.box[1]),actor.x,box[3]+22)]
                    _,actor.x,actor.y=min(choices)
            actor.vy=0

    @property
    def speed(self):
        return 240.0 * (1.0 if self.age < 25 else .95 if self.age < 30 else .9 if self.age < 35 else .8)

    @property
    def precision(self):
        return .5 if self.age < 25 else .4 if self.age < 30 else .25 if self.age < 35 else .1

    @property
    def held(self):
        return next((c for c in self.crates if c.held), None)

    @property
    def death_finished(self):
        return self.player.alive or self.player.death_elapsed >= DEATH_DURATION

    def aim_direction(self, aim, actor=None):
        actor = actor or self.player
        x,y=self.muzzle_position(aim,actor)
        return unit(aim[0]-x,aim[1]-y)

    def muzzle_position(self, aim, actor=None):
        actor=actor or self.player
        if actor.kind=='midboss':
            dx,dy=unit(aim[0]-actor.x,aim[1]-actor.y-28)
            return actor.x+dx*44,actor.y+28+dy*44
        if self.mode==2:
            angle=torso_angle(aim[0]-actor.x,aim[1]-actor.y-24)
            side=1 if aim[0]>=actor.x else -1
            x,y=deform_upper_point(side*27/84,15/84,angle,side)
            return actor.x+x*84,actor.y+18+y*84
        dx,dy=unit(aim[0]-actor.x,aim[1]-actor.y-24)
        return actor.x+dx*25,actor.y+24+dy*25

    @property
    def grounded(self):
        return self.actor_grounded(self.player)

    @gravity_frame
    def actor_grounded(self, actor):
        if self.mode != 2 or not actor.alive or actor.vy > 0:
            return False
        feet = actor.y-PLAYER_HALF
        if abs(feet-self.movement_bounds(actor)[1]) <= .5:
            return True
        return any(abs(feet-top) <= .5 and actor.x+actor.half_width > left
                   and actor.x-actor.half_width < right
                   for left,bottom,right,top in self.solids())

    @gravity_frame
    def jump(self):
        if self.state != 'playing' or not self.grounded:
            return False
        self.player.vy = JUMP_SPEED
        self.events.append('jump')
        return True

    def advance_deaths(self, dt):
        for actor in [self.player]+self.enemies:
            if not actor.alive:
                actor.death_elapsed = min(DEATH_DURATION+3, actor.death_elapsed+dt)

    def message(self, text, seconds=2.4):
        self.hint, self.hint_left = text, seconds

    def start(self):
        self.age, self.room_index, self.mode = 20, 0, 2
        self.awakened=False;self.knife_owned=True
        self.grenade_stock = 0
        self.knife_throws = self.kills = self.total_deaths = self.streak = 0
        self.score = self.entry_score = self.best_combo = self.assassinations = 0
        self.elapsed = 0.0
        self.load_room()

    def load_room(self, retry=False):
        self.state = "playing"
        self.bounds = tuple(self.room.get("bounds", (LEFT, BOTTOM, RIGHT, TOP)))
        self.mode = self.room.get('start_mode',2)
        self.view_turn=0
        self.awakened=self.awakened or self.room_index>=6
        self.player = Actor(*self.room.get("spawn", [160, 176]))
        self.footstep_distance = 0.
        self.enemies = [Actor(float(e[0]), float(e[1]), e[2], timer=FIRE_WINDUP+(i%3)*.15, facing=4, alerted=False,
                              home_x=float(e[0]), patrol_dir=-1 if i%2 else 1,
                              ammo=GRENADE_VOLLEY if e[2]=='grenadier' else ENEMY_MAGAZINE)
                        for i, e in enumerate(self.room["enemies"])]
        self.crates = [Crate(float(x), float(y)) for x, y in self.room["crates"]]
        self.obstacles = [tuple(o) for o in self.room.get("obstacles", [])]
        self.reinforced = {tuple(o) for o in self.room.get('reinforced', [])}
        # Watchtower: a reinforced lookout deck; its legs and ladder are scenery you can pass.
        self.towers = [tuple(t) for t in self.room.get('towers', [])]
        for x,top,half in self.towers:
            deck=(x-half,top-TOWER_DECK,x+half,top)
            self.obstacles.append(deck);self.reinforced.add(deck)
        self.supplies = [tuple(p) for p in self.room.get("supplies", [])]
        self.seams = [Seam(tuple(r)) for r in self.room.get("seams", [])]
        self.phases = [tuple(r) for r in self.room.get("phase", [])]
        self.springs = [tuple(r) for r in self.room.get("springs", [])]
        mechanism = self.room.get("gravity_lock")
        self.gravity_lock = GravityLock(*(tuple(mechanism[k]) for k in ("gate", "home", "plate"))) if mechanism else None
        self.boss_shift_left = BOSS_SHIFT_COOLDOWN
        self.boss_shift = self.pending_shift = None
        self.shift_warning = 0.
        spec=self.room.get('command_window')
        self.command_window=ObservationWindow(tuple(spec['box']),spec.get('hp',36),spec.get('hp',36)) if spec else None
        self._combat_bounds=tuple(self.room['arena'][:3])+ (min(self.room['arena'][3],self.command_window.box[1]),) if spec else None
        self.lasers=[];self.laser_clock=1.;self.laser_cycle=0
        self.bomb_clock=2.2
        self.knives=[]
        self.settle_initial_layout()
        for i,e in enumerate(self.enemies):
            e.home_y=e.y
            e.patrol_index=i%4
        if self.command_window:
            self.player.x,self.player.y=self.room['spawn']
            for e in self.enemies:
                if e.kind=='finalboss':
                    e.x=(self.command_window.box[0]+self.command_window.box[2])/2
                    e.y=self.command_window.box[1]+12
                    e.hp=e.max_hp=self.command_window.max_hp
        if self.mode==2:self.settle_supplies()
        errors = self.layout_errors()
        if errors:
            raise ValueError(f"Invalid room {self.room_index+1}: " + "; ".join(errors))
        self.bullets, self.effects, self.events = [], [], []
        self.grenades, self.blasts, self.fragments = [], [], []
        self.destroyed_cover = 0
        self.history.clear()
        self.world_time = 0.0
        self.time_left = 0.0
        self.time_frozen = False
        self.knife_throw_left = self.melee_left = 0.0
        self.knife_action = None
        self.player_look_pitch = 0.
        self.roll_left = self.roll_cooldown = 0.
        self.roll_direction = (1.,0.)
        self.clear = False
        self.grace = 1.8 if self.room_index<3 else 1.2
        self._nav_signature = None
        self._nav_cache = {}
        self._nav_layout_key = None
        self.prebuild_navigation()
        self.combo,self.combo_left,self.popups = 0,0.,[]
        if retry:
            self.grenade_stock = self.entry_grenades
            self.knife_owned=self.entry_knife
            self.score = self.entry_score
        else:
            self.entry_grenades = self.grenade_stock
            self.entry_knife=self.knife_owned
            self.entry_score = self.score
        if not self.knife_owned:self.knives=[ThrownKnife(self.player.x+45,self.player.y)]
        self.history.append((0.0, self.player.x, self.player.y))
        self.message(self.room["hint"], 6.0)

    def settle_initial_layout(self):
        """Place objects on support without simulating damaging startup falls."""
        supports = list(self.obstacles)
        for crate in sorted(self.crates, key=lambda c: c.y):
            tops = [r[3] for r in supports
                    if crate.x+23 > r[0] and crate.x-23 < r[2]
                    and r[3] <= crate.y-23+.5]
            crate.y = max([self.bottom] + tops) + 23
            crate.vx = crate.vy = 0.0
            supports.append(crate.box)
        for actor in [self.player] + self.enemies:
            tops = [r[3] for r in supports
                    if actor.x+actor.half_width > r[0] and actor.x-actor.half_width < r[2]
                    and r[3] <= actor.y-PLAYER_HALF+.5]
            actor.y = max([self.bottom] + tops) + PLAYER_HALF
            actor.vy = 0.0

    def layout_errors(self):
        """Reject room entries inside cover instead of hiding authoring errors."""
        errors = []
        actors = [self.player] + self.enemies
        for index, actor in enumerate(actors):
            label = "player" if index == 0 else f"enemy {index}"
            x1,y1,x2,y2 = actor.box
            if x1 < self.left or x2 > self.right or y1 < self.bottom-.5 or y2 > self.top:
                errors.append(f"{label} outside room")
            if any(self.overlap(actor.box, rect) for rect in self.movement_solids()):
                errors.append(f"{label} overlaps cover")
            if any(self.overlap(actor.box, other.box) for other in actors[:index]):
                errors.append(f"{label} overlaps another actor")
        for index, crate in enumerate(self.crates):
            x1,y1,x2,y2 = crate.box
            if x1 < self.left or x2 > self.right or y1 < self.bottom-.5 or y2 > self.top:
                errors.append(f"crate {index+1} outside room")
            if any(self.overlap(crate.box, rect) for rect in self.solids(skip=crate)):
                errors.append(f"crate {index+1} overlaps cover")
        return errors

    def next_room(self):
        if not self.clear or self.state != "playing" or (self.gravity_lock and not self.gravity_lock.passed):
            return False
        if self.mode == 4:
            self.leave_time()
            if self.state != "playing":
                return False
        self.streak = 0
        if self.room_index == len(self.levels)-1:
            self.state = "won"
            self.events.append("win")
        else:
            self.room_index += 1
            self.load_room()
        return True

    def age_up(self, amount):
        self.age += amount
        self.last_age_cost = amount
        if self.age >= 40:
            self.state = "over"
            self.time_frozen = False

    def die(self):
        if self.state != "playing":
            return
        cost = 2 ** self.streak
        # A death also ends an active 4D session, so both existing costs apply.
        if self.mode == 4:
            cost += 1
        self.streak += 1
        self.total_deaths += 1
        self.player.hp = 0
        self.player.alive = False
        self.player.moving = False
        self.player.death_elapsed = 0.0
        self.time_frozen = False
        self.state = "dead"
        self.age_up(cost)
        self.events.append("death")

    def hurt_player(self):
        if (self.state!="playing" or self.grace>0 or self.player.hurt_left>0
                or self.roll_left>0):
            return False
        self.player.hp -= 1
        self.player.hurt_left = .8
        self.death_cause = 'hits'
        self.combo = 0
        self.events += ["hit", "hurt"]
        if self.player.hp == 0:
            self.die()
        return True

    def start_roll(self, move):
        """Move in screen coordinates so rotated rooms keep the same controls."""
        if self.state!="playing" or self.roll_cooldown>0:
            return False
        if self.knife_action and self.knife_action.elapsed<KNIFE_IMPACT_TIME[self.knife_action.kind]:
            return False
        self.knife_action=None
        x,y=move
        if self.mode==2:
            y=0
        if abs(x)+abs(y)<.001:
            angle=(self.player.facing-self.view_turn*2)*pi/4
            x,y=cos(angle),0 if self.mode==2 else sin(angle)
        self.roll_direction=unit(x,y)
        self.roll_left=ROLL_DURATION
        self.roll_cooldown=ROLL_COOLDOWN
        self.events.append('roll')
        return True

    def retry(self):
        if self.state == "dead":
            self.load_room(retry=True)
        elif self.state in ("over", "won"):
            self.start()

    def set_mode(self, mode):
        if self.state != "playing" or mode not in (2, 3, 4) or mode == self.mode:
            return False
        old_mode = self.mode
        if old_mode == 2 and mode != 2:
            hazards = [seam.box for seam in self.seams]+list(self.phases)
            if self.gravity_lock:
                hazards.append(self.gravity_lock.gate)
            if any(self.overlap(self.player.box, box) for box in hazards):
                self.message('경계·위상 펜스에서 벗어난 뒤 차원을 전환하세요')
                return False
        if self.mode == 4:
            self.leave_time()
            if self.state != "playing":
                return False
        self.mode = mode
        self.footstep_distance = 0.
        for actor in [self.player]+self.enemies:actor.body_turn=self.view_turn;actor.fall=0
        for obj in self.crates+self.knives:obj.fall_distance=0
        if self.gravity_lock:
            lock = self.gravity_lock
            lock.speed = 0
            if old_mode == 2:
                lock.opened = False
                lock.return_at, lock.return_from = 0., lock.travel
                for enemy in self.enemies:
                    if enemy.alive and self.overlap(enemy.box,lock.gate):
                        left,_,right,_=lock.gate
                        enemy.x=left-enemy.half_width if enemy.x<(left+right)/2 else right+enemy.half_width
        if old_mode == 2 and mode != 2:
            self.clear_phases()
        if old_mode != 2 and mode == 2:
            self.settle_supplies()
            for knife in self.knives:
                knife.direct = False
                knife.vx = knife.vy = 0
                knife.hit_actors.clear()
        for actor in self.enemies:
            actor.route.clear()
            actor.nav_left = 0
        if mode == 2:
            for actor in [self.player]+self.enemies:
                if actor.alive:
                    actor.facing = 4 if actor.facing in (3,4,5) else 0
        self.player.vy = 0.0
        if old_mode == 2 and mode in (3, 4):
            # Height velocity does not become motion across the reinterpreted floor.
            for obj in self.crates+self.knives:
                vx,vy=turn_point(obj.vx,obj.vy,self.view_turn)
                obj.vx,obj.vy=turn_point(vx,0,-self.view_turn)
            for enemy in self.enemies:
                enemy.vy = 0.0
        if mode == 4:
            self.time_left, self.selected = 10.0, 0
            self.message('각성: Z/X 공간 회전 / 휠·←→ 과거 선택 / Space 이동' if self.awakened else '정지 중에도 10초 제한은 흐릅니다. 휠·←→로 과거 선택, Space로 이동',4.5)
        self.events.append("switch")
        return True

    @gravity_frame
    def clear_phases(self):
        """A fence that materialises in 3D pushes bodies to its nearer side."""
        for fence in self.phases:
            left,_,right,_=fence
            for enemy in self.enemies:
                if enemy.alive and self.overlap(enemy.box,fence):
                    enemy.x=left-enemy.half_width-1 if enemy.x<(left+right)/2 else right+enemy.half_width+1
                    enemy.route.clear()
            for body in self.crates+self.knives:
                half=(body.box[2]-body.box[0])/2
                if self.overlap(body.box,fence):
                    body.x=left-half-1 if body.x<(left+right)/2 else right+half+1

    @gravity_frame
    def settle_supplies(self):
        """2D: supply boxes rest on the floor or the first ledge below them."""
        supports=list(self.obstacles)+[seam.box for seam in self.seams if not seam.broken]
        bottom=self.movement_bounds()[1]
        settled=[]
        for x,y in self.supplies:
            tops=[r[3] for r in supports if x+20>r[0] and x-20<r[2] and r[3]<=y-SUPPLY_HALF+.5]
            settled.append((x,max([bottom]+tops)+SUPPLY_HALF))
        self.supplies=settled

    def leave_time(self):
        if self.mode != 4:
            return
        self.mode = 3
        self.time_left = 0.0
        self.time_frozen = False
        self.footstep_distance = 0.
        self.age_up(1)
        self.events.append("switch")

    @gravity_frame
    def safe_position(self, x, y):
        left,bottom,right,top=self.movement_bounds(self.player)
        if not left+16 <= x <= right-16 or not bottom+PLAYER_HALF <= y <= top-48:
            return False
        box = (x-14, y-21, x+14, y+47)
        if any(self.overlap(box, r) for r in self.movement_solids()):
            return False
        if any(laser.active and self.overlap(box,laser.box) for laser in self.lasers):return False
        return not any(e.alive and (self.overlap(box,e.box) or hypot(x-e.x,y-e.y)<38) for e in self.enemies)

    def rewind_points(self):
        if not self.history:
            return []
        points = []
        for index in range(1, int(4.0/self.precision+.001)+1):
            ago = round(index*self.precision, 3)
            target_time = self.world_time-ago
            if target_time < self.history[0][0]-.03:
                continue
            record = min(self.history, key=lambda h: abs(h[0]-target_time))
            if not any(hypot(p[1]-record[1], p[2]-record[2]) < 4 for p in points):
                points.append((ago, record[1], record[2], self.safe_position(record[1], record[2])))
        return points

    def select_rewind(self, delta=0, index=None):
        points = self.rewind_points()
        if points:
            self.selected = int(clamp(index if index is not None else self.selected+delta, 0, len(points)-1))

    def rewind(self):
        points = self.rewind_points()
        if self.mode != 4 or not points or self.state != "playing":
            return False
        self.selected = int(clamp(self.selected, 0, len(points)-1))
        ago, x, y, safe = points[self.selected]
        if not safe:
            self.message("사물이 겹친 위치입니다. 다른 잔상을 선택하세요")
            return False
        start = (self.player.x, self.player.y+30)
        self.player.x, self.player.y, self.player.vy = x, y, 0.0
        self.player.fall = 0.0
        # Presentation only: a closing portal where we left, an opening one where we land.
        self.effects += [[*start, PORTAL_LIFE, 'portal_out'], [x, y+30, PORTAL_LIFE, 'portal_in']]
        self.last_rewind = (*start, x, y+30)
        if self.held:
            ox,oy=turn_point(0,49,-self.view_turn)
            self.held.x, self.held.y = x+ox, y+oy
        self.leave_time()
        self.events.append("rewind")
        self.message(f"{ago:g}초 전 위치로 이동 / 나이 +1")
        return True

    @gravity_frame
    def pickup(self):
        if self.state != "playing":
            return False
        if self.clear and self.player.x > self.right-110:
            return self.next_room()
        nearby_knives=[k for k in self.knives if hypot(k.x-self.player.x,k.y-self.player.y)<104]
        if not self.knife_owned and nearby_knives:
            self.knives.remove(min(nearby_knives,key=lambda k:hypot(k.x-self.player.x,k.y-self.player.y)))
            self.knife_owned=True;self.events.append('knife_pickup');self.message('칼 회수 / F 투척');return True
        if self.grenade_stock < MAX_GRENADES:
            for supply in self.supplies:
                if hypot(supply[0]-self.player.x,supply[1]-self.player.y)<100 and not self.blocked(
                        self.player.x,self.player.y+20,*supply):
                    self.supplies.remove(supply)
                    self.grenade_stock = min(MAX_GRENADES, self.grenade_stock+2)
                    self.events.append('pickup')
                    self.message('수류탄 보급 / G 투척')
                    return True
        if self.held:
            self.message("Q로 물체를 던질 수 있습니다")
            return False
        near = [c for c in self.crates if hypot(c.x-self.player.x, c.y-self.player.y) < 104]
        if not near:
            if self.recall_knife():
                return True
            self.message('가까운 상자 또는 던진 칼에 다가가 E를 누르세요')
            return False
        crate = min(near, key=lambda c: hypot(c.x-self.player.x, c.y-self.player.y))
        crate.held, crate.vx, crate.vy = True, 0.0, 0.0
        crate.hit_actors.clear()
        crate.fall_distance=0
        self.events.append("pickup")
        return True

    @gravity_frame
    def throw(self, aim):
        crate = self.held
        if not crate or self.state != "playing":
            return False
        dx, dy = self.aim_direction(aim)
        crate.held = False
        crate.x = clamp(self.player.x+dx*48, self.left+24, self.right-24)
        crate.y = clamp(self.player.y+dy*48, self.bottom+24, self.top-24)
        crate.vx, crate.vy = dx*480, dy*480+(100 if self.mode == 2 else 0)
        crate.fall_distance=0
        self.events.append("throw")
        return True

    @gravity_frame
    def throw_knife(self,aim):
        if self.knife_throw_left>0 or not self.start_knife_action('throw',aim):
            return False
        self.knife_throw_left = KNIFE_THROW_COOLDOWN
        return True

    def recall_knife(self):
        """Pull the single knife back through cover; it cuts enemies on the way."""
        if self.state!='playing' or self.knife_owned or not self.knives:
            return False
        knife=self.knives[0]
        if knife.returning:
            return False
        knife.returning,knife.direct=True,False
        knife.hit_actors.clear()
        knife.fall_distance=0
        if not knife.path:knife.path=[(knife.x,knife.y)]
        self.events.append('recall')
        self.message('칼이 시간을 거슬러 던진 자리로 돌아갑니다 / 경로의 적을 벱니다',1.8)
        return True

    @gravity_frame
    def place_knife(self, aim):
        if self.state!='playing' or self.mode!=3 or not self.knife_owned or self.knife_action:
            return False
        x,y=self.player.x,self.player.y+24
        target=(clamp(aim[0],self.left+10,self.right-10),clamp(aim[1],self.bottom+10,self.top-10))
        if hypot(target[0]-x,target[1]-y)>185 or self.blocked(x,y,*target):
            self.message('가까운 빈 곳을 조준해 C로 칼을 놓으세요')
            return False
        if any(self.overlap((target[0]-9,target[1]-9,target[0]+9,target[1]+9), r) for r in self.solids()):
            return False
        self.knives.append(ThrownKnife(*target,path=[(x,y),target]))
        self.knife_owned=False
        self.message('칼 배치 / 2D로 전환해 낙하')
        return True

    @gravity_frame
    def melee(self, aim):
        if self.melee_left>0 or not self.start_knife_action('melee',aim):
            return False
        self.melee_left=.38
        return True

    def start_knife_action(self, kind, aim):
        if self.state!='playing' or not self.knife_owned or self.knife_action or self.roll_left>0:
            return False
        self.knife_action=KnifeAction(kind,unit(aim[0]-self.player.x,aim[1]-self.player.y-24))
        return True

    def update_knife_action(self, dt):
        action=self.knife_action
        if not action:
            return
        previous=action.elapsed
        action.elapsed+=dt
        if previous<KNIFE_IMPACT_TIME[action.kind]<=action.elapsed:
            self.finish_knife_strike(action)
        if action.elapsed>=KNIFE_FRAME_ENDS[action.kind][-1]:
            self.knife_action=None

    def finish_knife_strike(self, action):
        x,y=self.player.x,self.player.y+24
        dx,dy=action.direction
        if action.kind=='throw':
            self.knives.append(ThrownKnife(x,y,dx*960,dy*960,direct=True,path=[(x,y)]))
            self.knife_throws+=1
            self.knife_owned=False
            self.events.append('knife_throw')
        else:
            end=(x+dx*76,y+dy*76)
            self.knife_contact(x,y,*end)
            self.effects.append([*end,.22,'melee'])
            self.events.append('swing')

    @gravity_frame
    def throw_grenade(self, aim):
        if self.state!='playing' or not self.grenade_stock:
            return False
        self.grenade_stock -= 1
        self.launch_grenade(self.player, aim)
        return True

    @staticmethod
    def overlap(a, b):
        return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]

    def solids(self, skip=None):
        walls = [seam.box for seam in self.seams if not seam.broken] if self.mode==2 else list(self.phases)
        if self.gravity_lock and not self.gravity_lock.opened:
            walls.append(self.gravity_lock.gate)
        return self.obstacles + walls + [c.box for c in self.crates if not c.held and c is not skip]

    def movement_solids(self, actor=None):
        pits = [seam.box for seam in self.seams] if self.mode!=2 and actor is not self.player else []
        return self.solids() + pits

    def over_pit(self):
        """3D/4D: the player's feet are past the edge of a black chasm."""
        if self.mode==2:return None
        x,y=self.player.x,self.player.y-10
        return next((seam for seam in self.seams
                     if seam.box[0]+4<x<seam.box[2]-4 and seam.box[1]+4<y<seam.box[3]-4),None)

    def fall_into_pit(self):
        self.death_cause='pit'
        self.popup(self.player.x,self.player.y+60,'낭떠러지 추락','fall',1.6)
        self.events.append('fall')
        self.die()

    def move_actor(self, actor, dx, dy, dt, gravity=False):
        before_x,before_y = actor.x,actor.y
        left,bottom,right,top=self.movement_bounds(actor)
        solids=self.movement_solids(actor)
        actor.x += dx
        actor.x = clamp(actor.x, left+actor.half_width+1, right-actor.half_width-1)
        for box in solids:
            if self.overlap(actor.box, box):
                if dx > 0: actor.x = box[0]-actor.half_width
                elif dx < 0: actor.x = box[2]+actor.half_width
        old_y = actor.y
        if gravity:
            dy = actor.vy*dt-.5*GRAVITY*dt*dt
            actor.vy -= GRAVITY*dt
        actor.y = clamp(actor.y+dy, bottom+PLAYER_HALF, top-actor.head_height)
        if actor.y in (bottom+PLAYER_HALF, top-actor.head_height):
            actor.vy = 0
        for box in solids:
            if self.overlap(actor.box, box):
                if dy < 0 and (not gravity or old_y-PLAYER_HALF >= box[3]-.5):
                    actor.y, actor.vy = box[3]+PLAYER_HALF, 0
                elif dy > 0:
                    actor.y, actor.vy = box[1]-actor.head_height, 0
                elif not gravity and abs(dx) < .001:
                    actor.y = old_y
        if gravity:
            if actor.y < old_y-1e-6:
                actor.fall += old_y-actor.y
            elif actor.y > old_y+1e-6:
                actor.fall = 0.0
            if dy < 0 and actor.vy == 0:
                fall, actor.fall = actor.fall, 0.0
                if fall >= FALL_TIERS[0]:
                    self.fall_damage(actor, sum(fall >= tier for tier in FALL_TIERS))
                elif actor is self.player and actor.alive and fall >= 6:
                    self.events.append("land")
        distance = hypot(actor.x-before_x, 0 if gravity else actor.y-before_y)
        actor.moving = distance > .001
        if actor.moving:
            actor.walk_distance += distance

    def on_spring(self, actor):
        feet=actor.y-PLAYER_HALF
        return any(abs(actor.x-x)<=SPRING_HALF and abs(feet-y)<=1 for x,y in self.springs)

    def fall_damage(self, actor, amount):
        """2D landings from high above hurt; spring pads absorb the impact."""
        if (self.state!='playing' or not actor.alive or self.view_turn
                or (actor is self.player and self.on_spring(actor))):
            return
        self.popup(actor.x,actor.y+actor.head_height+10,f'낙하 -{amount}','fall',1.2)
        self.effects.append([actor.x,actor.y-18,.35,'hit'])
        if actor is not self.player:
            self.damage_enemy(actor,amount)
            return
        self.player.hp=max(0,self.player.hp-amount)
        self.player.hurt_left=.8
        self.death_cause='fall'
        self.combo=0
        self.events += ['hit','hurt','fall']
        if self.player.hp==0:
            self.die()

    def break_seam(self, seam, x, y):
        if self.mode!=2 or seam.broken:
            return
        seam.broken=True
        self.destroyed_cover+=1
        self.settle_supplies()
        for index in range(7):
            angle=index*2.4
            self.fragments.append(Fragment(x,y,cos(angle)*150,sin(angle)*110+70))
        self.events.append('glass_break')

    def knife_contact(self, x, y, nx, ny):
        """Resolve the first swept contact for both direct attacks."""
        targets = [(r,None) for r in self.solids()]
        if self.mode==2:
            targets += [(s.box,s) for s in self.seams if not s.broken]
        window=self.command_window
        if window and window.hp>0:
            targets.append((window.box,window))
        targets += [(enemy.box,enemy) for enemy in self.enemies
                    if enemy.alive and not (enemy.kind=='finalboss' and window)]
        best,hit=2.,None
        for box,target in targets:
            contact=segment_box(x,y,nx,ny,box,2)
            if contact is not None and (contact<best or (contact==best and isinstance(target,Seam))):
                best,hit=contact,target
        if best<=1:
            impact=(x+(nx-x)*best,y+(ny-y)*best)
            if isinstance(hit,Actor):
                self.kill(hit)
            elif isinstance(hit,Seam):
                self.break_seam(hit,*impact)
            elif hit is not None:
                self.damage_window(6,impact)
        return best

    def update_crates(self, dt):
        """Resolve the reusable knife and gravity-driven impacts."""
        for c in self.crates+self.knives:
            knife=isinstance(c,ThrownKnife)
            half=9 if knife else 23
            if knife and c.returning:
                self.update_returning_knife(c,dt)
                continue
            if knife and c.direct:
                step_x,step_y=c.vx*dt,c.vy*dt
                nx=clamp(c.x+step_x,self.left+half,self.right-half)
                ny=clamp(c.y+step_y,self.bottom+half,self.top-half)
                contact=self.knife_contact(c.x,c.y,nx,ny)
                if contact<=1:
                    backoff=8/max(8,hypot(nx-c.x,ny-c.y))
                    nx=c.x+(nx-c.x)*max(0,contact-backoff)
                    ny=c.y+(ny-c.y)*max(0,contact-backoff)
                if contact<=1 or nx!=c.x+step_x or ny!=c.y+step_y:
                    c.direct=False
                    c.vx=c.vy=0
                c.x,c.y=nx,ny
                self.record_knife(c)
                continue
            if not knife and c.held:
                c.x,c.y=self.player.x,min(self.top-half,self.player.y+49)
                c.fall_distance=0
                continue
            old_x,old_y=c.x,c.y
            if self.mode==2:c.vy-=GRAVITY*dt
            else:
                c.vx*=max(0,1-1.5*dt);c.vy*=max(0,1-1.5*dt)
            previous_fall=c.fall_distance
            c.x+=c.vx*dt;c.y+=c.vy*dt
            c.fall_distance=c.fall_distance+max(0,old_y-c.y) if self.mode==2 and c.vy<0 else 0
            solid_t=min((t for r in self.solids(skip=c)
                         if (t:=segment_box(old_x,old_y,c.x,c.y,r,half)) is not None),default=2.)
            if self.mode==2 and c.vy<0:
                for enemy in self.enemies:
                    t=segment_box(old_x,old_y,c.x,c.y,enemy.box,half)
                    if enemy.alive and t is not None and t<=solid_t and id(enemy) not in c.hit_actors:
                        c.hit_actors.add(id(enemy))
                        distance_at_contact=previous_fall+max(0,old_y-c.y)*t
                        if distance_at_contact>=MIN_LETHAL_FALL or (knife and c.vy < -35):
                            if knife and distance_at_contact>=MIN_LETHAL_FALL and enemy.kind!='finalboss':
                                self.kill(enemy)
                            else:
                                amount = (6 if enemy.kind in BOSS_KINDS else enemy.max_hp) if not knife else 1
                                self.damage_enemy(enemy,amount)
                            self.effects.append([c.x,c.y,.3,'slash' if knife else 'hit'])
            landed=False
            if c.y<self.bottom+half:
                c.y,c.vy,c.vx=self.bottom+half,0.,c.vx*.72;landed=True
            if c.x<self.left+half or c.x>self.right-half:
                c.x,c.vx=clamp(c.x,self.left+half,self.right-half),-c.vx*.3
            if c.y>self.top-half:c.y,c.vy=self.top-half,0;landed=True
            for box in self.solids(skip=c):
                if self.overlap(c.box,box):
                    if old_y-half>=box[3]-.5 and c.vy<=0:
                        c.y,c.vy,c.vx=box[3]+half,0,c.vx*.8;landed=True
                    elif old_y+half<=box[1]+.5 and c.vy>0:
                        c.y,c.vy=box[1]-half,0;landed=True
                    elif old_x<c.x:c.x,c.vx=box[0]-half,0
                    elif old_x>c.x:c.x,c.vx=box[2]+half,0
            if landed:c.fall_distance=0
            if knife:self.record_knife(c)

    @staticmethod
    def record_knife(knife):
        if not knife.path or hypot(knife.x-knife.path[-1][0],knife.y-knife.path[-1][1])>=6:
            knife.path.append((knife.x,knife.y))

    def update_returning_knife(self, knife, dt):
        """Replay the flight backwards to the throw point, cutting what stands in it."""
        hand=(self.player.x,self.player.y+24)
        step=RECALL_SPEED*dt
        while step>0 and knife.path:
            tx,ty=knife.path[-1]
            distance=hypot(tx-knife.x,ty-knife.y)
            move=min(step,distance)
            dx,dy=unit(tx-knife.x,ty-knife.y)
            nx,ny=knife.x+dx*move,knife.y+dy*move
            for enemy in self.enemies:
                if (enemy.alive and id(enemy) not in knife.hit_actors
                        and not (enemy.kind=='finalboss' and self.command_window)
                        and segment_box(knife.x,knife.y,nx,ny,enemy.box,6) is not None):
                    knife.hit_actors.add(id(enemy))
                    if enemy.kind in BOSS_KINDS:self.damage_enemy(enemy,6)
                    else:self.kill(enemy)
                    self.effects.append([enemy.x,enemy.y+24,.3,'slash'])
            if move>.001:knife.vx,knife.vy=dx*RECALL_SPEED,dy*RECALL_SPEED
            knife.x,knife.y=nx,ny
            step-=move
            if hypot(hand[0]-knife.x,hand[1]-knife.y)<34:
                knife.path=[]
                break
            if move>=distance-1e-6:knife.path.pop()
        if knife.path:
            return
        if hypot(hand[0]-knife.x,hand[1]-knife.y)<=RECALL_CATCH:
            if knife in self.knives:self.knives.remove(knife)
            self.knife_owned=True
            self.knife_throw_left=min(self.knife_throw_left,.12)
            self.events.append('pickup')
            return
        knife.returning=False
        knife.vx=knife.vy=0
        knife.fall_distance=0
        knife.path=[(knife.x,knife.y)]
        self.message('칼이 던진 자리로 돌아왔습니다 / 가까이 가서 E로 회수',2.4)

    def popup(self, x, y, text, kind='score', life=1.1):
        self.popups.append([x,y,text,life,kind])

    def score_kill(self, enemy):
        boss=enemy.kind in BOSS_KINDS
        silent=not enemy.alerted and not boss
        self.combo=self.combo+1 if self.combo_left>0 else 1
        self.combo_left=COMBO_WINDOW
        self.best_combo=max(self.best_combo,self.combo)
        points=BOSS_SCORE if boss else KILL_SCORE*self.combo
        top=enemy.y+enemy.head_height+10
        if silent:
            self.assassinations+=1
            points+=ASSASSIN_BONUS
            self.popup(enemy.x,top+34,'암살 +%d'%ASSASSIN_BONUS,'silent',1.4)
            self.events.append('assassin')
        self.score+=points
        self.popup(enemy.x,top,f'+{points}' if self.combo<2 else f'+{points}  x{self.combo}','combo' if self.combo>1 else 'score')

    def kill(self, enemy):
        if enemy.alive:
            if enemy.kind=='finalboss' and self.command_window:
                self.command_window.hp=0
                self.lasers.clear()
            self.score_kill(enemy)
            enemy.hp = 0
            enemy.alive = False
            enemy.moving = False
            enemy.death_elapsed = 0.0
            self.kills += 1
            self.effects.append([enemy.x, enemy.y, .45, "hit"])
            self.effects.append([enemy.x, enemy.y+30, .5, "kill"])
            self.events += ["hit", "kill"]

    def damage_enemy(self, enemy, amount=1):
        if not enemy.alive:
            return
        if enemy.kind=='finalboss' and self.command_window:return
        enemy.alerted = True
        enemy.hp = max(0, enemy.hp-amount)
        enemy.hurt_left = .18
        if not enemy.hp:
            self.kill(enemy)
        else:
            self.effects.append([enemy.x, enemy.y+25, .18, 'hit'])
            self.events.append('hit')

    def damage_window(self, amount=1, impact=None):
        window=self.command_window
        if window is None or window.hp<=0:return
        window.hp=max(0,window.hp-amount);window.hit_flash=.18
        boss=next((e for e in self.enemies if e.kind=='finalboss'),None)
        if boss:boss.hp=window.hp
        x,y=(window.box[0]+window.box[2])/2,(window.box[1]+window.box[3])/2
        self.effects.append([*(impact or (x,y)),.18,'glass'])
        self.events.append('glass_hit')
        if not window.hp:
            if boss:self.kill(boss)
            self.lasers.clear()
            self.grenades.clear()
            self.events.append('glass_break')
            for i in range(22):
                angle=i*2.4
                self.fragments.append(Fragment(x+(i%7-3)*43,y,cos(angle)*150,-70-abs(sin(angle))*180,1.1,True))
            self.message('관제창 파괴! 사령관 제압 / 레이저 정지',6)

    def spawn_laser_wave(self):
        left,bottom,right,top=self.movement_bounds(self.player)
        side=('left','top','right','bottom')[self.laser_cycle%4]
        phase=next(e for e in self.enemies if e.kind=='finalboss').phase
        # Dense staggered lanes retain gaps wider than the player's body.
        target_x=clamp(self.player.x,left+70,right-70)
        target_y=clamp(self.player.y+20,bottom+65,top-65)
        xs=[target_x]
        for offset in (-230,230,-430,430):
            value=clamp(target_x+offset,left+45,right-45)
            if all(abs(value-v)>100 for v in xs):xs.append(value)
        ys=[target_y]
        for value in (bottom+65,top-65,(bottom+top)/2):
            if all(abs(value-v)>112 for v in ys):ys.append(value)
        if phase==3:ys=[bottom+65,(bottom+top)/2,top-65]
        vertical=(2,3,4)[phase-1];horizontal=(1,2,3)[phase-1]
        # Narrow rotated local arenas still have deliberately avoidable lanes.
        xs=xs[:vertical];ys=ys[:horizontal]
        for i,x in enumerate(xs):
            direction='top' if i%2==0 else 'bottom'
            args=(x,top-3,x,bottom+3) if direction=='top' else (x,bottom+3,x,top-3)
            self.lasers.append(LaserBeam(*args,direction,warning=(.9,.85,.8)[phase-1],duration=.48))
        for i,y in enumerate(ys):
            direction=side if side in ('left','right') and i==0 else ('left' if i%2==0 else 'right')
            args=(left+3,y,right-3,y) if direction=='left' else (right-3,y,left+3,y)
            self.lasers.append(LaserBeam(*args,direction,warning=(.9,.85,.8)[phase-1],duration=.48))
        self.laser_cycle+=1
        self.laser_clock=(1.55,1.4,1.3)[phase-1]
        self.events.append('laser_charge')

    def update_command_stage(self,dt):
        window=self.command_window
        if window is None:return
        window.hit_flash=max(0,window.hit_flash-dt)
        boss=next((e for e in self.enemies if e.kind=='finalboss'),None)
        if window.hp<=0 or boss is None or not boss.alive:
            self.lasers.clear();return
        boss.phase=1+(window.hp<=window.max_hp*2/3)+(window.hp<=window.max_hp/3)
        if self.grace<=0:
            self.laser_clock-=dt;self.bomb_clock-=dt
            if self.laser_clock<=0:self.spawn_laser_wave()
            if self.bomb_clock<=0:
                self.launch_grenade(boss,(self.player.x,self.player.y+18))
                if boss.phase==3:
                    self.launch_grenade(boss,(clamp(self.player.x+160,*self.movement_bounds()[::2]),self.player.y+18))
                self.bomb_clock=(2.7,2.3,1.9)[boss.phase-1]
        for laser in self.lasers:
            was_active=laser.active
            laser.age+=dt
            if laser.active and not was_active:self.events.append('laser_fire')
            if laser.active and self.overlap(self.player.box,laser.box):self.hurt_player()
        self.lasers=[laser for laser in self.lasers if not laser.finished]

    @staticmethod
    def distance_to_rect(x, y, rect):
        return hypot(x-clamp(x,rect[0],rect[2]),y-clamp(y,rect[1],rect[3]))

    def explode(self, grenade):
        """Near-cover blast tests use the nearest edge, not the wall centre."""
        x,y,radius = grenade.x,grenade.y,grenade.radius
        if grenade.redirected and self.command_window and self.distance_to_rect(x,y,self.command_window.box)<=radius*.7:
            self.damage_window(6,(x,y))
        for seam in self.seams:
            if self.distance_to_rect(x,y,seam.box)<=radius:
                self.break_seam(seam,clamp(x,seam.box[0],seam.box[2]),clamp(y,seam.box[1],seam.box[3]))
        removed=[r for r in self.obstacles if r not in self.reinforced
                 and self.distance_to_rect(x,y,r)<=radius]
        self.obstacles=[r for r in self.obstacles if r not in removed]
        broken=[c for c in self.crates if self.distance_to_rect(x,y,c.box)<=radius]
        self.crates=[c for c in self.crates if c not in broken]
        self.destroyed_cover += len(removed)+len(broken)
        if removed and self.mode==2:self.settle_supplies()
        if removed or broken:
            self._nav_layout_key = None
            self._nav_signature = None
            for e in self.enemies:
                e.route.clear();e.nav_left=0
            for i,r in enumerate(removed+[c.box for c in broken]):
                for j in range(5):
                    angle=(i*1.1+j*1.7)% (2*pi)
                    self.fragments.append(Fragment((r[0]+r[2])/2,(r[1]+r[3])/2,
                                                   cos(angle)*(95+j*22),sin(angle)*160+80))
        # The owner is immune to its own blast; other enemies can be caught in it.
        for enemy in self.enemies:
            if enemy.alive and enemy is not grenade.source and self.distance_to_rect(x,y,enemy.box)<=radius*.7:
                self.damage_enemy(enemy,4 if enemy.kind in BOSS_KINDS else enemy.max_hp)
        if self.distance_to_rect(x,y,self.player.box)<=radius*.7:
            self.hurt_player()
        self.blasts.append(Blast(x,y,radius))
        self.events.append('explosion')

    def launch_grenade(self, enemy, target=None):
        tx,ty=target or (enemy.aim_x,enemy.aim_y)
        sx,sy=(enemy.x,enemy.y+24) if enemy is self.player else self.muzzle_position((tx,ty),enemy)
        flight=clamp(hypot(tx-sx,ty-sy)/470,.55,1.3)
        vx,vy=(tx-sx)/flight,(ty-sy)/flight
        if self.mode==2:vy+=.5*GRAVITY*.75*flight
        self.grenades.append(Grenade(sx,sy,vx,vy,flight+.45,BLAST_RADIUS,
                                     flight_time=flight,source=enemy))
        self.events.append('grenade')

    def update_grenades(self, dt):
        kept=[]
        for grenade in list(self.grenades):
            grenade.age+=dt;grenade.fuse-=dt
            if grenade.age>=grenade.flight_time and self.mode!=2:
                grenade.vx=grenade.vy=0
            nx,ny=grenade.x+grenade.vx*dt,grenade.y+grenade.vy*dt
            if self.mode==2:
                ny-=.5*GRAVITY*.75*dt*dt
                grenade.vy-=GRAVITY*.75*dt
            contact=min((t for r in self.solids()
                         if (t:=segment_box(grenade.x,grenade.y,nx,ny,r,7)) is not None),default=2.)
            window_t=segment_box(grenade.x,grenade.y,nx,ny,self.command_window.box,7) if self.command_window and grenade.redirected else None
            if window_t is not None and window_t<=contact:contact=window_t
            edge=not self.left+7<nx<self.right-7 or not self.bottom+7<ny<self.top-7
            if contact<=1:
                grenade.x+=(nx-grenade.x)*contact;grenade.y+=(ny-grenade.y)*contact
            else:grenade.x,grenade.y=nx,ny
            if contact<=1 or edge or grenade.fuse<=0:
                grenade.x=clamp(grenade.x,self.left+7,self.right-7)
                grenade.y=clamp(grenade.y,self.bottom+7,self.top-7)
                self.explode(grenade)
                if self.command_window and self.command_window.hp<=0:
                    kept=[];break
            else:kept.append(grenade)
        self.grenades=kept
        for b in self.blasts:b.life-=dt
        self.blasts=[b for b in self.blasts if b.life>0]
        for p in self.fragments:
            p.life-=dt;p.x+=p.vx*dt;p.y+=p.vy*dt;p.vy-=460*dt
        self.fragments=[p for p in self.fragments if p.life>0]

    def nav_layout(self):
        """Pathfinding layout for this tick: static cover exact, crates snapped to an 8px grid."""
        key=(self._tick_id,self.mode,self.view_turn,self._local_depth,
             id(self.crates),len(self.crates),id(self.obstacles),len(self.obstacles))
        if self._nav_layout_key!=key:
            boxes=self._crate_boxes()
            static=[s for s in self.movement_solids() if s not in boxes]
            crates=[tuple(round(v/8)*8 for v in c.box) for c in self.crates if not c.held]
            signature=(tuple(tuple(round(v,1) for v in r) for r in static),tuple(crates),self.bounds)
            if signature!=self._nav_signature:
                self._nav_signature=signature
                self._nav_revision+=1
            self._nav_layout=(signature,static+[c.box for c in self.crates if not c.held])
            self._nav_layout_key=key
        return self._nav_layout

    def _crate_boxes(self):
        return {c.box for c in self.crates if not c.held}

    def navigator_for(self, enemy):
        signature,solids=self.nav_layout()
        shape=(enemy.half_width,enemy.head_height)
        key=(signature,shape)
        navigator=self._nav_cache.get(key)
        if navigator is None:
            if len(self._nav_cache)>=12:
                self._nav_cache.pop(next(iter(self._nav_cache)))
            navigator=self._nav_cache[key]=Navigator(solids,
                (self.left+enemy.half_width+1,self.bottom+22,self.right-enemy.half_width-1,self.top-enemy.head_height),
                segment_box,enemy.half_width,enemy.head_height)
        return navigator

    def prebuild_navigation(self):
        """Build the 3D map on chapter entry so the first switch into 3D does not stall."""
        if not self.enemies:return
        mode=self.mode
        self.mode=3;self._nav_layout_key=None
        try:
            for shape in {(e.half_width,e.head_height):e for e in self.enemies if e.kind not in BOSS_KINDS}.values():
                self.navigator_for(shape)
        finally:
            self.mode=mode;self._nav_layout_key=None

    def blocked(self, x1, y1, x2, y2):
        lx,hx=(x1,x2) if x1<x2 else (x2,x1);ly,hy=(y1,y2) if y1<y2 else (y2,y1)
        return any(b[0]<=hx and b[2]>=lx and b[1]<=hy and b[3]>=ly
                   and segment_box(x1, y1, x2, y2, b) is not None for b in self.solids())

    def chase(self, enemy, speed, dt, target=None):
        """Use the same collision body as the player; never move through cover."""
        before=enemy.x,enemy.y
        if self.mode == 2:
            target_x=(target or (self.player.x,self.player.y))[0]
            if self.actor_grounded(enemy):
                feet=enemy.y-PLAYER_HALF
                support=next((r for r in self.solids() if abs(r[3]-feet)<.5
                              and r[0]-15<enemy.x<r[2]+15),None)
                if support and self.player.y < enemy.y-45 and support[0]-15<target_x<support[2]+15:
                    # Leave a ledge via its nearer end instead of pacing above the player.
                    edges=(support[0]-18,support[2]+18)
                    target_x=min(edges,key=lambda x:abs(enemy.x-x)+abs(self.player.x-x))
                direction=1 if target_x>enemy.x else -1
                lookahead=max(32,speed*.12)
                x1,x2=sorted((enemy.x+direction*15,enemy.x+direction*lookahead))
                blockers=[r for r in self.solids() if r[0]<x2 and r[2]>x1
                          and r[1]<enemy.y+48 and r[3]>feet+.5]
                max_height=ENEMY_JUMP_SPEED**2/(2*GRAVITY)-5
                jumpable=blockers and all(r[3]-feet<=max_height for r in blockers)
                overhead=any(r[0]<enemy.x+15 and r[2]>enemy.x-15
                             and enemy.y+48<=r[1]<enemy.y+48+max_height for r in self.solids())
                if jumpable and not overhead:
                    enemy.vy=ENEMY_JUMP_SPEED
            dx=clamp(target_x-enemy.x,-speed*dt,speed*dt)
            self.move_actor(enemy,dx,0,dt,True)
        else:
            self._navigator=self.navigator_for(enemy)
            enemy.nav_left-=dt
            goal=target or (self.player.x,self.player.y)
            if (enemy.nav_left<=0 or enemy.nav_revision!=self._nav_revision
                    or hypot(goal[0]-enemy.nav_goal[0],goal[1]-enemy.nav_goal[1])>60):
                enemy.route=self._navigator.route((enemy.x,enemy.y),goal)
                enemy.nav_goal=goal;enemy.nav_left=.22;enemy.nav_revision=self._nav_revision
            while enemy.route and hypot(enemy.route[0][0]-enemy.x,enemy.route[0][1]-enemy.y)<.4:
                enemy.route.pop(0)
            if enemy.route:
                x,y=enemy.route[0];dx,dy=unit(x-enemy.x,y-enemy.y)
                distance=min(speed*dt,hypot(x-enemy.x,y-enemy.y))
                self.move_actor(enemy,dx*distance,dy*distance,dt)
            else:
                self.move_actor(enemy,0,0,dt)
        if enemy.moving and enemy.kind in ('hunter','knife'):
            enemy.facing=direction_index(enemy.x-before[0],enemy.y-before[1],self.mode)

    def guard_sees_player(self, enemy):
        dx,dy=self.player.x-enemy.x,self.player.y-enemy.y
        a=enemy.look_angle
        depth=dx*cos(a)+dy*sin(a)
        side=-dx*sin(a)+dy*cos(a)
        return (0<depth<=GUARD_SIGHT*cos(SIGHT_HALF_ANGLE)
                and abs(side)<=depth*sin(SIGHT_HALF_ANGLE)/cos(SIGHT_HALF_ANGLE)
                and not self.blocked(enemy.x,enemy.y+24,self.player.x,self.player.y+24))

    def vision_polygon(self, enemy):
        """Triangular sight footprint, clipped by the same cover as detection."""
        ox,oy=turn_point(0,24,-enemy.body_turn)
        x,y=enemy.x+ox,enemy.y+oy
        points=[(x,y)]
        reach=GUARD_SIGHT
        cover=[r for r in self.solids()
               if r[0]<x+reach and r[2]>x-reach and r[1]<y+reach and r[3]>y-reach]
        for i in range(19):
            offset=(i/9-1)*SIGHT_HALF_ANGLE
            angle=enemy.look_angle+offset
            length=GUARD_SIGHT*cos(SIGHT_HALF_ANGLE)/cos(offset)
            dx,dy=cos(angle)*length,sin(angle)*length
            ex,ey=x+dx,y+dy
            lx,hx=(x,ex) if x<ex else (ex,x);ly,hy=(y,ey) if y<ey else (ey,y)
            end=min((t for r in cover
                     if r[0]<=hx and r[2]>=lx and r[1]<=hy and r[3]>=ly
                     and (t:=segment_box(x,y,ex,ey,r)) is not None),default=1.)
            if abs(dx)>.001:
                end=min(end,((self.right if dx>0 else self.left)-x)/dx)
            if abs(dy)>.001:
                end=min(end,((self.top if dy>0 else self.bottom)-y)/dy)
            points.append((x+dx*end,y+dy*end))
        return points

    def update_enemies(self, dt):
        for e in self.enemies:
            if not e.alive or (e.kind=='finalboss' and self.command_window):
                continue
            e.hurt_left=max(0,e.hurt_left-dt)
            if e.reload_left>0:
                e.reload_left=max(0,e.reload_left-dt)
                if e.reload_left==0:
                    e.ammo=GRENADE_VOLLEY if e.kind=='grenadier' else ENEMY_MAGAZINE
            e.sees_player=self.guard_sees_player(e)
            if self.grace>0:
                self.move_actor(e,0,0,dt,self.mode==2)
                continue
            dx,dy=self.player.x-e.x,self.player.y-e.y
            distance=hypot(dx,dy)
            e.alerted=e.alerted or e.sees_player
            if e.kind=='midboss':
                self.update_boss_shift(e,dt,dx,dy)
                self.update_boss(e,dt,distance)
                continue
            chaser=e.kind in ('hunter','knife')
            if e.sees_player:
                e.look_angle=atan2(dy,dx)
                e.aim_x,e.aim_y=self.player.x,self.player.y+24
                e.last_seen,e.search_left=(self.player.x,self.player.y),SEARCH_TIME
                if chaser and distance>180:self.chase(e,108 if e.kind=='hunter' else 138,dt)
                else:self.move_actor(e,0,0,dt,self.mode==2)
            elif e.last_seen and e.search_left>0 and not self.view_turn:
                self.search(e,dt)
            else:
                self.patrol(e,dt)
            e.facing=direction_index(cos(e.look_angle),sin(e.look_angle),self.mode)
            if e.sees_player and e.reload_left==0 and e.ammo and not self.clear:
                e.timer-=dt
                e.winding=e.timer<=.38
                if e.timer<=0:
                    e.winding=False
                    e.burst_delay-=dt
                    if e.kind=='grenadier':self.grenade_volley(e)
                    else:self.full_auto(e)
            else:
                if e.timer<FIRE_WINDUP:e.timer=FIRE_WINDUP
                e.winding=False
                e.burst_delay=0

    def full_auto(self, e):
        """Spray the whole magazine while the player stays in sight."""
        speed=min(520,ENEMY_BULLET_SPEED+self.room_index*25)
        while e.burst_delay<=0 and e.ammo and e.reload_left==0:
            spread=sin(e.ammo*1.7)*.06
            self.fire_guard(e,e.look_angle+spread,speed)
            e.burst_delay+=FIRE_INTERVAL

    def grenade_volley(self, e):
        offsets=(0,-110,110,-200,200,0)
        while e.burst_delay<=0 and e.ammo and e.reload_left==0:
            shot=GRENADE_VOLLEY-e.ammo
            ox=offsets[shot%len(offsets)]
            left,_,right,_=self.movement_bounds()
            self.launch_grenade(e,(clamp(self.player.x+ox,left+20,right-20),self.player.y+18))
            e.ammo-=1
            e.burst_delay+=VOLLEY_INTERVAL
            if not e.ammo:
                e.reload_left=VOLLEY_RELOAD
                self.events.append('reload')

    def search(self, e, dt):
        """Walk to where the player was last seen, then give up and resume patrol."""
        e.search_left-=dt
        tx,ty=e.last_seen
        before=e.x,e.y
        self.chase(e,PATROL_SPEED*1.6,dt,target=(tx,ty))
        mx,my=e.x-before[0],e.y-before[1]
        if abs(mx)+abs(my)>.01:e.look_angle=atan2(my,mx) if self.mode!=2 else (0. if mx>0 else pi)
        if abs(e.x-tx)<30 and (self.mode==2 or abs(e.y-ty)<30) or e.search_left<=0:
            e.last_seen=None;e.search_left=0

    def supported_ahead(self, e, direction):
        probe=e.x+direction*(e.half_width+6)
        feet=e.y-PLAYER_HALF
        if abs(feet-self.movement_bounds(e)[1])<=.5:return True
        return any(r[0]<=probe<=r[2] and abs(r[3]-feet)<=.5 for r in self.solids())

    def patrol(self, e, dt):
        """Pace around the spawn point and look where they walk; no turret spinning."""
        if self.view_turn or e.home_x is None or e.kind in BOSS_KINDS:
            self.move_actor(e,0,0,dt,self.mode==2)
            return
        if self.mode!=2:
            self.patrol_plane(e,dt)
            return
        if (e.x-e.home_x)*e.patrol_dir>=PATROL_RANGE:e.patrol_dir*=-1
        if self.mode==2 and self.actor_grounded(e) and not self.supported_ahead(e,e.patrol_dir):
            e.patrol_dir*=-1
        before=e.x
        step=e.patrol_dir*PATROL_SPEED*dt
        self.move_actor(e,step,0,dt,self.mode==2)
        if abs(e.x-before)<abs(step)*.3:e.patrol_dir*=-1
        sway=.22*sin(self.world_time*1.4+e.home_x*.01)
        e.look_angle=(0. if e.patrol_dir>0 else pi)+sway

    def patrol_points(self, e):
        """3D: a diamond round on the floor plane around the post (right, down, left, up)."""
        hy=e.home_y if e.home_y is not None else e.y
        left,bottom,right,top=self.movement_bounds(e)
        reach=PATROL_RANGE*.7
        raw=((e.home_x+PATROL_RANGE,hy),(e.home_x,hy-reach),(e.home_x-PATROL_RANGE,hy),(e.home_x,hy+reach))
        return [(clamp(x,left+e.half_width+2,right-e.half_width-2),
                 clamp(y,bottom+PLAYER_HALF+1,top-e.head_height-1)) for x,y in raw]

    def patrol_plane(self, e, dt):
        points=self.patrol_points(e)
        tx,ty=points[e.patrol_index%4]
        before=e.x,e.y
        self.chase(e,PATROL_SPEED,dt,target=(tx,ty))
        mx,my=e.x-before[0],e.y-before[1]
        moved=hypot(mx,my)
        if moved>.01:
            sway=.18*sin(self.world_time*1.4+e.home_x*.01)
            e.look_angle=atan2(my,mx)+sway
            e.patrol_stuck=0.
        else:
            e.patrol_stuck+=dt
        # Next corner when reached; skip corners blocked by cover or chasms.
        if hypot(tx-e.x,ty-e.y)<14 or e.patrol_stuck>.8:
            e.patrol_index=(e.patrol_index+1)%4
            e.patrol_stuck=0.
            e.route.clear();e.nav_left=0

    def fire_guard(self, enemy, angle, speed, style='normal'):
        dx,dy=cos(angle),sin(angle)
        self.bullets.append(Bullet(enemy.x,enemy.y+24,dx*speed,dy*speed,'enemy',6,style))
        self.events.append('machinegun' if style=='machinegun' else 'enemy_shot')
        enemy.ammo-=1
        if not enemy.ammo:
            enemy.reload_left=ENEMY_RELOAD_TIME
            self.events.append('reload')

    def update_boss_shift(self, boss, dt, dx, dy):
        if self.mode not in (2,3) or hypot(dx,dy)>900 or self.clear:
            return
        if self.boss_shift:
            self.shift_warning=max(0,self.shift_warning-dt)
            if self.shift_warning==0:
                self.pending_shift=self.boss_shift
                self.boss_shift=None
                self.boss_shift_left=BOSS_SHIFT_COOLDOWN
        else:
            self.boss_shift_left=max(0,self.boss_shift_left-dt)
            if self.boss_shift_left>0:
                return
            cover=self.blocked(boss.x,boss.y+24,self.player.x,self.player.y+24)
            if self.mode==3 and dy>85:
                # Bring a player moving above the boss back down to the floor.
                self.boss_shift=('mode',2)
            elif self.mode==2 and (cover or abs(dy)>85):
                # Regain vertical movement when cover cuts off the firing lane.
                self.boss_shift=('mode',3)
            else:
                self.boss_shift=('turn',-1 if dx>0 else 1)
            self.shift_warning=1.0
            self.events.append('boss_shift_warning')

    def apply_boss_shift(self):
        if not self.pending_shift:
            return
        action,value=self.pending_shift
        self.pending_shift=None
        if self.state!='playing' or not any(e.alive and e.kind=='midboss' for e in self.enemies):
            return
        if action=='mode' and self.set_mode(value):
            self.message(f'중간보스가 {value}D로 전환했습니다')
        elif action=='turn':
            self.turn_room(value)
            self.message(f'중간보스가 방을 회전시켰습니다 / {self.view_turn*90}°')

    def update_boss(self, e, dt, distance):
        """Elite soldier: locked aim, short machine-gun burst, then reload."""
        if e.kind!='midboss':return
        phase=1+(e.hp<=e.max_hp*.5)
        if e.phase!=phase:
            e.phase=phase
            self.message('엘리트 기관총 사수 / 연사 강화',3)
        if self.grace>0 or e.reload_left>0:
            self.move_actor(e,0,0,dt,self.mode==2)
            return
        if e.burst_left<=0:
            blocked=self.blocked(e.x,e.y+24,self.player.x,self.player.y+24)
            if e.alerted and not e.winding and (distance>450 or (self.mode==3 and blocked)):
                self.chase(e,115,dt)
            else:self.move_actor(e,0,0,dt,self.mode==2)
            if not e.sees_player:
                e.look_angle=(e.look_angle+.85*dt)%(2*pi)
                e.facing=direction_index(cos(e.look_angle),sin(e.look_angle),self.mode)
                e.winding=False
                return
            e.look_angle=atan2(self.player.y-e.y,self.player.x-e.x)
            e.timer-=dt
            if e.timer<=.95:
                e.winding=True
                if e.timer>.3:e.aim_x,e.aim_y=self.player.x,self.player.y+24
            if e.timer>0:return
            e.burst_total=e.burst_left=min(e.ammo,12 if phase==1 else 18)
            e.burst_delay=0
            e.burst_angle=atan2(e.aim_y-e.y-24,e.aim_x-e.x)
            e.winding=False
        else:
            self.move_actor(e,0,0,dt,self.mode==2)
            if not e.sees_player:
                e.burst_left=0
                e.timer=.95
                return
        e.look_angle=e.burst_angle
        e.facing=direction_index(cos(e.burst_angle),sin(e.burst_angle),self.mode)
        e.burst_delay-=dt
        while e.burst_left>0 and e.burst_delay<=0 and e.ammo:
            index=e.burst_total-e.burst_left
            angle=e.burst_angle+sin((index+1)*1.83)*(.028 if phase==1 else .045)
            sx,sy=self.muzzle_position((e.x+cos(angle)*400,e.y+24+sin(angle)*400),e)
            self.fire_guard(e,angle,460+phase*20,'machinegun')
            self.effects.append([sx,sy,.07,'flash'])
            e.burst_left-=1;e.burst_delay+=.085 if phase==1 else .07
        if e.burst_left<=0:
            e.attack_cycle+=1;e.timer=2.05 if phase==1 else 1.7

    def update_bullets(self, dt):
        kept = []
        for b in self.bullets:
            nx, ny = b.x+b.vx*dt, b.y+b.vy*dt
            best_t, hit_player = 2.0, False
            for rect in self.solids():
                t = segment_box(b.x, b.y, nx, ny, rect, 2)
                if t is not None and t < best_t:
                    best_t = t
            t=segment_box(b.x,b.y,nx,ny,self.player.box,2)
            if t is not None and t<best_t:
                best_t,hit_player=t,True
            if best_t <= 1:
                if hit_player:
                    self.hurt_player()
                self.effects.append([b.x+(nx-b.x)*best_t, b.y+(ny-b.y)*best_t, .2, "spark"])
                continue
            b.x, b.y, b.life = nx, ny, b.life-dt
            if b.life > 0 and self.left-10 < nx < self.right+10 and self.bottom-10 < ny < self.top+10:
                kept.append(b)
        self.bullets = kept

    def update_gravity_lock(self, dt):
        lock=self.gravity_lock
        if lock is None:
            return
        if self.mode==2 and self.view_turn==0:
            if not lock.opened:
                lock.speed+=GRAVITY*dt
                lock.travel=min(1.,lock.travel+lock.speed*dt/hypot(lock.home[0]-lock.plate[0],lock.home[1]-lock.plate[1]))
                if lock.travel==1:
                    lock.opened=True
                    self.message('추가 압력판에 닿았습니다 / 2D에서 문을 통과하세요')
                    self.events.append('gate_open')
            if lock.opened and self.player.box[0]>=lock.gate[2]:
                lock.passed=True
        elif lock.travel>0:
            lock.return_at=min(1.,lock.return_at+dt/.85)
            t=lock.return_at
            lock.travel=lock.return_from*(1-t*t*(3-2*t))

    def spring_launch(self):
        feet=self.player.y-PLAYER_HALF
        for x,y in self.springs:
            if abs(self.player.x-x)<=SPRING_HALF and abs(feet-y)<=1:
                self.player.vy=SPRING_SPEED
                self.effects.append([x,y+6,.3,'spring'])
                self.events.append('spring')
                return True
        return False

    def tick(self, dt, move=(0,0), aim=(900,300)):
        self.tick_world(dt,move,aim)
        self.apply_boss_shift()

    def update_player_look(self, dt, aim):
        actor=self.player
        dx=aim[0]-actor.x
        if self.mode!=2:
            actor.facing=direction_index(dx,aim[1]-actor.y-24,self.mode)
            self.player_look_pitch=0.
            return
        if abs(dx)>PATIENT_SIDE_DEAD_ZONE:
            actor.facing=direction_index(dx,0,2)
        elif actor.facing not in (0,4):
            actor.facing=4 if actor.facing in (3,5) else 0
        dy=aim[1]-actor.y-PATIENT_EYE_HEIGHT
        if self.knife_action:
            vx,vy=self.knife_action.direction
            dx,dy=vx*100,vy*100
        target=patient_look_target(dx,dy)
        self.player_look_pitch=ease_patient_look(self.player_look_pitch,target,dt)

    @gravity_frame
    def tick_world(self, dt, move=(0, 0), aim=(900, 300)):
        dt = clamp(dt, 0, .05)
        self._tick_id += 1
        if self.state in ('dead','over'):
            self.advance_deaths(dt)
            return
        if self.state != "playing":
            return
        self.elapsed += dt
        self.hint_left = max(0, self.hint_left-dt)
        self.roll_cooldown=max(0,self.roll_cooldown-dt)
        if self.mode == 4:
            self.time_left -= dt
            if self.time_left <= 0:
                self.leave_time()
                if self.state != "playing":
                    return
        rolling=self.roll_left>0
        mx,my=self.roll_direction if rolling else move
        if self.mode!=2 and self.view_turn and not self._local_depth:mx,my=turn_point(mx,my,-self.view_turn)
        if self.mode == 2:
            my = 0
        length = hypot(mx, my)
        if length > 1:
            mx, my = mx/length, my/length
        before = self.player.x, self.player.y
        travel=ROLL_SPEED*min(dt,self.roll_left) if rolling else self.speed*dt
        walked = self.player.walk_distance
        self.move_actor(self.player,mx*travel,my*travel,dt,self.mode==2)
        distance = self.player.walk_distance - walked
        if rolling:
            self.footstep_distance = 0.
        elif distance > 0 and self.player.alive and (self.mode != 2 or self.grounded):
            self.footstep_distance += distance
            if self.footstep_distance >= 58:
                self.footstep_distance -= 58
                self.events.append("step_metal" if self.mode == 2 else "step_floor")
        self.update_player_look(dt,aim)
        if self.over_pit():
            self.fall_into_pit()
            return
        moving = hypot(self.player.x-before[0], self.player.y-before[1]) > .01
        self.time_frozen = self.mode == 4 and not moving
        world_dt = 0.0 if self.time_frozen else dt
        self.effects = [[x,y,remaining,kind] for x,y,life,kind in self.effects
                        if (remaining:=life-(dt if kind=='melee' else world_dt))>0]
        self.popups = [[x,y+38*dt,text,life-dt,kind] for x,y,text,life,kind in self.popups if life>dt]
        self.update_knife_action(dt)
        if self.held:
            ox,oy=turn_point(0,49,-self.view_turn if not self._local_depth else 0)
            self.held.x,self.held.y=self.player.x+ox,self.player.y+oy
        if world_dt > 0:
            self.advance_deaths(world_dt)
            self.world_time += world_dt
            self.grace = max(0, self.grace-world_dt)
            if self.combo_left>0:
                self.combo_left=max(0,self.combo_left-world_dt)
                if not self.combo_left:self.combo=0
            self.player.hurt_left=max(0,self.player.hurt_left-world_dt)
            self.melee_left=max(0,self.melee_left-world_dt)
            self.knife_throw_left=max(0,self.knife_throw_left-world_dt)
            self.update_gravity_lock(world_dt)
            self.update_crates(world_dt)
            self.update_enemies(world_dt)
            if self.state != "playing":
                return
            self.update_bullets(world_dt)
            if self.state != "playing":
                return
            self.update_grenades(world_dt)
            if self.state != 'playing':return
            self.update_command_stage(world_dt)
            if self.state != 'playing':return
            if not self.history or self.world_time-self.history[-1][0] >= .045:
                self.history.append((self.world_time, self.player.x, self.player.y))
            while len(self.history) > 1 and self.history[0][0] < self.world_time-4.1:
                self.history.popleft()
        if self.mode==2 and self.springs and self.grounded:
            self.spring_launch()
        if (not self.clear and not any(e.alive for e in self.enemies)
                and (not self.gravity_lock or self.gravity_lock.passed)):
            self.clear = True
            if self.room_index==5 and not self.awakened:
                self.awakened=True;self.events.append('rewind')
            self.message('각성 해금! 4D에서 Z/X 회전 / Enter 다음 챕터' if self.room_index==5 else '관제창 파괴! 레이저 정지 / 엔딩 재생' if self.command_window else '챕터 클리어! Enter 또는 오른쪽 출구로 다음 챕터',30)
            self.events.append("clear")
        if self.clear and self.player.x >= self.right-29:
            self.next_room()
        if rolling:
            self.roll_left=max(0,self.roll_left-dt)
