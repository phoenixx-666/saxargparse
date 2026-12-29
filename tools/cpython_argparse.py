#!/usr/bin/env python3
"""Run CPython's own ``test_argparse`` against saxargparse's argparse facade.

The suite (``tests/cpython_argparse/test_argparse.py``) is a pinned, vendored
copy of CPython's ``Lib/test/test_argparse.py`` (PSF License 2.0). It is the
measure of "drop-in": ``import saxargparse as argparse`` should pass the tests
that exercise argparse's public behaviour.

Commands::

    python tools/cpython_argparse.py fetch [--ref 3.15]   # refresh the vendored copy
    python tools/cpython_argparse.py run [--impl sax|stdlib] [--detail]
    python tools/cpython_argparse.py check                # CI gate (see below)
    python tools/cpython_argparse.py update-expected      # rewrite the xfail list

``check`` runs the suite twice, once against the standard library of the
current interpreter (the control) and once against saxargparse. A test counts
as a regression only if saxargparse fails it, the control passes it, and it is
not listed in ``tests/cpython_argparse/expected_failures.txt``. Tests that
begin to pass are reported so the list can be pruned. Needs Python 3.14+ (the
3.15 suite imports the standard library's ``_colorize``).
"""
from __future__ import annotations

import argparse
import collections
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import types
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUITE_DIR = ROOT / 'tests' / 'cpython_argparse'
SUITE = SUITE_DIR / 'test_argparse.py'
EXPECTED = SUITE_DIR / 'expected_failures.txt'
SOURCE_URL = 'https://raw.githubusercontent.com/python/cpython/{ref}/Lib/test/test_argparse.py'
COMMITS_URL = ('https://api.github.com/repos/python/cpython/commits'
               '?path=Lib/test/test_argparse.py&sha={ref}&per_page=1')


# ---------------------------------------------------------------- fetch

def _resolve_commit(ref):
    """Pin ``ref`` to a commit so the vendored copy is reproducible."""
    if re.fullmatch(r'[0-9a-f]{40}', ref):
        return ref
    try:                                    # the commit that last touched the file
        with urllib.request.urlopen(COMMITS_URL.format(ref=ref), timeout=30) as r:
            return json.load(r)[0]['sha']
    except Exception:
        pass
    try:                                    # the branch/tag head (works when the API is rate-limited)
        out = subprocess.run(
            ['git', 'ls-remote', 'https://github.com/python/cpython.git',
             f'refs/heads/{ref}', f'refs/tags/{ref}'],
            capture_output=True, text=True, timeout=60, check=True).stdout.split()
        if out:
            return out[0]
    except Exception:
        pass
    print(f'note: could not resolve {ref!r} to a commit; pinning the ref name itself')
    return ref


def fetch(ref):
    sha = _resolve_commit(ref)
    with urllib.request.urlopen(SOURCE_URL.format(ref=sha), timeout=60) as r:
        body = r.read().decode('utf-8')
    header = (
        '# Vendored from CPython, PSF License 2.0 (see LICENSE-PSF and NOTICE).\n'
        f'# Source: https://github.com/python/cpython/blob/{sha}/Lib/test/test_argparse.py\n'
        '# Do not edit by hand; refresh with: python tools/cpython_argparse.py fetch\n\n')
    SUITE_DIR.mkdir(parents=True, exist_ok=True)
    SUITE.write_text(header + body, encoding='utf-8', newline='\n')
    print(f'wrote {SUITE.relative_to(ROOT)} from {sha}')


# ------------------------------------------------------------ the harness

def _install_test_support_stubs():
    """Minimal in-memory stand-ins for the parts of ``test.support`` used."""
    import functools
    import shutil

    @contextlib.contextmanager
    def captured_stderr():
        old, sys.stderr = sys.stderr, io.StringIO()
        try:
            yield sys.stderr
        finally:
            sys.stderr = old

    class EnvironmentVarGuard:
        def __init__(self):
            self._saved = {}

        def set(self, k, v):
            self._saved.setdefault(k, os.environ.get(k))
            os.environ[k] = v

        __setitem__ = set

        def unset(self, k):
            self._saved.setdefault(k, os.environ.get(k))
            os.environ.pop(k, None)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            for k, v in self._saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def swap_attr(obj, attr, new):
        @contextlib.contextmanager
        def cm():
            old = getattr(obj, attr)
            setattr(obj, attr, new)
            try:
                yield old
            finally:
                setattr(obj, attr, old)
        return cm()

    color_vars = ('PYTHON_COLORS', 'FORCE_COLOR', 'NO_COLOR')

    @contextlib.contextmanager
    def not_colorized():
        import _colorize
        saved = {k: os.environ.pop(k, None) for k in color_vars}
        original = _colorize.can_colorize
        os.environ['NO_COLOR'] = '1'
        _colorize.can_colorize = lambda *a, **k: False
        try:
            yield
        finally:
            _colorize.can_colorize = original
            os.environ.pop('NO_COLOR', None)
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v

    def force_not_colorized(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            with not_colorized():
                return func(*args, **kwargs)
        return wrapper

    def force_not_colorized_test_class(cls):
        original = cls.setUpClass.__func__

        @classmethod
        def setUpClass(klass):
            cm = not_colorized()
            cm.__enter__()
            klass.addClassCleanup(cm.__exit__, None, None, None)
            original(klass)
        cls.setUpClass = setUpClass
        return cls

    def needs_cpython_infrastructure(*args, **kwargs):
        raise unittest.SkipTest('needs CPython test infrastructure (tests the stdlib itself)')

    def identity(f):
        return f

    def mod(name, **attrs):
        m = types.ModuleType(name)
        m.__dict__.update(attrs)
        sys.modules[name] = m
        return m

    os_helper = mod('test.support.os_helper', FS_NONASCII='', TESTFN_UNDECODABLE=None,
                    TESTFN='@test_argparse_tmp',
                    rmtree=lambda p: shutil.rmtree(p, ignore_errors=True),
                    skip_if_dac_override=identity, skip_unless_working_chmod=identity,
                    EnvironmentVarGuard=EnvironmentVarGuard)
    i18n = mod('test.support.i18n_helper',
               TestTranslationsBase=type('TestTranslationsBase', (unittest.TestCase,), {}),
               update_translation_snapshots=lambda *a, **k: None)
    import_helper = mod('test.support.import_helper',
                        ensure_lazy_imports=lambda *a, **k: None,
                        make_legacy_pyc=needs_cpython_infrastructure)
    script_helper = mod('test.support.script_helper', make_script=needs_cpython_infrastructure,
                        make_zip_script=needs_cpython_infrastructure,
                        assert_python_ok=needs_cpython_infrastructure)
    support = mod('test.support', captured_stderr=captured_stderr, os_helper=os_helper,
                  i18n_helper=i18n, import_helper=import_helper, script_helper=script_helper,
                  swap_attr=swap_attr, force_not_colorized=force_not_colorized,
                  force_not_colorized_test_class=force_not_colorized_test_class)
    mod('test', support=support)


def _make_shim(stdlib, fallback_log):
    import saxargparse
    shim = types.ModuleType('argparse')
    for name in dir(stdlib):                          # fallback: the standard library
        setattr(shim, name, getattr(stdlib, name))
    served_by_stdlib = set(dir(stdlib))
    for name in dir(saxargparse):
        if not (name.startswith('__') and name.endswith('__')) and name in served_by_stdlib:
            setattr(shim, name, getattr(saxargparse, name))
            served_by_stdlib.discard(name)
    shim.__file__ = stdlib.__file__
    fallback_log.extend(sorted(n for n in served_by_stdlib if not n.startswith('__')))
    return shim


def _load_suite(impl):
    import argparse as stdlib
    fallback = []
    if impl == 'sax':
        sys.modules['argparse'] = _make_shim(stdlib, fallback)
    _install_test_support_stubs()
    import importlib.util
    spec = importlib.util.spec_from_file_location('test_argparse', SUITE)
    module = importlib.util.module_from_spec(spec)
    sys.modules['test_argparse'] = module
    spec.loader.exec_module(module)
    return module, fallback


def _iter_tests(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _iter_tests(item)
        else:
            yield item


def run_suite(impl, detail=False):
    module, fallback = _load_suite(impl)
    suite = unittest.defaultTestLoader.loadTestsFromModule(module)
    all_ids = [t.id().replace('test_argparse.', '', 1) for t in _iter_tests(suite)]
    result = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0, buffer=True).run(suite)
    failed = {}
    for test, tb in result.failures + result.errors:
        test = getattr(test, 'test_case', test)       # a subTest belongs to its method
        failed.setdefault(test.id().replace('test_argparse.', '', 1), tb)
    skipped = sorted({t.id().replace('test_argparse.', '', 1) for t, _ in result.skipped})
    out = {'impl': impl, 'total': result.testsRun, 'all': all_ids, 'failed': sorted(failed),
           'skipped': skipped, 'fallback_names': fallback}
    if detail:
        out['tracebacks'] = failed
    return out


# ------------------------------------------------------------- commands

def _run_child(impl, detail=False):
    cmd = [sys.executable, str(Path(__file__).resolve()), 'run', '--impl', impl, '--json']
    if detail:
        cmd.append('--detail')
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
    for line in reversed(proc.stdout.splitlines()):
        if line.startswith('{'):
            return json.loads(line)
    raise SystemExit(f'{impl} run produced no result:\n{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}')


def _expected():
    if not EXPECTED.exists():
        return set()
    return {ln.strip() for ln in EXPECTED.read_text().splitlines()
            if ln.strip() and not ln.startswith('#')}


def check(update=False, quiet=False):
    control, sax = _run_child('stdlib'), _run_child('sax')
    control_bad, sax_bad, expected = set(control['failed']), set(sax['failed']), _expected()
    skipped = set(control['skipped']) | set(sax['skipped'])
    regressions = sorted(sax_bad - control_bad - expected)
    fixed = sorted(expected & (set(sax['all']) - sax_bad))
    comparable = control['total'] - len(control_bad) - len(skipped)
    summary = {
        'comparable_tests': comparable,
        'passing': len(set(sax['all']) - sax_bad - control_bad - skipped),
        'failing': len(sax_bad - control_bad),
        'control_failures_ignored': len(control_bad),
        'regressions': regressions,
        'fixed_since_last_update': fixed,
        'fallback_names': sax['fallback_names'],
    }
    if update:
        EXPECTED.write_text(
            "# Tests from CPython's test_argparse that saxargparse does not pass yet.\n"
            '# Regenerate with: python tools/cpython_argparse.py update-expected\n'
            + ''.join(f'{t}\n' for t in sorted(sax_bad - control_bad)), encoding='utf-8', newline='\n')
        print(f'expected_failures.txt: {len(sax_bad - control_bad)} entries')
    if not quiet:
        pct = 100 * summary['passing'] / max(1, comparable)
        print(f"passing {summary['passing']} / {comparable} comparable tests ({pct:.1f}%)")
        print(f"  ignored (also fail on the standard library here): {len(control_bad)}")
        print(f"  skipped (need CPython's own test infrastructure): {len(skipped)}")
        print(f"  regressions (not in expected_failures.txt): {len(regressions)}")
        print(f"  now passing but still listed: {len(fixed)}")
        print(f"  names still served by the standard library: {len(sax['fallback_names'])}")
        for r in regressions[:40]:
            print('   REGRESSION', r)
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    fetch_cmd = sub.add_parser('fetch')
    fetch_cmd.add_argument('--ref', default='3.15')
    run_cmd = sub.add_parser('run')
    run_cmd.add_argument('--impl', choices=['sax', 'stdlib'], default='sax')
    run_cmd.add_argument('--json', action='store_true')
    run_cmd.add_argument('--detail', action='store_true')
    sub.add_parser('check')
    sub.add_parser('update-expected')
    args = ap.parse_args(argv)
    if args.cmd == 'fetch':
        fetch(args.ref)
    elif args.cmd == 'run':
        res = run_suite(args.impl, args.detail)
        if args.json:
            print(json.dumps(res))
        else:
            bad = len(res['failed'])
            print(f"{res['impl']}: {res['total'] - bad}/{res['total']} test methods pass")
            if args.detail:
                kinds = collections.Counter()
                for tb in res['tracebacks'].values():
                    last = [ln for ln in tb.strip().splitlines() if ln.strip()][-1]
                    kinds[re.sub(r"0x[0-9a-f]+|'[^']*'|\d+", '#', last)[:100]] += 1
                for msg, n in kinds.most_common(20):
                    print(f'  {n:5} {msg}')
    elif args.cmd == 'check':
        s = check()
        return 1 if s['regressions'] else 0
    else:
        check(update=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
