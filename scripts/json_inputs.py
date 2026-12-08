"""Bounded JSON transport; reading stdin never relaxes reference validation."""
import hashlib
import json
from pathlib import Path
import sys


def read(value, *, repo=None):
    if value == '-':
        raw = sys.stdin.read(1024 * 1024 + 1)
        original = raw.encode()
        reference = {'source': 'stdin'}
    else:
        from scripts.path_guard import repo_file
        path = repo_file(repo, value) if repo is not None else Path(value)
        if path.stat().st_size > 1024 * 1024:
            raise ValueError('JSON_INPUT_TOO_LARGE')
        original = path.read_bytes()
        raw = original.decode('utf-8-sig')
        reference = {'path': path.relative_to(repo.resolve()).as_posix() if repo is not None else str(path)}
    if len(raw.encode()) > 1024 * 1024:
        raise ValueError('JSON_INPUT_TOO_LARGE')
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeError):
        raise ValueError('JSON_INPUT_INVALID: expected nonempty JSON') from None
    return body, {**reference, 'sha256': hashlib.sha256(original).hexdigest()}
