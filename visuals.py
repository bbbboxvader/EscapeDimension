"""Pure direction and atlas geometry shared by the renderer and tests."""
from math import atan2, floor, pi, sin, cos, expm1
from bisect import bisect_right

DIRECTIONS = ('E', 'NE', 'N', 'NW', 'W', 'SW', 'S', 'SE')
KNIFE_FRAME_ENDS = {
    'melee': (.055, .125, .195, .28),
    'throw': (.065, .135, .205, .31),
}
KNIFE_IMPACT_TIME = {'melee': KNIFE_FRAME_ENDS['melee'][0], 'throw': KNIFE_FRAME_ENDS['throw'][1]}
PATIENT_EYE_HEIGHT = 35
PATIENT_SIDE_DEAD_ZONE = 8
# Neck pivots in the 256px cells of patient_cartoon.png.
PATIENT_NECK_PIXELS = {
    0: (136, 113), 4: (134, 112),
    8: (136, 114), 9: (138, 113), 10: (149, 114), 11: (144, 114),
    12: (136, 115), 13: (145, 114), 14: (153, 114), 15: (137, 114),
}


def patient_walk_frame(facing, phase=0):
    """Return a cartoon tile and whether the right-facing pose needs mirroring."""
    columns = (0, 1, 2, 1, 0, 3, 3, 3)
    return phase*4+columns[facing], facing in (3, 4, 5)


def patient_knife_frame(kind, elapsed):
    start = 8 if kind=='melee' else 12
    return start + min(3, bisect_right(KNIFE_FRAME_ENDS[kind], elapsed))


def torso_angle(dx, dy):
    """Side-view torso pitch around the belt; legs keep their left/right pose."""
    angle=atan2(dy,max(abs(dx),.001))
    return -angle if dx<0 else angle


def smoothstep(low, high, value):
    t=max(0,min(1,(value-low)/(high-low)))
    return t*t*(3-2*t)


def patient_look_target(dx, dy):
    """Head pitch, positive upward for either side; limit the bend near vertical."""
    return max(-.62,min(.68,atan2(dy,max(abs(dx),18))))


def ease_patient_look(current, target, dt):
    return current+(target-current)*-expm1(-18*dt)


def deform_patient_look(x, y, pitch, side, frame):
    """Move the cartoon head around its neck, with a small shoulder lean."""
    waist=-.16
    if y<=waist or not pitch:
        return x,y
    x*=side
    nx,ny=PATIENT_NECK_PIXELS.get(frame,PATIENT_NECK_PIXELS[0])
    nx,ny=nx/256-.5,.5-ny/256

    def lean(px, py):
        angle=pitch*.10*smoothstep(waist,ny,py)
        c,s=cos(angle),sin(angle)
        return px*c-(py-waist)*s,waist+px*s+(py-waist)*c

    px,py=lean(x,y)
    hx,hy=lean(nx,ny)
    weight=(smoothstep(ny-.024,ny+.024,y)
            *smoothstep(nx-.25,nx-.16,x)
            *(1-smoothstep(nx+.16,nx+.25,x)))
    angle=pitch*weight
    c,s=cos(angle),sin(angle)
    rx,ry=px-hx,py-hy
    return side*(hx+rx*c-ry*s),hy+rx*s+ry*c


def deform_upper_point(x, y, angle, side):
    """Skin a normalized sprite point: fixed belt, small chest lean, aiming arm.

    Coordinates are relative to the centre of a square sprite. Vertices at or
    below the belt stay fixed, so the upper body cannot separate from the legs.
    """
    waist=-.05
    if y<=waist:
        return x,y
    lean=max(-.18,min(.18,angle*.15))
    body_weight=smoothstep(waist,.18,y)
    bend=lean*body_weight
    px=x*cos(bend)-(y-waist)*sin(bend)
    py=waist+x*sin(bend)+(y-waist)*cos(bend)
    arm_weight=(smoothstep(.02,.24,side*x)*smoothstep(.04,.12,y)
                *(1-smoothstep(.31,.39,y)))
    shoulder_x=-(.18-waist)*sin(lean)
    shoulder_y=waist+(.18-waist)*cos(lean)
    turn=angle-lean
    ax=shoulder_x+(px-shoulder_x)*cos(turn)-(py-shoulder_y)*sin(turn)
    ay=shoulder_y+(px-shoulder_x)*sin(turn)+(py-shoulder_y)*cos(turn)
    return px+(ax-px)*arm_weight,py+(ay-py)*arm_weight


def direction_index(dx, dy, mode=3):
    """Counter-clockwise octant; screen y points upward like the simulation."""
    if mode == 2:
        return 0 if dx >= 0 else 4
    if abs(dx)+abs(dy) < .001:
        return 0
    return floor((atan2(dy, dx)+pi/8)/(pi/4)) % 8


def motion_frame(facing, distance, moving=False, reload_progress=None,
                 death_elapsed=None, enemy=False, death_duration=.8):
    """Select real sprite frames; caller owns clocks so pausing freezes poses."""
    if death_elapsed is not None:
        left = facing in (3,4,5)
        row = (2 if enemy else 0) + int(left)
        return 'death_both', row*4 + min(3, int(death_elapsed/death_duration*4))
    if reload_progress is not None and not enemy:
        # Reach for magazine -> insert magazine -> return to the ready pose.
        phase = 0 if reload_progress < .45 else 1
        return 'reload_player', phase*8+facing
    if moving:
        phase = int(distance/32) % 2
        return 'walk_enemy' if enemy else 'walk_player', phase*8+facing
    return 'idle', facing+(8 if enemy else 0)


def atlas_region(frame, width, height):
    """4x4 grid; proportional edges also handle non-divisible image dimensions."""
    if not 0 <= frame < 16:
        raise ValueError('Character frame must be between 0 and 15')
    col, row = frame % 4, frame // 4
    x1, x2 = round(col*width/4), round((col+1)*width/4)
    y1, y2 = round(row*height/4), round((row+1)*height/4)
    return x1, height-y2, x2-x1, y2-y1
