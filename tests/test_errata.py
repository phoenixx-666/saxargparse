import pytest

from saxargparse import (
    ArgumentError,
    AtFileErrorEvent,
    DuplicateEvent,
    EndEvent,
    ErrorEvent,
    HelpRequestedEvent,
    Namespace,
    OptionEvent,
    Parser,
    PositionalEvent,
    SAXParser,
    VersionRequestedEvent,
    argument,
)


# ---------------------------------------------------------------------------
# Erratum 1: single=True message does not duplicate the argument prefix
# ---------------------------------------------------------------------------
def test_single_error_message_no_duplicate_prefix():
    p = Parser(add_help=False)
    p.add_argument('--config', '-c', single=True)
    evs = list(p.iter_events(['--config', 'a', '--config', 'b']))
    err = next(e for e in evs if isinstance(e, DuplicateEvent))
    assert err.message == 'may only be given once'
    with pytest.raises(ArgumentError) as ei:
        p.parse_into(Namespace, ['--config', 'a', '--config', 'b'])
    # str(ArgumentError) has the prefix exactly once
    s = str(ei.value)
    assert s.count('argument') == 1
    assert s.endswith(': may only be given once')


# ---------------------------------------------------------------------------
# Erratum 2: parse_into rejects multi-handler groups
# ---------------------------------------------------------------------------
def test_parse_into_rejects_multi_handler():
    p = Parser(add_help=False)
    p.add_argument('--color', flag=True)
    p.add_argument('--color', nargs=1)
    with pytest.raises(NotImplementedError) as ei:
        p.parse_into(Namespace, ['--color'])
    assert 'multi-handler' in str(ei.value)
    assert '--color' in str(ei.value)


def test_parse_into_ok_without_multi_handler():
    p = Parser(add_help=False)
    p.add_argument('--verbose', flag=True)
    p.add_argument('file')
    ns = p.parse_into(Namespace, ['--verbose', 'a.txt'])
    assert ns.verbose is True and ns.file == 'a.txt'


# ---------------------------------------------------------------------------
# Errata 3+4: parse_into raises on unrecognized extras
# ---------------------------------------------------------------------------
def test_parse_into_raises_on_unknown_option():
    p = Parser(add_help=False)
    p.add_argument('--verbose', flag=True)
    with pytest.raises(ArgumentError) as ei:
        p.parse_into(Namespace, ['--verbose', '--not-a-flag'])
    assert 'unrecognized arguments' in str(ei.value)
    assert '--not-a-flag' in str(ei.value)


def test_parse_into_raises_on_surplus_after_range():
    p = Parser(add_help=False)
    p.add_argument('--items', nargs='2-4')
    with pytest.raises(ArgumentError) as ei:
        p.parse_into(Namespace,
                     ['--items', 'a', 'b', 'c', 'd', 'e'])
    assert 'unrecognized arguments' in str(ei.value)
    assert ' e' in str(ei.value) or str(ei.value).endswith('e')


def test_parse_into_ok_when_positional_absorbs_surplus():
    p = Parser(add_help=False)
    p.add_argument('--items', nargs='2-4')
    p.add_argument('rest', nargs='*')
    ns = p.parse_into(Namespace,
                      ['--items', 'a', 'b', 'c', 'd', 'e', 'f'])
    assert ns.items == ['a', 'b', 'c', 'd']
    assert ns.rest == ['e', 'f']


# ---------------------------------------------------------------------------
# Erratum 5: eager help / version
# ---------------------------------------------------------------------------
def _eager_parser():
    p = Parser(add_help=True)     # auto-adds -h/--help
    p.add_argument('--verbose', '-v', flag=True)
    p.add_argument('--output', '-o', nargs=1)
    return p


def test_eager_help_at_end_of_bad_argv():
    p = _eager_parser()
    evs = list(p.iter_events(['--bad-xyz', '--verbose', '--help']))
    assert [type(e).__name__ for e in evs] == [
        'StartEvent', 'HelpRequestedEvent', 'EndEvent']
    # no ErrorEvent fired for --bad-xyz
    assert not any(isinstance(e, ErrorEvent) for e in evs)


def test_eager_help_in_middle():
    p = _eager_parser()
    evs = list(p.iter_events(['--verbose', '--help', 'file']))
    assert isinstance(evs[1], HelpRequestedEvent)
    assert isinstance(evs[2], EndEvent)


def test_eager_help_bundled_short():
    p = _eager_parser()
    evs = list(p.iter_events(['-vh']))
    assert isinstance(evs[1], HelpRequestedEvent)


def test_eager_help_bundled_hv():
    p = _eager_parser()
    evs = list(p.iter_events(['-hv']))
    assert isinstance(evs[1], HelpRequestedEvent)


def test_bundled_value_form_stops_scan():
    """-oh where -o takes a value: -h is the value, not help."""
    p = _eager_parser()
    evs = list(p.iter_events(['-oh']))
    assert not any(isinstance(e, HelpRequestedEvent) for e in evs)
    opt = [e for e in evs if isinstance(e, OptionEvent)]
    assert opt[0].values == ['h']


def test_double_dash_blocks_eager():
    p = Parser(add_help=True)
    p.add_argument('rest', nargs='*')
    evs = list(p.iter_events(['--', '--help']))
    assert not any(isinstance(e, HelpRequestedEvent) for e in evs)
    pos = [e for e in evs if isinstance(e, PositionalEvent)]
    assert pos[0].values == ['--help']


def test_equals_form_does_not_eager():
    p = _eager_parser()
    evs = list(p.iter_events(['--help=x']))
    assert not any(isinstance(e, HelpRequestedEvent) for e in evs)
    assert any(isinstance(e, ErrorEvent) for e in evs)


def test_abbreviation_does_not_eager():
    p = Parser(add_help=True)
    p.add_argument('--help-me', flag=True)
    evs = list(p.iter_events(['--hel']))
    # --hel ambiguous between --help and --help-me; no eager fire
    assert isinstance(evs[1], ErrorEvent)


def test_eager_help_can_be_disabled():
    p = _eager_parser()
    p.eager_help = False
    evs = list(p.iter_events(['--verbose', '--help']))
    # --verbose fires first (argv order), then --help fires normally
    assert isinstance(evs[1], OptionEvent)
    assert evs[1].action.dest == 'verbose'
    assert isinstance(evs[2], HelpRequestedEvent)


def test_eager_version_fires_before_positionals():
    from saxargparse._action import VersionAction
    p = Parser(add_help=False)
    p.add_argument('files', nargs='+')
    p.add_action(VersionAction(['--version'], version='1.0'))
    evs = list(p.iter_events(['f1', '--version', 'f2']))
    assert isinstance(evs[1], VersionRequestedEvent)
    assert not any(isinstance(e, PositionalEvent) for e in evs)


def test_user_declared_help_flag_not_eager():
    """A regular @argument('--help', flag=True) is not a HelpAction."""
    p = Parser(add_help=False)
    p.add_argument('--help', flag=True)
    p.add_argument('--verbose', '-v', flag=True)
    evs = list(p.iter_events(['--verbose', '--help']))
    assert not any(isinstance(e, HelpRequestedEvent) for e in evs)
    assert any(isinstance(e, OptionEvent) and e.option_string == '--help'
               for e in evs)


def test_eager_help_via_sax_handler():
    class CLI(SAXParser):
        @argument('--verbose', '-v', flag=True)
        def _v(self, ev):
            self.verbose = True

    c = CLI()
    with pytest.raises(SystemExit) as ei:
        c.parse(['--bad', '--help'])
    assert ei.value.code == 0


# ---------------------------------------------------------------------------
# Bonus: @file read error is now an ErrorEvent
# ---------------------------------------------------------------------------
def test_at_file_read_error_is_event():
    p = Parser(add_help=False, fromfile_prefix_chars='@')
    evs = list(p.iter_events(['@/definitely/does/not/exist']))
    assert isinstance(evs[1], AtFileErrorEvent)


def test_at_file_read_error_can_be_continued():
    p = Parser(add_help=False, fromfile_prefix_chars='@')
    recovered = []
    for ev in p.iter_events(['@/definitely/does/not/exist']):
        if isinstance(ev, ErrorEvent):
            recovered.append(ev.message)
    assert len(recovered) == 1


def test_default_event_does_not_reach_action_method():
    """Action methods fire only for explicit use; defaults go to on_default."""
    class CLI(SAXParser):
        @argument('--verbose', flag=True)
        def _v(self, ev):
            self.verbose = getattr(self, 'verbose', 0) + 1

    # no -v on argv → method must NOT run, verbose stays unset
    c = CLI()
    c.parse([])
    assert not hasattr(c, 'verbose') or c.verbose == 0


def test_on_default_hook_sees_defaults():
    class CLI(SAXParser):
        # Deliberately a shared class attribute: the on_default hook appends to it.
        seen = []  # noqa: RUF012

        @argument('--verbose', flag=True, default=False)
        def _v(self, ev):
            self.verbose = True

        def on_default(self, ev):
            self.seen.append((ev.action.dest, ev.value))

    c = CLI()
    c.parse([])
    assert c.seen == [('verbose', False)]
