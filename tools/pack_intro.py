"""Pack a cutscene video into SDL-readable image sheets and audio."""
import argparse
import json
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('video', type=Path)
    parser.add_argument('--ffmpeg', default='ffmpeg')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--ending', action='store_true', help='Use 16:9 ending assets')
    args = parser.parse_args()
    if args.output is None:
        args.output=Path(__file__).resolve().parents[1]/'assets'/('ending' if args.ending else 'intro')
    args.output.mkdir(parents=True, exist_ok=True)
    source = [args.ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', '-i', str(args.video)]
    fps, width, height, columns, rows = (12,640,360,4,5) if args.ending else (15,384,384,4,4)
    audio_name='ending.ogg' if args.ending else 'intro.ogg'
    count = subprocess.check_output([
        *source, '-map', '0:v:0', '-vf', f'fps={fps},scale=64:64', '-f', 'framemd5', '-',
    ], text=True)
    frames = sum(line[:1].isdigit() for line in count.splitlines())
    if frames < 1:
        raise ValueError('No video frames to pack')
    subprocess.run([
        *source, '-map', '0:v:0', '-vf',
        f'fps={fps},scale={width}:{height}:flags=lanczos,tile={columns}x{rows}:nb_frames={columns*rows}',
        '-q:v', '4', '-start_number', '0', str(args.output/'sheet-%02d.jpg'),
    ], check=True)
    subprocess.run([
        *source, '-map', '0:a:0', '-c:a', 'libvorbis', '-q:a', '4', str(args.output/audio_name),
    ], check=True)
    meta = dict(fps=fps, columns=columns, rows=rows, frames=frames)
    if args.ending:
        meta.update(tile_width=width,tile_height=height,audio=audio_name)
    else:
        meta['tile']=width
    (args.output/'frames.json').write_text(json.dumps(meta, indent=2)+'\n', encoding='utf-8')
    print(f'Packed {frames} frames ({frames/fps:.2f} seconds)')


if __name__ == '__main__':
    main()
