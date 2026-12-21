"""Overriding and removing inherited options.

A plain method keeps the inherited declaration and replaces only the
handler; ``None`` removes the option; a decorated method redeclares it.
"""
import pytest

from saxargparse import SAXParser, arg_group, argument, mutex_group


def _help(cls, capsys):
    with pytest.raises(SystemExit):
        cls().parse(['-h'])
    return capsys.readouterr().out


def _option_lines(help_text):
    return [ln.split()[0].rstrip(',') for ln in help_text.splitlines()
            if ln.startswith('  -')]


class Base(SAXParser):
    PROG = 'tool'

    @argument('--level', type=int, help='verbosity')
    def _level(self, ev):
        self.calls = [*getattr(self, 'calls', []), ('base', ev.values)]

    @argument('--name')
    def _name(self, ev):
        pass


# ---- plain method: same declaration, new handler -------------------------

def test_plain_override_replaces_the_handler_and_keeps_the_declaration():
    class Sub(Base):
        def _level(self, ev):
            self.calls = [('sub', ev.values)]

    s = Sub()
    s.parse(['--level', '5'])
    assert s.calls == [('sub', 5)]          # new handler ran, value converted by the
    #                                        inherited type=int declaration


def test_plain_override_can_call_the_inherited_handler():
    class Sub(Base):
        def _level(self, ev):
            super()._level(ev)
            self.calls.append(('sub', ev.values))

    s = Sub()
    s.parse(['--level', '7'])
    assert s.calls == [('base', 7), ('sub', 7)]


def test_inherited_declaration_is_enforced_for_the_override():
    class Sub(Base):
        def _level(self, ev):
            pass

    with pytest.raises(Exception, match='invalid int value'):
        Sub().parse(['--level', 'abc'])


def test_plain_override_keeps_help_text_and_position(capsys):
    class Sub(Base):
        def _level(self, ev):
            pass

    base_help, sub_help = _help(Base, capsys), _help(Sub, capsys)
    assert 'verbosity' in sub_help
    assert _option_lines(sub_help) == _option_lines(base_help)


def test_override_chain_across_several_levels():
    class Mid(Base):
        def _level(self, ev):
            super()._level(ev)
            self.calls.append(('mid', ev.values))

    class Leaf(Mid):
        def _level(self, ev):
            super()._level(ev)
            self.calls.append(('leaf', ev.values))

    s = Leaf()
    s.parse(['--level', '2'])
    assert s.calls == [('base', 2), ('mid', 2), ('leaf', 2)]


def test_plain_override_of_a_redecorated_method_uses_the_redeclared_option():
    class Mid(Base):
        @argument('--level', type=float)       # redeclared: now a float
        def _level(self, ev):
            pass

    class Leaf(Mid):
        def _level(self, ev):
            self.calls = [('leaf', ev.values)]

    s = Leaf()
    s.parse(['--level', '1.5'])
    assert s.calls == [('leaf', 1.5)]


def test_mixin_defining_the_same_name_overrides_by_mro():
    class Audit:
        def _level(self, ev):
            self.calls = [('mixin', ev.values)]

    class Sub(Audit, Base):
        pass

    s = Sub()
    s.parse(['--level', '3'])
    assert s.calls == [('mixin', 3)]


def test_override_works_inside_a_subcommand():
    class Root(SAXParser):
        class Child(Base):
            name = 'child'

            def _level(self, ev):
                self.calls = [('child-override', ev.values)]

    root = Root()
    root.parse(['child', '--level', '4'])
    assert root._subhandlers['child'].calls == [('child-override', 4)]


# ---- None: remove the option ---------------------------------------------

def test_none_removes_the_option_from_help(capsys):
    class Sub(Base):
        _level = None

    sub_help = _help(Sub, capsys)
    assert '--level' not in sub_help
    assert '--name' in sub_help                  # siblings are untouched


def test_removed_option_is_no_longer_recognised():
    seen = []

    class Sub(Base):
        _level = None

        def on_unknown_option(self, ev):
            seen.append(ev.option_string)

    s = Sub()
    s.parse(['--level', '5', '--name', 'x'])
    assert seen == ['--level']
    assert not hasattr(s, 'calls')               # the inherited handler never ran


def test_a_deeper_subclass_can_bring_a_removed_option_back():
    class Sub(Base):
        _level = None

    class Back(Sub):
        @argument('--level', type=int)
        def _level(self, ev):
            self.calls = [('back', ev.values)]

    s = Back()
    s.parse(['--level', '9'])
    assert s.calls == [('back', 9)]


def test_plain_method_after_a_removal_does_not_resurrect_the_option(capsys):
    class Sub(Base):
        _level = None

    class Leaf(Sub):
        def _level(self, ev):                    # an ordinary method now
            raise AssertionError('must not be registered as a handler')

    assert '--level' not in _help(Leaf, capsys)
    Leaf().parse(['--level', '1'])               # unknown option: ignored by default


def test_removal_inside_an_arg_group_keeps_the_rest_of_the_group(capsys):
    class Net(SAXParser):
        PROG = 'tool'

        @arg_group('Network')
        @argument('--host')
        def _host(self, ev):
            pass

        @arg_group('Network')
        @argument('--port', type=int)
        def _port(self, ev):
            pass

    class Local(Net):
        _port = None

    out = _help(Local, capsys)
    assert 'Network' in out and '--host' in out and '--port' not in out


def test_none_on_a_name_that_was_never_an_option_is_just_an_attribute():
    class Plain(SAXParser):
        helper = None

    class Sub(Plain):
        helper = None

    Sub().parse([])                              # nothing to resolve, no error


# ---- removing options from groups -----------------------------------------

def _mutex_cli(required):
    class Mx(SAXParser):
        PROG = 't'

        @mutex_group('fmt', required=required)
        @argument('--json', flag=True)
        def _j(self, ev):
            pass

        @mutex_group('fmt', required=required)
        @argument('--yaml', flag=True)
        def _y(self, ev):
            pass

    return Mx


def _usage(cls, capsys):
    return _help(cls, capsys).splitlines()[0]


def test_required_mutex_group_losing_a_member_makes_the_other_required(capsys):
    class Sub(_mutex_cli(required=True)):
        _y = None

    assert _usage(Sub, capsys) == 'usage: t [-h] --json'
    with pytest.raises(Exception, match='--json is required'):
        Sub().parse([])
    Sub().parse(['--json'])


def test_optional_mutex_group_losing_a_member_leaves_a_plain_option(capsys):
    class Sub(_mutex_cli(required=False)):
        _y = None

    assert _usage(Sub, capsys) == 'usage: t [-h] [--json]'
    Sub().parse([])
    Sub().parse(['--json'])


def test_mutex_group_losing_every_member_no_longer_applies(capsys):
    class Sub(_mutex_cli(required=True)):
        _j = None
        _y = None

    assert _usage(Sub, capsys) == 'usage: t [-h]'
    Sub().parse([])                              # nothing is required any more


def test_arg_group_losing_every_member_disappears_from_help(capsys):
    class Net(SAXParser):
        PROG = 't'

        @arg_group('Network')
        @argument('--host')
        def _host(self, ev):
            pass

        @arg_group('Network')
        @argument('--port')
        def _port(self, ev):
            pass

        @argument('--other')
        def _other(self, ev):
            pass

    class Some(Net):
        _port = None

    class NoNet(Some):
        _host = None

    assert 'Network' in _help(Some, capsys)
    out = _help(NoNet, capsys)
    assert 'Network' not in out and '--other' in out


# ---- shadowing with something that is neither a function nor None ---------
# The error is raised at the class statement, not at the first parse().

SHADOWS = [
    'property(lambda self: 1)',
    'staticmethod(lambda ev: None)',
    '42',
]


@pytest.mark.parametrize('shadow', SHADOWS)
def test_shadowing_a_decorated_method_fails_at_class_definition(shadow):
    ns = {'Base': Base}
    with pytest.raises(ValueError, match='shadows the decorated method'):
        exec(f'class Sub(Base):\n    _level = {shadow}\n', ns)


def test_the_error_names_the_class_and_the_way_out():
    ns = {'Base': Base}
    with pytest.raises(ValueError) as ei:
        exec('class Broken(Base):\n    _level = 42\n', ns)
    msg = str(ei.value)
    assert 'Broken._level' in msg and 'Base._level' in msg
    assert 'None' in msg and 're-apply the decorator' in msg


def test_a_bad_override_in_a_subcommand_fails_when_the_outer_class_is_built():
    with pytest.raises(ValueError, match='shadows the decorated method'):
        class Root(SAXParser):
            class Child(Base):
                name = 'child'
                _level = property(lambda self: 1)


def test_valid_overrides_and_removals_are_accepted_at_class_definition():
    class Plain(Base):
        def _level(self, ev):
            pass

    class Removed(Base):
        _level = None

    class Redeclared(Base):
        @argument('--level')
        def _level(self, ev):
            pass

    assert issubclass(Plain, Base) and issubclass(Removed, Base) and issubclass(Redeclared, Base)


def test_init_subclass_stays_cooperative_with_mixins_and_class_keywords():
    seen = []

    class Hook:
        def __init_subclass__(cls, tag=None, **kwargs):
            super().__init_subclass__(**kwargs)
            seen.append((cls.__name__, tag))

    class Mixed(SAXParser, Hook, tag='x'):
        pass

    assert seen == [('Mixed', 'x')]
