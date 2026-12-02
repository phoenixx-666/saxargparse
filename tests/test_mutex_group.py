import pytest

from saxargparse import (
    SAXHandler, argument, argument as _a, Namespace, ArgumentError, SUPPRESS,
    OptionEvent, PositionalEvent,
    MutexViolationEvent, MutexRequiredEvent,
)
from saxargparse._handler import arg_group, mutex_group


def _parser(cls):
    return cls()._compile()


def _help(cls):
    return _parser(cls).format_help()


# --------------------------------------------------------- tag mode
def test_tag_creates_group():
    class CLI(SAXHandler):
        @mutex_group('format', required=True)
        @argument('--json', flag=True)
        def _json(self, ev): ...

        @mutex_group('format', required=True)
        @argument('--yaml', flag=True)
        def _yaml(self, ev): ...

    p = _parser(CLI)
    mg = p._mutex_groups['format']
    assert mg.id == 'format'
    assert mg.name == 'format'
    assert mg.required is True
    assert len(mg.actions) == 2


def test_tag_with_id_only():
    class CLI(SAXHandler):
        @mutex_group(id='mode')
        @argument('--fast', flag=True)
        def _fast(self, ev): ...

        @mutex_group(id='mode')
        @argument('--slow', flag=True)
        def _slow(self, ev): ...

    p = _parser(CLI)
    mg = p._mutex_groups['mode']
    assert mg.id == 'mode'
    assert mg.name is None


def test_tag_with_name_and_id():
    class CLI(SAXHandler):
        @mutex_group('output mode', id='out', required=True)
        @argument('--json', flag=True)
        def _j(self, ev): ...

        @mutex_group(id='out', required=True)
        @argument('--yaml', flag=True)
        def _y(self, ev): ...

    p = _parser(CLI)
    mg = p._mutex_groups['out']
    assert mg.id == 'out'
    assert mg.name == 'output mode'


# ------------------------------------------------------ violation
def test_violation_fires_event():
    class CLI(SAXHandler):
        @mutex_group('mode')
        @argument('--fast', flag=True)
        def _f(self, ev): ...

        @mutex_group('mode')
        @argument('--slow', flag=True)
        def _s(self, ev): ...

    p = _parser(CLI)
    evs = list(p.iter_events(['--fast', '--slow']))
    mutex = [e for e in evs if isinstance(e, MutexViolationEvent)]
    assert len(mutex) == 1
    assert mutex[0].group_id == 'mode'
    # offender event never fires
    opts = [e for e in evs if isinstance(e, OptionEvent)]
    assert [o.option_string for o in opts] == ['--fast']


def test_violation_message_no_name():
    class CLI(SAXHandler):
        @mutex_group(id='m')
        @argument('--fast', flag=True)
        def _f(self, ev): ...

        @mutex_group(id='m')
        @argument('--slow', flag=True)
        def _s(self, ev): ...

    p = _parser(CLI)
    evs = list(p.iter_events(['--fast', '--slow']))
    v = [e for e in evs if isinstance(e, MutexViolationEvent)][0]
    assert 'not allowed with argument --fast' in v.message
    assert 'mutually exclusive group' not in v.message


def test_violation_message_with_name():
    class CLI(SAXHandler):
        @mutex_group('output mode', id='out')
        @argument('--fast', flag=True)
        def _f(self, ev): ...

        @mutex_group(id='out')
        @argument('--slow', flag=True)
        def _s(self, ev): ...

    p = _parser(CLI)
    evs = list(p.iter_events(['--fast', '--slow']))
    v = [e for e in evs if isinstance(e, MutexViolationEvent)][0]
    assert "not allowed with argument --fast" in v.message
    assert "(mutually exclusive group: 'output mode')" in v.message


def test_violation_handler_raises():
    class CLI(SAXHandler):
        @mutex_group('mode')
        @argument('--fast', flag=True)
        def _f(self, ev): self.fast = True

        @mutex_group('mode')
        @argument('--slow', flag=True)
        def _s(self, ev): self.slow = True

    with pytest.raises(ArgumentError) as ei:
        CLI().parse(['--fast', '--slow'])
    assert 'not allowed with argument --fast' in str(ei.value)


def test_violation_handler_override():
    seen = []

    class CLI(SAXHandler):
        @mutex_group('mode')
        @argument('--fast', flag=True)
        def _f(self, ev): self.fast = True

        @mutex_group('mode')
        @argument('--slow', flag=True)
        def _s(self, ev): self.slow = True

        def on_mutex_violation(self, ev):
            seen.append(ev)

    c = CLI()
    c.parse(['--fast', '--slow'])
    assert len(seen) == 1
    assert c.fast is True
    assert not hasattr(c, 'slow') or c.slow is not True


def test_violation_exposes_wrapped_event():
    class CLI(SAXHandler):
        @mutex_group('mode')
        @argument('--fast', flag=True)
        def _f(self, ev): ...

        @mutex_group('mode')
        @argument('--slow', flag=True)
        def _s(self, ev): ...

    p = _parser(CLI)
    evs = list(p.iter_events(['--fast', '--slow']))
    v = [e for e in evs if isinstance(e, MutexViolationEvent)][0]
    assert v.offender_event is not None
    assert v.offender_event.action.dest == 'slow'


# ------------------------------------------------------ required
def test_required_violated():
    class CLI(SAXHandler):
        @mutex_group('mode', required=True)
        @argument('--fast', flag=True)
        def _f(self, ev): ...

        @mutex_group('mode', required=True)
        @argument('--slow', flag=True)
        def _s(self, ev): ...

    p = _parser(CLI)
    evs = list(p.iter_events([]))
    req = [e for e in evs if isinstance(e, MutexRequiredEvent)]
    assert len(req) == 1
    assert req[0].group_id == 'mode'


def test_required_satisfied():
    class CLI(SAXHandler):
        @mutex_group('mode', required=True)
        @argument('--fast', flag=True)
        def _f(self, ev): ...

        @mutex_group('mode', required=True)
        @argument('--slow', flag=True)
        def _s(self, ev): ...

    p = _parser(CLI)
    evs = list(p.iter_events(['--fast']))
    assert not any(isinstance(e, MutexRequiredEvent) for e in evs)


def test_required_message_with_name():
    class CLI(SAXHandler):
        @mutex_group('output mode', id='out', required=True)
        @argument('--json', flag=True)
        def _j(self, ev): ...

        @mutex_group(id='out', required=True)
        @argument('--yaml', flag=True)
        def _y(self, ev): ...

    p = _parser(CLI)
    evs = list(p.iter_events([]))
    req = [e for e in evs if isinstance(e, MutexRequiredEvent)][0]
    assert '(--group' in req.message or "(group: 'output mode')" in req.message


def test_required_message_no_name():
    class CLI(SAXHandler):
        @mutex_group(id='m', required=True)
        @argument('--a', flag=True)
        def _a(self, ev): ...

        @mutex_group(id='m', required=True)
        @argument('--b', flag=True)
        def _b(self, ev): ...

    p = _parser(CLI)
    evs = list(p.iter_events([]))
    req = [e for e in evs if isinstance(e, MutexRequiredEvent)][0]
    assert 'one of the arguments' in req.message
    assert 'group' not in req.message.split('required')[1]


# ------------------------------------------------------ bracket mode
def test_bracket_basic():
    class CLI(SAXHandler):
        @mutex_group.begin('format', required=True)
        @argument('--json', flag=True)
        def _json(self, ev): ...

        @argument('--yaml', flag=True)
        def _yaml(self, ev): ...

        @mutex_group.end()
        @argument('--text', flag=True)
        def _text(self, ev): ...

    p = _parser(CLI)
    mg = p._mutex_groups['format']
    assert len(mg.actions) == 3


def test_bracket_end_on_last_member():
    class CLI(SAXHandler):
        @mutex_group.begin('A')
        @argument('--a1', flag=True)
        def _a1(self, ev): ...

        @mutex_group.end()
        @argument('--a2', flag=True)
        def _a2(self, ev): ...

        @argument('--b', flag=True)
        def _b(self, ev): ...

    p = _parser(CLI)
    assert len(p._mutex_groups['A'].actions) == 2
    # --b is not in A
    assert not any('--b' in a.option_strings
                   for a in p._mutex_groups['A'].actions)


def test_bracket_class_boundary_closes():
    class Base(SAXHandler):
        @mutex_group.begin('mode')
        @argument('--fast', flag=True)
        def _f(self, ev): ...

    class Sub(Base):
        @argument('--slow', flag=True)
        def _s(self, ev): ...

    p = _parser(Sub)
    assert len(p._mutex_groups['mode'].actions) == 1


def test_bracket_unclosed_at_walk_end_errors():
    class CLI(SAXHandler):
        @mutex_group.begin('X')
        @argument('--a', flag=True)
        def _a(self, ev): ...

        @argument('--b', flag=True)
        def _b(self, ev): ...

    with pytest.raises(ValueError, match='unclosed @mutex_group.begin'):
        _parser(CLI)


# ------------------------------------------------------ mixed mode
def test_begin_then_tag_extends():
    class CLI(SAXHandler):
        @mutex_group.begin('X')
        @argument('--a', flag=True)
        def _a(self, ev): ...

        @mutex_group.end()
        @argument('--b', flag=True)
        def _b(self, ev): ...

        @mutex_group('X')
        @argument('--c', flag=True)
        def _c(self, ev): ...

    p = _parser(CLI)
    assert len(p._mutex_groups['X'].actions) == 3


def test_tag_then_begin_errors():
    class CLI(SAXHandler):
        @mutex_group('X')
        @argument('--a', flag=True)
        def _a(self, ev): ...

        @mutex_group.begin('X')
        @argument('--b', flag=True)
        def _b(self, ev): ...

    with pytest.raises(ValueError, match='created via @mutex_group'):
        _parser(CLI)


def test_tag_inside_bracket_errors():
    class CLI(SAXHandler):
        @mutex_group.begin('X')
        @argument('--a', flag=True)
        def _a(self, ev): ...

        @mutex_group('Y')
        @argument('--b', flag=True)
        def _b(self, ev): ...

        @mutex_group.end()
        @argument('--c', flag=True)
        def _c(self, ev): ...

    with pytest.raises(ValueError, match='inside an open @mutex_group.begin'):
        _parser(CLI)


def test_nested_begin_errors():
    class CLI(SAXHandler):
        @mutex_group.begin('A')
        @argument('--a', flag=True)
        def _a(self, ev): ...

        @mutex_group.begin('B')
        @argument('--b', flag=True)
        def _b(self, ev): ...

    with pytest.raises(ValueError, match='nested @mutex_group.begin'):
        _parser(CLI)


def test_arg_begin_inside_mutex_errors():
    class CLI(SAXHandler):
        @mutex_group.begin('m')
        @argument('--a', flag=True)
        def _a(self, ev): ...

        @arg_group.begin('A')
        @argument('--b', flag=True)
        def _b(self, ev): ...

    with pytest.raises(ValueError, match='close @mutex_group.begin'):
        _parser(CLI)


def test_arg_end_inside_mutex_errors():
    class CLI(SAXHandler):
        @arg_group.begin('A')
        @argument('--a', flag=True)
        def _a(self, ev): ...

        @mutex_group.begin('m')
        @argument('--b', flag=True)
        def _b(self, ev): ...

        @arg_group.end()
        @argument('--c', flag=True)
        def _c(self, ev): ...

    with pytest.raises(ValueError, match='close @mutex_group.end'):
        _parser(CLI)


# ------------------------------------------------------ arg group interaction
def test_mutex_inside_arg_group():
    class CLI(SAXHandler):
        @arg_group.begin('Output')
        @mutex_group.begin('mode', required=True)
        @argument('--json', flag=True)
        def _j(self, ev): ...

        @argument('--yaml', flag=True)
        def _y(self, ev): ...

        @mutex_group.end()
        @argument('--text', flag=True)
        def _t(self, ev): ...

        @arg_group.end()
        @argument('--dry-run', flag=True)
        def _dr(self, ev): ...

    p = _parser(CLI)
    assert p._mutex_groups['mode'].arg_group_id == 'Output'
    assert len(p._mutex_groups['mode'].actions) == 3


def test_mutex_spans_arg_groups_errors():
    class CLI(SAXHandler):
        @arg_group.begin('A')
        @mutex_group('m')
        @argument('--a', flag=True)
        def _a(self, ev): ...

        @arg_group.end()
        @argument('--b', flag=True)
        def _b(self, ev): ...

        @arg_group.begin('B')
        @mutex_group('m')
        @argument('--c', flag=True)
        def _c(self, ev): ...

        @arg_group.end()
        @argument('--d', flag=True)
        def _d(self, ev): ...

    with pytest.raises(ValueError, match="belongs to arg group 'A'"):
        _parser(CLI)


def test_conflicting_required_errors():
    class CLI(SAXHandler):
        @mutex_group('mode', required=True)
        @argument('--fast', flag=True)
        def _f(self, ev): ...

        @mutex_group('mode')
        @argument('--slow', flag=True)
        def _s(self, ev): ...

    with pytest.raises(ValueError, match='conflicting required'):
        _parser(CLI)


def test_help_inside_bracket_errors():
    from saxargparse import help as _help_dec

    class CLI(SAXHandler):
        @mutex_group.begin('m')
        @_help_dec('-?', help_text='help')
        def _h(self, ev): ...

        @mutex_group.end()
        @argument('--x', flag=True)
        def _x(self, ev): ...

    with pytest.raises(ValueError, match='@help cannot be used inside'):
        _parser(CLI)


# ------------------------------------------------------ usage rendering
def test_usage_renders_mutex_optional():
    class CLI(SAXHandler):
        @mutex_group('mode')
        @argument('--fast', flag=True)
        def _f(self, ev): ...

        @mutex_group('mode')
        @argument('--slow', flag=True)
        def _s(self, ev): ...

    out = _help(CLI)
    first = out.splitlines()[0]
    assert '[--fast | --slow]' in first or '[--fast | --slow]' in out


def test_usage_renders_mutex_required():
    class CLI(SAXHandler):
        @mutex_group('mode', required=True)
        @argument('--fast', flag=True)
        def _f(self, ev): ...

        @mutex_group('mode', required=True)
        @argument('--slow', flag=True)
        def _s(self, ev): ...

    out = _help(CLI)
    assert '(--fast | --slow)' in out


# ------------------------------------------------------ parse_into
def test_parse_into_raises_on_mutex_violation():
    p = _parser(_make_simple_cli())
    with pytest.raises(ArgumentError) as ei:
        p.parse_into(Namespace, ['--fast', '--slow'])
    assert 'not allowed with argument' in str(ei.value)


def _make_simple_cli():
    class CLI(SAXHandler):
        @mutex_group('mode')
        @argument('--fast', flag=True)
        def _f(self, ev): ...

        @mutex_group('mode')
        @argument('--slow', flag=True)
        def _s(self, ev): ...

    return CLI