"""Verify the exact frozen v4.1 release, without importing or modifying it."""
import argparse
import hashlib
import json
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument('engine_root', type=Path, help='Directory containing neura_ai/ and Data_Pack/')
a = p.parse_args()
lock = json.loads(Path(__file__).with_name('ENGINE_LOCK.json').read_text())
errors = []
for name, expected in lock['sha256'].items():
    path = a.engine_root / name
    if not path.is_file():
        errors.append(f'MISSING {name}')
    elif hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        errors.append(f'CHANGED {name}')
actual = {str(p.relative_to(a.engine_root)) for p in (a.engine_root / 'neura_ai').rglob('*.py')}
expected_py = {n for n in lock['sha256'] if n.startswith('neura_ai/')}
errors.extend(f'UNEXPECTED SOURCE {n}' for n in sorted(actual - expected_py))
print(json.dumps({'release': lock['release'], 'locked_files': len(lock['sha256']), 'passed': not errors, 'errors': errors}, indent=2))
raise SystemExit(bool(errors))
