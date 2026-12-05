import pytest

from saxargparse import SAXHandler, argument


def _names(cls):
    from saxargparse._handler import _collect_subparsers
    return list(_collect_subparsers(cls))


def test_nested_class_name_fallback():
    class CLI(SAXHandler):
        class Start(SAXHandler):
            pass
        class Stop(SAXHandler):
            pass
    assert _names(CLI) == ['Start', 'Stop']


def test_nested_explicit_name():
    class CLI(SAXHandler):
        class Start(SAXHandler):
            name = 'start'
        class Stop(SAXHandler):
            name = 'stop'
    assert set(_names(CLI)) == {'start', 'stop'}


def test_assigned_class_uses_attr_name():
    class InnerParser(SAXHandler):
        pass
    class CLI(SAXHandler):
        inner = InnerParser
    assert _names(CLI) == ['inner']


def test_assigned_class_explicit_name_wins():
    class InnerParser(SAXHandler):
        name = 'custom'
    class CLI(SAXHandler):
        foo = InnerParser
    assert _names(CLI) == ['custom']


def test_attr_name_ignored_when_name_set():
    class Sub(SAXHandler):
        name = 'canonical'
    class CLI(SAXHandler):
        whatever = Sub
    assert _names(CLI) == ['canonical']


def test_no_name_no_attr_fallback():
    """A SAXHandler subclass without name uses attr/class name."""
    class Foo(SAXHandler):
        pass
    class CLI(SAXHandler):
        class Bar(SAXHandler):
            pass
        assigned = Foo
    assert set(_names(CLI)) == {'Bar', 'assigned'}


def test_opt_out_with_name_none():
    class _Helper(SAXHandler):
        name = None
    class CLI(SAXHandler):
        helper = _Helper
        class Real(SAXHandler):
            name = 'real'
    assert _names(CLI) == ['real']


def test_inherited_name():
    class Shared(SAXHandler):
        name = 'shared'
    class CLI(SAXHandler):
        class A(Shared):
            pass
        class B(Shared):
            pass
    # Both inherit 'shared' → duplicate
    with pytest.raises(ValueError, match='duplicate subparser name'):
        _names(CLI)


def test_subclass_overrides_name():
    class Shared(SAXHandler):
        name = 'shared'
    class CLI(SAXHandler):
        class A(Shared):
            name = 'a'
        class B(Shared):
            name = 'b'
    assert set(_names(CLI)) == {'a', 'b'}


def test_inheritance_add():
    class Base(SAXHandler):
        class Start(SAXHandler):
            name = 'start'
    class Prod(Base):
        class Stop(SAXHandler):
            name = 'stop'
    assert set(_names(Prod)) == {'start', 'stop'}


def test_inheritance_override():
    class Base(SAXHandler):
        class Cmd(SAXHandler):
            name = 'cmd'
            help = 'base'
    class Prod(Base):
        class Cmd(SAXHandler):
            name = 'cmd'
            help = 'prod'
    subs = __import__('saxargparse._handler', fromlist=['_collect_subparsers'])._collect_subparsers(Prod)
    assert subs['cmd'].help == 'prod'


def test_duplicate_name_same_body():
    class CLI(SAXHandler):
        class A(SAXHandler):
            name = 'cmd'
        class B(SAXHandler):
            name = 'cmd'
    with pytest.raises(ValueError, match='duplicate subparser name'):
        _names(CLI)


def test_same_class_two_attrs_raises():
    class Shared(SAXHandler):
        pass  # no name; aliases intent
    class CLI(SAXHandler):
        a = Shared
        b = Shared
    with pytest.raises(ValueError, match='use aliases= instead'):
        _names(CLI)


def test_same_class_same_name_ok():
    class Shared(SAXHandler):
        name = 'shared'
    class CLI(SAXHandler):
        a = Shared
        b = Shared
    assert _names(CLI) == ['shared']


def test_name_must_be_string_or_none():
    class Bad(SAXHandler):
        name = 42
    class CLI(SAXHandler):
        bad = Bad
    with pytest.raises(TypeError, match='name must be str or None'):
        _names(CLI)


def test_saxhandler_itself_not_subparser():
    class CLI(SAXHandler):
        handler = SAXHandler      # the base itself
        class Real(SAXHandler):
            name = 'real'
    assert _names(CLI) == ['real']