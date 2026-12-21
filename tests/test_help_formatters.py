"""The stock argparse help formatters are public and work everywhere."""
import pytest

import saxargparse
from saxargparse import (
    ArgumentDefaultsHelpFormatter,
    ArgumentParser,
    HelpFormatter,
    MetavarTypeHelpFormatter,
    Parser,
    RawDescriptionHelpFormatter,
    RawTextHelpFormatter,
    SAXParser,
    _formatter,
    argument,
)

NAMES = [
    'HelpFormatter',
    'RawDescriptionHelpFormatter',
    'RawTextHelpFormatter',
    'ArgumentDefaultsHelpFormatter',
    'MetavarTypeHelpFormatter',
]
STOCK = [RawDescriptionHelpFormatter, RawTextHelpFormatter,
         ArgumentDefaultsHelpFormatter, MetavarTypeHelpFormatter]


@pytest.mark.parametrize('name', NAMES)
def test_formatter_is_exported_and_is_the_vendored_class(name):
    assert name in saxargparse.__all__
    assert getattr(saxargparse, name) is getattr(_formatter, name)


@pytest.mark.parametrize('cls', STOCK)
def test_stock_formatters_extend_helpformatter(cls):
    assert issubclass(cls, HelpFormatter)


def _help(fmt, capsys):
    class CLI(SAXParser):
        PROG = 't'
        FORMATTER = fmt
        DESCRIPTION = 'Line one.\n    indented line two.'

        @argument('--n', type=int, default=3,
                  help='how many\n  (keep these\n  line breaks)')
        def _n(self, ev):
            pass

    with pytest.raises(SystemExit):
        CLI().parse(['-h'])
    return capsys.readouterr().out


def _lines(out):
    return [ln.strip() for ln in out.splitlines()]


def test_default_formatter_reflows_text(capsys):
    out = _help(None, capsys)
    assert 'Line one. indented line two.' in out
    assert 'how many (keep these line breaks)' in out


def test_raw_description_keeps_description_line_breaks(capsys):
    out = _help(RawDescriptionHelpFormatter, capsys)
    assert '    indented line two.' in out                 # indentation survives
    assert 'how many (keep these line breaks)' in out      # help is still reflowed


def test_raw_text_keeps_help_line_breaks(capsys):
    out = _help(RawTextHelpFormatter, capsys)
    assert '(keep these' in _lines(out) and 'line breaks)' in _lines(out)
    assert '    indented line two.' in out


def test_argument_defaults_appends_the_default(capsys):
    assert '(default: 3)' in _help(ArgumentDefaultsHelpFormatter, capsys)


def test_metavar_type_uses_the_type_name_as_metavar(capsys):
    assert '--n int' in _help(MetavarTypeHelpFormatter, capsys)


@pytest.mark.parametrize('factory', [Parser, ArgumentParser])
def test_formatters_work_through_parser_and_facade(factory):
    p = factory(prog='t', formatter_class=ArgumentDefaultsHelpFormatter)
    p.add_argument('--n', type=int, default=3, help='how many')
    assert '(default: 3)' in p.format_help()
