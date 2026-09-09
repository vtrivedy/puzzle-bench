"""Update SHA-256 inventory of versioned and nonignored repository files."""
import hashlib
from pathlib import Path
import subprocess


def main():
    root = Path(__file__).resolve().parents[1]
    paths = subprocess.check_output(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'], cwd=root)
    lines = []
    for name in sorted(set(paths.decode().split('\0'))):
        if not name or name == 'MANIFEST.sha256':
            continue
        path = root / name
        if not path.is_file():
            continue
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        lines.append(f'{digest}  {name}\n')
    (root / 'MANIFEST.sha256').write_text(''.join(lines))
    print(f'Manifest covers {len(lines)} files')


if __name__ == '__main__':
    main()
