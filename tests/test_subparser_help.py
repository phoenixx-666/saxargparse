import pytest

from saxargparse import SAXParser, argument


def test_eager_help_dispatches_to_child(capsys):
    class CLI(SAXParser):
        PROG = 'tool'

        class Sub(SAXParser):
            name = 'sub'
            DESCRIPTION = 'a subcommand'

    with pytest.raises(SystemExit) as ei:
        CLI().parse(['sub', '-h'])
    assert ei.value.code == 0
    out = capsys.readouterr().out
    assert 'usage: tool sub' in out      # child usage
    assert 'a subcommand' in out         # child description
    assert 'usage: tool [-h]' not in out # parent usage not shown


def test_eager_help_before_subcommand_stays_on_parent(capsys):
    class CLI(SAXParser):
        PROG = 'tool'

        class Sub(SAXParser):
            name = 'sub'

    with pytest.raises(SystemExit) as ei:
        CLI().parse(['-h', 'sub'])
    assert ei.value.code == 0
    out = capsys.readouterr().out
    assert 'usage: tool [-h]' in out     # parent usage


def test_eager_help_via_alias(capsys):
    class CLI(SAXParser):
        PROG = 'tool'

        class Sub(SAXParser):
            name = 'sub'
            aliases = ('s',)

    with pytest.raises(SystemExit):
        CLI().parse(['s', '-h'])
    out = capsys.readouterr().out
    assert 'usage: tool sub' in out      # canonical, not alias


# --- Help is found by a pre-scan of argv (see README, "Eager help") ---------

class Cli(SAXParser):
    PROG = 'tool'
    DESCRIPTION = 'ROOT-LEVEL'

    @argument('--top')
    def _top(self, ev):
        pass

    @argument('--port', type=int)
    def _port(self, ev):
        pass

    class Sub(SAXParser):
        name = 'sub'
        DESCRIPTION = 'MIDDLE-LEVEL'

        @argument('--x')
        def _x(self, ev):
            pass

        class Deep(SAXParser):
            name = 'deep'
            DESCRIPTION = 'INNERMOST-LEVEL'


LEVELS = ('ROOT-LEVEL', 'MIDDLE-LEVEL', 'INNERMOST-LEVEL')


def _help_shown(argv, capsys):
    """Return which parser's description the help printed (exactly one)."""
    with pytest.raises(SystemExit) as ei:
        Cli().parse(argv)
    assert ei.value.code == 0
    out = capsys.readouterr().out
    shown = [level for level in LEVELS if level in out]
    assert len(shown) == 1, out
    return shown[0]


@pytest.mark.parametrize('argv, expected', [
    (['-h'], 'ROOT-LEVEL'),
    (['sub', '-h'], 'MIDDLE-LEVEL'),
    (['sub', 'deep', '-h'], 'INNERMOST-LEVEL'),              # nested subcommands
    (['sub', 'deep', '--help'], 'INNERMOST-LEVEL'),
    (['--top', '1', 'sub', '-h'], 'MIDDLE-LEVEL'),           # parent option first
    (['sub', '--x', '1', '-h'], 'MIDDLE-LEVEL'),             # option before help
    (['-h', 'sub'], 'ROOT-LEVEL'),                           # help before the subcommand
    (['--top', 'sub', '-h'], 'ROOT-LEVEL'),                  # 'sub' is a value here
])
def test_eager_help_shows_the_innermost_parser_reached(argv, expected, capsys):
    assert _help_shown(argv, capsys) == expected


@pytest.mark.parametrize('argv, expected', [
    (['sub', '--help', '--bogus'], 'MIDDLE-LEVEL'),
    (['sub', '--bogus', '--help'], 'MIDDLE-LEVEL'),
])
def test_help_wins_over_an_unknown_option_like_argparse(argv, expected, capsys):
    assert _help_shown(argv, capsys) == expected


@pytest.mark.parametrize('argv, expected', [
    # Each of these is an error in argparse, because it processes tokens
    # strictly left to right and fails before it reaches --help. Here help
    # takes priority over every other problem (documented in the README).
    (['--port', 'abc', '--help'], 'ROOT-LEVEL'),            # invalid value first
    (['--top', '--help'], 'ROOT-LEVEL'),                    # option would consume --help
    (['sub', '--x', '--help'], 'MIDDLE-LEVEL'),             # option missing its value
    (['nope', '--help'], 'ROOT-LEVEL'),                     # unknown subcommand
])
def test_help_takes_priority_over_errors_that_argparse_reports(argv, expected, capsys):
    assert _help_shown(argv, capsys) == expected


def test_help_after_double_dash_is_not_help(capsys):
    Cli().parse(['sub', 'deep', '--', '-h'])        # '-h' is just a positional
    assert capsys.readouterr().out == ''
