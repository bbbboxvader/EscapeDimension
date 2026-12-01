"""Versioned chapter-entry checkpoints for continuing a campaign."""
from dataclasses import asdict, dataclass
import json
from math import isfinite
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from core import MAX_GRENADES


@dataclass(frozen=True)
class Checkpoint:
    chapter: int
    age: int
    awakened: bool
    grenades: int
    knife_owned: bool
    streak: int
    total_deaths: int
    kills: int
    knife_throws: int
    elapsed: float

    @classmethod
    def capture(cls, game):
        return cls(game.room_index, game.age, game.awakened, game.entry_grenades,
                   game.entry_knife, game.streak, game.total_deaths, game.kills,
                   game.knife_throws, game.elapsed)

    def restore(self, game):
        game.room_index = self.chapter
        game.age, game.awakened = self.age, self.awakened
        game.grenade_stock, game.knife_owned = self.grenades, self.knife_owned
        game.streak, game.total_deaths = self.streak, self.total_deaths
        game.kills, game.knife_throws = self.kills, self.knife_throws
        game.elapsed, game.last_age_cost = self.elapsed, 0
        game.load_room()

    def valid(self, levels):
        whole = (self.chapter, self.age, self.grenades, self.streak,
                 self.total_deaths, self.kills, self.knife_throws)
        return (all(type(value) is int and value >= 0 for value in whole)
                and self.chapter < levels and 20 <= self.age < 40
                and self.grenades <= MAX_GRENADES and self.streak <= 5
                and type(self.awakened) is bool and type(self.knife_owned) is bool
                and type(self.elapsed) in (int, float) and isfinite(self.elapsed)
                and self.elapsed >= 0)


class CheckpointStore:
    def __init__(self, path: Path | None, levels: int):
        self.path = path
        self.levels = levels
        self.memory = None

    def read(self):
        if self.path is None:
            return self.memory
        try:
            record = json.loads(self.path.read_text(encoding='utf-8'))
            if type(record['version']) is not int or record['version'] != 1:
                return None
            checkpoint = Checkpoint(**record['checkpoint'])
            return checkpoint if checkpoint.valid(self.levels) else None
        except (OSError, UnicodeError, ValueError, KeyError, TypeError, OverflowError):
            return None

    def write(self, checkpoint):
        if not checkpoint.valid(self.levels):
            raise ValueError('Invalid campaign checkpoint')
        if self.path is None:
            self.memory = checkpoint
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.path.parent,
                                    prefix='checkpoint-', suffix='.tmp', delete=False) as file:
                temporary = Path(file.name)
                json.dump({'version': 1, 'checkpoint': asdict(checkpoint)}, file)
                file.flush()
                os.fsync(file.fileno())
            temporary.replace(self.path)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)
