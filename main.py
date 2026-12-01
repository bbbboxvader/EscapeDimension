"""Python + pico2d desktop game. Run main.py or the packaged Windows EXE."""
from __future__ import annotations
import argparse
import ctypes
from collections import deque
from copy import copy
from dataclasses import replace
import math
import os
from pathlib import Path
import random
import subprocess
import sys
import time

# Keep main.py as the entry point even when launched with the system Python.
# The project environment owns its pico2d / SDL dependencies.
if __name__ == '__main__' and not getattr(sys, 'frozen', False):
    project_root = Path(__file__).resolve().parent
    project_env = project_root / '.venv'
    project_python = project_env / 'Scripts' / 'python.exe'
    if project_python.is_file() and Path(sys.prefix).resolve() != project_env.resolve():
        raise SystemExit(subprocess.call([str(project_python), str(Path(__file__).resolve()), *sys.argv[1:]]))

import pico2d as p
import pico2d.pico2d as api
from sdl2 import (SDL_SetWindowTitle, SDL_SetRenderDrawColor, SDL_RenderClear,
                  SDL_SetRenderDrawBlendMode, SDL_BLENDMODE_BLEND,
                  SDL_SetTextureAlphaMod, SDL_SetTextureColorMod,
                  SDL_RenderReadPixels, SDL_PIXELFORMAT_ARGB8888,
                  SDL_RenderGeometry, SDL_Vertex,
                  SDL_GetMouseState, SDL_WINDOWEVENT, SDL_GetWindowFlags,
                  SDL_WINDOW_INPUT_FOCUS, SDL_RenderSetClipRect, SDL_Rect)

from core import (Game, WIDTH, HEIGHT, LEFT, RIGHT, BOTTOM, TOP, clamp,
                  ENEMY_RELOAD_TIME, DEATH_DURATION, ROLL_DURATION, ROLL_COOLDOWN,
                  BOSS_KINDS, Grenade)
from visuals import (direction_index, atlas_region, motion_frame, torso_angle,
                     deform_upper_point, deform_patient_look,
                     patient_knife_frame, patient_walk_frame)
from camera import Camera
from checkpoint import Checkpoint, CheckpointStore
from intro import IntroPlayer
from space import turn_point

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
ASSETS = ROOT / "assets"
INK = (39, 48, 62)
MUTED = (114, 124, 134)
CYAN = (5, 150, 177)
RED = (216, 81, 72)
PURPLE = (121, 90, 185)
PAPER = (250, 248, 241)
MENU_CENTERS = (250, 185, 120)
MENU_LEFT, MENU_RIGHT, MENU_HALF_HEIGHT = 106, 541, 27
CHAPTER_COLUMNS = 3
ENDING_TRANSITION_DELAY = .9


class App:
    def __init__(self, args):
        self.args = args
        self.game = Game(ROOT/"levels.json")
        self.camera = Camera()
        self.scene_scale=1.
        self.selected_chapter = (getattr(args,'chapter',None) or 1)-1
        self.menu, self.menu_focus = 'home', 0
        self.campaign_active = False
        self.checkpoint_player = None
        save_path = None
        if not (args.smoke or getattr(args,'self_test',False) or getattr(args,'ending',False)):
            base = Path(os.environ['LOCALAPPDATA']) if os.environ.get('LOCALAPPDATA') else Path.home()
            save_path = base/'EscapeDimension'/'checkpoint.json'
        self.checkpoints = CheckpointStore(save_path, len(self.game.levels))
        self.saved_game = self.checkpoints.read()
        self.keys = set()
        self.mouse = (820, 320)
        self.paused = False
        self.help = False
        self.running = True
        self.muted = False
        self.ui_time = 0.0
        p.open_canvas(WIDTH, HEIGHT, sync=True)
        api.print_fps = lambda: None
        SDL_SetWindowTitle(api.window, b"Escape Dimension - Python + pico2d")
        p.hide_lattice()
        SDL_SetRenderDrawBlendMode(api.renderer, SDL_BLENDMODE_BLEND)
        p.hide_cursor()
        self.atlas = p.load_image(str(ASSETS/"sprites.png"))
        self.cw, self.ch = self.atlas.w//3, self.atlas.h//2
        self.characters = p.load_image(str(ASSETS/"characters_8dir.png"))
        self.special_enemies = p.load_image(str(ASSETS/'special_enemies.png'))
        self.elite_gunner = p.load_image(str(ASSETS/'elite_gunner.png'))
        self.commander_art = p.load_image(str(ASSETS/'commander_window.png'))
        self.facility_art = p.load_image(str(ASSETS/'facility_art.png'))
        self.hazard_art = {name:p.load_image(str(ASSETS/'hazards'/(name+'.png')))
                           for name in ('wall','beam','bomb','blast')}
        self.intro = IntroPlayer(ASSETS/'intro')
        self.ending = IntroPlayer(ASSETS/'ending')
        self.ending_played = False
        self.ending_preview = False
        self.ending_wait = 0.
        self.motion_atlases = {'idle':self.characters}
        self.motion_atlases['elite']=self.elite_gunner
        for name in ('walk_player','walk_enemy','reload_player','death_both','knife_enemy'):
            self.motion_atlases[name] = p.load_image(str(ASSETS/(name+'.png')))
        self.motion_atlases['patient']=p.load_image(str(ASSETS/'patient_cartoon.png'))
        fonts = [Path("C:/Windows/Fonts/malgun.ttf"), Path(os.getenv("PICO2D_DATA_PATH", ""))/"ConsolaMalgun.TTF",
                 Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")]
        self.fontpath = next((f for f in fonts if f.is_file()), None)
        if not self.fontpath:
            raise RuntimeError("사용 가능한 글꼴을 찾을 수 없습니다.")
        self.fonts = {size:p.load_font(str(self.fontpath),size) for size in (14,16,18,20,23,26,32,42,66)}
        self.sounds = {}
        if api.audio_on:
            for name in ("shot","switch","hit","death","reload","pickup","clear","rewind","enemy_shot","win","throw","grenade","explosion","machinegun","glass_hit","glass_break","laser_charge","laser_fire"):
                f = ASSETS/(name+".wav")
                if f.exists():
                    self.sounds[name] = p.load_wav(str(f))
                    self.sounds[name].set_volume(28 if name == "shot" else 36)
            if 'throw' in self.sounds:
                self.sounds['roll']=self.sounds['throw']
                self.sounds['swing']=self.sounds['throw']
        rng = random.Random(3)
        self.grain = [(rng.randrange(65,1210),rng.randrange(143,679),rng.choice((230,235,240))) for _ in range(300)]
        if args.smoke and args.smoke_scene not in ('title','directions','motions'):
            self.game.start()
            self.game.room_index = self.selected_chapter if getattr(args,'chapter',None) else args.smoke_room-1
            self.game.load_room()
            if args.smoke_scene in ('3d','4d'):
                self.game.set_mode(3)
                for _ in range(100):
                    self.game.tick(.016, (1,.45), (870,250))
            else:
                for _ in range(40):self.game.tick(.016)
            if args.smoke_scene == '4d':
                self.game.set_mode(4)
                self.game.tick(.001)
        if getattr(args,'chapter',None) and not args.smoke:self.start_game()
        if getattr(args,'ending',False):
            self.preview_ending()

    def start_game(self):
        self.ending_played = False
        self.ending_wait = 0.
        self.game.start()
        if self.selected_chapter:
            self.game.room_index=self.selected_chapter
            self.game.load_room()
        self.follow_camera()

    def save_checkpoint(self):
        if (not self.campaign_active or self.game.state!='playing'
                or self.checkpoint_player is self.game.player):
            return
        self.checkpoint_player=self.game.player
        checkpoint=Checkpoint.capture(self.game)
        try:
            self.checkpoints.write(checkpoint)
        except OSError:
            self.game.message('자동 저장에 실패했습니다. 이전 기록을 유지합니다.',5)
        else:
            self.saved_game=checkpoint

    def activate_menu(self):
        if self.menu=='home':
            if self.menu_focus==0:
                self.menu, self.menu_focus='campaign',0
            elif self.menu_focus==1:
                self.help=True
            else:
                self.preview_ending()
        elif self.menu=='chapters':
            self.selected_chapter=self.menu_focus
            self.campaign_active=False
            self.start_game()
        elif self.menu_focus==0:
            self.intro.start(api.audio_on and not self.muted)
        elif self.menu_focus==2:
            self.menu,self.menu_focus='chapters',self.selected_chapter
        elif self.saved_game:
            self.saved_game.restore(self.game)
            self.campaign_active=True
            self.checkpoint_player=self.game.player
            self.follow_camera()

    def finish_intro(self):
        self.intro.stop()
        self.selected_chapter=0
        self.start_game()
        self.campaign_active=True
        self.save_checkpoint()

    def advance_intro(self, dt):
        if not self.intro.active:
            return
        self.intro.elapsed+=dt
        if self.intro.elapsed>=self.intro.duration:
            self.finish_intro()

    def start_ending_if_won(self):
        if self.game.state!='won' or self.ending_played:
            return False
        self.ending.start(api.audio_on and not self.muted)
        self.ending_played=True
        self.game.events[:]=[event for event in self.game.events if event!='win']
        return True

    def preview_ending(self):
        self.ending.start(api.audio_on and not self.muted)
        self.ending_preview=True
        self.keys.clear()

    def finish_ending_playback(self):
        self.ending.stop()
        if self.ending_preview:
            self.ending_preview=False
            self.menu,self.menu_focus='home',2

    def advance_ending(self, dt):
        if self.ending.active:
            self.ending.elapsed+=dt
            if self.ending.elapsed>=self.ending.duration:
                self.finish_ending_playback()

    def update_final_transition(self, dt):
        game=self.game
        if game.state=='playing' and game.clear and game.command_window and game.command_window.hp==0:
            if not self.paused and not self.help:
                self.ending_wait+=dt
                if self.ending_wait>=ENDING_TRANSITION_DELAY:
                    game.next_room()
        else:
            self.ending_wait=0.
        self.start_ending_if_won()

    def return_from_ending(self):
        self.game.state='title'
        self.ending_played=False
        self.ending_wait=0.
        self.campaign_active=False
        self.checkpoint_player=None
        self.menu,self.menu_focus='home',0

    def menu_key(self, key):
        if key==p.SDLK_ESCAPE:
            if self.help:
                self.help=False
            elif self.menu=='chapters':
                self.menu,self.menu_focus='campaign',2
            elif self.menu=='campaign':
                self.menu, self.menu_focus='home',0
            else:
                self.running=False
        elif key==p.SDLK_F1:
            self.help=not self.help
        elif key==p.SDLK_m:
            self.muted=not self.muted
        elif not self.help:
            if key==p.SDLK_RETURN:
                self.activate_menu()
            elif self.menu=='chapters':
                offsets={p.SDLK_LEFT:-1,p.SDLK_RIGHT:1,p.SDLK_UP:-CHAPTER_COLUMNS,
                         p.SDLK_DOWN:CHAPTER_COLUMNS,p.SDLK_a:-1,p.SDLK_d:1,
                         p.SDLK_w:-CHAPTER_COLUMNS,p.SDLK_s:CHAPTER_COLUMNS}
                self.menu_focus=(self.menu_focus+offsets.get(key,0))%len(self.game.levels)
            elif key in (p.SDLK_UP,p.SDLK_w):
                self.menu_focus=(self.menu_focus-1)%len(MENU_CENTERS)
            elif key in (p.SDLK_DOWN,p.SDLK_s):
                self.menu_focus=(self.menu_focus+1)%len(MENU_CENTERS)

    def menu_box(self, index):
        if self.menu=='chapters':
            row,col=divmod(index,CHAPTER_COLUMNS)
            x,y=MENU_LEFT+col*149,257-row*47
            return x,y-19,x+137,y+19
        center=MENU_CENTERS[index]
        return MENU_LEFT,center-MENU_HALF_HEIGHT,MENU_RIGHT,center+MENU_HALF_HEIGHT

    def menu_button_at(self, point):
        x,y=point
        count=len(self.game.levels) if self.menu=='chapters' else len(MENU_CENTERS)
        for index in range(count):
            left,bottom,right,top=self.menu_box(index)
            if left<=x<=right and bottom<=y<=top:
                return index
        return None

    def follow_camera(self):
        game=self.game
        arena=game.room['arena'] if game.command_window else game.bounds if game.room_index==5 else None
        self.camera.follow(game.player,game.bounds,arena,game.view_turn)

    @property
    def world_mouse(self):
        self.follow_camera()
        return self.camera.to_world(*self.mouse)

    def move_direction(self):
        return (int(p.SDLK_d in self.keys)-int(p.SDLK_a in self.keys),
                int(p.SDLK_w in self.keys)-int(p.SDLK_s in self.keys))

    def roll_direction(self):
        dx,dy=self.move_direction()
        if self.game.mode==2:
            dy=0
        if dx or dy:
            return dx,dy
        self.follow_camera()
        px,py=self.camera.to_screen(self.game.player.x,self.game.player.y)
        return self.mouse[0]-px,self.mouse[1]-py-24*self.camera.scale

    def text(self, value, x, y, size=18, color=INK):
        self.fonts[size].draw(x, y, str(value), color)

    @staticmethod
    def rect(x1,y1,x2,y2,color,filled=False,alpha=255):
        p.draw_rectangle(x1,y1,x2,y2,*color,alpha,filled)

    @staticmethod
    def line(x1,y1,x2,y2,color=INK,alpha=255):
        p.draw_line(x1,y1,x2,y2,*color,alpha)

    def sprite(self, cell, x,y,size=96,flip=False,alpha=255):
        size*=self.scene_scale
        col,row=cell%3,cell//3
        SDL_SetTextureAlphaMod(self.atlas.texture, int(clamp(alpha,0,255)))
        self.atlas.clip_composite_draw(col*self.cw, (1-row)*self.ch, self.cw,self.ch,0,"h" if flip else "",x,y,size,size)
        SDL_SetTextureAlphaMod(self.atlas.texture,255)

    def character_frame(self, frame, x, y, size=84, alpha=255, atlas='idle', angle=0, flip=False):
        size*=self.scene_scale
        image = self.motion_atlases[atlas]
        region = atlas_region(frame, image.w, image.h)
        SDL_SetTextureAlphaMod(image.texture, int(clamp(alpha,0,255)))
        image.clip_composite_draw(*region,angle,'h' if flip else '',x,y,size,size)
        SDL_SetTextureAlphaMod(image.texture,255)

    def upper_mesh(self, image, region, x, y, size, alpha, angle, side, flip=False):
        """Continuous textured mesh with a fixed waist and flexible arm weights."""
        first=.45-4/region[3]
        self.character_mesh(image,region,x,y,size,alpha,
                            lambda dx,dy:deform_upper_point(dx,dy,angle,side),flip,first)

    def character_mesh(self, image, region, x, y, size, alpha, deform, flip=False, first=0.,
                       columns=16, rows=14):
        sx,sy,sw,sh=region
        vertices=(SDL_Vertex*((columns+1)*(rows+1)))()
        for row in range(rows+1):
            fy=first+(1-first)*row/rows
            for col in range(columns+1):
                fx=col/columns
                dx,dy=deform(fx-.5,fy-.5)
                vertex=vertices[row*(columns+1)+col]
                vertex.position.x=x+dx*size;vertex.position.y=HEIGHT-y-dy*size
                vertex.color.r=vertex.color.g=vertex.color.b=255;vertex.color.a=alpha
                vertex.tex_coord.x=(sx+(1-fx if flip else fx)*sw)/image.w
                vertex.tex_coord.y=(image.h-sy-fy*sh)/image.h
        indices=(ctypes.c_int*(columns*rows*6))()
        for row in range(rows):
            for col in range(columns):
                a=row*(columns+1)+col;b=a+1;c=a+columns+1;d=c+1
                offset=(row*columns+col)*6
                for i,value in enumerate((a,b,c,b,d,c)):indices[offset+i]=value
        if SDL_RenderGeometry(api.renderer,image.texture,vertices,len(vertices),indices,len(indices))!=0:
            raise RuntimeError('Character mesh rendering failed')

    def patient_gaze(self, frame, x, y, alpha, flip):
        image=self.motion_atlases['patient']
        pitch=self.game.player_look_pitch
        side=-1 if flip else 1
        self.character_mesh(image,atlas_region(frame,image.w,image.h),x,y,84*self.scene_scale,
                            alpha,lambda dx,dy:deform_patient_look(dx,dy,pitch,side,frame),
                            flip,columns=22,rows=26)
        self.player_layers={'lower':(frame,flip),'pitch':pitch}

    def character_layers(self, upper, lower, x, y, size=84, alpha=255, angle=0, flip=False):
        """Keep the belt attached while independently animating torso and legs."""
        size*=self.scene_scale
        bottom=y-size/2
        for part,(name,frame) in (('legs',lower),('torso',upper)):
            image=self.motion_atlases[name]
            sx,sy,sw,sh=atlas_region(frame,image.w,image.h)
            cut=round(sh*.45)
            SDL_SetTextureAlphaMod(image.texture,alpha)
            if part=='legs':
                height=size*cut/sh
                image.clip_composite_draw(sx,sy,sw,cut,0,'h' if flip else '',
                                          x,bottom+height/2,size,height+2)
            else:
                overlap=min(4,cut)
                height=size*(sh-cut+overlap)/sh
                waist=bottom+size*.45
                offset=height/2-size*overlap/sh
                if abs(angle)>.001:
                    side=-1 if flip else 1 if name=='patient' or frame%8==0 else -1
                    self.upper_mesh(image,(sx,sy,sw,sh),x,y,size,alpha,angle,side,flip)
                else:
                    image.clip_composite_draw(sx,sy+cut-overlap,sw,sh-cut+overlap,
                                              0,'h' if flip else '',x,waist+offset,size,height)
            SDL_SetTextureAlphaMod(image.texture,255)

    def actor(self, actor, target, player=False, alpha=255):
        scale=self.scene_scale
        dx,dy = target[0]-actor.x, target[1]-(actor.y+24*scale)
        facing=actor.facing
        if player and actor.alive:
            if self.game.mode==2:
                facing=4 if facing in (3,4,5) else 0
            else:
                facing=direction_index(dx,dy,self.game.mode)
        if player:
            self.player_actor(actor,facing,dx,dy,alpha)
            return
        if actor.kind=='midboss':
            self.elite_actor(actor,target,alpha)
            return
        if actor.kind in ('grenadier',*BOSS_KINDS):
            self.special_actor(actor,alpha)
            return
        atlas,frame = motion_frame(facing,actor.walk_distance,actor.moving,
                                  death_elapsed=actor.death_elapsed if not actor.alive else None,
                                  enemy=True,death_duration=DEATH_DURATION)
        if not actor.alive:
            alpha = int(max(95,255-max(0,actor.death_elapsed-1)*65))
        bob = abs(math.sin(actor.walk_distance*.15))*1.0 if actor.alive and actor.moving else 0
        self.line(actor.x-13,actor.y-21,actor.x+13,actor.y-21,RED,70)
        self.line(actor.x-8,actor.y-23,actor.x+8,actor.y-23,RED,35)
        if actor.alive and self.game.mode==2:
            lower=motion_frame(facing,actor.walk_distance,actor.moving,enemy=True)
            angle=torso_angle(dx,dy)
            self.character_layers((atlas,frame),lower,actor.x,actor.y+(18+bob)*scale,84,alpha,angle)
        else:
            self.character_frame(frame,actor.x,actor.y+(18+bob)*scale,84,alpha,atlas)

    def player_actor(self, actor, facing, dx, dy, alpha):
        g=self.game
        scale=self.scene_scale
        self.player_facing=facing
        frame,flip=patient_walk_frame(facing,int(actor.walk_distance/30)%2)
        self.player_motion=('patient',frame)
        self.player_layers=None
        x,y=actor.x,actor.y
        self.line(x-14*scale,y-21*scale,x+14*scale,y-21*scale,CYAN,100)
        if not actor.alive:
            t=clamp(actor.death_elapsed/DEATH_DURATION,0,1)
            self.player_motion=('patient_fall',min(3,int(t*4)))
            self.character_frame(frame,x,y+(16-22*t)*scale,84,alpha,'patient',-math.pi/2*t,flip)
            return
        if g.roll_left>0:
            t=1-g.roll_left/ROLL_DURATION
            rx,ry=g.roll_direction
            roll_frame,roll_flip=patient_walk_frame(direction_index(rx,ry,g.mode))
            angle=-math.copysign(2*math.pi*t,rx if abs(rx)>.1 else ry)
            tuck=math.sin(math.pi*t)
            self.character_frame(roll_frame,x-rx*25*scale,y+(10-ry*25-10*tuck)*scale,
                                 76-20*tuck,60,'patient',angle+.30,roll_flip)
            self.character_frame(roll_frame,x,y+(15-13*tuck)*scale,
                                 84-25*tuck,alpha,'patient',angle,roll_flip)
            return
        if actor.hurt_left and int(self.ui_time*18)%2:
            alpha=min(alpha,120)
        if g.knife_action:
            action=g.knife_action
            vx,vy=action.direction
            action_flip=vx<0 if abs(vx)>.001 else flip
            frame=patient_knife_frame(action.kind,action.elapsed)
            self.player_motion=(action.kind,frame)
            if g.mode==2:
                self.patient_gaze(frame,x,y+18*scale,alpha,action_flip)
            else:
                pitch=clamp(torso_angle(vx,vy)*.24,-.25,.25)
                self.character_frame(frame,x,y+18*scale,84,alpha,'patient',pitch,action_flip)
            return
        if g.mode==2:
            self.patient_gaze(frame,x,y+18*scale,alpha,flip)
        else:
            bob=abs(math.sin(actor.walk_distance*.14))*1.5 if actor.moving else 0
            self.character_frame(frame,x,y+(18+bob)*scale,84,alpha,'patient',flip=flip)
        if g.knife_owned:
            if g.mode==2:
                side=-1 if flip else 1
                pitch=g.player_look_pitch*.45
                ux,uy=side*math.cos(pitch),math.sin(pitch)
                hx,hy=x+side*18*scale,y+(6 if frame==0 else 10)*scale
            else:
                length=math.hypot(dx,dy) or 1
                ux,uy=dx/length,dy/length
                hx,hy=x+ux*15*scale,y+(22+uy*15)*scale
            self.line(hx,hy,hx+ux*7*scale,hy+uy*7*scale,INK,alpha)
            self.line(hx+ux*6*scale,hy+uy*6*scale,hx+ux*20*scale,hy+uy*20*scale,(48,83,105),alpha)
            self.line(hx+ux*7*scale-uy,hy+uy*7*scale+ux,
                      hx+ux*19*scale,hy+uy*19*scale,(224,240,244),alpha)

    def special_actor(self,actor,alpha):
        group={'grenadier':0,'midboss':1,'finalboss':2}[actor.kind]
        size=(92,136,164)[group]*self.scene_scale
        row=group*2+actor.facing//4;col=actor.facing%4
        w,h=self.special_enemies.w//4,self.special_enemies.h//6
        progress=clamp(actor.death_elapsed/DEATH_DURATION,0,1) if not actor.alive else 0
        bob=abs(math.sin(actor.walk_distance*.12))*2 if actor.moving else 0
        if actor.hurt_left>0 and int(self.ui_time*24)%2:alpha=min(alpha,110)
        SDL_SetTextureAlphaMod(self.special_enemies.texture,int(alpha))
        self.special_enemies.clip_composite_draw(col*w,(5-row)*h,w,h,progress*math.pi/2,'',
              actor.x,actor.y-22+.44*size-progress*24+bob,size,size)
        SDL_SetTextureAlphaMod(self.special_enemies.texture,255)
        if actor.alive:
            label=('유탄병','중간보스','최종보스')[group]
            self.text(label,actor.x-23,actor.y+size*.78,14,(155,103,30) if group<2 else PURPLE)
            if group and actor.phase>1:
                p.draw_circle(actor.x,actor.y+20,45+group*7,*PURPLE,100,False)

    def elite_actor(self,actor,target,alpha):
        firing=actor.burst_left>0 and int(self.ui_time*24)%2==0
        frame=actor.facing+(8 if firing else 0)
        if actor.hurt_left>0 and int(self.ui_time*24)%2:alpha=min(alpha,110)
        y=actor.y+33*self.scene_scale
        if actor.moving:y+=abs(math.sin(actor.walk_distance*.12))*2
        if actor.alive and self.game.mode==2:
            angle=torso_angle(target[0]-actor.x,target[1]-actor.y-28)
            self.character_layers(('elite',frame),('elite',actor.facing),actor.x,y,125,alpha,angle)
        else:
            progress=clamp(actor.death_elapsed/DEATH_DURATION,0,1) if not actor.alive else 0
            self.character_frame(frame,actor.x,y-progress*23,125,alpha,'elite',progress*math.pi/2)
        if actor.alive:
            self.text('엘리트 기관총 사수',actor.x-49,actor.y+110,14,(149,106,43))

    def events(self):
        for event in p.get_events():
            if event.type == p.SDL_QUIT:
                self.running=False
            elif event.type == p.SDL_KEYUP:
                self.keys.discard(event.key)
            elif event.type == p.SDL_KEYDOWN:
                was_down=event.key in self.keys
                self.keys.add(event.key)
                key=event.key
                if self.ending_preview:
                    if key==p.SDLK_ESCAPE and not was_down:
                        self.finish_ending_playback()
                    continue
                if self.ending_played and self.game.state=='won':
                    if key==p.SDLK_ESCAPE and self.ending.active and not was_down:
                        self.ending.stop()
                    elif key in (p.SDLK_RETURN,p.SDLK_ESCAPE) and not self.ending.active and not was_down:
                        self.return_from_ending()
                    continue
                if self.intro.active:
                    if key==p.SDLK_ESCAPE and not was_down:
                        self.finish_intro()
                    continue
                if self.game.state=='title':
                    if not was_down:
                        self.menu_key(key)
                    continue
                if key==p.SDLK_ESCAPE:
                    if was_down:
                        continue
                    if self.help:
                        self.help=False
                    elif self.game.state=="playing":
                        self.paused=not self.paused
                    else:
                        self.running=False
                elif key==p.SDLK_m:
                    self.muted=not self.muted
                elif key==p.SDLK_F1:
                    self.help=not self.help
                elif key==p.SDLK_RETURN:
                    if was_down or self.help:
                        continue
                    if self.game.state in ("dead","over","won"):
                        if self.game.death_finished:self.game.retry()
                    elif not self.paused and not self.help:
                        if self.game.mode==4: self.game.rewind()
                        elif self.game.clear:
                            self.game.next_room()
                            self.start_ending_if_won()
                elif self.game.state=="playing" and not self.paused and not self.help:
                    if key in (p.SDLK_2,p.SDLK_3,p.SDLK_4): self.game.set_mode(key-p.SDLK_0)
                    elif key==p.SDLK_SPACE and not was_down: self.game.jump()
                    elif key in (p.SDLK_LSHIFT,p.SDLK_RSHIFT) and not was_down:
                        self.game.start_roll(self.roll_direction())
                    elif key==p.SDLK_e: self.game.pickup()
                    elif key==p.SDLK_q: self.game.throw(self.world_mouse)
                    elif key==p.SDLK_f and not was_down:self.game.throw_knife(self.world_mouse)
                    elif key==p.SDLK_c and not was_down:self.game.place_knife(self.world_mouse)
                    elif key==p.SDLK_g and not was_down:self.game.throw_grenade(self.world_mouse)
                    elif key==p.SDLK_v and not was_down:self.game.melee(self.world_mouse)
                    elif key in (p.SDLK_z,p.SDLK_x) and not was_down:self.game.rotate_view(-1 if key==p.SDLK_z else 1)
                    elif key==p.SDLK_LEFT: self.game.select_rewind(-1)
                    elif key==p.SDLK_RIGHT: self.game.select_rewind(1)
            elif event.type == p.SDL_MOUSEMOTION:
                self.mouse=(event.x,HEIGHT-event.y)
                if self.game.state=='title' and not self.intro.active and not self.ending_preview and not self.help:
                    button=self.menu_button_at(self.mouse)
                    if button is not None:
                        self.menu_focus=button
            elif event.type == p.SDL_MOUSEWHEEL:
                if self.game.mode==4:self.game.select_rewind(-event.y)
            elif event.type == p.SDL_MOUSEBUTTONDOWN:
                self.mouse=(event.x,HEIGHT-event.y)
                if self.intro.active or self.ending_preview:
                    continue
                if self.help:
                    if event.button==1 and 300<=self.mouse[0]<=980 and 185<=self.mouse[1]<=231:
                        self.help=False
                    continue
                if self.game.state=="title":
                    button=self.menu_button_at(self.mouse)
                    if event.button==1 and button is not None:
                        self.menu_focus=button
                        self.activate_menu()
                elif self.game.state!='playing' or self.paused or self.help:
                    continue
                elif event.button==3:
                    self.game.throw_knife(self.world_mouse)
                elif event.button!=1:
                    continue
                elif self.game.mode==4 and self.mouse[1]<135:
                    points=self.game.rewind_points()
                    if points:
                        index=round((self.mouse[0]-334)/790*(len(points)-1))
                        self.game.select_rewind(index=index)
                else:
                    points=self.game.rewind_points() if self.game.mode==4 else []
                    wx,wy=self.world_mouse
                    near=[(math.hypot(x-wx,y-wy),i) for i,(_,x,y,_) in enumerate(points)]
                    if near and min(near)[0]<25:self.game.select_rewind(index=min(near)[1])
                    else:self.game.melee(self.world_mouse)
        self.save_checkpoint()
        # Focus loss should never leave movement latched.
        if not SDL_GetWindowFlags(api.window)&SDL_WINDOW_INPUT_FOCUS and not self.args.smoke:
            self.keys.clear()

    def arrow(self,x,y,dx,dy,color=CYAN,length=29,alpha=255):
        endx,endy=x+dx*length,y+dy*length
        self.line(x,y,endx,endy,color,alpha)
        self.line(endx,endy,endx-dx*9-dy*5,endy-dy*9+dx*5,color,alpha)
        self.line(endx,endy,endx-dx*9+dy*5,endy-dy*9-dx*5,color,alpha)

    def map_art(self, index, x, y, width, height, alpha=255, crop=1):
        atlas=self.facility_art
        w,h=atlas.w//2,atlas.h//2
        SDL_SetTextureAlphaMod(atlas.texture,alpha)
        atlas.clip_draw(index%2*w,(1-index//2)*h,round(w*crop),h,x,y,width,height)
        SDL_SetTextureAlphaMod(atlas.texture,255)

    def hazard_sprite(self, name, x, y, width, height, angle=0, alpha=255, tint=(255,255,255)):
        art=self.hazard_art[name]
        SDL_SetTextureAlphaMod(art.texture,int(clamp(alpha,0,255)))
        SDL_SetTextureColorMod(art.texture,*tint)
        art.clip_composite_draw(0,0,art.w,art.h,angle,'',x,y,width,height)
        SDL_SetTextureColorMod(art.texture,255,255,255)
        SDL_SetTextureAlphaMod(art.texture,255)

    def draw_wall(self, box, tint=(255,255,255)):
        l,b,r,t=box
        if r<=LEFT or l>=RIGHT or t<=BOTTOM or b>=TOP:
            return
        width,height=r-l,t-b
        horizontal=width>=height
        length,depth=(width,height) if horizontal else (height,width)
        segments=min(30,max(1,math.ceil(length/max(44*self.scene_scale,depth))))
        step=length/segments
        self.rect(l+3,b-4,r+3,t-4,(34,48,67),True,58)
        for i in range(segments):
            if horizontal:
                x,y=l+(i+.5)*step,(b+t)/2
            else:
                x,y=(l+r)/2,b+(i+.5)*step
            self.hazard_sprite('wall',x,y,step,depth,0 if horizontal else math.pi/2,tint=tint)
        self.rect(l,b,r,t,(45,60,77),False,160)

    def background(self):
        SDL_SetRenderDrawColor(api.renderer,*PAPER,255);SDL_RenderClear(api.renderer)
        # A memo outline, not a perspective floor or wall.
        self.rect(64,142,1216,678,(222,218,207),True)
        self.rect(61,146,1213,682,(255,254,249),True)
        if self.game.state!='title':
            index=self.game.room_index
            theme=1 if index in (0,1,5) else 2 if index<8 else 3
            self.map_art(theme,640,410,1128,512,104)
            self.rect(LEFT,548,RIGHT,TOP,(252,252,246),True,156)
        for x,y,v in self.grain:self.line(x,y,x+1,y,(v,v-1,v-4),120)
        self.rect(LEFT,BOTTOM,RIGHT,TOP,(178,177,167))
        for y in range(190,650,40):
            for x in range(105,1195,40):
                self.line(x,y,x+1,y,(209,211,204),100)
        for y in (240,400,560):
            p.draw_circle(69,y,3,207,205,194,200,True)
        self.line(94,157,94,659,(213,173,160),110)
        self.line(1177,678,1213,646,(218,214,200))
        self.line(1177,678,1177,646,(218,214,200))
        self.line(1177,646,1213,646,(218,214,200))
        self.text("ESCAPE DIMENSION",76,746,32)
        self.text('격리시설 탈출 기록',78,714,14,MUTED)

    def map_details(self):
        g=self.game
        accent={'cyan':CYAN,'gold':(159,126,55),'purple':PURPLE}.get(g.room.get('accent'),CYAN)
        for x1,y1,x2,y2,label in g.room.get('zones',[]):
            self.rect(x1,y1,x2,y2,accent,True,9)
            for x,y,sx,sy in ((x1,y1,1,1),(x2,y1,-1,1),(x1,y2,1,-1),(x2,y2,-1,-1)):
                self.line(x,y,x+sx*15,y,accent,80)
                self.line(x,y,x,y+sy*15,accent,80)
            if not g.command_window:self.text(label,x1+12,y2-20,14,(157,165,161))
        for x,y,label in g.room.get('marks',[]):
            self.text(label,x,y,14,(162,166,157))
        self.text(g.room.get('tag','FIELD NOTE'),92,573,14,accent)
        self.line(92,554,300,554,accent,80)
        if g.command_window:return
        self.text('IN',g.left+19,g.bottom+101,14,CYAN)
        self.arrow(g.left+25,g.bottom+74,1,0,CYAN,22,110)
        self.rect(g.right-25,g.bottom+1,g.right-1,g.bottom+90,(214,215,204),True,110)
        self.rect(g.right-25,g.bottom+1,g.right-1,g.bottom+90,(156,162,151))
        self.line(g.right-22,g.bottom+85,g.right-4,g.bottom+85,accent,150)
        self.text('EXIT',g.right-39,g.bottom+107,14,accent)
        if g.mode==2:
            self.arrow(LEFT+35,455,0,-1,accent,30,130)
            self.text('G',LEFT+30,476,14,accent)

    def hud(self):
        g=self.game
        boss=next((e for e in g.enemies if e.alive and e.kind in BOSS_KINDS),None)
        mode_colors={2:CYAN,3:(167,126,24),4:PURPLE}
        self.rect(520,715,623,775,mode_colors[g.mode],True,30)
        self.text(f"{g.mode}D",538,747,42,mode_colors[g.mode])
        label={2:"좌우 이동 + 중력",3:"8방향 자유 이동",4:"정지 + 과거 위치"}[g.mode]
        self.text(label,636,751,20,mode_colors[g.mode])
        self.text(f"AGE {g.age:02d} / 40",970,754,26,RED if g.age>=35 else INK)
        self.text(f"CHAPTER {g.room_index+1:02d} / {len(g.levels):02d}",970,715,18,MUTED)
        self.text("체력",79,111,16,INK)
        for i in range(g.player.max_hp):
            x=79+34*i
            self.rect(x,80,x+26,99,RED if i<g.player.hp else (217,212,204),True)
        knife_label='E 칼 회수'
        if g.knife_action and g.knife_action.kind=='throw' and g.knife_owned:
            knife_label='칼 투척 중'
        elif g.knife_owned:
            knife_label=f'칼 준비 {g.knife_throw_left:.1f}초' if g.knife_throw_left else '칼 소지'
        self.text(knife_label,79,59,16,CYAN)
        self.text(f'G 수류탄 {g.grenade_stock}',79,35,16,MUTED)
        ready=1-g.roll_cooldown/ROLL_COOLDOWN
        self.text('Shift 구르기',185,111,14,INK)
        self.rect(185,86,266,94,(218,218,214),True)
        self.rect(185,86,185+81*ready,94,CYAN if g.roll_cooldown==0 else MUTED,True)
        self.text(f"{g.room['name']}   ·   남은 적 {sum(e.alive for e in g.enemies)}",92,638,20,MUTED)
        if g.mode==4:
            self.text(f"{g.time_left:04.1f}s",983,638,23,PURPLE)
            self.text("WORLD PAUSED" if g.time_frozen else "WORLD MOVING",880,610,14,PURPLE)
            self.rect(880,596,1158,600,(224,216,237),True)
            self.rect(880,596,880+278*max(0,g.time_left)/10,600,PURPLE,True)
        self.text('좌클릭 휘두르기   우클릭 투척   E 집기   G 수류탄   2/3/4 차원   F1 도움말',286,30,14,MUTED)
        self.text(('각성 ON' if g.awakened else '6챕터 클리어 시 각성')+f' / 회전 {g.view_turn*90}°',92,530,14,PURPLE if g.awakened else MUTED)
        if g.hint_left>0 and boss and ('각성' in g.hint or '칼' in g.hint):self.text(g.hint,92,604,14,CYAN)
        if g.mode==2:
            self.text("A / D 좌우 이동   ·   SPACE 점프",293,101,20,CYAN)
            self.text('80px 이상 칼 낙하: 즉사 / 짧은 낙하: 약한 피해',293,72,16,MUTED)
        elif g.mode==3:
            self.text("W / A / S / D 자유 이동",293,101,20,(152,115,27))
            self.text("C 칼 배치 → 2D에서 낙하 / 검은 선은 낭떠러지",293,72,16,MUTED)
        else:self.timeline()
        boss=next((e for e in g.enemies if e.alive and e.kind in BOSS_KINDS),None)
        if boss:
            label='관제창 내구도' if g.command_window else g.room.get('boss_name','보스')
            self.text(f"{label}  /  {boss.phase}단계",450,686,18,PURPLE)
            self.rect(450,675,890,680,(221,212,230),True)
            self.rect(450,675,450+440*boss.hp/boss.max_hp,680,PURPLE,True)
            self.text(f'{boss.hp} / {boss.max_hp}',900,682,16,PURPLE)
            if boss.kind=='midboss':
                if g.boss_shift:
                    action,value=g.boss_shift
                    warning=f'{value}D 전환' if action=='mode' else ('오른쪽 회전' if value>0 else '왼쪽 회전')
                    self.text(f'{warning} 예고  {g.shift_warning:.1f}초',95,610,18,PURPLE)
                else:
                    self.text(f'공간 조작 대기 {g.boss_shift_left:.1f}초',95,610,14,PURPLE)
        if g.hint_left>0 and not boss:
            self.text(g.hint,95,609,16,PURPLE if g.mode==4 else CYAN)
        if g.command_window and g.mode!=4:
            self.rect(285,56,969,121,PAPER,True)
            self.text('A/D·Space / 3 자유 이동 / F 관제창 공격' if g.mode==2 else 'WASD 회피 / F 관제창에 칼 투척 / E 회수',293,101,20,CYAN)
            self.text('4 → Z/X 회전 → 2 낙하 / 회전 폭탄은 창문에 6피해',293,72,16,MUTED)
        if g.mode!=4:self.minimap()

    def minimap(self):
        g=self.game
        left,bottom,width,height=1014,44,190,77
        ml,mb,mr,mt=g.room['arena'] if g.command_window else g.bounds
        sx=width/(mr-ml);sy=height/(mt-mb)
        def point(x,y):return left+(x-ml)*sx,bottom+(y-mb)*sy
        self.rect(left,bottom,left+width,bottom+height,(225,224,214),True)
        for r in g.obstacles:
            a,b=point(r[0],r[1]);c,d=point(r[2],r[3])
            self.rect(a,b,max(a+1,c),max(b+1,d),(145,132,107),True)
        for seam in g.seams:
            if g.mode!=2 or not seam.broken:
                self.rect(*point(*seam.box[:2]),*point(*seam.box[2:]),INK,True)
        if g.gravity_lock and not g.gravity_lock.opened:
            gate=g.gravity_lock.gate
            self.rect(*point(*gate[:2]),*point(*gate[2:]),PURPLE,True)
        for e in g.enemies:
            if e.alive:
                x,y=point(e.x,e.y);p.draw_circle(x,y,3 if e.kind in BOSS_KINDS else 2,*RED,235,True)
        if g.command_window:
            a,b,c,d=g.command_window.box
            x1,y1=point(a,b);x2,y2=point(c,d)
            self.rect(x1,y1,x2,y2,(179,139,54) if g.command_window.hp else MUTED,True)
            for laser in g.lasers:
                a,b=point(laser.x1,laser.y1);c,d=point(laser.x2,laser.y2)
                self.line(a,b,c,d,RED,230 if laser.active else 90)
        x,y=point(g.player.x,g.player.y);p.draw_circle(x,y,3,*CYAN,255,True)
        corners=[self.camera.to_world(x,y) for x,y in ((LEFT,BOTTOM),(LEFT,TOP),(RIGHT,BOTTOM),(RIGHT,TOP))]
        a,b=point(clamp(min(p[0] for p in corners),ml,mr),clamp(min(p[1] for p in corners),mb,mt))
        c,d=point(clamp(max(p[0] for p in corners),ml,mr),clamp(max(p[1] for p in corners),mb,mt))
        self.rect(a,b,c,d,CYAN,False,180)
        self.text('LASER CHAMBER' if g.command_window else 'MAP / 검은 선: 차원 경계',1014,130,14,MUTED)

    def timeline(self):
        g=self.game;points=g.rewind_points()
        self.text("과거 위치",250,110,18,PURPLE)
        self.line(334,95,1124,95,(197,184,216))
        if not points:
            self.text("움직임 기록이 필요합니다. 이동 후 4D를 사용하세요",346,108,16,MUTED)
            return
        g.selected=int(clamp(g.selected,0,len(points)-1))
        for i,(ago,x,y,safe) in enumerate(points):
            tx=334+(i/(len(points)-1) if len(points)>1 else 0)*790
            color=PURPLE if safe else RED
            p.draw_circle(tx,95,7 if i==g.selected else 4,*color,255,i==g.selected)
        ago,x,y,safe=points[g.selected]
        self.text(f"{ago:g}초 전 / {g.precision:g}초 간격  ·  휠·방향키 선택 / Enter 이동",334,65,16,PURPLE if safe else RED)

    def world(self):
        """Project an isolated render copy through the same camera used by aiming."""
        real=self.game
        self.follow_camera()
        point=self.camera.to_screen;box=self.camera.box;vector=self.camera.vector
        scale=self.camera.scale
        g=copy(real)
        g.bounds=box(real.bounds);g._combat_bounds=box(real._combat_bounds) if real._combat_bounds else None
        def actor(a):
            x,y=point(a.x,a.y);ax,ay=point(a.aim_x,a.aim_y)
            return replace(a,x=x,y=y,aim_x=ax,aim_y=ay,facing=(a.facing-real.view_turn*2)%8,body_turn=0)
        def moving(obj):
            x,y=point(obj.x,obj.y);vx,vy=vector(obj.vx,obj.vy)
            return replace(obj,x=x,y=y,vx=vx,vy=vy)
        g.player=actor(real.player);g.enemies=[actor(e) for e in real.enemies]
        if real.knife_action:
            g.knife_action=replace(real.knife_action,direction=vector(*real.knife_action.direction))
        g.crates=[moving(c) for c in real.crates];g.knives=[moving(k) for k in real.knives]
        g.obstacles=[box(r) for r in real.obstacles];g.reinforced={box(r) for r in real.reinforced}
        g.seams=[replace(s,box=box(s.box)) for s in real.seams]
        if real.gravity_lock:
            lock=real.gravity_lock
            g.gravity_lock=replace(lock,gate=box(lock.gate),home=point(*lock.home),plate=point(*lock.plate))
        self.vision_outlines=[
            ([point(*v) for v in real.vision_polygon(e)],e.sees_player)
            for e in real.enemies if e.alive and not (e.kind=='finalboss' and real.command_window)
        ]
        g.bullets=[moving(b) for b in real.bullets]
        g.grenades=[replace(moving(b),radius=b.radius*scale,source=g.player if b.source is real.player else b.source)
                    for b in real.grenades]
        g.blasts=[replace(b,x=point(b.x,b.y)[0],y=point(b.x,b.y)[1],radius=b.radius*scale) for b in real.blasts]
        g.fragments=[moving(b) for b in real.fragments]
        g.command_window=replace(real.command_window,box=box(real.command_window.box)) if real.command_window else None
        g.lasers=[replace(l,x1=point(l.x1,l.y1)[0],y1=point(l.x1,l.y1)[1],x2=point(l.x2,l.y2)[0],y2=point(l.x2,l.y2)[1],width=l.width*scale) for l in real.lasers]
        g.supplies=[point(*v) for v in real.supplies]
        g.effects=[[*point(x,y),life,kind] for x,y,life,kind in real.effects]
        points=[(ago,*point(x,y),safe) for ago,x,y,safe in real.rewind_points()]
        g.rewind_points=lambda:points
        room=dict(real.room)
        room['zones']=[[*box((a,b,c,d)),label] for a,b,c,d,label in room.get('zones',[])]
        room['marks']=[[*point(x,y),label] for x,y,label in room.get('marks',[])]
        if 'arena' in room:room['arena']=box(room['arena'])
        g.levels=list(real.levels);g.levels[g.room_index]=room
        self.game=g;self.scene_scale=scale
        clip=SDL_Rect(int(LEFT),int(HEIGHT-TOP),int(RIGHT-LEFT),int(TOP-BOTTOM))
        SDL_RenderSetClipRect(api.renderer,ctypes.byref(clip))
        try:self.draw_world()
        finally:
            SDL_RenderSetClipRect(api.renderer,None)
            self.game=real;self.scene_scale=1.

    def draw_vision(self, points, alert):
        color=RED if alert else (174,130,47)
        vertices=(SDL_Vertex*len(points))()
        for vertex,(x,y) in zip(vertices,points):
            vertex.position.x,vertex.position.y=x,HEIGHT-y
            vertex.color.r,vertex.color.g,vertex.color.b=color
            vertex.color.a=42 if alert else 25
        indices=[index for i in range(1,len(points)-1) for index in (0,i,i+1)]
        SDL_RenderGeometry(api.renderer,None,vertices,len(vertices),
                           (ctypes.c_int*len(indices))(*indices),len(indices))
        self.line(*points[0],*points[1],color,145)
        self.line(*points[0],*points[-1],color,145)
        for a,b in zip(points[1:],points[2:]):
            self.line(*a,*b,color,95)

    def draw_dimension_objects(self):
        g=self.game
        for seam in g.seams:
            l,b,r,t=seam.box
            if seam.broken and g.mode==2:
                self.rect(l,b,r,t,INK,False,45)
                continue
            if g.mode==2:
                self.draw_wall(seam.box,(131,148,173))
            else:
                self.rect(l,b,r,t,(18,23,33),True)
                self.rect(l,b,r,t,INK)
            self.text('파괴 가능' if g.mode==2 else '낭떠러지',l+10,t+18,14,INK)
        if g.gravity_lock:
            lock=g.gravity_lock
            l,b,r,t=lock.gate
            if not lock.opened:
                self.draw_wall(lock.gate,(112,117,161))
            else:
                self.rect(l,b,r,t,CYAN,False,100)
            self.line(*lock.home,*lock.plate,(166,126,44),170)
            x,y=lock.plate
            self.rect(x-24,y-32,x+24,y-24,CYAN if lock.opened else (171,137,62),True)
            x,y=lock.weight
            self.rect(x-16,y-19,x+16,y+19,(200,156,54),True)
            self.rect(x-16,y-19,x+16,y+19,INK)
            self.text('중력 추',x-68,y+4,14,INK)
            if lock.travel>0 and g.mode!=2:
                self.text('회수 중',x-68,y-13,14,PURPLE)

    def draw_world(self):
        g=self.game
        self.map_details()
        if g.command_window or g.room_index==5:
            l,b,r,t=g.movement_bounds(g.player)
            self.rect(l,b,l+6,t,(88,98,109),True)
            self.rect(r-6,b,r,t,(88,98,109),True)
            self.rect(l,b,r,b+6,(88,98,109),True)
            self.rect(l,t-6,r,t,(88,98,109),True)
        if g.mode==4:
            points=g.rewind_points()
            for i,(_,x,y,safe) in enumerate(points):
                p.draw_circle(x,y,15 if i==g.selected else 9,*(PURPLE if safe else RED),100,False)
                if i==g.selected:
                    frame,flip=patient_walk_frame(direction_index(self.mouse[0]-x,self.mouse[1]-y-24,g.mode))
                    self.character_frame(frame,x,y+18,84,78,'patient',flip=flip)
        self.draw_dimension_objects()
        for points,alert in self.vision_outlines:
            self.draw_vision(points,alert)
        for rect in g.obstacles:
            self.draw_wall(rect,(151,176,211) if rect in g.reinforced else (255,255,255))
        for pickup in g.supplies:
            self.sprite(5,*pickup,64)
            if math.hypot(pickup[0]-g.player.x,pickup[1]-g.player.y)<100*self.scene_scale:
                self.text('E 수류탄 보급',pickup[0]-27,pickup[1]+31,14,CYAN)
        for crate in g.crates:
            if g.mode!=2:self.line(crate.x-18,crate.y-24,crate.x+18,crate.y-24,(181,177,154),90)
            self.sprite(4,crate.x,crate.y+3*self.scene_scale,79)
            if crate.fall_distance>=80:self.arrow(crate.x,crate.y-30,0,-1,CYAN,17,170)
            if crate.held:self.text("Q",crate.x-6,crate.y+43,16,CYAN)
            elif math.hypot(crate.x-g.player.x,crate.y-g.player.y)<104:
                self.text("E 집기",crate.x-24,crate.y+43,14,CYAN)
        for knife in g.knives:
            dx,dy=(knife.vx,knife.vy) if math.hypot(knife.vx,knife.vy)>8 else (1,-.35)
            norm=math.hypot(dx,dy);dx,dy=dx/norm,dy/norm
            length=22*self.scene_scale
            color=CYAN if knife.fall_distance>=80 else (106,119,130)
            self.line(knife.x-dx*length*.5,knife.y-dy*length*.5,knife.x+dx*length,knife.y+dy*length,color)
            self.line(knife.x-dx*length*.5-dy*3,knife.y-dy*length*.5+dx*3,knife.x+dx*length,knife.y+dy*length,(204,220,225))
            self.line(knife.x-dx*length,knife.y-dy*length,knife.x-dx*length*.45,knife.y-dy*length*.45,(106,72,43))
            if math.hypot(knife.x-g.player.x,knife.y-g.player.y)<104*self.scene_scale:
                self.text('E 칼 회수',knife.x-25,knife.y+25,14,CYAN)
        for e in g.enemies:
            if e.kind=='finalboss' and g.command_window:continue
            if e.alive and e.winding and not g.clear:
                self.line(e.x,e.y+24,e.aim_x,e.aim_y,RED,145 if g.time_frozen else 220)
                p.draw_circle(e.aim_x,e.aim_y,10,*RED,145,False)
                grenade_attack=e.kind=='grenadier' and e.grenade_left<=.65
                if grenade_attack:
                    p.draw_circle(e.aim_x,e.aim_y,100,*RED,85,False)
                elif e.kind in BOSS_KINDS:
                    if e.kind=='finalboss' and e.attack_cycle%3==2:
                        p.draw_circle(e.x,e.y+24,140,*PURPLE,90,False)
                        for k in range(8):self.arrow(e.x,e.y+24,math.cos(k*math.pi/4),math.sin(k*math.pi/4),PURPLE,110,65)
                    else:
                        angle=math.atan2(e.aim_y-e.y-24,e.aim_x-e.x)
                        length=math.hypot(e.aim_x-e.x,e.aim_y-e.y-24)
                        for delta in (-.04,.04) if e.kind=='midboss' else (-.575,.575):
                            self.line(e.x,e.y+24,e.x+math.cos(angle+delta)*length,e.y+24+math.sin(angle+delta)*length,RED,65)
            angle=e.look_angle-g.view_turn*math.pi/2
            target=(e.aim_x,e.aim_y) if e.winding else (e.x+math.cos(angle)*100,e.y+24*self.scene_scale+math.sin(angle)*100)
            self.actor(e,target)
            if e.alive and e.reload_left:
                y=e.y+(e.head_height+22)*self.scene_scale
                self.text('장전 중',e.x-22,y+8,14,RED)
                self.rect(e.x-21,y-5,e.x+21,y-2,(224,214,199),True)
                self.rect(e.x-21,y-5,e.x-21+42*(1-e.reload_left/ENEMY_RELOAD_TIME),y-2,RED,True)
        if g.command_window:self.draw_command_window()
        self.actor(g.player,self.mouse,player=True)
        if g.grace>0 and g.player.alive:
            p.draw_circle(g.player.x,g.player.y,35,*CYAN,100,False)
        for b in g.bullets:
            color=(228,166,55) if b.style=='machinegun' else RED
            p.draw_circle(b.x,b.y,4,*color,255,True)
            norm=math.hypot(b.vx,b.vy) or 1
            length=24 if b.style=='machinegun' else 12
            self.line(b.x-b.vx/norm*length,b.y-b.vy/norm*length,b.x,b.y,color)
        for laser in g.lasers:self.draw_laser(laser)
        for grenade in g.grenades:
            bomb_color=CYAN if grenade.redirected or grenade.source is self.game.player else RED
            lift=(max(0,math.sin(math.pi*min(1,grenade.age/grenade.flight_time)))*65*self.scene_scale if g.mode!=2 else 0)
            landing=max(0,grenade.flight_time-grenade.age)
            tx,ty=grenade.x+grenade.vx*landing,grenade.y+grenade.vy*landing
            if g.mode==2:ty-=.5*880*.75*landing*landing*self.scene_scale
            p.draw_circle(tx,ty,round(grenade.radius*.7),*bomb_color,95,False)
            self.line(tx-8,ty,tx+8,ty,RED,150)
            self.line(tx,ty-8,tx,ty+8,RED,150)
            self.line(grenade.x,grenade.y,grenade.x,grenade.y+lift,(151,111,39),90)
            size=max(16,31*self.scene_scale)
            p.draw_circle(grenade.x,grenade.y+lift,round(size*.57),*bomb_color,150,False)
            self.hazard_sprite('bomb',grenade.x,grenade.y+lift,size,size,
                               angle=(grenade.age*6 if grenade.vx>=0 else -grenade.age*6))
            self.text(('반사 ' if grenade.redirected else '')+f'{max(0,grenade.fuse):.1f}',grenade.x+10,grenade.y+lift+8,14,bomb_color)
        for blast in g.blasts:
            progress=1-blast.life/.55
            radius=round(blast.radius*(.35+.65*progress))
            p.draw_circle(blast.x,blast.y,radius,216,78,47,int(155*(1-progress)),False)
            self.hazard_sprite('blast',blast.x,blast.y,2*radius,2*radius,
                               alpha=235*(1-progress))
        for fragment in g.fragments:
            color=(146,211,228) if fragment.glass else (139,119,88)
            self.rect(fragment.x-3,fragment.y-3,fragment.x+3,fragment.y+3,color,True,int(255*clamp(fragment.life/.8,0,1)))
        for x,y,life,kind in g.effects:
            if kind=='melee':
                progress=1-life/.22
                cx,cy=g.player.x,g.player.y+24*self.scene_scale
                angle=math.atan2(y-cy,x-cx)+1.6*progress
                radius=(25+22*progress)*self.scene_scale
                opacity=int(235*(1-progress))
                for i in range(6):
                    start=angle-i*.2
                    end=start-.2
                    self.line(cx+math.cos(start)*radius,cy+math.sin(start)*radius,
                              cx+math.cos(end)*radius,cy+math.sin(end)*radius,CYAN,opacity)
                continue
            color=RED if kind=="hit" else (211,166,38)
            if kind=='slash':color=(220,114,33)
            if kind=="flash":color=(218,161,25)
            if kind=='glass':color=(150,218,237)
            radius=9 if kind=="flash" else int(25*(1-life/.45))
            p.draw_circle(x,y,max(2,radius),*color,int(clamp(life*700,0,255)),False)
        # Exit is only emphasized after combat, keeping the page nearly blank.
        if g.clear:
            self.rect(g.right-31,g.bottom+7,g.right-7,g.bottom+82,CYAN)
            self.text("NEXT",g.right-57,g.bottom+97,16,CYAN)
            self.text('관제창 파괴 / 엔딩 재생' if g.command_window else 'CHAPTER CLEAR / Enter 다음 챕터',370,510 if g.command_window else 574,26,CYAN)
        else:
            self.line(g.right-5,g.bottom+6,g.right-5,g.bottom+70,(186,184,174))
        mx,my=self.mouse
        self.line(mx-8,my,mx-3,my,CYAN);self.line(mx+3,my,mx+8,my,CYAN)
        self.line(mx,my-8,mx,my-3,CYAN);self.line(mx,my+3,mx,my+8,CYAN)
        p.draw_circle(mx,my,2,*CYAN,255,False)

    def draw_command_window(self):
        window=self.game.command_window
        l,b,r,t=window.box
        stage=window.damage_stage
        art=self.commander_art
        y1,y2=round(stage*art.h/4),round((stage+1)*art.h/4)
        width,height=(t-b,r-l) if self.game.view_turn%2 else (r-l,t-b)
        art.clip_composite_draw(0,art.h-y2,art.w,y2-y1,-self.game.view_turn*math.pi/2,'',(l+r)/2,(b+t)/2,width,height)
        if window.hp>0:
            hits=(window.max_hp-window.hp)%12
            for i in range(hits):
                ox=(-.4+((i*67+42)%331)/331*.8)*width
                oy=(-.28+((i*41+13)%79)/79*.56)*height
                ox,oy=turn_point(ox,oy,self.game.view_turn)
                x,y=(l+r)/2+ox,(b+t)/2+oy
                for angle in (i*.8,i*.8+2.1,i*.8+4.2):
                    angle-=self.game.view_turn*math.pi/2
                    length=(8+i%4*3)*self.scene_scale
                    self.line(x,y,x+math.cos(angle)*length,y+math.sin(angle)*length,(199,233,241),220)
            if window.hit_flash:
                self.rect(l+8,b+8,r-8,t-8,(172,230,246),False,round(255*window.hit_flash/.18))

    def draw_laser(self,laser):
        dx,dy=laser.x2-laser.x1,laser.y2-laser.y1
        length=math.hypot(dx,dy)
        ux,uy=dx/max(1,length),dy/max(1,length)
        if laser.active:
            self.hazard_sprite('beam',(laser.x1+laser.x2)/2,(laser.y1+laser.y2)/2,
                               length+laser.width,laser.width*1.28,math.atan2(dy,dx))
        else:
            alpha=round(110+60*math.sin(self.ui_time*10))
            for distance in range(0,round(length),18):
                end=min(length,distance+10)
                self.line(laser.x1+ux*distance,laser.y1+uy*distance,laser.x1+ux*end,laser.y1+uy*end,RED,alpha)
        self.rect(laser.x1-10,laser.y1-10,laser.x1+10,laser.y1+10,(48,57,69),True)
        p.draw_circle(laser.x1,laser.y1,5,*(RED if laser.active else (235,155,63)),255,True)
        self.arrow(laser.x1+ux*14,laser.y1+uy*14,ux,uy,RED,20,180)

    def panel(self,title,sub,lines,footer):
        self.rect(0,0,WIDTH,HEIGHT,(249,247,241),True,236)
        self.rect(242,147,1038,665,(255,254,249),True)
        self.rect(242,147,1038,665,(195,192,179))
        self.text(title,300,579,42,INK)
        self.text(sub,300,532,23,PURPLE)
        for i,line in enumerate(lines):self.text(line,300,465-i*43,20,INK)
        self.rect(300,185,980,231,(237,240,231),True)
        self.text(footer,325,207,20,CYAN)

    def title(self):
        pale=(224,238,243)
        ice=(133,224,231)
        self.map_art(0,640,400,WIDTH,HEIGHT,crop=.72)
        self.character_frame(11,1008,399,450,atlas='patient',flip=True)
        self.rect(60,60,1220,740,(117,190,207),False,150)
        self.rect(61,72,614,670,(9,25,40),True,172)
        self.text("격리실 탈출 기록",106,611,20,ice)
        self.text("ESCAPE",101,528,66,pale)
        self.text("DIMENSION",101,446,66,pale)
        self.line(106,397,548,397,ice,160)
        self.text("차원을 바꾸고, 시야를 피해 탈출하세요.",106,354,20,pale)
        if self.menu=='chapters':
            name=self.game.levels[self.menu_focus]['name']
            self.text(f'{self.menu_focus+1:02}챕터  {name}',106,311,23,ice)
            for index in range(len(self.game.levels)):
                box=self.menu_box(index)
                left,bottom,right,top=box
                selected=index==self.menu_focus
                self.rect(*box,(19,83,98) if selected else (15,34,52),True)
                self.rect(*box,ice if selected else (79,111,125))
                self.text(f'{index+1:02}챕터',left+36,(bottom+top)/2,18,pale)
            self.text('방향키 선택 · Enter 시작 · Esc 뒤로',106,77,14,ice)
            return
        self.text("2D 중력    3D 자유 이동    4D 시간 정지",106,304,18,ice)
        if self.menu=='home':
            options=(('게임 시작','새 게임 또는 이어하기',True),
                     ('도움말','조작 방법과 차원 규칙',True),
                     ('엔딩 미리 보기','최종 챕터의 결말 애니메이션',True))
        else:
            previous=self.saved_game
            record=(f'{previous.chapter+1}챕터 · {self.game.levels[previous.chapter]["name"]} · {previous.age}세'
                    if previous else '저장된 기록이 없습니다')
            options=(('새 게임','각성 컷신을 보고 1챕터부터 시작',True),
                     ('이어하기',record,bool(previous)),
                     ('챕터 선택','원하는 챕터에서 연습',True))
        for index,(label,detail,enabled) in enumerate(options):
            center=MENU_CENTERS[index]
            focused=index==self.menu_focus and not self.help
            border=ice if focused and enabled else (79,111,125)
            fill=(19,83,98) if focused and enabled else (15,34,52)
            box=self.menu_box(index)
            self.rect(*box,fill,True)
            self.rect(*box,border)
            self.text(label,MENU_LEFT+19,center+10,23,pale if enabled else (135,154,165))
            self.text(detail,MENU_LEFT+19,center-14,14,ice if enabled else (135,154,165))
        self.text('↑ ↓ 선택  ·  Enter 확인  ·  Esc '+('종료' if self.menu=='home' else '뒤로'),
                  106,77,14,ice)

    def draw_intro(self):
        SDL_SetRenderDrawColor(api.renderer,8,14,24,255)
        SDL_RenderClear(api.renderer)
        self.rect(271,37,1009,775,(82,91,119))
        self.intro.draw(640,406,734)
        self.text('격리시설 · 각성',37,754,18,(193,210,229))
        self.text('Esc  건너뛰기',1043,52,18,(193,210,229))

    def draw(self):
        if self.ending_preview or (self.ending_played and self.game.state=='won'):
            SDL_SetRenderDrawColor(api.renderer,5,8,15,255)
            SDL_RenderClear(api.renderer)
            if self.ending.active:
                self.ending.draw(WIDTH/2,HEIGHT/2,WIDTH,WIDTH*9/16)
                self.text('Esc  건너뛰기',WIDTH-144,20,14,(144,159,176))
            else:
                self.text('Enter  메인 메뉴',WIDTH/2-70,64,16,(160,177,195))
            return
        if self.intro.active:
            self.draw_intro()
            return
        self.background()
        if self.args.smoke and self.args.smoke_scene=='motions':
            self.text('CHARACTER MOTION / FRAME PREVIEW',100,625,26,INK)
            rows=[('이동', [0,4,1,5]),
                  ('휘두르기', [8,9,10,11]),
                  ('투척', [12,13,14,15])]
            for row,(label,frames) in enumerate(rows):
                y=510-row*145
                self.text(label,105,y,16,CYAN)
                for col,frame in enumerate(frames):
                    self.character_frame(frame,365+col*210,y,132,atlas='patient')
            self.text('좌클릭 휘두르기   ·   우클릭 투척',100,95,16,MUTED)
        elif self.args.smoke and self.args.smoke_scene=='directions':
            self.text('8-DIRECTION CHARACTER ATLAS',100,624,26,INK)
            self.text('PLAYER / MOUSE AIM     ·     ENEMY / TARGET TRACKING',100,590,16,MUTED)
            names=('E','NE','N','NW','W','SW','S','SE')
            for i in range(8):
                x=150+i*140
                frame,flip=patient_walk_frame(i)
                self.character_frame(frame,x,447,132,atlas='patient',flip=flip)
                self.text(names[i],x-10,345,16,CYAN)
                self.character_frame(i+8,x,254,132)
            self.text('2D 좌우 방향   ·   3D와 4D 여덟 방향 조준',100,95,18,MUTED)
        elif self.game.state=="title":self.title()
        else:
            self.world();self.hud()
            g=self.game
            if g.state=="dead" and g.death_finished:
                self.panel("페이지를 다시 펼칩니다",f"나이 +{g.last_age_cost}  /  현재 {g.age}세",[
                    "세 번 피격되어 이번 시도가 끝났습니다.","체력이 회복되고 해당 방의 진입 상태로 돌아갑니다.",
                    f"다음 연속 사망의 기본 비용: +{2**g.streak}세","4D 종료 비용은 사망 비용과 별도로 적용됩니다."],"Enter  이 방 다시 도전")
            elif g.state=="over" and g.death_finished:
                self.panel("수명을 모두 사용했습니다",f"AGE {g.age}  /  40세 도달",[
                    f"도달한 챕터: {g.room_index+1} / {len(g.levels)}",f"전체 사망 {g.total_deaths}회   /   처치 {g.kills}회",
                    "지나친 시간 조작은 다음 시도를 어렵게 만듭니다.","다시 20세가 되어 첫 방부터 시작합니다."],"Enter  처음부터 다시 시작")
            elif g.state=="won":
                self.panel("ESCAPE COMPLETE",f"모든 방 섬멸 / 생존 나이 {g.age}세",[
                    f"방 {len(g.levels)}개 클리어   /   플레이 {int(g.elapsed//60)}분 {int(g.elapsed%60)}초",
                    f"칼 투척 {g.knife_throws}회   /   전체 사망 {g.total_deaths}회","관제창을 파괴하고 사령관의 레이저를 멈췄습니다.",
                    "20세에 가까운 나이로 클리어해 보세요."],"Enter  새로운 플레이")
        if self.paused:self.panel("PAUSED","시간도 함께 멈춰 있습니다",["ESC를 누르면 이어서 플레이합니다.","F1을 누르면 조작과 규칙을 확인할 수 있습니다."],"ESC  계속하기")
        if self.help:
            self.panel("조작과 규칙","모든 화면은 2D로 구현됩니다",[
                "2D: A/D 좌우·SPACE 점프 / 3D·4D: WASD 이동",
                "왼쪽 클릭·V 칼 휘두르기 / 오른쪽 클릭·F 칼 투척",
                "3D에서 C 칼 배치 / 2D에서 낙하 / E 칼·보급품 회수",
                "Shift 방향 구르기 / Q 상자 투척 / G 수류탄",
                "검은 경계: 3D 낭떠러지 / 2D 파괴 가능한 벽",
                "4D: 휠 선택·Enter 이동 / 각성 후 Z/X 회전"],"닫기  ·  F1 / Esc")
        if self.game.state=='title':
            x,y=self.mouse
            for offset in range(7):
                self.line(x+offset,y-offset*1.8,x+offset,y-17,(32,48,63),255)
            self.line(x,y,x+11,y-12,(231,247,249),255)
            self.line(x,y,x,y-17,(231,247,249),255)

    def screenshot(self, filename):
        """Capture our SDL framebuffer. No OS/UI automation is used here."""
        import struct,zlib
        pixels=(ctypes.c_ubyte*(WIDTH*HEIGHT*4))()
        if SDL_RenderReadPixels(api.renderer,None,SDL_PIXELFORMAT_ARGB8888,pixels,WIDTH*4)!=0:
            raise RuntimeError("Framebuffer capture failed")
        raw=bytes(pixels)
        scan=bytearray()
        for row in range(HEIGHT):
            scan.append(0)
            for i in range(row*WIDTH*4,(row+1)*WIDTH*4,4):
                scan.extend((raw[i+2],raw[i+1],raw[i],255))
        def chunk(tag,data):return struct.pack('!I',len(data))+tag+data+struct.pack('!I',zlib.crc32(tag+data)&0xffffffff)
        png=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('!2I5B',WIDTH,HEIGHT,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(scan))+chunk(b'IEND',b'')
        Path(filename).write_bytes(png)

    def run(self):
        previous=time.perf_counter();frames=0
        while self.running:
            now=time.perf_counter();elapsed=now-previous;previous=now
            dt=min(.2,elapsed)
            self.ui_time+=dt
            self.events()
            if self.intro.active:
                self.advance_intro(elapsed)
            elif self.ending.active:
                self.advance_ending(elapsed)
            elif self.game.state!='title' and not self.paused and not self.help and not self.args.smoke:
                move,aim=self.move_direction(),self.world_mouse
                while dt>0:
                    step=min(dt,1/60)
                    self.game.tick(step,move,aim)
                    dt-=step
            self.update_final_transition(elapsed)
            self.save_checkpoint()
            for event in self.game.events:
                sound=self.sounds.get(event)
                if sound and not self.muted:sound.play()
            self.game.events.clear()
            self.draw()
            if self.args.smoke and frames==3:
                if self.args.capture:self.screenshot(self.args.capture)
                self.running=False
            p.update_canvas();frames+=1
            time.sleep(.002)
        self.motion_atlases.clear()
        self.intro.stop()
        self.ending.stop()
        del self.atlas,self.characters,self.special_enemies,self.elite_gunner,self.commander_art
        p.close_canvas()

    def integration_test(self):
        """Test this app's real SDL event path, without controlling any other app."""
        import json
        from sdl2 import SDL_Event,SDL_PushEvent
        checks=[]
        def press(key):
            for kind in (p.SDL_KEYDOWN,p.SDL_KEYUP):
                event=SDL_Event();event.type=kind;event.key.type=kind
                event.key.repeat=0;event.key.keysym.sym=key
                SDL_PushEvent(ctypes.byref(event))
            self.events()
        def mouse(kind,x,y,button=1):
            event=SDL_Event();event.type=kind;event.button.type=kind
            event.button.button=button;event.button.x=int(x);event.button.y=int(HEIGHT-y)
            SDL_PushEvent(ctypes.byref(event));self.events()
        def check(name,condition):
            if not condition:raise AssertionError(name)
            checks.append(name)
        # Exercise the title flow through the same mouse and keyboard handlers as normal play.
        mouse(p.SDL_MOUSEBUTTONDOWN,245,MENU_CENTERS[1])
        check('title_help_opens_on_click',self.help and self.game.state=='title')
        mouse(p.SDL_MOUSEBUTTONDOWN,440,206)
        check('title_help_closes_on_click',not self.help)
        press(p.SDLK_DOWN);press(p.SDLK_RETURN)
        check('title_can_preview_ending_by_keyboard',self.ending_preview and self.ending.active
              and self.game.state=='title' and self.checkpoints.read() is None)
        self.advance_ending(self.ending.duration)
        check('ending_preview_returns_to_title_when_finished',not self.ending_preview
              and not self.ending.active and self.game.state=='title')
        mouse(p.SDL_MOUSEBUTTONDOWN,245,MENU_CENTERS[2])
        check('title_can_preview_ending_by_mouse',self.ending_preview and self.ending.active)
        press(p.SDLK_ESCAPE)
        check('escape_closes_preview_without_starting_game',not self.ending.active
              and not self.ending_preview and self.game.state=='title')
        mouse(p.SDL_MOUSEBUTTONDOWN,245,MENU_CENTERS[0])
        check('game_start_opens_campaign_menu',self.menu=='campaign' and self.game.state=='title')
        mouse(p.SDL_MOUSEBUTTONDOWN,245,MENU_CENTERS[1])
        check('continue_without_save_stays_on_menu',self.game.state=='title' and not self.intro.active)
        mouse(p.SDL_MOUSEBUTTONDOWN,245,MENU_CENTERS[0])
        check('new_game_opens_intro',self.intro.active and self.game.state=='title')
        self.advance_intro(1.25);self.draw()
        check('intro_renders_the_next_frame_sheet',self.intro.sheet_number==1)
        press(p.SDLK_ESCAPE)
        check('escape_skips_intro_and_saves_chapter_one',
              not self.intro.active and self.intro.music is None and self.game.state=='playing'
              and self.saved_game.chapter==0)
        self.game.age=23
        self.game.enemies=[]
        self.game.tick(.02)
        press(p.SDLK_RETURN)
        check('next_chapter_autosaves',self.saved_game.chapter==1 and self.saved_game.age==23)
        self.game=Game(ROOT/'levels.json')
        self.menu, self.menu_focus='home',0
        self.campaign_active=False
        self.saved_game=self.checkpoints.read()
        press(p.SDLK_RETURN);press(p.SDLK_DOWN);press(p.SDLK_RETURN)
        check('continue_restores_checkpoint_without_intro',self.game.state=='playing'
              and self.game.room_index==1 and self.game.age==23 and not self.intro.active)
        saved=self.checkpoints.read()
        self.game=Game(ROOT/'levels.json')
        self.menu,self.menu_focus='home',0
        press(p.SDLK_RETURN)
        mouse(p.SDL_MOUSEBUTTONDOWN,245,MENU_CENTERS[2])
        check('campaign_menu_opens_chapter_selection',self.menu=='chapters' and self.game.state=='title')
        press(p.SDLK_UP);press(p.SDLK_RIGHT);press(p.SDLK_RIGHT)
        self.draw()
        check('chapter_grid_keyboard_reaches_final_chapter',self.menu_focus==11)
        left,bottom,right,top=self.menu_box(11)
        mouse(p.SDL_MOUSEBUTTONDOWN,(left+right)/2,(bottom+top)/2)
        check('chapter_selection_starts_chapter_twelve',self.game.room_index==11 and self.game.state=='playing')
        check('chapter_practice_preserves_checkpoint',not self.campaign_active and self.checkpoints.read()==saved)
        self.game=Game(ROOT/'levels.json')
        self.menu, self.menu_focus='campaign',0
        self.campaign_active=False
        press(p.SDLK_RETURN)
        check('new_game_keeps_previous_checkpoint_until_intro_ends',self.saved_game.chapter==1)
        self.advance_intro(self.intro.duration)
        check('intro_natural_end_starts_fresh_campaign',not self.intro.active
              and self.game.state=='playing' and self.game.room_index==0 and self.game.age==20)
        press(p.SDLK_SPACE)
        check('space_jumps_in_2d',self.game.player.vy>0)
        velocity=self.game.player.vy;press(p.SDLK_SPACE)
        check('space_cannot_double_jump',self.game.player.vy==velocity)
        for _ in range(60):self.game.tick(.02)
        check('jump_returns_to_floor',self.game.grounded)
        press(p.SDLK_3);check('key_3_free_mode',self.game.mode==3)
        press(p.SDLK_SPACE);check('space_does_not_jump_in_3d',self.game.player.vy==0)
        self.game.grace=100
        for _ in range(50):self.game.tick(.04,(1,.4))
        before=self.game.player.x
        press(p.SDLK_4);self.game.tick(.04)
        check('key_4_freezes_world',self.game.mode==4 and self.game.time_frozen)
        press(p.SDLK_SPACE);check('space_does_not_jump_in_4d',self.game.player.vy==0)
        press(p.SDLK_RIGHT);press(p.SDLK_RETURN)
        check('enter_rewind_returns_3d',self.game.mode==3 and self.game.age==21 and self.game.player.x<before)
        supply=self.game.supplies[0]
        self.game.player.x,self.game.player.y=supply
        press(p.SDLK_e);check('key_e_loots_grenades',self.game.grenade_stock==2)
        press(p.SDLK_g);check('key_g_throws_grenade',self.game.grenade_stock==1 and bool(self.game.grenades))
        crate=self.game.crates[0];self.game.player.x=crate.x-55;self.game.player.y=crate.y
        press(p.SDLK_e);check('key_e_pickup',self.game.held is not None)
        press(p.SDLK_q);check('key_q_throw',self.game.held is None)
        mouse(p.SDL_MOUSEBUTTONDOWN,1050,420)
        check('left_mouse_swings_without_releasing_knife',self.game.knife_owned and self.game.melee_left>0)
        self.draw();check('melee_starts_in_windup_pose',self.player_motion==('melee',8))
        for _ in range(2):self.game.tick(.04)
        self.draw();check('melee_plays_sweep_pose_on_impact',self.player_motion==('melee',9))
        for _ in range(5):self.game.tick(.05)
        mouse(p.SDL_MOUSEBUTTONDOWN,1050,420,button=3)
        self.draw();check('throw_starts_with_knife_in_hand',self.player_motion==('throw',12) and self.game.knife_owned)
        for _ in range(3):self.game.tick(.05)
        self.draw();check('throw_renders_empty_hand_at_release',self.player_motion==('throw',14))
        check('right_mouse_throws_knife',not self.game.knife_owned and self.game.knives[0].direct)
        press(p.SDLK_e)
        for _ in range(4):self.game.tick(.05)
        app_aim=self.camera.to_screen(self.game.player.x,self.game.player.y+120)
        self.mouse=app_aim
        press(p.SDLK_c)
        check('key_c_places_knife',not self.game.knife_owned and not self.game.knives[0].direct)
        self.keys.add(p.SDLK_w)
        press(p.SDLK_LSHIFT)
        self.keys.discard(p.SDLK_w)
        check('shift_uses_held_movement_direction',self.game.roll_direction==(0,1) and self.game.roll_left>0)
        self.draw()
        for _ in range(7):self.game.tick(.04)
        check('roll_finishes_before_cooldown',self.game.roll_left==0 and self.game.roll_cooldown>0)
        press(p.SDLK_F1);check('f1_help',self.help)
        press(p.SDLK_ESCAPE);check('escape_closes_help',not self.help)
        press(p.SDLK_ESCAPE);check('escape_pause',self.paused)
        press(p.SDLK_ESCAPE);check('escape_resume',not self.paused)
        press(p.SDLK_m);check('m_mutes',self.muted)
        self.game.die();age=self.game.age;press(p.SDLK_RETURN)
        check('death_animation_blocks_early_retry',self.game.state=='dead')
        self.draw();check('death_first_frame',self.player_motion==('patient_fall',0))
        for _ in range(45):self.game.tick(.02)
        self.draw()
        check('death_finishes_on_prone_frame',self.game.death_finished and self.player_motion[1]%4==3)
        press(p.SDLK_RETURN)
        check('enter_checkpoint_retry',self.game.state=='playing' and self.game.age==age and self.game.mode==2)
        self.game.age=39;press(p.SDLK_4);press(p.SDLK_3)
        check('age_40_game_over',self.game.state=='over')
        press(p.SDLK_RETURN);check('enter_full_restart',self.game.age==20 and self.game.room_index==0)
        # Follow real SDL mouse-motion events all the way through the renderer.
        self.game.player.x,self.game.player.y=620,340
        for mode in (2,3,4):
            press(p.SDLK_0+mode)
            horizontal=0
            for index in range(8):
                angle=index*math.pi/4
                x=round(620+math.cos(angle)*220)
                y=round(364+math.sin(angle)*220)
                event=SDL_Event();event.type=p.SDL_MOUSEMOTION
                event.motion.type=p.SDL_MOUSEMOTION;event.motion.x=x;event.motion.y=HEIGHT-y
                SDL_PushEvent(ctypes.byref(event));self.events()
                self.game.tick(0,aim=self.world_mouse)
                self.draw()
                if x!=620:horizontal=4 if x<620 else 0
                expected=horizontal if mode==2 else index
                check(f'mouse_render_{mode}d_direction_{index}',self.player_facing==expected)
        self.game.set_mode(3)
        self.game.player.moving=True;self.game.player.walk_distance=0;self.draw()
        first=self.player_motion
        self.game.player.walk_distance=33;self.draw()
        check('patient_sprites_animate_walk',first[0]=='patient' and self.player_motion!=first)
        self.game.set_mode(2);self.game.player.moving=False
        self.mouse=(900,550)
        for _ in range(6):self.game.tick(.03,aim=self.world_mouse)
        self.draw()
        up=self.player_layers
        self.mouse=(900,200)
        for _ in range(6):self.game.tick(.03,aim=self.world_mouse)
        self.draw()
        check('two_d_gaze_looks_up_and_down_without_turning_legs',
              up['pitch']>0 and self.player_layers['pitch']<0
              and up['lower']==self.player_layers['lower'])
        self.mouse=(315,490)
        for _ in range(6):self.game.tick(.03,aim=self.world_mouse)
        self.draw()
        check('two_d_left_gaze_uses_same_positive_upward_pitch',
              self.player_facing==4 and self.player_layers['pitch']>0)
        self.verify_waist_connections(check)
        # Keep the new input/physics paths inside the packaged EXE self-test too.
        self.game.start();self.game.room_index=11;self.game.load_room()
        g=self.game;g.grace=100;g.player.x=2900
        check('late_chapter_preview_has_awakening',g.awakened)
        g.grenades=[Grenade(2544,300,0,0,fuse=3,flight_time=10,source=g.enemies[0])]
        press(p.SDLK_4);press(p.SDLK_x)
        check('x_rotates_awakened_four_d',g.view_turn==1 and g.mode==4)
        before=g.grenades[0].fuse;g.tick(.02);self.draw()
        check('rotated_world_keeps_bomb_frozen',g.grenades[0].fuse==before and g.time_frozen)
        check('rotated_arena_fits_screen',self.camera.scale<1)
        sx,sy=self.camera.to_screen(2544,590);wx,wy=self.camera.to_world(sx,sy)
        check('rotated_aim_round_trip',abs(wx-2544)<.001 and abs(wy-590)<.001)
        press(p.SDLK_x);check('x_turns_window_below_bomb',g.view_turn==2)
        press(p.SDLK_2);check('two_d_keeps_rotated_gravity',g.mode==2 and g.view_turn==2)
        for _ in range(80):
            g.tick(.02)
            if g.command_window.hp<36:break
        self.draw()
        check('gravity_counter_bomb_damages_glass',g.command_window.hp==30)
        check('counter_bomb_preserves_knife',g.knife_owned)
        press(p.SDLK_f);press(p.SDLK_f)
        for _ in range(3):g.tick(.05)
        check('f_throws_only_one_knife',len(g.knives)==1 and not g.knife_owned)
        g.knives[0].x,g.knives[0].y=g.player.x,g.player.y
        press(p.SDLK_e);check('e_recovers_single_knife',g.knife_owned and not g.knives)
        press(p.SDLK_z);check('rotation_rejected_outside_four_d',g.view_turn==2)
        g.die()
        for _ in range(45):g.tick(.02)
        press(p.SDLK_RETURN)
        check('retry_keeps_awakening_resets_view',g.awakened and g.view_turn==0 and g.state=='playing')
        g.damage_window(g.command_window.hp)
        g.tick(.02)
        self.update_final_transition(.4)
        check('final_clear_briefly_shows_shattered_window',g.state=='playing' and not self.ending.active)
        self.update_final_transition(.51)
        check('final_clear_automatically_enters_ending',g.state=='won' and self.ending.active)
        self.advance_ending(self.ending.duration-.1)
        self.draw()
        check('ending_draws_final_frame_sheet',self.ending.sheet_number
              == (self.ending.frames-1)//(self.ending.columns*self.ending.rows))
        self.advance_ending(.2)
        check('ending_completes_once',not self.ending.active and not self.start_ending_if_won())
        press(p.SDLK_RETURN)
        check('ending_returns_to_title',g.state=='title' and not self.ending_played)
        g.state='won'
        self.start_ending_if_won()
        press(p.SDLK_ESCAPE)
        check('ending_can_be_skipped',not self.ending.active and g.state=='won')
        press(p.SDLK_RETURN)
        check('skipped_ending_returns_to_title',g.state=='title')
        self.game.start()
        self.draw()
        if self.args.capture:self.screenshot(self.args.capture)
        p.update_canvas()
        report={'status':'pass','checks':checks,'count':len(checks)}
        if self.args.test_report:Path(self.args.test_report).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        self.motion_atlases.clear()
        self.intro.stop()
        self.ending.stop()
        del self.atlas,self.characters,self.special_enemies,self.elite_gunner,self.commander_art;p.close_canvas()

    def verify_waist_connections(self, check):
        """Read our own framebuffer and check head-to-feet silhouette continuity."""
        from sdl2 import SDL_Rect
        width,height=120,140
        pixels=(ctypes.c_ubyte*(width*height*4))()
        region=SDL_Rect(580,HEIGHT-470,width,height)
        cases=[]
        for facing in (0,4):
            for degrees in (-85,-45,0,45,85):
                cases.append((f'aim_{facing}_{degrees}',('idle',facing),('idle',facing),math.radians(degrees)))
            for phase in (0,8):
                cases.append((f'reload_walk_{facing}_{phase}',('reload_player',facing+8),('walk_player',facing+phase),0))
        for name,upper,lower,angle in cases:
            SDL_SetRenderDrawColor(api.renderer,255,0,255,255);SDL_RenderClear(api.renderer)
            self.character_layers(upper,lower,640,400,angle=angle)
            if SDL_RenderReadPixels(api.renderer,ctypes.byref(region),SDL_PIXELFORMAT_ARGB8888,pixels,width*4)!=0:
                raise RuntimeError('Sprite continuity capture failed')
            raw=bytes(pixels)
            mask=set()
            for y in range(height):
                for x in range(width):
                    i=(y*width+x)*4
                    if abs(raw[i]-255)+raw[i+1]+abs(raw[i+2]-255)>45:
                        mask.add((x,y))
            largest=0;span=0
            while mask:
                start=mask.pop();pending=[start];count=0;lo=hi=start[1]
                while pending:
                    x,y=pending.pop();count+=1;lo=min(lo,y);hi=max(hi,y)
                    for dx in (-1,0,1):
                        for dy in (-1,0,1):
                            point=x+dx,y+dy
                            if point in mask:
                                mask.remove(point);pending.append(point)
                if count>largest:largest=count;span=hi-lo+1
            check('waist_connected_'+name,span>=60)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--smoke',action='store_true',help='Render a deterministic 4D frame and exit')
    parser.add_argument('--smoke-scene',choices=['title','2d','3d','4d','directions','motions'],default='4d')
    parser.add_argument('--smoke-room',type=int,choices=range(1,13),default=1)
    parser.add_argument('--chapter',type=int,choices=range(1,13),help='Start directly in a selected chapter')
    parser.add_argument('--ending',action='store_true',help='Preview the ending cutscene')
    parser.add_argument('--capture',help='Save smoke-test framebuffer to PNG')
    parser.add_argument('--self-test',action='store_true',help='Run real SDL input integration tests')
    parser.add_argument('--test-report',help='Write input test report JSON')
    args=parser.parse_args()
    app=App(args)
    if args.self_test:app.integration_test()
    else:app.run()


if __name__=='__main__':
    try:main()
    except Exception:
        import traceback
        error=traceback.format_exc()
        print(error)
        if getattr(sys,'frozen',False):
            log=Path(sys.executable).with_name('error.log');log.write_text(error,encoding='utf-8')
            ctypes.windll.user32.MessageBoxW(None,'실행 중 문제가 발생했습니다. 같은 폴더의 error.log를 확인하세요.','Escape Dimension',0x10)
        raise
