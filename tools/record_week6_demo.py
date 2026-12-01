"""Record a repeatable gameplay demonstration from the actual SDL framebuffer."""
import argparse
from array import array
import ctypes
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pico2d as p
import pico2d.pico2d as api
from sdl2 import SDL_PIXELFORMAT_ARGB8888, SDL_RenderReadPixels
from main import App, ASSETS, HEIGHT, WIDTH

FPS = 24
SAMPLE_RATE = 22050


def record(app, encoder):
    pixels = (ctypes.c_ubyte * (WIDTH * HEIGHT * 4))()
    sound_cues = []
    frame_index = 0

    def capture(seconds, caption=None, update=None):
        nonlocal frame_index
        for frame in range(round(seconds * FPS)):
            if update:
                update(frame)
            for event in app.game.events:
                sound_cues.append((frame_index / FPS, event))
            app.game.events.clear()
            app.ui_time += 1 / FPS
            app.draw()
            if caption:
                app.rect(770, 727, 1206, 776, (11, 27, 42), True, 235)
                app.text(caption, 789, 751, 18, (223, 242, 245))
            if SDL_RenderReadPixels(api.renderer, None, SDL_PIXELFORMAT_ARGB8888,
                                    pixels, WIDTH * 4) != 0:
                raise RuntimeError("Could not read the SDL framebuffer")
            encoder.stdin.write(memoryview(pixels).cast("B"))
            frame_index += 1

    def chapter(index, x, y):
        app.game.room_index = index
        app.game.load_room()
        app.game.player.x, app.game.player.y = x, y
        app.follow_camera()

    def tick(move=(0, 0), target=(900, 285)):
        app.follow_camera()
        app.mouse = app.camera.to_screen(*target)
        for _ in range(2):
            app.game.tick(.5 / FPS, move, target)

    g = app.game
    capture(2.25)
    app.start_game()
    chapter(0, 625, 270)
    g.set_mode(3)

    def stealth(frame):
        if frame == 12:
            g.start_roll((1, 0))
        if frame == 32:
            g.throw_knife((865, 200))
        tick((.7, 0) if 16 < frame < 34 else (0, 0), (865, 200))

    capture(3.5, 'Shift 구르기 · 우클릭 칼 투척', stealth)
    chapter(2, 600, 176)

    def lock(frame):
        if frame == 19:
            g.set_mode(2)
        if frame == 76:
            g.set_mode(3)
        tick((1, 0) if 39 <= frame < 70 else (0, 0), (752, 365))

    capture(4.5, '2D 중력이 격리문을 엽니다', lock)
    chapter(9, 240, 250)
    g.set_mode(3)

    def rewind(frame):
        if frame == 43:
            g.set_mode(4)
        if frame == 51:
            g.select_rewind(2)
        if frame == 73:
            g.rewind()
        tick((1, .35) if frame < 43 else (0, 0), (718, 369))

    capture(3.75, '4D 시간 정지와 과거 위치 이동', rewind)
    chapter(5, 580, 176)
    g.boss_shift_left = 1.0

    def boss(frame):
        tick((.35, 0) if frame < 20 else (0, 0), (870, 235))

    capture(4.5, '6챕터 · 정사각형 회전 격리실', boss)
    return frame_index / FPS, sound_cues


def write_soundtrack(path, seconds, cues):
    effects = {}
    mixed = [0] * round(seconds * SAMPLE_RATE)
    for start, event in cues:
        key = 'throw' if event in ('swing', 'roll') else event
        if key not in effects:
            audio = ASSETS / (key + '.wav')
            effects[key] = array('h')
            if audio.is_file():
                with wave.open(str(audio)) as wav:
                    effects[key].frombytes(wav.readframes(wav.getnframes()))
        index = round(start * SAMPLE_RATE)
        for offset, sample in enumerate(effects[key][:len(mixed) - index]):
            mixed[index + offset] += int(sample * .47)
    with wave.open(str(path), 'wb') as wav:
        wav.setparams((1, 2, SAMPLE_RATE, 0, 'NONE', 'not compressed'))
        wav.writeframes(array('h', (max(-32768, min(32767, x)) for x in mixed)).tobytes())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--ffmpeg', default='ffmpeg')
    parser.add_argument('--output', type=Path, default=ROOT / 'docs' / 'week-06-gameplay.mp4')
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    app = App(argparse.Namespace(smoke=True, smoke_scene='title', smoke_room=1, capture=None))
    try:
        with TemporaryDirectory(prefix='escape-demo-') as temp:
            video, sound = Path(temp) / 'video.mp4', Path(temp) / 'effects.wav'
            command = [args.ffmpeg, '-hide_banner', '-loglevel', 'error', '-f', 'rawvideo',
                       '-pixel_format', 'bgra', '-video_size', f'{WIDTH}x{HEIGHT}',
                       '-framerate', str(FPS), '-i', '-', '-an', '-c:v', 'libx264',
                       '-pix_fmt', 'yuv420p', '-preset', 'fast', '-crf', '20', str(video)]
            with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
                try:
                    seconds, cues = record(app, encoder)
                finally:
                    encoder.stdin.close()
                if encoder.wait():
                    raise RuntimeError('FFmpeg did not encode the gameplay')
            write_soundtrack(sound, seconds, cues)
            subprocess.run([args.ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', '-i', str(video),
                            '-i', str(sound), '-c:v', 'copy', '-c:a', 'aac', '-movflags', '+faststart',
                            str(args.output)], check=True)
    finally:
        p.close_canvas()


if __name__ == '__main__':
    main()
