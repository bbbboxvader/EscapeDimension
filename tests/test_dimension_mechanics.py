import unittest

from core import Actor, Game, Grenade, ROLL_DURATION, ROLL_SPEED
from hazards import Seam


class DimensionMechanicsTests(unittest.TestCase):
    def test_roll_uses_screen_direction_avoids_damage_and_respects_cooldown(self):
        game=Game();game.start();game.set_mode(3)
        game.grace=0
        game.obstacles=[];game.crates=[];game.seams=[]
        game.player.x,game.player.y=350,400
        self.assertTrue(game.start_roll((0,1)))
        self.assertFalse(game.hurt_player())
        self.assertFalse(game.start_roll((1,0)))
        for _ in range(6):game.tick(.04)
        self.assertAlmostEqual(game.player.y,400+ROLL_SPEED*ROLL_DURATION)
        self.assertTrue(game.hurt_player())
        for _ in range(15):game.tick(.05)
        self.assertTrue(game.start_roll((-1,0)))

    def test_roll_cannot_cross_pit_or_locked_gate(self):
        game=Game();game.room_index=2;game.load_room()
        game.enemies=[]
        game.player.x=620
        self.assertTrue(game.start_roll((1,0)))
        for _ in range(6):game.tick(.04)
        self.assertLess(game.player.x,game.gravity_lock.gate[0])
        self.assertFalse(game.gravity_lock.passed)
        game.seams=[Seam((540,154,756,550))]
        game.player.x=490
        for _ in range(16):game.tick(.05)
        self.assertTrue(game.start_roll((1,0)))
        for _ in range(6):game.tick(.04)
        # 3D chasms are no longer walls: rolling over the edge is a fatal fall.
        self.assertEqual(game.state,'dead');self.assertEqual(game.death_cause,'pit')

    def test_gravity_lock_needs_2d_and_rewinds_weight_smoothly(self):
        game=Game()
        game.room_index=2
        game.load_room()
        game.enemies=[]
        lock=game.gravity_lock
        game.player.x=680
        for _ in range(45):
            game.tick(.05,(1,0))
        self.assertLess(game.player.x,lock.gate[0])
        self.assertEqual(lock.weight,lock.home)
        self.assertFalse(game.next_room())
        game.set_mode(2)
        for _ in range(25):
            game.tick(.05)
        self.assertEqual(lock.weight,lock.plate)
        self.assertTrue(lock.opened)
        self.assertFalse(game.next_room())
        game.set_mode(3)
        self.assertFalse(lock.opened)
        game.tick(.05)
        self.assertGreater(lock.travel,0)
        self.assertLess(lock.travel,1)
        for _ in range(20):
            game.tick(.05)
        self.assertEqual(lock.weight,lock.home)
        game.set_mode(2)
        for _ in range(50):
            game.tick(.05,(1,0))
        self.assertTrue(lock.passed)
        self.assertTrue(game.next_room())

    def test_seam_blocks_movement_in_both_modes_until_2d_wall_breaks(self):
        game=Game();game.start()
        game.set_mode(3);game.enemies=[]
        game.seams=[Seam((560,154,780,500))]
        game.obstacles=[];game.crates=[]
        game.player.x=520
        self.assertFalse(game.jump())
        game.explode(Grenade(540,195,0,0))
        self.assertFalse(game.seams[0].broken)
        # Walking into the 3D chasm is a fatal fall (checked on a copy of the room).
        import copy
        fall=copy.deepcopy(game)
        for _ in range(10):fall.tick(.05,(1,0))
        self.assertEqual(fall.state,'dead');self.assertEqual(fall.death_cause,'pit')
        self.assertLess(fall.player.x,780)
        self.assertFalse(game.safe_position(665,220))
        game.set_mode(2)
        game.throw_knife((700,200))
        for _ in range(3):game.tick(.05)
        self.assertTrue(game.seams[0].broken)
        for _ in range(10):game.tick(.05,(1,0))
        self.assertFalse(game.set_mode(3))
        for _ in range(20):game.tick(.05,(1,0))
        self.assertGreater(game.player.x,780)
        self.assertTrue(game.set_mode(3))
        self.assertFalse(game.safe_position(665,220))

    def test_placing_knife_in_3d_drops_it_for_lethal_or_partial_damage(self):
        for height,expected_hp in [(23,1),(125,0)]:
            with self.subTest(height=height):
                game=Game();game.start();game.set_mode(3)
                game.crates=[];game.obstacles=[]
                game.player.x,game.player.y=645,265
                victim=Actor(700,176,'sentry',timer=100)
                game.enemies=[victim]
                self.assertTrue(game.place_knife((700,233+height)))
                for _ in range(10):game.tick(.02)
                self.assertEqual(victim.hp,2)
                game.set_mode(2)
                for _ in range(40):game.tick(.02)
                self.assertEqual(victim.hp,expected_hp)

    def test_midboss_turns_square_then_switches_both_ways_with_cooldown(self):
        game=Game();game.room_index=5;game.load_room()
        self.assertEqual(game.right-game.left,game.top-game.bottom)
        boss=next(e for e in game.enemies if e.kind=='midboss')
        game.enemies=[boss]
        game.obstacles=[];game.crates=[];game.grace=0
        game.player.x,game.player.y=boss.x-260,boss.y
        game.player.hp=game.player.max_hp
        boss.timer=100
        game.boss_shift_left=.1
        for _ in range(3):game.tick(.05)
        self.assertEqual(game.boss_shift,('turn',1))
        self.assertEqual(game.view_turn,0)
        for _ in range(25):game.tick(.05)
        self.assertEqual(game.view_turn,1)
        self.assertGreater(game.boss_shift_left,6)
        for _ in range(30):game.tick(.05)
        self.assertEqual((game.view_turn,game.mode),(1,3))
        game.boss_shift_left=.1
        for _ in range(26):game.tick(.05)
        self.assertEqual(game.mode,2)
        game.obstacles=[(600,154,645,1178)]
        game.player.x,game.player.y=550,420
        boss.x,boss.y=745,420
        game.boss_shift_left=.1
        for _ in range(26):game.tick(.05)
        self.assertEqual(game.mode,3)
