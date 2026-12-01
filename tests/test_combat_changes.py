import sys
import unittest
from math import hypot
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core import Game, Actor, Bullet, ENEMY_MAGAZINE, MAX_GRENADES


def arena():
    g=Game();g.start();g.crates=[];g.obstacles=[];g.supplies=[];g.seams=[]
    g.enemies=[Actor(1100,176,'sentry',timer=100)]
    g.grace=100
    return g


class CombatChanges(unittest.TestCase):
    def test_player_survives_two_bullets_and_dies_on_the_third(self):
        g=arena();g.set_mode(3);g.grace=0;g.player.x,g.player.y=600,300
        for hp in (2,1,0):
            g.bullets=[Bullet(555,324,900,0,'enemy')]
            g.update_bullets(.05)
            self.assertEqual(g.player.hp,hp)
            self.assertEqual(g.player.alive,hp>0)
            g.bullets=[Bullet(555,324,900,0,'enemy')]
            g.update_bullets(.05)
            self.assertEqual(g.player.hp,hp)
            for _ in range(17):g.tick(.05)
        self.assertEqual(g.state,'dead')
        g.retry();self.assertEqual(g.player.hp,3)

    def test_box_supplies_grenades_until_inventory_is_full(self):
        g=arena();g.supplies=[(g.player.x+35,g.player.y)];g.grenade_stock=MAX_GRENADES
        self.assertFalse(g.pickup())
        self.assertTrue(g.throw_grenade((350,300)))
        self.assertTrue(g.pickup())
        self.assertEqual(g.grenade_stock,MAX_GRENADES)
        self.assertFalse(g.supplies)
        self.assertIs(g.grenades[0].source,g.player)

    def test_direct_throw_defeats_both_near_and_distant_targets(self):
        for distance in (45,1350):
            g=arena();g.set_mode(3);g.player.x,g.player.y=155,300
            victim=Actor(155+distance,300,'midboss');g.enemies=[victim]
            self.assertTrue(g.throw_knife((victim.x,324)))
            for _ in range(80):g.tick(.02)
            self.assertFalse(victim.alive)
            self.assertFalse(g.knife_owned)

    def test_close_attack_respects_cover(self):
        g=arena();g.set_mode(3);g.player.x,g.player.y=500,300
        victim=Actor(565,300,'sentry');g.enemies=[victim]
        g.obstacles=[(530,280,535,395)]
        self.assertTrue(g.melee((565,324)));self.assertTrue(victim.alive)
        for _ in range(10):g.tick(.05)
        self.assertTrue(victim.alive)
        g.obstacles=[]
        self.assertTrue(g.melee((565,324)))
        g.tick(.05)
        self.assertTrue(victim.alive)
        g.tick(.01)
        self.assertFalse(victim.alive);self.assertTrue(g.knife_owned)

    def test_guard_only_fires_inside_a_visible_cone(self):
        g=arena();g.set_mode(3);g.grace=0;g.player.x,g.player.y=500,300
        e=Actor(740,300,'sentry',timer=0);g.enemies=[e]
        g.update_enemies(.02);self.assertFalse(g.bullets)
        e.look_angle=3.141592653589793
        g.obstacles=[(650,270,675,400)]
        g.update_enemies(.02);self.assertFalse(g.bullets)
        g.obstacles=[]
        # A short wind-up telegraph precedes the spray.
        for _ in range(20):g.update_enemies(.02)
        self.assertFalse(g.bullets)
        for _ in range(5):g.update_enemies(.02)
        self.assertGreaterEqual(len(g.bullets),1)
        self.assertAlmostEqual(hypot(g.bullets[0].vx,g.bullets[0].vy),320)

    def test_guard_reloads_every_36_shots_with_unlimited_reserve(self):
        g=arena();g.set_mode(3);g.grace=0;g.player.x,g.player.y=500,300
        e=Actor(740,300,'sentry',timer=0,facing=4);g.enemies=[e]
        for _ in range(2):
            # Full auto: the whole magazine goes out in one continuous burst (~3 seconds).
            for _ in range(200):
                g.update_enemies(.02)
                if not e.ammo:break
            self.assertEqual(e.ammo,0)
            count=len(g.bullets)
            for _ in range(30):g.update_enemies(.05)
            self.assertEqual(len(g.bullets),count)
            for _ in range(10):g.update_enemies(.05)
            self.assertEqual(e.ammo,ENEMY_MAGAZINE)

    def test_walk_phase_advances_only_with_actual_ground_motion(self):
        g=arena();before=g.player.walk_distance;g.tick(.04,(1,0))
        self.assertGreater(g.player.walk_distance,before)
        self.assertTrue(g.player.moving)
        before=g.player.walk_distance;g.tick(.04)
        self.assertEqual(g.player.walk_distance,before)
        self.assertFalse(g.player.moving)
        g.player.y=400;g.tick(.04)
        self.assertFalse(g.player.moving)

    def test_death_animation_advances_without_age_or_world_progress(self):
        g=arena();g.die();age=g.age;time=g.world_time
        self.assertFalse(g.death_finished)
        for _ in range(45):g.tick(.02)
        self.assertTrue(g.death_finished)
        self.assertFalse(g.player.alive)
        self.assertEqual((g.age,g.world_time),(age,time))

    def test_enemy_death_motion_freezes_with_four_d_world(self):
        g=arena();g.set_mode(4);enemy=g.enemies[0];g.kill(enemy)
        for _ in range(20):g.tick(.02)
        self.assertEqual(enemy.death_elapsed,0)
        g.tick(.04,(1,0))
        self.assertGreater(enemy.death_elapsed,0)

    def test_enemy_reload_clock_freezes_in_four_d(self):
        g=arena();g.grace=0;e=g.enemies[0];e.reload_left=1;g.set_mode(4)
        g.tick(.05);self.assertEqual(e.reload_left,1)
        g.tick(.05,(1,0));self.assertLess(e.reload_left,1)
