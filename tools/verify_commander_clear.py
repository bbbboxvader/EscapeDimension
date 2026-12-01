"""Receding-horizon dodging bot using normal damage, knife throws and recovery."""
import json,math,sys
from copy import deepcopy
from pathlib import Path
repo=Path(__file__).resolve().parents[1];sys.path.insert(0,str(repo))
from core import Game

g=Game();g.room_index=11;g.load_room();g.grace=0
moves=[(0,0),(1,0),(-1,0),(0,1),(0,-1),(1,1),(-1,1),(1,-1),(-1,-1)]
used=set();bombs_seen=0

def step(game,move,dt=.05):
    b=game.command_window.box
    target=((b[0]+b[2])/2,(b[1]+b[3])/2)
    if game.knives and not game.knives[0].direct:
        knife=game.knives[0]
        if math.hypot(game.player.x-knife.x,game.player.y-knife.y)<104:
            game.pickup()
    if game.knife_owned:
        game.throw_knife(target)
    game.tick(dt,move,target)

def risk(game):
    if game.state!='playing':return 1e6
    l,b,r,t=game.movement_bounds();x,y=game.player.x,game.player.y
    target_x=(l+r)/2
    if game.knives and not game.knives[0].direct:
        target_x=game.knives[0].x
    value=math.hypot(x-target_x,y-(t-55))*.006
    value+=12*(game.player.max_hp-game.player.hp)+game.command_window.hp*.4
    for beam in game.lasers:
        delay=max(0,beam.warning-beam.age)
        if delay<.35 and game.overlap(game.player.box,beam.box):value+=4*(.4-delay)
    for bomb in game.grenades:
        remaining=max(0,min(bomb.flight_time-bomb.age,bomb.fuse))
        bx,by=bomb.x+bomb.vx*remaining,bomb.y+bomb.vy*remaining
        distance=game.distance_to_rect(bx,by,game.player.box)
        value+=max(0,bomb.radius*.7+30-distance)*.12/(bomb.fuse+.2)
    return value

for frame in range(400):
    # The simulation predicts hazards and checks where the knife can be recovered.
    beam=[(0.,g,None)]
    for depth in range(9):
        options=[]
        for cost,game,first in beam:
            for move in moves:
                sim=deepcopy(game)
                step(sim,move);step(sim,move)
                if sim.state!='playing':continue
                first_move=move if first is None else first
                options.append((cost+risk(sim)+.002*math.hypot(*move),sim,first_move))
        if not options:break
        options.sort(key=lambda n:n[0]);beam=[];cells=set()
        for option in options:
            sim=option[1];cell=(round(sim.player.x/10),round(sim.player.y/10))
            if cell in cells:continue
            cells.add(cell);beam.append(option)
            if len(beam)>=7:break
    if not beam:raise AssertionError('No safe input sequence found')
    move=min(beam,key=lambda n:n[0])[2] or (0,0)
    for _ in range(2):
        step(g,move);used.update(l.side for l in g.lasers);bombs_seen=max(bombs_seen,len(g.grenades))
        if g.command_window.hp<=0 or g.state!='playing':break
    if g.command_window.hp<=0 or g.state!='playing':break
if g.command_window.hp==0 and g.clear:g.next_room()
report={'state':g.state,'window_hp':g.command_window.hp,'seconds':round(g.elapsed,2),
        'knife_throws':g.knife_throws,'deaths':g.total_deaths,'sides_seen':sorted(used),
        'bombs_seen_at_once':bombs_seen,'age':g.age,'remaining_hp':g.player.hp,
        'controls':'Normal movement, throws and pickup; no invulnerability or damage overrides.'}
print(json.dumps(report))
assert g.state=='won' and g.total_deaths==0
(repo/'verification'/'commander-clear.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
