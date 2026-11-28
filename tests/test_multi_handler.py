import pytest

from saxargparse import (
    Parser, Namespace, ArgumentError,
    StartEvent, OptionEvent, ErrorEvent, EndEvent,
)


def _events(p, argv):
    return list(p.iter_events(argv))


def _option_events(p, argv):
    return [e for e in _events(p, argv) if isinstance(e, OptionEvent)]


# ---------- flag vs nargs=1 -----------------------------------------------
def _color_parser():
    p = Parser(add_help=False)
    p.add_argument('--color', flag=True)
    p.add_argument('--color', nargs=1)
    return p


def test_flag_alone():
    p = _color_parser()
    evs = _option_events(p, ['--color'])
    assert len(evs) == 1
    assert evs[0].values == []
    assert evs[0].action.nargs == 0


def test_value_after_flag():
    p = _color_parser()
    evs = _option_events(p, ['--color', 'red'])
    assert len(evs) == 1
    assert evs[0].values == ['red']
    assert evs[0].action.nargs == 1


def test_flag_followed_by_other_option():
    """Strict [A] means --color doesn't swallow --verbose."""
    p = Parser(add_help=False)
    p.add_argument('--color', flag=True)
    p.add_argument('--color', nargs=1)
    p.add_argument('--verbose', flag=True)
    evs = _option_events(p, ['--color', '--verbose'])
    assert len(evs) == 2
    assert evs[0].action.option_strings == ['--color']
    assert evs[0].values == []
    assert evs[1].action.option_strings == ['--verbose']


def test_explicit_value():
    p = _color_parser()
    evs = _option_events(p, ['--color=red'])
    assert len(evs) == 1
    assert evs[0].values == ['red']


def test_explicit_value_on_flag_rejected():
    p = Parser(add_help=False)
    p.add_argument('--verbose', flag=True)
    evs = _events(p, ['--verbose=x'])
    assert any(isinstance(e, ErrorEvent) for e in evs)


# ---------- ranges ---------------------------------------------------------
def test_nargs_2_plus():
    p = Parser(add_help=False)
    p.add_argument('--pair', nargs='2+')
    evs = _option_events(p, ['--pair', 'a', 'b'])
    assert evs[0].values == ['a', 'b']
    evs = _option_events(p, ['--pair', 'a', 'b', 'c', 'd'])
    assert evs[0].values == ['a', 'b', 'c', 'd']


def test_nargs_2_plus_requires_two():
    p = Parser(add_help=False)
    p.add_argument('--pair', nargs='2+')
    evs = _events(p, ['--pair', 'a'])
    assert any(isinstance(e, ErrorEvent) for e in evs)


def test_nargs_2_4():
    p = Parser(add_help=False)
    p.add_argument('--items', nargs='2-4')
    evs = _option_events(p, ['--items', 'a', 'b', 'c'])
    assert evs[0].values == ['a', 'b', 'c']


def test_nargs_2_4_clamps_to_max():
    p = Parser(add_help=False)
    p.add_argument('--items', nargs='2-4')
    p.add_argument('rest', nargs='*')
    evs = _events(p, ['--items', 'a', 'b', 'c', 'd', 'e', 'f'])
    opt = [e for e in evs if isinstance(e, OptionEvent)][0]
    assert opt.values == ['a', 'b', 'c', 'd']
    # 'e', 'f' become the positional 'rest'
    from saxargparse import PositionalEvent
    pos = [e for e in evs if isinstance(e, PositionalEvent)]
    assert len(pos) == 1
    assert pos[0].values == ['e', 'f']


# ---------- longest-match, tie → source order ------------------------------
def test_longest_wins():
    p = Parser(add_help=False)
    p.add_argument('--foo', nargs=1)
    p.add_argument('--foo', nargs='+')
    evs = _option_events(p, ['--foo', 'a', 'b'])
    assert len(evs) == 1
    assert evs[0].action.nargs == '+'
    assert evs[0].values == ['a', 'b']


def test_tie_goes_to_source_order():
    p = Parser(add_help=False)
    p.add_argument('--foo', nargs=1)
    p.add_argument('--foo', nargs='+')
    evs = _option_events(p, ['--foo', 'a'])
    assert len(evs) == 1
    # both match 1, first-declared (nargs=1) wins
    assert evs[0].action.nargs == 1
    assert evs[0].values == ['a']


def test_tie_order_reversed():
    p = Parser(add_help=False)
    p.add_argument('--foo', nargs='+')
    p.add_argument('--foo', nargs=1)
    evs = _option_events(p, ['--foo', 'a'])
    assert evs[0].action.nargs == '+'  # first-declared


# ---------- conflict guard --------------------------------------------------
def test_same_nargs_is_a_conflict():
    p = Parser(add_help=False)
    p.add_argument('--foo', nargs=1)
    with pytest.raises(ArgumentError):
        p.add_argument('--foo', nargs=1)


def test_different_nargs_is_allowed():
    p = Parser(add_help=False)
    p.add_argument('--foo', flag=True)
    p.add_argument('--foo', nargs=1)   # no error


# ---------- single + multi-handler -----------------------------------------
def test_single_per_handler():
    p = Parser(add_help=False)
    p.add_argument('--foo', flag=True, single=True)
    p.add_argument('--foo', nargs=1, single=True)
    evs = _events(p, ['--foo'])
    # one OptionEvent for the flag; no error yet
    assert any(isinstance(e, OptionEvent) for e in evs)
    evs = _events(p, ['--foo', '--foo'])
    assert any(isinstance(e, ErrorEvent) for e in evs)
    # a value fire and a flag fire are on different actions; each can fire once
    evs = _events(p, ['--foo', '--foo', 'red'])
    # first --foo fires flag, second --foo would fire flag again → error
    # OR: first --foo (flag), second --foo red (value) — depends on tie-break
    # tie-break: flag matches 0, value matches 1 → value wins, no error
    # Actually with pattern 'O A' (--foo --foo red):
    #   first --foo: flag matches 0; value matches 1 (sees '--foo')
    #   but --foo is 'O' pattern, so value nargs=1 pattern ([A]) rejects
    #   → only flag matches first --foo
    #   second --foo: flag matches 0; value matches 1 ('red' is A)
    #   → value wins
    # So this test should pass without error
