"""Complete tour of the argparse-compatible ArgumentParser facade.

Demonstrates every argparse feature the facade supports, both parse
methods (parse_args / parse_known_args), the error path, and the
loud-failure behaviour for removed features.

For new code, prefer SAXParser (declarative) or Parser (imperative).
The facade exists for gradual migration from argparse.
"""
import sys
from pathlib import Path

from saxargparse import ArgumentParser, ArgumentError, Namespace


# ---------------------------------------------------------------------------
# 1. Constructing the parser
# ---------------------------------------------------------------------------
#
# The constructor accepts argparse's full signature minus `parents=` and
# `conflict_handler=`. Both raise NotImplementedError with a message
# telling you what to use instead.

def build_parser() -> ArgumentParser:
    p = ArgumentParser(
        prog='backup',
        description='Back up files to a target directory.',
        epilog='See docs for details.',
        formatter_class=None,             # None → HelpFormatter (argparse-style)
        add_help=True,
        allow_abbrev=True,
        color=False,                      # disable ANSI in the demo output
    )

    # ---- plain positionals and options --------------------------------
    p.add_argument(
        'sources', nargs='+', type=Path,
        help='files or directories to back up')
    p.add_argument(
        '-d', '--dest', type=Path, required=True,
        help='target directory')
    p.add_argument(
        '-j', '--jobs', type=int, default=1,
        help='parallel workers (default: %(default)s)')
    p.add_argument(
        '-v', '--verbose', flag=True,
        help='verbose output')
    p.add_argument(
        '-q', '--quiet', flag=True,
        help='suppress non-error output')

    # ---- argument group (a section in --help) ------------------------
    #
    # add_argument_group() returns a proxy with .add_argument() that
    # routes actions into the group. Matches argparse's chaining idiom.

    fmt = p.add_argument_group('format', 'how to compress the archive')
    fmt.add_argument(
        '--format', choices=['zip', 'tar', 'tar.gz'], default='tar.gz',
        help='archive format (default: %(default)s)')
    fmt.add_argument(
        '--level', type=int, default=6,
        help='compression level (default: %(default)s)')

    # ---- mutually exclusive group -------------------------------------
    #
    # add_mutually_exclusive_group() returns a proxy. required=True means
    # one of the members must fire. Violations raise ArgumentError.

    overwrite = p.add_mutually_exclusive_group(required=True)
    overwrite.add_argument(
        '--replace', flag=True,
        help='overwrite existing archives')
    overwrite.add_argument(
        '--skip', flag=True,
        help='skip existing archives')

    # ---- subparsers ---------------------------------------------------
    #
    # add_subparsers() returns a proxy. add_parser() builds a fresh Parser
    # for the subcommand and returns it for further .add_argument() calls.

    subs = p.add_subparsers(dest='command', required=True,
                             title='commands', description='what to do')

    # `backup verify <archive>` — a simple subcommand
    verify = subs.add_parser(
        'verify', help='verify an existing archive',
        description='Check integrity of a backup archive.',
        aliases=['v'])
    verify.add_argument('archive', type=Path, help='archive to verify')
    verify.add_argument('--deep', flag=True,
                        help='byte-for-byte comparison')

    # `backup inspect <archive> [--show-files]` — another
    inspect = subs.add_parser(
        'inspect', help='list contents of an archive',
        aliases=['i'])
    inspect.add_argument('archive', type=Path)
    inspect.add_argument('--show-files', flag=True,
                         help='list individual files')

    return p


# ---------------------------------------------------------------------------
# 2. parse_args — strict, returns a Namespace
# ---------------------------------------------------------------------------

def demo_parse_args():
    print('=== parse_args: happy path ===')
    p = build_parser()
    ns = p.parse_args([
        'src/',                   # positional
        '-d', 'backups/2025',     # required option
        '-j', '4',                # typed option with default override
        '--format', 'tar',        # choices option
        '--replace',              # one of the mutex group
        'v',                      # subcommand alias → verify
        'backups/2025/backup.tar',  # subcommand's positional
        '--deep',                 # subcommand's flag
    ])
    print(f'  ns = {ns!r}')
    print()
    print(f'  ns.sources    = {ns.sources}')
    print(f'  ns.dest       = {ns.dest}')
    print(f'  ns.jobs       = {ns.jobs}')
    print(f'  ns.verbose    = {ns.verbose}')
    print(f'  ns.format     = {ns.format}')
    print(f'  ns.level      = {ns.level}')
    print(f'  ns.replace    = {ns.replace}')
    print(f'  ns.skip       = {ns.skip!r}')          # not fired → absent or default
    print(f'  ns.command    = {ns.command}')
    print(f'  ns.archive    = {ns.archive}')
    print(f'  ns.deep       = {ns.deep}')
    print()


# ---------------------------------------------------------------------------
# 3. parse_args — error handling
# ---------------------------------------------------------------------------

def demo_parse_args_errors():
    print('=== parse_args: error handling ===')

    # ------------------------------------------------------------------
    # Unlike argparse, errors raise ArgumentError instead of sys.exit(2).
    # The message matches argparse's format exactly.
    # ------------------------------------------------------------------

    print('-- required option missing --')
    p = build_parser()
    try:
        p.parse_args(['src/', 'v', 'a.tar'])   # no -d, no mutex, no...
    except ArgumentError as exc:
        print(f'  ArgumentError: {exc}')
    print()

    print('-- mutex violation (--replace and --skip) --')
    p = build_parser()
    try:
        p.parse_args(['src/', '-d', 'out', '--replace', '--skip',
                      'v', 'a.tar'])
    except ArgumentError as exc:
        print(f'  ArgumentError: {exc}')
    print()

    print('-- invalid choice --')
    p = build_parser()
    try:
        p.parse_args(['src/', '-d', 'out', '--format', 'rar',
                      '--replace', 'v', 'a.tar'])
    except ArgumentError as exc:
        print(f'  ArgumentError: {exc}')
    print()

    print('-- unknown subcommand --')
    p = build_parser()
    try:
        p.parse_args(['src/', '-d', 'out', '--replace',
                      'nonsense', 'a.tar'])
    except ArgumentError as exc:
        print(f'  ArgumentError: {exc}')
    print()

    print('-- unrecognized option (parse_args rejects extras) --')
    p = build_parser()
    try:
        p.parse_args(['src/', '-d', 'out', '--replace',
                      'v', 'a.tar', '--bogus'])
    except ArgumentError as exc:
        print(f'  ArgumentError: {exc}')
    print()

    # ------------------------------------------------------------------
    # To mimic argparse's sys.exit(2) behaviour, wrap in try/except.
    # ------------------------------------------------------------------

    print('-- bridging to argparse-style sys.exit(2) --')
    p = build_parser()
    try:
        p.parse_args(['src/'])   # missing required
    except ArgumentError as exc:
        print(f'  would print usage to stderr, then sys.exit(2)')
        print(f'  message: {exc}')
    print()


# ---------------------------------------------------------------------------
# 4. parse_known_args — collect extras instead of raising
# ---------------------------------------------------------------------------

def demo_parse_known_args():
    print('=== parse_known_args: collect extras ===')
    p = build_parser()
    ns, extras = p.parse_known_args([
        'src/',
        '-d', 'out',
        '--replace',
        'v', 'a.tar',
        '--bogus',              # unknown at any level
        'trailing-arg',         # extra positional
    ])
    print(f'  ns.command = {ns.command}')
    print(f'  ns.archive = {ns.archive}')
    print(f'  extras     = {extras}')
    print()
    print('  All recognized tokens land in ns. Extras are yours to handle:')
    print('    - forward to another parser (plugin dispatch)')
    print('    - error if non-empty')
    print('    - ignore')
    print()


# ---------------------------------------------------------------------------
# 5. help / version — SystemExit(0), matching argparse
# ---------------------------------------------------------------------------

def demo_help():
    print('=== --help → SystemExit(0), matching argparse ===')
    p = build_parser()
    try:
        p.parse_args(['--help'])
    except SystemExit as exc:
        print(f'  SystemExit({exc.code}) — usage was printed to stdout')
    print()


# ---------------------------------------------------------------------------
# 6. What fails loudly — removed features raise at construction time
# ---------------------------------------------------------------------------

def demo_failures():
    print('=== removed features: loud, actionable errors ===')

    cases = [
        ('action="store_true"',
         lambda: build_parser().add_argument('--x', action='store_true')),

        ('action="append"',
         lambda: build_parser().add_argument('--x', action='append')),

        ('const= with nargs="?"',
         lambda: build_parser().add_argument('--x', nargs='?', const=1)),

        ('parents=[...]',
         lambda: ArgumentParser(parents=[build_parser()])),

        ('conflict_handler="resolve"',
         lambda: ArgumentParser(conflict_handler='resolve')),

        ('parse_intermixed_args()',
         lambda: build_parser().parse_intermixed_args([])),
    ]

    for label, fn in cases:
        try:
            fn()
            print(f'  {label:35} DID NOT RAISE (bug!)')
        except (TypeError, NotImplementedError) as exc:
            first_line = str(exc).split('\n')[0]
            print(f'  {label:35} {type(exc).__name__}: {first_line}')
    print()


# ---------------------------------------------------------------------------
# 7. Migration cheat sheet — what to change in existing argparse code
# ---------------------------------------------------------------------------

MIGRATION = [
    ('action="store_true"',       'flag=True'),
    ('action="append"',           'handler body: self.x = [...] + [ev.values]'),
    ('action="count"',            'handler body: self.x = getattr(...) + 1'),
    ('nargs="?", const=...',      'two handlers on same option string'),
    ('parents=[base]',            'class MyCLI(BaseCLI): ...'),
    ('conflict_handler="resolve"','resolve manually before adding'),
    ('parse_intermixed_args()',   'parse_args (options before positionals)'),
]


def demo_migration_cheatsheet():
    print('=== migration cheat sheet ===')
    for old, new in MIGRATION:
        print(f'  {old:30} → {new}')
    print()


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    demo_parse_args()
    demo_parse_args_errors()
    demo_parse_known_args()
    demo_help()
    demo_failures()
    demo_migration_cheatsheet()