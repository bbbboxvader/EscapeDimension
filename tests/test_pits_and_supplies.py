"""3D chasms are fatal for the player; 2D supply boxes never float."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core import Game, Actor, Grenade, SUPPLY_HALF
from hazards import Seam


def room(index):
    g=Game();g.start();g.room_index=index;g.load_room();g.grace=1000
    return g


class PitFall(unittest.TestCase):
    def test_walking_off_a_3d_chasm_edge_kills(self):
        g=room(0);g.set_mode(3);g.enemies=[Actor(2200,176,'sentry',timer=99)]
        g.obstacles=[];g.crates=[];g.seams=[Seam((600,154,800,700))]
        g.player.x,g.player.y=520,400
        for _ in range(40):
            g.tick(.02,(1,0))
            if g.state!='playing':break
        self.assertEqual(g.state,'dead');self.assertEqual(g.death_cause,'pit')
        self.assertIn('fall',g.events)

    def test_brushing_the_edge_is_safe(self):
        g=room(0);g.set_mode(3);g.enemies=[];g.obstacles=[];g.crates=[]
        g.seams=[Seam((600,154,800,700))]
        g.player.x,g.player.y=592,400
        g.tick(.02)
        self.assertEqual(g.state,'playing')

    def test_enemies_still_stop_at_the_edge(self):
        g=room(0);g.set_mode(3);g.obstacles=[];g.crates=[]
        g.seams=[Seam((600,154,800,700))]
        e=Actor(540,400,'knife');g.enemies=[e]
        for _ in range(40):g.move_actor(e,4,0,.02)
        self.assertLessEqual(e.x+e.half_width,600)

    def test_2d_seam_is_still_a_wall(self):
        g=room(0);g.enemies=[];g.obstacles=[];g.crates=[]
        g.seams=[Seam((600,154,800,700))];g.player.x=560
        for _ in range(40):g.tick(.02,(1,0))
        self.assertEqual(g.state,'playing');self.assertLessEqual(g.player.x,600)


class SupplyBoxes(unittest.TestCase):
    def resting(self,g,supply):
        x,y=supply
        supports=[r for r in g.obstacles+[s.box for s in g.seams if not s.broken]
                  if x+20>r[0] and x-20<r[2]]
        foot=y-SUPPLY_HALF
        return abs(foot-g.movement_bounds()[1])<.5 or any(abs(foot-r[3])<.5 for r in supports)

    def test_every_supply_rests_on_something_in_2d(self):
        for index in range(len(Game().levels)):
            with self.subTest(chapter=index+1):
                g=room(index)
                if g.mode!=2:g.set_mode(2)
                for supply in g.supplies:
                    self.assertTrue(self.resting(g,supply),supply)

    def test_supply_lands_and_stays_after_switching_back_to_3d(self):
        g=room(2);g.supplies=[(400,700)];g.obstacles=[(350,300,450,316)]
        g.set_mode(3);g.supplies=[(400,700)]
        g.set_mode(2);self.assertEqual(g.supplies,[(400,316+SUPPLY_HALF)])
        g.set_mode(3);self.assertEqual(g.supplies,[(400,316+SUPPLY_HALF)])

    def test_blown_ledge_drops_its_supply(self):
        g=room(0);g.enemies=[Actor(2200,176,'sentry',timer=99)];g.crates=[]
        g.obstacles=[(350,300,450,316)];g.supplies=[(400,316+SUPPLY_HALF)]
        g.explode(Grenade(400,308,0,0))
        self.assertEqual(g.supplies,[(400,g.bottom+SUPPLY_HALF)])


class WatchtowersAndSpacing(unittest.TestCase):
    def test_tower_deck_holds_a_guard_and_survives_blasts(self):
        g=room(1)
        x,top,half=g.towers[0]
        deck=(x-half,top-16,x+half,top)
        self.assertIn(deck,g.obstacles);self.assertIn(deck,g.reinforced)
        guard=next(e for e in g.enemies if abs(e.x-x)<half)
        self.assertAlmostEqual(guard.y-22,top)
        g.explode(Grenade(x,top-8,0,0,source=guard))
        self.assertIn(deck,g.obstacles)

    def test_tower_legs_do_not_block_the_floor_in_2d(self):
        g=room(1);x,top,half=g.towers[0]
        g.enemies=[Actor(200,176,'sentry',timer=99)];g.grace=1000
        g.player.x,g.player.y=x-200,176
        for _ in range(120):g.tick(.02,(1,0))
        self.assertGreater(g.player.x,x+half)

    def test_regular_guards_are_spread_out_in_every_chapter(self):
        from math import hypot
        for index in range(len(Game().levels)):
            g=room(index)
            guards=[e for e in g.enemies if e.kind not in ('midboss','finalboss')]
            with self.subTest(chapter=index+1):
                for a,e in enumerate(guards):
                    for o in guards[a+1:]:
                        self.assertGreaterEqual(hypot(e.x-o.x,e.y-o.y),320,((e.x,e.y),(o.x,o.y)))


if __name__=='__main__':
    unittest.main()
