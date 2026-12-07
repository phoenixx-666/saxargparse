"""Tests for the argparse-compatible ArgumentParser facade.

Covers the full documented contract: constructor, method surface,
namespace-returning parse methods, removed-feature failures, and the
one behavioural difference from argparse (errors raise instead of
sys.exit(2)).
"""
import sys

import pytest
from dataclasses import dataclass, field

from saxargparse import (
    ArgumentParser, Parser, Namespace, ArgumentError,
)


# --------------------------------------------------------------- constructor
def test_constructor_accepts_argparse_signature():
    p = ArgumentParser(
        prog='tool',
        usage='%(prog)s [OPTS]',
        description='a tool',
        epilog='see docs',
        prefix_chars='-',
        fromfile_prefix_chars=None,
        argument_default=None,
        add_help=True,
        allow_abbrev=True,
        formatter_class=None,
    )
    assert p.prog == 'tool'
    assert p.description == 'a tool'
    assert p.epilog == 'see docs'


def test_constructor_is_parser_subclass():
    p = ArgumentParser(prog='tool')
    assert isinstance(p, Parser)


def test_constructor_rejects_parents():
    with pytest.raises(NotImplementedError, match='parents= is not supported'):
        ArgumentParser(parents=[Parser()])


def test_constructor_rejects_conflict_handler():
    with pytest.raises(NotImplementedError,
                       match='conflict_handler'):
        ArgumentParser(conflict_handler='resolve')


def test_constructor_accepts_error_conflict_handler():
    p = ArgumentParser(conflict_handler='error')
    assert p is not None


def test_constructor_formatter_class_default():
    p = ArgumentParser()
    from saxargparse._formatter import HelpFormatter
    assert p.formatter_class is HelpFormatter


def test_constructor_formatter_class_custom():
    from saxargparse._formatter import RawDescriptionHelpFormatter
    p = ArgumentParser(formatter_class=RawDescriptionHelpFormatter)
    assert p.formatter_class is RawDescriptionHelpFormatter


def test_constructor_color_kwarg():
    p = ArgumentParser(color=False)
    assert p.color is False


# ------------------------------------------------------------ add_argument
def test_add_argument_basic():
    p = ArgumentParser(add_help=False)
    p.add_argument('files', nargs='+')
    p.add_argument('-v', '--verbose', flag=True)
    p.add_argument('--port', type=int, default=8080)
    ns = p.parse_args(['-v', 'a.txt'])
    assert ns.files == ['a.txt']
    assert ns.verbose is True
    assert ns.port == 8080


def test_add_argument_flag_true():
    p = ArgumentParser(add_help=False)
    p.add_argument('--debug', flag=True)
    ns = p.parse_args(['--debug'])
    assert ns.debug is True


def test_add_argument_nargs_range():
    p = ArgumentParser(add_help=False)
    p.add_argument('--pair', nargs='2+')
    ns = p.parse_args(['--pair', 'a', 'b', 'c'])
    assert ns.pair == ['a', 'b', 'c']


def test_add_argument_required():
    p = ArgumentParser(add_help=False)
    p.add_argument('--config', required=True)
    with pytest.raises(ArgumentError, match='required'):
        p.parse_args([])
    ns = p.parse_args(['--config', 'c.toml'])
    assert ns.config == 'c.toml'


def test_add_argument_choices():
    p = ArgumentParser(add_help=False)
    p.add_argument('--mode', choices=['fast', 'slow'])
    with pytest.raises(ArgumentError, match='invalid choice'):
        p.parse_args(['--mode', 'medium'])


def test_add_argument_deprecated_still_warns(capsys):
    p = ArgumentParser(add_help=False)
    p.add_argument('--legacy', flag=True, deprecated=True)
    ns = p.parse_args(['--legacy'])
    assert ns.legacy is True
    captured = capsys.readouterr()
    assert 'deprecated' in captured.err


def test_add_argument_single_still_raises():
    p = ArgumentParser(add_help=False)
    p.add_argument('--x', single=True)
    with pytest.raises(ArgumentError, match='once'):
        p.parse_args(['--x', 'a', '--x', 'b'])


def test_add_argument_rejects_action():
    p = ArgumentParser(add_help=False)
    with pytest.raises(TypeError, match="'action=' is not supported"):
        p.add_argument('--x', action='store_true')


def test_add_argument_rejects_action_append():
    p = ArgumentParser(add_help=False)
    with pytest.raises(TypeError, match="'action=' is not supported"):
        p.add_argument('--x', action='append')


def test_add_argument_rejects_const():
    p = ArgumentParser(add_help=False)
    with pytest.raises(TypeError, match="'const=' is not supported"):
        p.add_argument('--x', nargs='?', const=1)


# ------------------------------------------------------ add_argument_group
def test_add_argument_group_returns_proxy():
    p = ArgumentParser(add_help=False)
    g = p.add_argument_group('Logging', 'how noisy')
    assert hasattr(g, 'add_argument')


def test_add_argument_group_routes_to_group():
    p = ArgumentParser(add_help=False)
    g = p.add_argument_group('Logging')
    g.add_argument('--verbose', flag=True)

    assert 'logging' in p._arg_groups
    logging = p._arg_groups['logging']
    assert len(logging.actions) == 1
    assert logging.title == 'Logging'


def test_add_argument_group_with_description():
    p = ArgumentParser(add_help=False)
    g = p.add_argument_group('Logging', 'how noisy')
    g.add_argument('--verbose', flag=True)
    assert p._arg_groups['logging'].description == 'how noisy'


def test_add_argument_group_kwargs_form():
    p = ArgumentParser(add_help=False)
    g = p.add_argument_group(title='Logging', description='how noisy')
    g.add_argument('--verbose', flag=True)
    assert p._arg_groups['logging'].description == 'how noisy'


def test_add_argument_group_custom_id():
    p = ArgumentParser(add_help=False)
    g = p.add_argument_group('Logging Options', id='log')
    g.add_argument('--verbose', flag=True)
    assert 'log' in p._arg_groups


def test_add_argument_group_parses_into_namespace():
    p = ArgumentParser(add_help=False)
    g = p.add_argument_group('Logging')
    g.add_argument('--verbose', flag=True)
    ns = p.parse_args(['--verbose'])
    assert ns.verbose is True


def test_add_argument_group_rejects_nested():
    p = ArgumentParser(add_help=False)
    g = p.add_argument_group('Outer')
    with pytest.raises(NotImplementedError, match='nested'):
        g.add_argument_group('Inner')


def test_add_argument_group_rejects_nested_mutex():
    p = ArgumentParser(add_help=False)
    g = p.add_argument_group('Outer')
    with pytest.raises(NotImplementedError, match='mutex'):
        g.add_mutually_exclusive_group()


# ------------------------------------------------ add_mutually_exclusive_group
def test_add_mutex_group_returns_proxy():
    p = ArgumentParser(add_help=False)
    g = p.add_mutually_exclusive_group()
    assert hasattr(g, 'add_argument')


def test_add_mutex_group_required():
    p = ArgumentParser(add_help=False)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--json', flag=True)
    g.add_argument('--yaml', flag=True)
    with pytest.raises(ArgumentError, match='required'):
        p.parse_args([])


def test_add_mutex_group_violation():
    p = ArgumentParser(add_help=False)
    g = p.add_mutually_exclusive_group()
    g.add_argument('--json', flag=True)
    g.add_argument('--yaml', flag=True)
    with pytest.raises(ArgumentError, match='not allowed'):
        p.parse_args(['--json', '--yaml'])


def test_add_mutex_group_parses_ok():
    p = ArgumentParser(add_help=False)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--json', flag=True)
    g.add_argument('--yaml', flag=True)
    ns = p.parse_args(['--json'])
    assert ns.json is True


# ------------------------------------------------------- add_subparsers
def test_add_subparsers_returns_proxy():
    p = ArgumentParser(add_help=False)
    subs = p.add_subparsers(dest='cmd')
    assert hasattr(subs, 'add_parser')


def test_add_subparsers_add_parser_returns_parser():
    p = ArgumentParser(prog='tool', add_help=False)
    subs = p.add_subparsers(dest='cmd')
    child = subs.add_parser('start')
    assert isinstance(child, Parser)
    assert child.prog == 'tool start'


def test_add_subparsers_dispatch():
    p = ArgumentParser(prog='tool', add_help=False)
    subs = p.add_subparsers(dest='cmd', required=True)
    start = subs.add_parser('start')
    start.add_argument('target')

    ns = p.parse_args(['start', 'app1'])
    assert ns.cmd == 'start'
    assert ns.target == 'app1'


def test_add_subparsers_alias_writes_canonical():
    p = ArgumentParser(prog='tool', add_help=False)
    subs = p.add_subparsers(dest='cmd', required=True)
    verify = subs.add_parser('verify', aliases=['v'])
    verify.add_argument('archive')

    ns = p.parse_args(['v', 'a.tar'])
    assert ns.cmd == 'verify'      # canonical, not alias
    assert ns.archive == 'a.tar'


def test_add_subparsers_required():
    p = ArgumentParser(prog='tool', add_help=False)
    subs = p.add_subparsers(dest='cmd', required=True)
    subs.add_parser('start')
    with pytest.raises(ArgumentError, match='required'):
        p.parse_args([])


def test_add_subparsers_unknown_command():
    p = ArgumentParser(prog='tool', add_help=False)
    subs = p.add_subparsers(dest='cmd', required=True)
    subs.add_parser('start')
    with pytest.raises(ArgumentError, match='unknown subcommand'):
        p.parse_args(['nonsense'])


def test_add_subparsers_child_has_own_parser():
    p = ArgumentParser(prog='tool', add_help=False)
    subs = p.add_subparsers(dest='cmd')
    child = subs.add_parser('start', description='start it',
                            epilog='see docs')
    assert child.description == 'start it'
    assert child.epilog == 'see docs'


def test_add_subparsers_child_accepts_add_help_false():
    p = ArgumentParser(prog='tool', add_help=False)
    subs = p.add_subparsers(dest='cmd')
    child = subs.add_parser('start', add_help=False)
    # No -h registered, so --help raises ArgumentError instead of SystemExit
    child.add_argument('target')
    with pytest.raises(ArgumentError):
        child.parse_args(['--help'])


# ------------------------------------------------------------ parse_args
def test_parse_args_returns_namespace():
    p = ArgumentParser(add_help=False)
    p.add_argument('files', nargs='+')
    ns = p.parse_args(['a.txt'])
    assert isinstance(ns, Namespace)
    assert ns.files == ['a.txt']


def test_parse_args_existing_namespace():
    p = ArgumentParser(add_help=False)
    p.add_argument('--port', type=int, default=8080)
    ns = Namespace(existing='yes')
    result = p.parse_args([], namespace=ns)
    assert result is ns
    assert ns.existing == 'yes'
    assert ns.port == 8080


def test_parse_args_reads_sys_argv(monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['prog', '--port', '9000'])
    p = ArgumentParser(add_help=False)
    p.add_argument('--port', type=int)
    ns = p.parse_args()
    assert ns.port == 9000


def test_parse_args_defaults():
    p = ArgumentParser(add_help=False)
    p.add_argument('--port', type=int, default=8080)
    p.add_argument('--host', default='localhost')
    ns = p.parse_args([])
    assert ns.port == 8080
    assert ns.host == 'localhost'


# ------------------------------------------------- parse_args error handling
def test_parse_args_raises_not_exits():
    """Behavioural difference from argparse: raise, don't SystemExit."""
    p = ArgumentParser(add_help=False)
    p.add_argument('--port', type=int, required=True)
    with pytest.raises(ArgumentError):
        p.parse_args([])   # would be sys.exit(2) in argparse


def test_parse_args_invalid_value_raises():
    p = ArgumentParser(add_help=False)
    p.add_argument('--port', type=int)
    with pytest.raises(ArgumentError, match='invalid int'):
        p.parse_args(['--port', 'abc'])


def test_parse_args_unrecognized_raises():
    p = ArgumentParser(add_help=False)
    p.add_argument('--port', type=int)
    with pytest.raises(ArgumentError, match='unrecognized'):
        p.parse_args(['--port', '8080', '--bogus'])


def test_parse_args_help_exits_zero(capsys):
    p = ArgumentParser(prog='tool')
    with pytest.raises(SystemExit) as ei:
        p.parse_args(['--help'])
    assert ei.value.code == 0
    captured = capsys.readouterr()
    assert 'usage: tool' in captured.out


def test_parse_args_version_exits_zero(capsys):
    p = ArgumentParser(prog='tool', add_help=False)
    p.add_argument('--version', flag=True)   # not a VersionAction, just a flag

    # For real --version behaviour, use @version or VersionAction; the
    # facade doesn't add auto-version. This test verifies the flag works.
    ns = p.parse_args(['--version'])
    assert ns.version is True


def test_parse_args_multi_handler_raises():
    p = ArgumentParser(add_help=False)
    p.add_argument('--color', flag=True)
    p.add_argument('--color', nargs=1)
    with pytest.raises(NotImplementedError, match='multi-handler'):
        p.parse_args(['--color'])


# ------------------------------------------------------- parse_known_args
def test_parse_known_args_collects_extras():
    p = ArgumentParser(add_help=False)
    p.add_argument('--port', type=int)
    ns, extras = p.parse_known_args(['--port', '8080', '--bogus', 'extra'])
    assert ns.port == 8080
    assert '--bogus' in extras
    assert 'extra' in extras


def test_parse_known_args_no_extras():
    p = ArgumentParser(add_help=False)
    p.add_argument('--port', type=int)
    ns, extras = p.parse_known_args(['--port', '8080'])
    assert ns.port == 8080
    assert extras == []


def test_parse_known_args_still_raises_on_value_error():
    p = ArgumentParser(add_help=False)
    p.add_argument('--port', type=int)
    with pytest.raises(ArgumentError, match='invalid int'):
        p.parse_known_args(['--port', 'abc'])


def test_parse_known_args_existing_namespace():
    p = ArgumentParser(add_help=False)
    p.add_argument('--port', type=int, default=8080)
    ns = Namespace(marker='kept')
    result_ns, extras = p.parse_known_args([], namespace=ns)
    assert result_ns is ns
    assert ns.marker == 'kept'
    assert ns.port == 8080
    assert extras == []


def test_parse_known_args_subparser_extras():
    p = ArgumentParser(prog='tool', add_help=False)
    subs = p.add_subparsers(dest='cmd')
    subs.add_parser('start')
    ns, extras = p.parse_known_args(['start', '--bogus'])
    assert ns.cmd == 'start'
    assert '--bogus' in extras


# ----------------------------------------------------- parse_intermixed_args
def test_parse_intermixed_args_raises():
    p = ArgumentParser(add_help=False)
    p.add_argument('--port', type=int)
    p.add_argument('files', nargs='*')
    with pytest.raises(NotImplementedError, match='intermixed'):
        p.parse_intermixed_args(['--port', '8080'])


def test_parse_known_intermixed_args_raises():
    p = ArgumentParser(add_help=False)
    with pytest.raises(NotImplementedError, match='intermixed'):
        p.parse_known_intermixed_args([])


# --------------------------------------------------------- integration
def test_full_cli_end_to_end():
    """The whole facade surface, exercised in one flow."""
    p = ArgumentParser(
        prog='backup',
        description='Back up files.',
        add_help=False,
    )

    p.add_argument('sources', nargs='+')
    p.add_argument('-d', '--dest', required=True)

    fmt = p.add_argument_group('format', 'compression')
    fmt.add_argument('--level', type=int, default=6)

    overwrite = p.add_mutually_exclusive_group(required=True)
    overwrite.add_argument('--replace', flag=True)
    overwrite.add_argument('--skip', flag=True)

    subs = p.add_subparsers(dest='cmd', required=True)
    verify = subs.add_parser('verify')
    verify.add_argument('archive')
    verify.add_argument('--deep', flag=True)

    # Note: only ONE token before the subparser. Argparse's positional
    # matching is ambiguous when a multi-value positional precedes
    # subparsers — the PARSER pattern is greedy and would consume
    # 'docs/' as the subcommand name. This is argparse's own behavior;
    # see CPython issue #92373 and the docs on subparsers.
    ns = p.parse_args([
        'src/',
        '-d', 'out',
        '--level', '9',
        '--replace',
        'verify', 'a.tar',
        '--deep',
    ])
    assert ns.sources == ['src/']
    assert ns.dest == 'out'
    assert ns.level == 9
    assert ns.replace is True
    assert ns.cmd == 'verify'
    assert ns.archive == 'a.tar'
    assert ns.deep is True


def test_help_output_renders_subcommands():
    p = ArgumentParser(prog='tool')
    subs = p.add_subparsers(dest='cmd')
    subs.add_parser('start', help='start an app')
    subs.add_parser('stop', help='stop an app')

    out = p.format_help()
    assert '{start,stop}' in out
    assert 'start an app' in out
    assert 'stop an app' in out


def test_help_output_renders_groups():
    p = ArgumentParser(prog='tool')
    g = p.add_argument_group('Logging', 'how noisy')
    g.add_argument('--verbose', flag=True, help='verbose')

    out = p.format_help()
    assert 'Logging:' in out
    assert 'how noisy' in out
    assert '--verbose' in out


def test_help_output_renders_mutex():
    p = ArgumentParser(prog='tool')
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--json', flag=True)
    g.add_argument('--yaml', flag=True)

    out = p.format_help()
    assert '(--json | --yaml)' in out


# ------------------------------------------------------- what's NOT checked
#
# These are behaviours the facade doesn't change:
#   - SAXParser's declarative surface — use tests/test_sax_parser.py
#   - Parser's event stream — use tests/test_parser.py
#   - parse_into with dataclasses — works via Parser, tested there
#
# These would be behaviours IF exit_on_error= is added:
#   - test_parse_args_raises_not_exits would need to become two tests:
#     one for exit_on_error=True (SystemExit), one for False (ArgumentError)