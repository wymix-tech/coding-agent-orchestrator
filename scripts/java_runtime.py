"""Observe the Java runtime on PATH for project-baseline diagnostics."""
import re
import subprocess


def major(value):
    if not isinstance(value, str):
        return None
    match = re.search(r'(?<!\d)(1\.)?(\d+)(?:\.\d+)*', value)
    return str(int(match[2])) if match else None


def observe(repo, context, scopes):
    selected = []
    for name in scopes:
        scope = (context.get('scopes') or {}).get(name) or {}
        language = ((scope.get('technology') or {}).get('language') or {}).get('value', '')
        if 'java' not in str(language).casefold():
            continue
        versions = scope.get('versions') or {}
        expected = versions.get('language') or versions.get('runtime') or versions.get('java')
        selected.append((name, major(str(expected)) if expected else None))
    if not selected:
        return None
    expected = sorted({value for _, value in selected if value})
    if len(expected) > 1:
        return {'status': 'conflict', 'scopes': [name for name, _ in selected], 'expected_majors': expected,
                'next': 'Resolve conflicting accepted Java versions by scope before comparing runtimes.'}
    try:
        result = subprocess.run(['java', '-version'], cwd=repo, capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {'status': 'unavailable', 'scopes': [name for name, _ in selected],
                'expected_major': expected[0] if expected else None, 'reason': str(exc),
                'next': 'Install or select the project Java runtime, then rerun the project baseline check.'}
    text = (result.stdout or '') + '\n' + (result.stderr or '')
    match = re.search(r'(?i)(?:openjdk|java) version\s+["\']?([^"\'\s]+)', text)
    actual = major(match[1]) if match else None
    expected_major = expected[0] if expected else None
    status = ('unavailable' if result.returncode or not actual else
              'observed' if not expected_major else 'match' if expected_major == actual else 'mismatch')
    next_step = ('Select the accepted JDK or configure an explicit Maven/Gradle toolchain; rerun the baseline check. CAO does not switch runtimes.'
                 if status == 'mismatch' else
                 'This records `java -version` from PATH; Maven/Gradle toolchains may select a different runtime. Confirm the runner runtime in its test output.'
                 if status in {'match', 'observed'} else
                 'Install/select Java and rerun the project baseline check.')
    return {'status': status, 'scopes': [name for name, _ in selected], 'expected_major': expected_major,
            'actual_major': actual, 'command': 'java -version', 'source': 'PATH runtime probe', 'next': next_step}
