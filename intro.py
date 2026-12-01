"""Play a packaged cutscene with the same SDL renderer as gameplay."""
import json

import pico2d as p


class IntroPlayer:
    def __init__(self, directory):
        self.directory = directory
        spec = json.loads((directory/'frames.json').read_text(encoding='utf-8'))
        self.fps, self.frames = spec['fps'], spec['frames']
        self.tile_width = spec.get('tile_width') or spec['tile']
        self.tile_height = spec.get('tile_height') or spec['tile']
        self.columns, self.rows = spec['columns'], spec['rows']
        self.audio_name = spec.get('audio', 'intro.ogg')
        self.duration = self.frames/self.fps
        self.elapsed = 0.
        self.active = False
        self.sheet = None
        self.sheet_number = -1
        self.music = None

    def start(self, audio, volume=58):
        self.stop()
        self.elapsed = 0.
        self.load_sheet(0)
        if audio:
            self.music = p.load_music(str(self.directory/self.audio_name))
            self.music.set_volume(volume)
            self.music.play(0)
        self.active = True

    def stop(self):
        if self.music:
            self.music.stop()
            self.music = None
        self.active = False
        self.sheet = None
        self.sheet_number = -1

    def load_sheet(self, number):
        if number != self.sheet_number:
            self.sheet = p.load_image(str(self.directory/f'sheet-{number:02d}.jpg'))
            self.sheet_number = number

    def draw(self, x, y, width, height=None):
        index = min(self.frames-1, int(self.elapsed*self.fps))
        page, frame = divmod(index, self.columns*self.rows)
        row, col = divmod(frame, self.columns)
        self.load_sheet(page)
        self.sheet.clip_draw(col*self.tile_width, (self.rows-1-row)*self.tile_height,
                             self.tile_width, self.tile_height, x, y, width,
                             width if height is None else height)
