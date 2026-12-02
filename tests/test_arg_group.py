import pytest

from saxargparse import SAXHandler, argument, help, SUPPRESS
from saxargparse._handler import arg_group
from saxargparse._parser import Parser


def _parser(cls):
    return cls()._compile()


def _help(cls):
    return _parser(cls).format_help()


# ------------------------------------------------------- tagging basics
def test_tag_creates_group():
    class CLI(SAXHandler):
        @arg_group('Logging', description='how noisy')
        @argument('--verbose', '-v', flag=True)
        def _v(self, ev): ...

    p = _parser(CLI)
    assert 'Logging' in p._arg_groups
    g = p._arg_groups['Logging']
    assert g.id == 'Logging'
    assert g.name == 'Logging'
    assert g.description == 'how noisy'
    assert len(g.actions) == 1


def test_tag_with_id():
    class CLI(SAXHandler):
        @arg_group('Logging options', id='log', description='how noisy')
        @argument('--verbose', '-v', flag=True)
        def _v(self, ev): ...

    p = _parser(CLI)
    assert 'log' in p._arg_groups
    assert 'Logging options' not in p._arg_groups
    g = p._arg_groups['log']
    assert g.id == 'log'
    assert g.name == 'Logging options'
    assert g.title == 'Logging options'


def test_tag_with_title_override():
    class CLI(SAXHandler):
        @arg_group('Logging options', id='log', title='Logging')
        @argument('--verbose', '-v', flag=True)
        def _v(self, ev): ...

    g = _parser(CLI)._arg_groups['log']
    assert g.name == 'Logging options'
    assert g.title == 'Logging'


def test_tag_multi_member_same_id():
    class CLI(SAXHandler):
        @arg_group('Logging', id='log')
        @argument('--verbose', '-v', flag=True)
        def _v(self, ev): ...

        @arg_group('Logging', id='log')
        @argument('--quiet', '-q', flag=True)
        def _q(self, ev): ...

    g = _parser(CLI)._arg_groups['log']
    assert len(g.actions) == 2


def test_tag_by_id_after_creation():
    class CLI(SAXHandler):
        @arg_group('Logging options', id='log')
        @argument('--verbose', '-v', flag=True)
        def _v(self, ev): ...

        @arg_group('log')      # match by id
        @argument('--quiet', '-q', flag=True)
        def _q(self, ev): ...

    p = _parser(CLI)
    assert len(p._arg_groups) == 3       # __positionals__, __options__, log
    assert len(p._arg_groups['log'].actions) == 2


def test_tag_by_name_after_creation():
    class CLI(SAXHandler):
        @arg_group('Logging options', id='log')
        @argument('--verbose', '-v', flag=True)
        def _v(self, ev): ...

        @arg_group('Logging options')   # match by name
        @argument('--quiet', '-q', flag=True)
        def _q(self, ev): ...

    p = _parser(CLI)
    assert len(p._arg_groups['log'].actions) == 2


# ------------------------------------------------------- conflicts
def test_conflicting_description():
    class CLI(SAXHandler):
        @arg_group('Logging', description='A')
        @argument('--verbose', '-v', flag=True)
        def _v(self, ev): ...

        @arg_group('Logging', description='B')
        @argument('--quiet', '-q', flag=True)
        def _q(self, ev): ...

    with pytest.raises(ValueError, match='conflicting descriptions'):
        _parser(CLI)


def test_conflicting_title():
    class CLI(SAXHandler):
        @arg_group('Logging', title='A')
        @argument('--verbose', '-v', flag=True)
        def _v(self, ev): ...

        @arg_group('Logging', title='B')
        @argument('--quiet', '-q', flag=True)
        def _q(self, ev): ...

    with pytest.raises(ValueError, match='conflicting titles'):
        _parser(CLI)


def test_description_merged_from_later_member():
    class CLI(SAXHandler):
        @arg_group('Logging')
        @argument('--verbose', '-v', flag=True)
        def _v(self, ev): ...

        @arg_group('Logging', description='how noisy')
        @argument('--quiet', '-q', flag=True)
        def _q(self, ev): ...

    g = _parser(CLI)._arg_groups['Logging']
    assert g.description == 'how noisy'


# ------------------------------------------------------- bracketing
def test_bracket_basic():
    class CLI(SAXHandler):
        @arg_group.begin('Logging', description='how noisy')
        @argument('--verbose', '-v', flag=True)
        def _v(self, ev): ...

        @argument('--quiet', '-q', flag=True)
        def _q(self, ev): ...

        @arg_group.end()
        @argument('--log-file', metavar='FILE')
        def _f(self, ev): ...

    p = _parser(CLI)
    g = p._arg_groups['Logging']
    assert len(g.actions) == 3


def test_bracket_end_on_last_member():
    class CLI(SAXHandler):
        @arg_group.begin('A')
        @argument('--a1', flag=True)
        def _a1(self, ev): ...

        @arg_group.end()
        @argument('--a2', flag=True)      # last member of A
        def _a2(self, ev): ...

        @argument('--b', flag=True)       # NOT in A
        def _b(self, ev): ...

    p = _parser(CLI)
    assert len(p._arg_groups['A'].actions) == 2
    b_actions = [a for a in p._arg_groups['__options__'].actions
                 if '--b' in a.option_strings]
    assert len(b_actions) == 1


def test_bracket_implicit_close_on_new_begin():
    class CLI(SAXHandler):
        @arg_group.begin('A')
        @argument('--a1', flag=True)
        def _a1(self, ev): ...

        @arg_group.begin('B')
        @argument('--b1', flag=True)
        def _b1(self, ev): ...

        @arg_group.end()
        @argument('--b2', flag=True)
        def _b2(self, ev): ...

    p = _parser(CLI)
    assert len(p._arg_groups['A'].actions) == 1
    assert len(p._arg_groups['B'].actions) == 2


def test_bracket_auto_closes_at_class_boundary():
    class Base(SAXHandler):
        @arg_group.begin('BaseLog')
        @argument('--verbose', '-v', flag=True)
        def _v(self, ev): ...

    class Sub(Base):
        @argument('--region')
        def _region(self, ev): ...

    p = _parser(Sub)
    assert len(p._arg_groups['BaseLog'].actions) == 1
    region = [a for a in p._arg_groups['__options__'].actions
              if '--region' in a.option_strings]
    assert len(region) == 1


def test_bracket_end_with_no_begin():
    class CLI(SAXHandler):
        @arg_group.end()
        @argument('--x', flag=True)
        def _x(self, ev): ...

    with pytest.raises(ValueError, match='no matching @arg_group.begin'):
        _parser(CLI)


def test_bracket_unclosed_at_end_of_walk():
    class CLI(SAXHandler):
        @arg_group.begin('X')
        @argument('--x', flag=True)
        @argument('--y', flag=True)       # would inherit X, no end
        def _x(self, ev): ...

    with pytest.raises(ValueError, match='unclosed'):
        _parser(CLI)


def test_bracket_with_id():
    class CLI(SAXHandler):
        @arg_group.begin('Logging options', id='log')
        @argument('--verbose', '-v', flag=True)
        def _v(self, ev): ...

        @arg_group.end()
        @argument('--quiet', '-q', flag=True)
        def _q(self, ev): ...

    p = _parser(CLI)
    g = p._arg_groups['log']
    assert g.name == 'Logging options'
    assert len(g.actions) == 2


# ------------------------------------------------------- mixed-mode errors
def test_tag_inside_bracket_errors():
    class CLI(SAXHandler):
        @arg_group.begin('A')
        @argument('--a', flag=True)
        def _a(self, ev): ...

        @arg_group('B')
        @argument('--b', flag=True)
        def _b(self, ev): ...

        @arg_group.end()
        @argument('--c', flag=True)
        def _c(self, ev): ...

    with pytest.raises(ValueError, match='inside an open'):
        _parser(CLI)


def test_tag_then_begin_same_id_errors():
    class CLI(SAXHandler):
        @arg_group('X')
        @argument('--a', flag=True)
        def _a(self, ev): ...

        @arg_group.begin('X')
        @argument('--b', flag=True)
        def _b(self, ev): ...

    with pytest.raises(ValueError, match='created via @arg_group.tag'):
        _parser(CLI)


def test_begin_then_tag_extends_group():
    """Tag after begin (bracket already closed) extends the group."""
    class CLI(SAXHandler):
        @arg_group.begin('X')
        @argument('--a', flag=True)
        def _a(self, ev): ...

        @arg_group.end()
        @argument('--b', flag=True)
        def _b(self, ev): ...

        @arg_group('X')
        @argument('--c', flag=True)
        def _c(self, ev): ...

    p = _parser(CLI)
    assert len(p._arg_groups['X'].actions) == 3


# ------------------------------------------------------- help / version
def test_help_inside_bracket_errors():
    class CLI(SAXHandler):
        @arg_group.begin('A')
        @help('-?', help_text='help')
        def _h(self, ev): ...

        @arg_group.end()
        @argument('--x', flag=True)
        def _x(self, ev): ...

    with pytest.raises(ValueError, match='@help cannot be used inside'):
        _parser(CLI)


# ------------------------------------------------------- rendering
def test_help_renders_tagged_group():
    class CLI(SAXHandler):
        @argument('files', nargs='+', metavar='FILE',
                  help='input files')
        def _files(self, ev): ...

        @arg_group('Logging', description='how noisy')
        @argument('--verbose', '-v', flag=True, help='verbose')
        def _v(self, ev): ...

    out = _help(CLI)
    assert 'Logging:' in out
    assert 'how noisy' in out
    assert '--verbose' in out
    pos_i = out.index('positional arguments')
    opt_i = out.index('options')
    log_i = out.index('Logging:')
    assert pos_i < opt_i < log_i


def test_help_empty_group_dropped():
    class CLI(SAXHandler):
        @arg_group('Empty')
        @argument('--x', help=SUPPRESS)
        def _x(self, ev): ...

    out = _help(CLI)
    assert 'Empty:' not in out


def test_help_uses_title_override():
    class CLI(SAXHandler):
        @arg_group('Logging options', id='log', title='Logging')
        @argument('-v', '--verbose', flag=True, help='verbose')
        def _v(self, ev): ...

    out = _help(CLI)
    assert 'Logging:' in out
    assert 'Logging options:' not in out


def test_help_multi_group_order():
    class CLI(SAXHandler):
        @arg_group('First')
        @argument('--a', flag=True)
        def _a(self, ev): ...

        @arg_group('Second')
        @argument('--b', flag=True)
        def _b(self, ev): ...

        @arg_group('Third')
        @argument('--c', flag=True)
        def _c(self, ev): ...

    out = _help(CLI)
    first_i = out.index('First:')
    second_i = out.index('Second:')
    third_i = out.index('Third:')
    assert first_i < second_i < third_i


# ------------------------------------------------------- parse_into routing
def test_grouped_action_parses_into_target():
    from saxargparse import Namespace
    from dataclasses import dataclass, field

    @dataclass
    class Config:
        verbose: bool = False
        files: list[str] = field(default_factory=list)

    class CLI(SAXHandler):
        @argument('files', nargs='+')
        def _files(self, ev): self.sink.files = ev.values

        @arg_group('Logging')
        @argument('--verbose', '-v', flag=True)
        def _v(self, ev): self.sink.verbose = True

    cfg = Config()
    CLI(sink=cfg).parse(['-v', 'a.txt'])
    assert cfg.verbose is True
    assert cfg.files == ['a.txt']