from dataclasses import dataclass, field

import pytest

from saxargparse import ArgumentError, Namespace, Parser


# ----------------------------------------------------------- basic
def test_parse_args_basic():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('files', nargs='+')
    p.add_argument('-v', '--verbose', flag=True)
    p.add_argument('--port', type=int, default=8080)

    ns = p.parse_args(['-v', 'a.txt'])
    assert isinstance(ns, Namespace)
    assert ns.files == ['a.txt']
    assert ns.verbose is True
    assert ns.port == 8080


def test_parse_args_empty():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--port', type=int, default=8080)
    ns = p.parse_args([])
    assert ns.port == 8080


def test_parse_args_reads_sys_argv(monkeypatch):
    monkeypatch.setattr('sys.argv', ['prog', '--port', '9000'])
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--port', type=int)
    ns = p.parse_args()
    assert ns.port == 9000


def test_parse_args_existing_namespace():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--port', type=int, default=8080)
    ns = Namespace(existing='yes')
    result = p.parse_args([], namespace=ns)
    assert result is ns
    assert ns.existing == 'yes'
    assert ns.port == 8080


# ----------------------------------------------------------- errors
def test_parse_args_unknown_token_raises():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--port', type=int)
    with pytest.raises(ArgumentError) as ei:
        p.parse_args(['--port', '8080', '--bogus'])
    assert 'unrecognized' in str(ei.value)
    assert '--bogus' in str(ei.value)


def test_parse_args_invalid_value_raises():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--port', type=int)
    with pytest.raises(ArgumentError):
        p.parse_args(['--port', 'abc'])


def test_parse_args_help_exits(capsys):
    p = Parser(prog='tool')     # add_help=True
    with pytest.raises(SystemExit) as ei:
        p.parse_args(['--help'])
    assert ei.value.code == 0
    captured = capsys.readouterr()
    assert 'usage: tool' in captured.out


# ---------------------------------------------------- parse_known_args
def test_parse_known_args_returns_extras():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--port', type=int)
    ns, extras = p.parse_known_args(['--port', '8080', '--bogus', 'extra'])
    assert ns.port == 8080
    assert '--bogus' in extras
    assert 'extra' in extras


def test_parse_known_args_no_extras():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--port', type=int)
    ns, extras = p.parse_known_args(['--port', '8080'])
    assert ns.port == 8080
    assert extras == []


def test_parse_known_args_still_raises_on_value_error():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--port', type=int)
    with pytest.raises(ArgumentError):
        p.parse_known_args(['--port', 'abc'])


def test_parse_known_args_deprecation_goes_to_stderr(capsys):
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--legacy', flag=True, deprecated=True)
    ns, extras = p.parse_known_args(['--legacy'])
    assert ns.legacy is True
    assert extras == []
    captured = capsys.readouterr()
    assert 'deprecated' in captured.err


# ---------------------------------------------------- subparsers
def test_parse_args_subparsers():
    p = Parser(prog='tool', add_help=False)
    sa = p.add_subparsers(dest='cmd', required=True)
    child = Parser(prog='tool start', add_help=False)
    child.add_argument('target')
    sa.add_parser('start', child)

    ns = p.parse_args(['start', 'app1'])
    assert ns.cmd == 'start'
    assert ns.target == 'app1'


def test_parse_args_subparser_extras():
    p = Parser(prog='tool', add_help=False)
    sa = p.add_subparsers(dest='cmd', required=True)
    child = Parser(prog='tool start', add_help=False)
    sa.add_parser('start', child)

    with pytest.raises(ArgumentError) as ei:
        p.parse_args(['start', '--bogus'])
    assert 'unrecognized' in str(ei.value)


def test_parse_known_args_subparser_extras():
    p = Parser(prog='tool', add_help=False)
    sa = p.add_subparsers(dest='cmd', required=True)
    child = Parser(prog='tool start', add_help=False)
    sa.add_parser('start', child)

    ns, extras = p.parse_known_args(['start', '--bogus'])
    assert ns.cmd == 'start'
    assert '--bogus' in extras


# ---------------------------------------------------- restrictions
def test_parse_args_multi_handler_raises():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--color', flag=True)
    p.add_argument('--color', nargs=1)
    with pytest.raises(NotImplementedError) as ei:
        p.parse_args(['--color'])
    assert 'multi-handler' in str(ei.value)


# ---------------------------------------------------- parse_into intact
def test_parse_into_still_works():
    @dataclass
    class Config:
        files: list[str] = field(default_factory=list)
        verbose: bool = False

        def __post_init__(self):
            self.checked = True

    p = Parser(prog='tool', add_help=False)
    p.add_argument('files', nargs='+')
    p.add_argument('-v', '--verbose', flag=True)

    cfg = p.parse_into(Config, ['-v', 'a.txt'])
    assert cfg.files == ['a.txt']
    assert cfg.verbose is True
    assert cfg.checked is True      # __post_init__ ran


def test_parse_args_does_not_call_post_init():
    """parse_args is argparse-compat: no __post_init__ magic."""
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--port', type=int, default=8080)

    class Watchful(Namespace):
        def __post_init__(self):
            raise AssertionError('should not be called')

    ns = Watchful()
    p.parse_args([], namespace=ns)
    assert ns.port == 8080
