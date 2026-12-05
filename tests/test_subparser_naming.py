import pytest

from saxargparse import SAXParser, argument


def _names(cls):
    from saxargparse._sax import _collect_subparsers
    return list(_collect_subparsers(cls))


def test_nested_class_name_fallback():
    class CLI(SAXParser):
        class Start(SAXParser):
            pass
        class Stop(SAXParser):
            pass
    assert _names(CLI) == ['Start', 'Stop']


def test_nested_explicit_name():
    class CLI(SAXParser):
        class Start(SAXParser):
            name = 'start'
        class Stop(SAXParser):
            name = 'stop'
    assert set(_names(CLI)) == {'start', 'stop'}


def test_assigned_class_uses_attr_name():
    class InnerParser(SAXParser):
        pass
    class CLI(SAXParser):
        inner = InnerParser
    assert _names(CLI) == ['inner']


def test_assigned_class_explicit_name_wins():
    class InnerParser(SAXParser):
        name = 'custom'
    class CLI(SAXParser):
        foo = InnerParser
    assert _names(CLI) == ['custom']


def test_attr_name_ignored_when_name_set():
    class Sub(SAXParser):
        name = 'canonical'
    class CLI(SAXParser):
        whatever = Sub
    assert _names(CLI) == ['canonical']


def test_no_name_no_attr_fallback():
    """A SAXHandler subclass without name uses attr/class name."""
    class Foo(SAXParser):
        pass
    class CLI(SAXParser):
        class Bar(SAXParser):
            pass
        assigned = Foo
    assert set(_names(CLI)) == {'Bar', 'assigned'}


def test_opt_out_with_name_none():
    class _Helper(SAXParser):
        name = None
    class CLI(SAXParser):
        helper = _Helper
        class Real(SAXParser):
            name = 'real'
    assert _names(CLI) == ['real']


def test_inherited_name():
    class Shared(SAXParser):
        name = 'shared'
    class CLI(SAXParser):
        class A(Shared):
            pass
        class B(Shared):
            pass
    # Both inherit 'shared' → duplicate
    with pytest.raises(ValueError, match='duplicate subparser name'):
        _names(CLI)


def test_subclass_overrides_name():
    class Shared(SAXParser):
        name = 'shared'
    class CLI(SAXParser):
        class A(Shared):
            name = 'a'
        class B(Shared):
            name = 'b'
    assert set(_names(CLI)) == {'a', 'b'}


def test_inheritance_add():
    class Base(SAXParser):
        class Start(SAXParser):
            name = 'start'
    class Prod(Base):
        class Stop(SAXParser):
            name = 'stop'
    assert set(_names(Prod)) == {'start', 'stop'}


def test_inheritance_override():
    class Base(SAXParser):
        class Cmd(SAXParser):
            name = 'cmd'
            help = 'base'
    class Prod(Base):
        class Cmd(SAXParser):
            name = 'cmd'
            help = 'prod'
    subs = __import__('saxargparse._sax', fromlist=['_collect_subparsers'])._collect_subparsers(Prod)
    assert subs['cmd'].help == 'prod'


def test_duplicate_name_same_body():
    class CLI(SAXParser):
        class A(SAXParser):
            name = 'cmd'
        class B(SAXParser):
            name = 'cmd'
    with pytest.raises(ValueError, match='duplicate subparser name'):
        _names(CLI)


def test_same_class_two_attrs_raises():
    class Shared(SAXParser):
        pass  # no name; aliases intent
    class CLI(SAXParser):
        a = Shared
        b = Shared
    with pytest.raises(ValueError, match='use aliases= instead'):
        _names(CLI)


def test_same_class_same_name_ok():
    class Shared(SAXParser):
        name = 'shared'
    class CLI(SAXParser):
        a = Shared
        b = Shared
    assert _names(CLI) == ['shared']


def test_name_must_be_string_or_none():
    class Bad(SAXParser):
        name = 42
    class CLI(SAXParser):
        bad = Bad
    with pytest.raises(TypeError, match='name must be str or None'):
        _names(CLI)


def test_saxhandler_itself_not_subparser():
    class CLI(SAXParser):
        handler = SAXParser      # the base itself
        class Real(SAXParser):
            name = 'real'
    assert _names(CLI) == ['real']
