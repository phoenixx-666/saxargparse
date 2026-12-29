import pytest

from saxargparse import (
    ArgumentError,
    Namespace,
    OptionEvent,
    Parser,
    PositionalEvent,
    RequiredMissingEvent,
    SAXParser,
    WarningEvent,
    argument,
)


# ----------------------------------------------------------- required
def test_required_option_missing():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--config', '-c', required=True)
    evs = list(p.iter_events([]))
    assert [type(e).__name__ for e in evs][-2:] == [
        'RequiredMissingEvent', 'EndEvent']
    ev = next(e for e in evs if isinstance(e, RequiredMissingEvent))
    assert ev.action is None
    assert 'config' in ev.message
    assert len(ev.actions) == 1


def test_required_positional_missing():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('files', nargs='+')  # auto-required
    evs = list(p.iter_events([]))
    req = [e for e in evs if isinstance(e, RequiredMissingEvent)]
    assert len(req) == 1
    assert 'files' in req[0].message


def test_required_satisfied():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--config', '-c', required=True)
    evs = list(p.iter_events(['--config', 'a.ini']))
    assert not any(isinstance(e, RequiredMissingEvent) for e in evs)


def test_required_message_lists_all():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('files', nargs='+')
    p.add_argument('--config', '-c', required=True)
    evs = list(p.iter_events([]))
    req = next(e for e in evs if isinstance(e, RequiredMissingEvent))
    assert 'files' in req.message
    assert '--config' in req.message


def test_parse_into_raises_required():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--config', '-c', required=True)
    with pytest.raises(ArgumentError) as ei:
        p.parse_into(Namespace, [])
    assert 'required' in str(ei.value)


def test_required_after_defaults():
    """DefaultEvent fires for non-required actions before required error."""
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--config', '-c', required=True)
    p.add_argument('--level', type=int, default=3)
    evs = list(p.iter_events([]))
    types = [type(e).__name__ for e in evs]
    # level default first, then required missing
    di = types.index('DefaultEvent')
    ri = types.index('RequiredMissingEvent')
    assert di < ri


def test_nargs_2_plus_positional_is_required():
    """Range strings with min>0 must be required."""
    p = Parser(prog='tool', add_help=False)
    p.add_argument('pair', nargs='2+')
    evs = list(p.iter_events([]))
    assert any(isinstance(e, RequiredMissingEvent) for e in evs)


def test_nargs_2_4_positional_is_required():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('items', nargs='2-4')
    evs = list(p.iter_events([]))
    assert any(isinstance(e, RequiredMissingEvent) for e in evs)


def test_nargs_0_1_positional_not_required():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('maybe', nargs='0-1')
    evs = list(p.iter_events([]))
    assert not any(isinstance(e, RequiredMissingEvent) for e in evs)


# ---------------------------------------------------------- deprecated
def test_deprecated_option_warns():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--legacy', '-l', flag=True, deprecated=True)   # flag=True
    evs = list(p.iter_events(['--legacy']))
    warns = [e for e in evs if isinstance(e, WarningEvent)]
    assert len(warns) == 1
    assert '--legacy' in warns[0].message
    assert 'deprecated' in warns[0].message


def test_deprecated_option_warns_once():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--legacy', flag=True, deprecated=True)
    evs = list(p.iter_events(['--legacy', '--legacy']))
    warns = [e for e in evs if isinstance(e, WarningEvent)]
    assert len(warns) == 1


def test_deprecated_short_and_long_warn_separately():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--legacy', '-l', flag=True, deprecated=True)
    evs = list(p.iter_events(['-l', '--legacy']))
    warns = [e for e in evs if isinstance(e, WarningEvent)]
    assert len(warns) == 2
    msgs = {w.message for w in warns}
    assert any("'-l'" in m for m in msgs)
    assert any("'--legacy'" in m for m in msgs)


def test_deprecated_positional_warns():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('oldarg', deprecated=True)
    evs = list(p.iter_events(['val']))
    warns = [e for e in evs if isinstance(e, WarningEvent)]
    assert len(warns) == 1
    assert "argument 'oldarg' is deprecated" in warns[0].message


def test_warning_does_not_stop_parse():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--legacy', flag=True, deprecated=True)
    p.add_argument('file')
    evs = list(p.iter_events(['--legacy', 'val']))
    assert any(isinstance(e, OptionEvent) for e in evs)
    assert any(isinstance(e, PositionalEvent) for e in evs)
    assert any(isinstance(e, WarningEvent) for e in evs)


def test_warning_before_option_event():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--legacy', flag=True, deprecated=True)
    evs = list(p.iter_events(['--legacy']))
    types = [type(e).__name__ for e in evs]
    wi = types.index('WarningEvent')
    oi = types.index('OptionEvent')
    assert wi < oi


def test_parse_into_prints_deprecation_warning(capsys):
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--legacy', flag=True, deprecated=True)
    p.parse_into(Namespace, ['--legacy'])
    captured = capsys.readouterr()
    assert 'warning' in captured.err
    assert "'--legacy' is deprecated" in captured.err


def test_sax_handler_on_warning_default_prints_to_stderr(capsys):
    class CLI(SAXParser):
        PROG = 'tool'

        @argument('--legacy', flag=True, deprecated=True)     # ← flag=True
        def _l(self, ev):
            self.legacy = True

    c = CLI()
    c.parse(['--legacy'])
    captured = capsys.readouterr()
    assert 'warning' in captured.err
    assert "'--legacy' is deprecated" in captured.err
    assert c.legacy is True


def test_sax_handler_on_warning_override():
    seen = []

    class CLI(SAXParser):
        PROG = 'tool'

        @argument('--legacy', flag=True, deprecated=True)     # ← flag=True
        def _l(self, ev):
            self.legacy = True

        def on_warning(self, ev):
            seen.append(ev.message)

    CLI().parse(['--legacy'])
    assert len(seen) == 1
    assert "'--legacy' is deprecated" in seen[0]


def test_sax_handler_required_missing_raises():
    class CLI(SAXParser):
        PROG = 'tool'

        @argument('--config', required=True)
        def _c(self, ev):
            self.config = ev.values

    with pytest.raises(ArgumentError) as ei:
        CLI().parse([])
    assert 'required' in str(ei.value)


def test_sax_handler_on_required_missing_override():
    seen = []

    class CLI(SAXParser):
        PROG = 'tool'

        @argument('--config', required=True)
        def _c(self, ev):
            self.config = ev.values

        def on_required_missing(self, ev):
            seen.append(ev.actions)

    CLI().parse([])
    assert len(seen) == 1
    assert len(seen[0]) == 1


# ---------------------------------------------------- nargs='0-1' behavior
def test_nargs_0_1_option_zero_tokens():
    """--color with nothing after it → values == []"""
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--color', nargs='0-1', metavar='WHEN')
    opts = [e for e in p.iter_events(['--color'])
            if isinstance(e, OptionEvent)]
    assert len(opts) == 1
    assert opts[0].values == []


def test_nargs_0_1_option_one_token():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--color', nargs='0-1', metavar='WHEN')
    opts = [e for e in p.iter_events(['--color', 'red'])
            if isinstance(e, OptionEvent)]
    assert len(opts) == 1
    assert opts[0].values == ['red']


def test_nargs_0_1_option_no_swallow_next_option():
    """Strict [A] pattern: --color doesn't swallow --verbose."""
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--color', nargs='0-1')
    p.add_argument('--verbose', flag=True)
    evs = list(p.iter_events(['--color', '--verbose']))
    opts = [e for e in evs if isinstance(e, OptionEvent)]
    assert len(opts) == 2
    assert opts[0].values == []              # --color, no value
    assert opts[1].option_string == '--verbose'


def test_nargs_0_1_positional_zero_tokens():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('file', nargs='0-1')
    pos = [e for e in p.iter_events([])
           if isinstance(e, PositionalEvent)]
    assert len(pos) == 1
    assert pos[0].values == []


def test_nargs_0_1_positional_one_token():
    p = Parser(prog='tool', add_help=False)
    p.add_argument('file', nargs='0-1')
    pos = [e for e in p.iter_events(['a.txt'])
           if isinstance(e, PositionalEvent)]
    assert len(pos) == 1
    assert pos[0].values == ['a.txt']


def test_nargs_0_1_matches_the_tokens_of_question_mark_but_keeps_lists():
    """'0-1' accepts what '?' accepts, but values stay lists.

    argparse's '?' unwraps its value (and yields ``const`` for a bare
    option); the range spec '0-1' is a plain list like every other range.
    """
    def evs_for(nargs):
        p = Parser(prog='tool', add_help=False)
        p.add_argument('--x', nargs=nargs)
        return [[e.values for e in p.iter_events(argv)
                 if isinstance(e, OptionEvent)]
                for argv in (['--x'], ['--x', 'v'])]

    assert evs_for('0-1') == [[[]], [['v']]]
    assert evs_for('?') == [[None], ['v']]


def test_parse_into_writes_list_for_0_1():
    """parse_into stores the list form (not unwrapped)."""
    p = Parser(prog='tool', add_help=False)
    p.add_argument('--color', nargs='0-1')
    ns = p.parse_into(Namespace, ['--color', 'red'])
    assert ns.color == ['red']
    ns = p.parse_into(Namespace, ['--color'])
    assert ns.color == []
