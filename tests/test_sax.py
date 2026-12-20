"""Consistency tests for the declarative decorators."""

import inspect
from dataclasses import dataclass

import pytest

from saxargparse import ArgumentError, Parser, SAXParser, make_action
from saxargparse._sax import argument


def test_argument_signature_matches_make_action():
    """Every kwarg in make_action is a named param on @argument."""
    factory_kw = {
        p.name for p in inspect.signature(make_action).parameters.values()
        if p.kind == inspect.Parameter.KEYWORD_ONLY
        and p.name != 'option_strings'
    }
    decorator_kw = {
        p.name for p in inspect.signature(argument).parameters.values()
        if p.kind == inspect.Parameter.KEYWORD_ONLY
    }
    assert decorator_kw == factory_kw, (
        f'missing on @argument: {factory_kw - decorator_kw}; '
        f'extra on @argument: {decorator_kw - factory_kw}'
    )


def test_main_does_not_double_call_post_init():
    """__post_init__ runs once at construction, not again in main()."""
    calls = []

    @dataclass
    class Cfg:
        verbose: bool = False
        def __post_init__(self):
            calls.append('post_init')

    class CLI(SAXParser):
        PROG = 'tool'
        verbose: bool = False

        @argument('-v', '--verbose', flag=True)
        def _v(self, ev):
            self.sink.verbose = True

    cfg = Cfg()
    assert calls == ['post_init']        # once from construction
    CLI(sink=cfg).main(['-v'])
    assert cfg.verbose is True
    assert calls == ['post_init']        # unchanged — main() didn't call it again


def test_main_prints_string_system_exit_to_stderr(capsys):
    """SystemExit('msg') → prints msg to stderr, returns 1."""
    class CLI(SAXParser):
        PROG = 'tool'

        def on_end(self, ev):
            raise SystemExit('fatal error')

    rc = CLI().main([])
    assert rc == 1
    assert 'fatal error' in capsys.readouterr().err


def test_main_int_system_exit_unchanged(capsys):
    """SystemExit(2) → returns 2, no stderr output."""
    class CLI(SAXParser):
        PROG = 'tool'

        def on_end(self, ev):
            raise SystemExit(2)

    rc = CLI().main([])
    assert rc == 2
    assert capsys.readouterr().err == ''


def test_plain_override_of_decorated_method_raises():
    """A non-decorated method cannot silently shadow a decorated one."""
    class Base(SAXParser):
        @argument('--foo')
        def _foo(self, ev):
            pass

    class Sub(Base):
        def _foo(self, ev):      # forgot @argument
            pass

    with pytest.raises(ValueError, match='without re-decorating'):
        Sub()._compile()


def test_redecorated_override_works():
    """Re-applying the decorator on the override is the valid path."""
    calls = []

    class Base(SAXParser):
        @argument('--foo')
        def _foo(self, ev):
            calls.append('base')

    class Sub(Base):
        @argument('--foo')
        def _foo(self, ev):
            calls.append('sub')

    s = Sub()
    s.parse(['--foo', 'x'])
    assert calls == ['sub']


def test_parse_into_does_not_double_call_post_init():
    """parse_into does not call __post_init__ a second time."""
    calls = []

    @dataclass
    class Cfg:
        verbose: bool = False
        def __post_init__(self):
            calls.append('post_init')

    p = Parser(prog='tool', add_help=False)
    p.add_argument('-v', '--verbose', flag=True)

    cfg = p.parse_into(Cfg, ['-v'])
    assert cfg.verbose is True
    assert calls == ['post_init']        # only the construction call


def test_dispatch_stack_is_reset_after_an_error_in_a_subparser():
    class CLI(SAXParser):
        class Sub(SAXParser):
            name = 'sub'

            @argument('--n', type=int)
            def _n(self, ev):
                pass

    cli = CLI()
    with pytest.raises(ArgumentError):
        cli.parse(['sub', '--n', 'x'])
    assert cli._stack == [cli]          # not left holding the child frame


def test_dispatch_stack_is_reset_after_help_exits_from_a_subparser():
    class CLI(SAXParser):
        PROG = 'tool'

        class Sub(SAXParser):
            name = 'sub'

    cli = CLI()
    with pytest.raises(SystemExit):
        cli.parse(['sub', '-h'])
    assert cli._stack == [cli]
