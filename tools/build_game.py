"""Build a standalone Windows game using the current Python environment."""
import argparse
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--dist', type=Path, default=root,
                    help='Write the executable to a separate folder when an older build is open')
dist = parser.parse_args().dist.resolve()
build = root / 'build'
build.mkdir(exist_ok=True)
command = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--onefile',
           '--windowed', '--name', 'EscapeDimension', '--collect-all', 'pico2d',
           '--collect-all', 'sdl2dll', '--hidden-import', 'sdl2.sdlimage',
           '--hidden-import', 'sdl2.sdlttf', '--hidden-import', 'sdl2.sdlmixer',
           '--add-data', f'{root / "assets"};assets',
           '--add-data', f'{root / "levels.json"};.',
           '--distpath', str(dist), '--workpath', str(build / 'cache'),
           '--specpath', str(build), str(root / 'main.py')]
subprocess.run(command, cwd=root, check=True)
print(f'Built: {dist / "EscapeDimension.exe"}')
