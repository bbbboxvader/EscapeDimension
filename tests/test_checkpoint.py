import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from checkpoint import Checkpoint, CheckpointStore
from core import Game


class CheckpointTests(unittest.TestCase):
    def test_chapter_entry_restores_progress_in_a_new_game_instance(self):
        game=Game()
        game.room_index,game.age=7,27
        game.grenade_stock,game.knife_owned=3,False
        game.elapsed,game.total_deaths,game.kills,game.knife_throws=152.5,2,19,13
        game.load_room()
        checkpoint=Checkpoint.capture(game)
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'save'/'checkpoint.json'
            CheckpointStore(path,len(game.levels)).write(checkpoint)
            resumed=Game()
            loaded=CheckpointStore(path,len(resumed.levels)).read()
            self.assertEqual(loaded,checkpoint)
            loaded.restore(resumed)
            self.assertEqual((resumed.room_index,resumed.age,resumed.elapsed),(7,27,152.5))
            self.assertEqual((resumed.awakened,resumed.grenade_stock,resumed.knife_owned),(True,3,False))
            self.assertEqual((resumed.total_deaths,resumed.kills,resumed.knife_throws),(2,19,13))
            self.assertEqual(len(resumed.knives),1)
            self.assertEqual(resumed.state,'playing')

    def test_missing_corrupt_or_unsupported_save_disables_continue(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'checkpoint.json'
            store=CheckpointStore(path,12)
            self.assertIsNone(store.read())
            for content in ('{broken', '{"version": 3, "checkpoint": {}}', 'null'):
                path.write_text(content,encoding='utf-8')
                self.assertIsNone(store.read())
            game=Game();game.start()
            store.write(Checkpoint.capture(game))
            body=json.loads(path.read_text(encoding='utf-8'))
            body['checkpoint']['chapter']=12
            path.write_text(json.dumps(body),encoding='utf-8')
            self.assertIsNone(store.read())
