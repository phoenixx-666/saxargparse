import pytest

from saxargparse import SAXParser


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
