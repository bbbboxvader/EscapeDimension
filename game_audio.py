"""Mix context-sensitive music and gameplay cues through pico2d."""
import pico2d as p
from sdl2.sdlmixer import Mix_AllocateChannels, Mix_HaltChannel


EFFECT_GAIN = {
    "shot": 29, "enemy_shot": 24, "machinegun": 20, "reload": 24,
    "hit": 22, "hurt": 37, "kill": 30, "death": 35, "assassin": 29,
    "pickup": 24, "throw": 22, "grenade": 24, "explosion": 38,
    "glass_hit": 23, "glass_break": 36, "laser_charge": 34, "laser_fire": 29,
    "clear": 34, "win": 38, "boss_shift_warning": 32, "gate_open": 30,
    "dimension_2": 32, "dimension_3": 32, "dimension_4": 35,
    "rewind": 39, "rotate": 32,
    "jump": 23, "land": 23, "step_metal": 15, "step_floor": 16,
    "roll": 23, "spring": 26, "fall": 32,
    "knife_pickup": 26, "knife_throw": 25, "swing": 28, "recall": 28,
    "menu_move": 16, "menu_confirm": 21,
}
MUSIC_GAIN = {"lobby": 25, "facility": 20, "boss": 25}
MIN_GAP = {"laser_fire": .09, "laser_charge": .1, "machinegun": .052, "menu_move": .075}


class GameAudio:
    def __init__(self, assets, enabled):
        self.enabled = enabled
        self.directory = assets / "audio"
        self.effects = {}
        self.last_played = {}
        self.music = None
        self.track = None
        self.gain = None
        self.muted = False
        if enabled:
            Mix_AllocateChannels(24)
            for name, volume in EFFECT_GAIN.items():
                path = self.directory / (name + ".wav")
                if not path.is_file():
                    path = assets / path.name
                sound = p.load_wav(str(path))
                sound.set_volume(volume)
                self.effects[name] = sound

    def set_muted(self, muted):
        self.muted = muted
        if muted and self.enabled:
            Mix_HaltChannel(-1)
            if self.music:
                self.set_gain(0)

    def effect(self, name, now):
        if self.muted or name not in self.effects:
            return
        if now - self.last_played.get(name, float("-inf")) < MIN_GAP.get(name, 0):
            return
        self.effects[name].play()
        self.last_played[name] = now

    def set_gain(self, gain):
        if self.music and self.gain != gain:
            self.music.set_volume(gain)
            self.gain = gain

    def suspend(self):
        # SDL_mixer shares its music channel with the intro and ending.
        if self.music:
            self.music.stop()
            self.music = None
        self.track = self.gain = None
        if self.enabled:
            Mix_HaltChannel(-1)

    def close(self):
        self.suspend()
        self.effects.clear()

    def update(self, game, now, *, cinematic, quiet):
        if not self.enabled or cinematic:
            return
        if game.state == "title":
            track = "lobby"
        elif game.state in ("playing", "dead"):
            track = "boss" if game.room_index in (5, 11) and not game.clear else "facility"
        else:
            track = None

        if track != self.track:
            if self.music:
                self.music.stop()
                self.music = None
            self.track, self.gain = track, None
            if track:
                self.music = p.load_music(str(self.directory / (track + ".ogg")))
                self.set_gain(0)
                self.music.repeat_play()
        if track:
            gain = MUSIC_GAIN[track]
            if self.muted:
                gain = 0
            elif game.state == "playing" and game.mode == 4 and game.time_frozen:
                gain = 4
            elif quiet or game.state == "dead":
                gain //= 2
            self.set_gain(gain)

        events = dict.fromkeys(game.events)
        for event in events:
            if event == "hit" and events.keys() & {"kill", "hurt", "assassin"}:
                continue
            if event == "switch":
                if "rewind" not in events:
                    self.effect(f"dimension_{game.mode}", now)
            else:
                self.effect(event, now)
