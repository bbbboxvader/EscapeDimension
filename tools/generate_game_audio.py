"""Synthesize the original Escape Dimension score and new sound cues."""

import argparse
from pathlib import Path
import subprocess
import wave

import numpy as np

RATE = 22050
TAU = 2 * np.pi
RNG = np.random.default_rng(61012)
DESTINATION = Path(__file__).resolve().parents[1] / "assets" / "audio"


def time_axis(seconds):
    return np.arange(round(seconds * RATE)) / RATE


def sweep(low, high, seconds, decay=4):
    t = time_axis(seconds)
    phase = TAU * (low * t + (high - low) * t * t / (2 * seconds))
    return (.8 * np.sin(phase) + .2 * np.sin(2 * phase)) * np.exp(-decay * t / seconds)


def noise(seconds, smoothing, decay=4):
    t = time_axis(seconds)
    white = RNG.normal(0, 1, len(t))
    if smoothing > 1:
        kernel = np.hanning(2 * smoothing + 1)
        white = np.convolve(white, kernel / kernel.sum(), mode="same")
    return white * np.exp(-decay * t / seconds)


def mix(out, sample, start=0, gain=1):
    first = round(start * RATE)
    take = min(len(sample), len(out) - first)
    if take > 0:
        out[first:first + take] += sample[:take] * gain


def sequence(seconds, notes):
    out = np.zeros(len(time_axis(seconds)))
    for start, low, high, length, gain in notes:
        mix(out, sweep(low, high, length), start, gain)
    return out


def soft_edges(samples, attack=.004, release=.025):
    t = np.arange(len(samples)) / RATE
    envelope = np.minimum(1, t / attack) * np.clip((t[-1] - t) / release, 0, 1)
    return samples * (envelope if samples.ndim == 1 else envelope[:, None])


def pcm(samples, peak):
    normalized = samples / max(1e-9, np.max(np.abs(samples)))
    return (normalized * (32767 * peak)).astype("<i2").tobytes()


def save_wave(path, samples, peak=.76):
    with wave.open(str(path), "wb") as output:
        output.setparams((1 if samples.ndim == 1 else 2, 2, RATE, 0, "NONE", "not compressed"))
        output.writeframes(pcm(samples, peak))


def make_effects():
    cues = {
        "menu_move": sweep(800, 650, .071, 5),
        "menu_confirm": sequence(.19, [(0, 414, 440, .12, 1), (.05, 620, 660, .14, .72)]),
        "step_metal": .34 * sweep(158, 71, .15, 6) + .7 * noise(.15, 2, 7)
        + .1 * sweep(1370, 1220, .15, 9),
        "step_floor": .45 * sweep(108, 55, .127, 7) + 1.1 * noise(.127, 11, 6),
        "land": .58 * sweep(110, 45, .24, 5) + 1.3 * noise(.24, 13, 6),
        "jump": .3 * sweep(85, 225, .18, 3) + .85 * noise(.18, 7),
        "spring": sweep(132, 415, .26, 3) + .25 * sweep(350, 870, .26, 5),
        "roll": .24 * sweep(104, 48, .31) + 1.7 * noise(.31, 15, 3),
        "fall": sweep(560, 70, .61, 2) + 1.3 * noise(.61, 9, 2),
        "knife_pickup": sequence(.23, [(0, 1850, 1300, .13, 1), (.075, 1030, 890, .15, .8)]),
        "knife_throw": .34 * sweep(1700, 620, .255, 2.7) + .95 * noise(.255, 3, 3),
        "swing": .74 * noise(.21, 4, 2) + .19 * sweep(330, 920, .21, 2),
        "recall": soft_edges(sweep(460, 1370, .27, .7) + .55 * noise(.27, 4, 1), .16, .04),
        "hurt": .67 * sweep(147, 55, .32, 2.6) + .55 * noise(.32, 7),
        "kill": .54 * sweep(187, 75, .21, 5) + .55 * noise(.21, 6, 6),
        "assassin": .65 * sweep(159, 47, .37) + .52 * noise(.37, 10),
        "gate_open": sequence(.54, [(0, 120, 60, .26, 1), (.14, 82, 155, .28, .9),
                                    (.36, 408, 260, .18, .55)]) + .8 * noise(.54, 9),
        "dimension_2": sequence(.37, [(0, 480, 245, .31, .72), (.09, 185, 85, .28, 1)]),
        "dimension_3": sequence(.42, [(0, 180, 414, .32, .85), (.075, 415, 630, .345, .62)]),
        "dimension_4": sequence(.66, [(0, 290, 990, .27, .62), (.21, 276, 550, .45, 1),
                                      (.29, 449, 552, .37, .65)]),
        "rotate": sequence(.48, [(0, 102, 63, .19, 1), (.10, 176, 293, .2, .75),
                                 (.27, 125, 56, .21, .96)]) + .65 * noise(.48, 8),
        "rewind": sequence(.76, [(0, 1130, 810, .24, .58), (.11, 910, 530, .27, .74),
                                 (.23, 655, 335, .30, .88), (.35, 370, 114, .41, 1)]),
        "boss_shift_warning": sequence(.63, [(0, 197, 202, .21, .74), (.23, 226, 239, .21, .87),
                                             (.43, 288, 330, .20, 1)]),
        "laser_charge": sequence(.54, [(0, 678, 704, .13, .75), (.145, 741, 776, .13, .83),
                                       (.285, 807, 1010, .255, 1)]),
        "laser_fire": sweep(720, 122, .45, 3.7) + .83 * noise(.45, 6, 5),
    }
    return cues


def hz(note):
    return 440 * 2 ** ((note - 69) / 12)


def pad(note, seconds):
    t = time_axis(seconds)
    phase = TAU * hz(note) * t
    signal = (.56 * np.sin(phase) + .21 * np.sin(phase * 1.002)
              + .12 * np.sin(2.005 * phase) + .04 * np.sin(3 * phase))
    return soft_edges(signal * (.84 + .16 * np.sin(TAU * .19 * t)), 1.4, 2.35)


def bell(note, seconds):
    t = time_axis(seconds)
    phase = TAU * hz(note) * t
    signal = np.sin(phase + .73 * np.sin(phase * 2.003) * np.exp(-t * 2))
    return soft_edges(signal * np.exp(-t * 1.65), .019, .32)


def stereo_add(track, sample, start, gain, pan):
    # Fold tails back to the start so a sustained pad can cross the loop point.
    offset = round(start * RATE) % len(track)
    stereo = sample[:, None] * (np.sqrt((1 - pan) / 2), np.sqrt((1 + pan) / 2))
    end_count = min(len(stereo), len(track) - offset)
    track[offset:offset + end_count] += stereo[:end_count] * gain
    track[:len(stereo) - end_count] += stereo[end_count:] * gain


def score(scene):
    bar = {"lobby": 4.4, "facility": 4.0, "boss": 2.5}[scene]
    chords = {
        "lobby": [(38, 50, 57, 64), (34, 53, 57, 62), (41, 53, 60, 64), (36, 52, 55, 62)],
        "facility": [(33, 45, 52, 59), (33, 45, 53, 57), (29, 41, 48, 55), (31, 43, 50, 57)],
        "boss": [(38, 50, 57, 65), (36, 48, 55, 62), (34, 46, 53, 60), (37, 49, 56, 64)],
    }[scene]
    track = np.zeros((len(time_axis(bar * 8)), 2))
    for measure in range(8):
        start = measure * bar
        root, fifth, color, top = chords[measure // 2]
        if measure % 2 == 0:
            for note, gain, pan in ((root, .26, 0), (fifth, .13, -.32),
                                    (color, .11, .34), (top, .067, .2)):
                stereo_add(track, pad(note, bar * 2 + 1.6), start - .75, gain, pan)

        if scene == "boss":
            for beat in (0, 1.5, 2, 3.25):
                offset = start + beat * bar / 4
                accent = 1 if beat in (0, 2) else .61
                kick = .34 * sweep(115, 38, .28, 4.6) + .36 * noise(.28, 12, 6)
                stereo_add(track, soft_edges(kick), offset, accent, 0)
                stereo_add(track, bell(root, .35), offset, .14 * accent, 0)
            for beat, note in ((.5, fifth + 12), (1.75, top), (2.75, color + 12)):
                stereo_add(track, bell(note, .62), start + bar * beat / 4, .08, .26)
            stereo_add(track, soft_edges(noise(.15, 3, 5)), start + bar * .75, .36, -.26)
        elif scene == "lobby":
            for fraction, note, pan in ((.12, color + 12, -.29), (.51, top, .35),
                                        (.81, color if measure % 2 else fifth + 12, .12)):
                offset = start + bar * fraction
                tone = bell(note, 2.7)
                stereo_add(track, tone, offset, .115, pan)
                stereo_add(track, tone, offset + .24, .026, -pan)
        else:
            stereo_add(track, bell(top, 2.35), start + .52 + .33 * (measure % 2), .084, -.48)
            hum = .27 * sweep(71, 49, 1.2, 2.6) + 1.5 * noise(1.2, 28, 3)
            stereo_add(track, soft_edges(hum, .08, .12), start + bar * .58, .27, .4)

    # Apply only a very short zero-crossing envelope around the stitched loop.
    return soft_edges(track, .012, .012)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()
    DESTINATION.mkdir(parents=True, exist_ok=True)
    for name, cue in make_effects().items():
        save_wave(DESTINATION / (name + ".wav"), soft_edges(cue))
    for scene in ("lobby", "facility", "boss"):
        subprocess.run([
            args.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "s16le", "-ar", str(RATE), "-ac", "2", "-i", "pipe:0",
            "-c:a", "libvorbis", "-q:a", "5", str(DESTINATION / (scene + ".ogg")),
        ], input=pcm(score(scene), .68), check=True)


if __name__ == "__main__":
    main()
