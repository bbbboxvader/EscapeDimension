import sys
import unittest
from math import pi
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core import (Game, Actor, ThrownKnife, COMBO_WINDOW, ENEMY_MAGAZINE, FALL_TIERS,
                  PATROL_RANGE, RECALL_CATCH)


def arena():
    g=Game();g.start();g.crates=[];g.obstacles=[];g.supplies=[];g.seams=[]
    g.phases=[];g.springs=[]
    g.enemies=[Actor(2000,176,'sentry',timer=100)]
    g.grace=100
    return g


def fly(g,steps=120):
    for _ in range(steps):g.tick(.01)


class KnifeRewind(unittest.TestCase):
    def test_recall_retraces_the_flight_back_to_the_hand(self):
        g=arena();g.set_mode(3);g.player.x,g.player.y=300,300
        g.throw_knife((1500,324));fly(g,150)
        knife=g.knives[0];self.assertGreater(knife.x,1400);self.assertGreater(len(knife.path),5)
        self.assertTrue(g.recall_knife());self.assertFalse(g.recall_knife())
        fly(g,150)
        self.assertTrue(g.knife_owned);self.assertFalse(g.knives)

    def test_rewind_follows_the_path_around_walls_not_through_them(self):
        g=arena();g.set_mode(3);g.player.x,g.player.y=300,300
        g.throw_knife((1200,324));fly(g,150)
        g.obstacles=[(700,500,720,700)]
        g.player.x,g.player.y=300,600
        g.recall_knife();fly(g,150)
        # The player left the throw point, so the knife comes back to it and drops there.
        self.assertFalse(g.knife_owned)
        knife=g.knives[0]
        self.assertFalse(knife.returning)
        self.assertAlmostEqual(knife.x,300,delta=2);self.assertAlmostEqual(knife.y,324,delta=2)
        self.assertGreater(abs(600-knife.y),RECALL_CATCH-200)

    def test_rewind_cuts_enemies_that_stepped_into_the_flight_line(self):
        g=arena();g.set_mode(3);g.player.x,g.player.y=300,300
        g.throw_knife((1400,324));fly(g,150)
        first,second=Actor(700,300,'sentry'),Actor(1000,300,'knife')
        aside=Actor(900,600,'sentry')
        g.enemies=[first,second,aside]
        g.recall_knife();fly(g,150)
        self.assertFalse(first.alive);self.assertFalse(second.alive)
        self.assertTrue(aside.alive)

    def test_rewind_only_wounds_a_boss(self):
        g=arena();g.set_mode(3);g.player.x,g.player.y=300,300
        g.throw_knife((1300,330));fly(g,150)
        boss=Actor(800,300,'midboss');g.enemies=[boss]
        g.recall_knife();fly(g,150)
        self.assertTrue(boss.alive);self.assertEqual(boss.hp,boss.max_hp-6)

    def test_e_far_from_everything_rewinds_the_knife(self):
        g=arena();g.set_mode(3);g.player.x,g.player.y=300,300
        g.knife_owned=False;g.knives=[ThrownKnife(1500,300,path=[(330,324),(1500,300)])]
        self.assertTrue(g.pickup())
        self.assertTrue(g.knives[0].returning)


class ComboAndScore(unittest.TestCase):
    def test_quick_kills_chain_into_a_combo_that_expires(self):
        g=arena();a,b=Actor(600,176,'sentry',alerted=True),Actor(700,176,'sentry',alerted=True)
        g.enemies+= [a,b]
        g.kill(a);g.kill(b)
        self.assertEqual(g.combo,2)
        self.assertEqual(g.score,100+200)
        for _ in range(int(COMBO_WINDOW/.05)+2):g.tick(.05)
        self.assertEqual(g.combo,0)
        self.assertEqual(g.best_combo,2)

    def test_unaware_enemy_kill_is_an_assassination(self):
        g=arena();victim=Actor(600,176,'sentry',alerted=False);g.enemies.append(victim)
        g.kill(victim)
        self.assertEqual(g.assassinations,1)
        self.assertEqual(g.score,100+150)
        self.assertTrue(any(p[2].startswith('암살') for p in g.popups))

    def test_clear_gives_no_rank_and_retry_restores_score(self):
        g=arena();g.grace=0
        victim=Actor(600,176,'sentry',alerted=False);g.enemies=[victim]
        g.kill(victim);g.tick(.02)
        self.assertTrue(g.clear);self.assertFalse(hasattr(g,'room_rank'))
        self.assertEqual(g.score,250)
        g.next_room();entry=g.score
        g.kill(g.enemies[0]);self.assertGreater(g.score,entry)
        g.die();g.retry()
        self.assertEqual(g.score,entry)


class FallDamage(unittest.TestCase):
    def drop(self,height,actor=None):
        g=arena();g.grace=0;g.set_mode(3)
        body=actor or g.player
        if actor:g.enemies=[actor]
        body.x,body.y=600,176+height
        g.set_mode(2)
        for _ in range(300):g.tick(.01)
        return g,body

    def test_short_and_jump_falls_are_safe(self):
        g,player=self.drop(FALL_TIERS[0]-30)
        self.assertEqual(player.hp,3)

    def test_each_tier_costs_one_hit_point_and_the_top_tier_kills(self):
        for tier,(height,hp) in enumerate(((FALL_TIERS[0]+20,2),(FALL_TIERS[1]+20,1))):
            with self.subTest(tier=tier):
                g,player=self.drop(height)
                self.assertEqual(player.hp,hp)
                self.assertIn('fall',g.events)
        g,player=self.drop(FALL_TIERS[2]+20)
        self.assertEqual(g.state,'dead')

    def test_enemies_take_fall_damage_too(self):
        g,enemy=self.drop(FALL_TIERS[1]+20,Actor(600,176,'sentry',timer=100))
        self.assertFalse(enemy.alive)

    def test_landing_on_a_spring_absorbs_the_fall(self):
        g=arena();g.grace=0;g.set_mode(3);g.springs=[(600,154)]
        g.player.x,g.player.y=600,176+FALL_TIERS[2]+20
        g.set_mode(2)
        for _ in range(200):g.tick(.01)
        self.assertEqual(g.player.hp,3);self.assertIn('spring',g.events)


class PatrolAndFire(unittest.TestCase):
    def guard(self,kind='sentry',**kw):
        g=arena();g.grace=0;g.set_mode(3)
        e=Actor(1000,300,kind,home_x=1000,alerted=False,**kw);g.enemies=[e]
        g.player.x,g.player.y=200,300
        return g,e

    def test_3d_patrol_walks_a_round_on_the_floor_plane_and_faces_its_heading(self):
        from math import atan2,cos,sin
        g,e=self.guard()
        trail=[]
        for _ in range(900):
            before=e.x,e.y
            g.tick(.02);trail.append((e.x,e.y))
            mx,my=e.x-before[0],e.y-before[1]
            if abs(mx)+abs(my)>.5:
                heading=atan2(my,mx)
                self.assertLess(abs(atan2(sin(e.look_angle-heading),cos(e.look_angle-heading))),.3)
        xs=[x for x,_ in trail];ys=[y for _,y in trail]
        self.assertGreater(max(xs)-min(xs),PATROL_RANGE*1.5)
        self.assertGreater(max(ys)-min(ys),PATROL_RANGE*.9)
        self.assertLessEqual(max(abs(x-1000) for x in xs),PATROL_RANGE+5)

    def test_3d_patrol_goes_around_cover_and_chasms(self):
        from hazards import Seam
        g,e=self.guard()
        g.obstacles=[(1060,250,1100,420)];g.seams=[Seam((880,330,940,520))]
        for _ in range(900):
            g.tick(.02)
            self.assertFalse(any(g.overlap(e.box,r) for r in g.movement_solids(e)))
        self.assertTrue(e.alive)

    def test_2d_patrol_still_paces_left_and_right(self):
        g=arena();g.grace=0;e=Actor(1000,176,'sentry',home_x=1000,alerted=False);g.enemies=[e]
        g.player.x=200
        ys=set()
        for _ in range(400):g.tick(.02);ys.add(round(e.y,3))
        self.assertEqual(ys,{176.0})

    def test_2d_patrol_turns_at_ledges_instead_of_falling(self):
        g=arena();g.grace=0
        g.obstacles=[(900,400,1100,416)]
        e=Actor(1000,438,'sentry',home_x=1000,alerted=False);g.enemies=[e]
        g.player.x=200
        for _ in range(600):g.tick(.02)
        self.assertTrue(e.alive);self.assertAlmostEqual(e.y,438,delta=.6)

    def test_spotting_the_player_sprays_the_full_magazine(self):
        g,e=self.guard(look_angle=pi);e.patrol_dir=-1
        g.player.x=700;g.player.hp=99
        shots=0
        for _ in range(250):
            g.update_enemies(.02);shots=g.events.count('enemy_shot')
            if not e.ammo:break
        self.assertEqual(shots,ENEMY_MAGAZINE)
        self.assertGreater(e.reload_left,0)

    def test_lost_player_is_searched_for_then_patrol_resumes(self):
        g,e=self.guard(look_angle=pi);g.player.x=700
        g.update_enemies(.02);self.assertTrue(e.sees_player)
        g.player.x,g.player.y=200,900
        for _ in range(30):g.update_enemies(.02)
        self.assertIsNotNone(e.last_seen);self.assertLess(e.x,1000)
        for _ in range(400):g.update_enemies(.02)
        self.assertIsNone(e.last_seen)


class TimeTravelPortal(unittest.TestCase):
    def test_rewind_opens_portals_at_departure_and_arrival_then_they_fade(self):
        from core import PORTAL_LIFE
        g=arena();g.set_mode(3);g.player.x,g.player.y=300,300
        for _ in range(60):g.tick(.02,(1,0))
        g.set_mode(4);start=(g.player.x,g.player.y)
        for _ in range(10):g.tick(.02,(1,0))
        start=(g.player.x,g.player.y)
        g.select_rewind(index=len(g.rewind_points())-1)
        self.assertTrue(g.rewind())
        kinds={k:(x,y) for x,y,life,k in g.effects if k.startswith('portal')}
        self.assertEqual(kinds['portal_out'],(start[0],start[1]+30))
        self.assertEqual(kinds['portal_in'],(g.player.x,g.player.y+30))
        self.assertEqual(g.last_rewind,(*kinds['portal_out'],*kinds['portal_in']))
        for _ in range(int(PORTAL_LIFE/.02)+2):g.tick(.02)
        self.assertFalse([k for *_,k in g.effects if k.startswith('portal')])


if __name__=='__main__':
    unittest.main()
