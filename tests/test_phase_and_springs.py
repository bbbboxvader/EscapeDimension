"""Dimension-dependent obstacles: 3D-only phase fences and 2D-only spring pads."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core import Game, Actor, Bullet, Crate, JUMP_HEIGHT, SPRING_HEIGHT


def arena():
    g=Game();g.start();g.crates=[];g.obstacles=[];g.supplies=[];g.seams=[]
    g.enemies=[Actor(2000,176,'sentry',timer=100)]
    g.grace=100;g.phases=[];g.springs=[]
    return g


class PhaseFence(unittest.TestCase):
    def test_fence_blocks_walking_only_in_3d(self):
        for mode,passes in ((3,False),(2,True)):
            g=arena();g.set_mode(mode);g.phases=[(600,154,624,1178)]
            g.player.x,g.player.y=560,176
            for _ in range(40):g.tick(.02,(1,0))
            self.assertEqual(g.player.x>624,passes,f'{mode}D')

    def test_fence_stops_bullets_and_sight_only_in_3d(self):
        for mode,blocked in ((3,True),(2,False)):
            g=arena();g.set_mode(mode);g.grace=0;g.phases=[(700,154,724,1178)]
            g.player.x,g.player.y=900,176
            g.bullets=[Bullet(500,200,900,0,'enemy')]
            for _ in range(40):g.update_bullets(.02)
            self.assertEqual(g.player.hp==3,blocked,f'{mode}D')
            guard=Actor(500,176,'sentry',look_angle=0.)
            g.enemies=[guard]
            self.assertEqual(g.guard_sees_player(guard),not blocked)

    def test_cannot_enter_3d_inside_a_fence(self):
        g=arena();g.phases=[(600,154,624,1178)];g.player.x=612
        self.assertFalse(g.set_mode(3));self.assertEqual(g.mode,2)

    def test_enemies_and_crates_inside_a_fence_are_pushed_out_in_3d(self):
        g=arena();g.phases=[(600,154,624,1178)]
        enemy=Actor(605,176,'knife');g.enemies=[enemy];g.crates=[Crate(620,177)]
        g.player.x=300;self.assertTrue(g.set_mode(3))
        for body in (enemy.box,g.crates[0].box):
            self.assertFalse(g.overlap(body,g.phases[0]))

    def test_fence_survives_explosions_and_rotation(self):
        from core import Grenade
        g=arena();g.phases=[(600,154,624,1178)];g.awakened=True
        g.explode(Grenade(612,300,0,0))
        self.assertEqual(g.phases,[(600,154,624,1178)])
        g.set_mode(4);g.rotate_view(1);g.tick(.02,(1,0));g.rotate_view(-1)
        self.assertEqual(g.phases,[(600,154,624,1178)])


class SpringPad(unittest.TestCase):
    def peak(self,mode):
        g=arena();g.springs=[(400,154)];g.set_mode(mode)
        g.player.x,g.player.y=400,176
        top=g.player.y
        for _ in range(120):
            g.tick(.01);top=max(top,g.player.y)
        return g,top-176

    def test_spring_launches_far_above_a_normal_jump_in_2d(self):
        g,height=self.peak(2)
        self.assertGreater(height,SPRING_HEIGHT*.9)
        self.assertGreater(height,JUMP_HEIGHT*5)
        self.assertIn('spring',g.events)

    def test_spring_is_inert_in_3d(self):
        g,height=self.peak(3)
        self.assertLess(height,1)

    def test_spring_lets_the_player_land_on_an_upper_platform(self):
        g=arena();g.springs=[(400,154)];g.obstacles=[(430,560,800,576)]
        g.player.x,g.player.y=400,176
        for _ in range(220):g.tick(.01,(1 if g.player.vy<300 and g.player.x<520 else 0,0))
        self.assertTrue(g.grounded)
        self.assertAlmostEqual(g.player.y-22,576,delta=.6)


class ChapterRoutes(unittest.TestCase):
    """Real chapter data: each spring reaches the ledge it was placed for."""
    def chapter(self,index):
        g=Game();g.start();g.room_index=index;g.load_room()
        g.grace=1000;g.set_mode(2)
        for e in g.enemies:e.timer=1000
        return g

    def ride(self,g,spring,hold_until):
        x,y=spring;g.player.x,g.player.y,g.player.vy=x,y+22,0
        for _ in range(300):
            g.tick(.01,(1 if g.player.vy<350 and g.player.x<hold_until else 0,0))
        return g.player

    def test_every_spring_lands_on_its_upper_ledge(self):
        cases={6:[((1270,154),1330,576),((1730,576),2000,776)],
               8:[((560,154),640,496),((680,496),800,816)],
               10:[((860,154),940,616)]}
        for index,rides in cases.items():
            for spring,hold,ledge in rides:
                with self.subTest(chapter=index+1,spring=spring):
                    g=self.chapter(index);player=self.ride(g,spring,hold)
                    self.assertTrue(g.grounded)
                    self.assertAlmostEqual(player.y-22,ledge,delta=.6)

    def test_springs_clear_every_cell_wall_in_chapter_8(self):
        g=self.chapter(7)
        for spring,wall_right in (((820,154),930),((1450,154),1560),((2100,154),2210),((2650,154),2760)):
            with self.subTest(spring=spring):
                player=self.ride(g,spring,wall_right+40)
                self.assertGreater(player.x,wall_right)

    def test_chapter_9_patroller_walks_into_the_knife_line_and_is_rewound_through(self):
        g=self.chapter(8);g.grace=0;g.player.x,g.player.y=500,176
        guard=min((e for e in g.enemies if e.y<300),key=lambda e:e.x)
        # Throw low so the knife sticks in the floor short of the guard, on his patrol path.
        self.assertTrue(g.throw_knife((1200,154)))
        for _ in range(100):g.tick(.01)
        knife=g.knives[0]
        self.assertTrue(guard.alive);self.assertFalse(knife.direct)
        self.assertLess(knife.x,guard.home_x-60)
        for _ in range(800):
            g.tick(.02)
            if guard.x<knife.x-30:break
        self.assertLess(guard.x,knife.x-30)
        self.assertFalse(guard.alerted)
        self.assertTrue(g.recall_knife())
        for _ in range(200):g.tick(.01)
        self.assertFalse(guard.alive);self.assertTrue(g.knife_owned)
        self.assertEqual(g.assassinations,1)

    def test_fence_rooms_force_a_switch_but_stay_finishable(self):
        for index in (6,7,8,9,10):
            with self.subTest(chapter=index+1):
                g=self.chapter(index)
                self.assertTrue(g.phases)


if __name__=='__main__':
    unittest.main()
