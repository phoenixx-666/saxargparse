from saxargparse import (
    Parser, SUPPRESS,
    SAXHandler, argument,
)


def _help(cls):
    return cls()._compile().format_help()


# ---------------------------------------------------------------- basic
def test_usage_line_basic():
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('files', nargs='+', metavar='FILE')
        def _files(self, ev): ...

        @argument('-v', '--verbose', flag=True)
        def _v(self, ev): ...

    first = _help(CLI).splitlines()[0]
    assert first == 'usage: tool [-h] [-v] FILE [FILE ...]'


def test_usage_line_long_first_is_respected():
    """Declaration order for option strings preserved; -h always first."""
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('--verbose', '-v', flag=True)
        def _v(self, ev): ...

    first = _help(CLI).splitlines()[0]
    assert first == 'usage: tool [-h] [--verbose]'


# ----------------------------------------------------------- sections
def test_positional_section():
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('files', nargs='+', metavar='FILE', help='input files')
        def _files(self, ev): ...

    out = _help(CLI)
    assert 'positional arguments:' in out
    assert 'FILE' in out
    assert 'input files' in out


def test_options_section():
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('-v', '--verbose', flag=True, help='verbose')
        def _v(self, ev): ...

    out = _help(CLI)
    assert 'options:' in out
    assert '-v, --verbose' in out


def test_empty_section_dropped():
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('-v', '--verbose', flag=True, help='verbose')
        def _v(self, ev): ...

    out = _help(CLI)
    assert 'positional arguments:' not in out
    assert 'options:' in out


def test_suppressed_help_hidden():
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('--secret', help=SUPPRESS)
        def _s(self, ev): ...

        @argument('--visible', help='shown')
        def _v(self, ev): ...

    out = _help(CLI)
    assert '--secret' not in out
    assert '--visible' in out


# ------------------------------------------------- metavar / choices
def test_metavar_override():
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('-o', '--output', metavar='PATH')
        def _o(self, ev): ...

    out = _help(CLI)
    assert '-o, --output PATH' in out


def test_default_metavar_dest_upper():
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('-o', '--output')
        def _o(self, ev): ...

    assert 'OUTPUT' in _help(CLI)


def test_choices_in_usage():
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('--mode', choices=['fast', 'slow'])
        def _m(self, ev): ...

    assert '{fast,slow}' in _help(CLI)


# --------------------------------------------------------- nargs forms
def test_nargs_star_positional():
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('files', nargs='*', metavar='F')
        def _f(self, ev): ...

    out = _help(CLI)
    assert '[F ...]' in out
    pos_section = out.split('positional arguments:')[1].split('\n\n')[0]
    assert '  F' in pos_section


def test_nargs_plus_positional():
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('files', nargs='+', metavar='F')
        def _f(self, ev): ...

    assert 'F [F ...]' in _help(CLI)


def test_nargs_int_positional():
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('coords', nargs=2, metavar='N')
        def _c(self, ev): ...

    assert 'N N' in _help(CLI)


# ------------------------------------------------- multi-handler display
def test_multi_handler_two_lines():
    class CLI(SAXHandler):
        PROG = 'color'

        @argument('--color', flag=True, help='auto-detect')
        def _auto(self, ev): ...

        @argument('--color', metavar='WHEN', help='explicit')
        def _set(self, ev): ...

    out = _help(CLI)
    assert out.count('--color') >= 2
    assert 'auto-detect' in out
    assert 'explicit' in out


# ----------------------------------------------------- alignment / wrap
def test_help_wraps_long_text():
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('--x', help='lorem ipsum ' * 20)
        def _x(self, ev): ...

    out = _help(CLI)
    body = [ln for ln in out.splitlines() if ln.startswith('   ')]
    assert len(body) > 1


def test_help_alignment_consistent():
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('-a', '--aaa', help='first help')
        def _a(self, ev): ...

        @argument('-b', '--bbb', help='second help')
        def _b(self, ev): ...

    out = _help(CLI)
    help_lines = [ln for ln in out.splitlines()
                  if 'first help' in ln or 'second help' in ln]
    assert len(help_lines) == 2
    cols = [ln.index('first help') if 'first help' in ln
            else ln.index('second help') for ln in help_lines]
    assert len(set(cols)) == 1


# ------------------------------------------------ default interpolation
def test_default_interpolation():
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('--level', type=int, default=3,
                  help='verbosity (default: %(default)s)')
        def _l(self, ev): ...

    assert 'default: 3' in _help(CLI)


# ----------------------------------------------- alternate formatters
def test_argument_defaults_formatter():
    from saxargparse._formatter import ArgumentDefaultsHelpFormatter

    class CLI(SAXHandler):
        PROG = 'tool'
        FORMATTER = ArgumentDefaultsHelpFormatter

        @argument('--level', default=3, help='verbosity')
        def _l(self, ev): ...

    assert 'default: 3' in _help(CLI)


def test_raw_description_formatter():
    from saxargparse._formatter import RawDescriptionHelpFormatter

    class CLI(SAXHandler):
        PROG = 'tool'
        DESCRIPTION = 'Line 1\nLine 2\nLine 3'
        FORMATTER = RawDescriptionHelpFormatter

        @argument('-v', '--verbose', flag=True, help='v')
        def _v(self, ev): ...

    out = _help(CLI)
    assert 'Line 1\nLine 2\nLine 3' in out


def test_nargs_range_0_1():
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('files', nargs='0-1', metavar='F')
        def _f(self, ev): ...

    # 0-1 renders identically to '?' positional: [F]
    assert '[F]' in _help(CLI)


def test_nargs_range_2_plus():
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('files', nargs='2+', metavar='F')
        def _f(self, ev): ...

    # usage shows F F [F ...]
    assert 'F F [F ...]' in _help(CLI)


def test_nargs_range_2_4():
    class CLI(SAXHandler):
        PROG = 'tool'

        @argument('files', nargs='2-4', metavar='F')
        def _f(self, ev): ...

    assert 'F F [F [F]]' in _help(CLI)