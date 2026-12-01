"""Pack the original intro video into SDL-readable image sheets and audio."""
import argparse
import json
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('video', type=Path)
    parser.add_argument('--ffmpeg', default='ffmpeg')
    parser.add_argument('--output', type=Path,
                        default=Path(__file__).resolve().parents[1]/'assets'/'intro')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    source = [args.ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', '-i', str(args.video)]
    fps, tile, columns, rows = 15, 384, 4, 4
    count = subprocess.check_output([
        *source, '-map', '0:v:0', '-vf', f'fps={fps},scale=64:64', '-f', 'framemd5', '-',
    ], text=True)
    frames = sum(line[:1].isdigit() for line in count.splitlines())
    if frames < 1:
        raise ValueError('No video frames to pack')
    subprocess.run([
        *source, '-map', '0:v:0', '-vf',
        f'fps={fps},scale={tile}:{tile}:flags=lanczos,tile={columns}x{rows}:nb_frames={columns*rows}',
        '-q:v', '4', '-start_number', '0', str(args.output/'sheet-%02d.jpg'),
    ], check=True)
    subprocess.run([
        *source, '-map', '0:a:0', '-c:a', 'libvorbis', '-q:a', '4', str(args.output/'intro.ogg'),
    ], check=True)
    meta = dict(fps=fps, tile=tile, columns=columns, rows=rows, frames=frames)
    (args.output/'frames.json').write_text(json.dumps(meta, indent=2)+'\n', encoding='utf-8')
    print(f'Packed {frames} frames ({frames/fps:.2f} seconds)')


if __name__ == '__main__':
    main()
