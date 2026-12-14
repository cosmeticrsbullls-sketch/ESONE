"""Run the existing browser-behavior fixtures with fail-fast subprocess handling."""
from pathlib import Path
import subprocess

if __name__ == '__main__':
    root = Path(__file__).resolve().parent.parent
    files = sorted((root / 'tests').glob('*.cjs'))
    for filename in files:
        subprocess.run(['node', str(filename)], cwd=root, check=True)
    print(f'JavaScript behavior suites passed: {len(files)}')
