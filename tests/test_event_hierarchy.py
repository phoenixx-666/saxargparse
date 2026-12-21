"""Every event in the stream is an instance of the ``Event`` base class."""
import dataclasses

import pytest

import saxargparse
from saxargparse import (
    EndEvent,
    ErrorEvent,
    Event,
    MutexRequiredEvent,
    OptionEvent,
    Parser,
    RequiredMissingEvent,
    StartEvent,
    UnknownOptionEvent,
    UnknownPositionalEvent,
    WarningEvent,
    _events,
)


def _module_event_classes():
    """Event classes defined in ``_events`` (everything named ``*Event``)."""
    return {
        name: cls
        for name, cls in vars(_events).items()
        if isinstance(cls, type)
        and name.endswith('Event')
        and cls.__module__ == _events.__name__
    }


def _all_subclasses_by_name():
    """Names of every transitive subclass of ``Event``.

    ``slots=True`` dataclasses leave their pre-slots class behind in
    ``__subclasses__()``, so classes are deduplicated by name.
    """
    names, stack = set(), [Event]
    while stack:
        for sub in stack.pop().__subclasses__():
            names.add(sub.__name__)
            stack.append(sub)
    return names


def test_every_event_class_inherits_from_event():
    classes = _module_event_classes()
    assert classes, 'no event classes found; the discovery helper is broken'
    not_events = [n for n, c in classes.items() if not issubclass(c, Event)]
    assert not_events == []


def test_no_event_subclass_exists_outside_the_events_module():
    # Catches a subclass added elsewhere, or one that is not reachable by name.
    assert _all_subclasses_by_name() == set(_module_event_classes()) - {'Event'}


def test_every_event_subclass_is_public():
    for name in _all_subclasses_by_name():
        assert name in saxargparse.__all__, f'{name} missing from __all__'
        assert isinstance(getattr(saxargparse, name), type)
    assert 'Event' in saxargparse.__all__


@pytest.mark.parametrize('cls', sorted(_module_event_classes().values(),
                                       key=lambda c: c.__name__))
def test_event_classes_stay_frozen_and_slotted(cls):
    # A plain (non-slotted) base class would silently give every event
    # instance a __dict__ again; a non-frozen one would make events mutable.
    assert dataclasses.is_dataclass(cls)
    assert cls.__dataclass_params__.frozen
    for klass in cls.__mro__:
        if klass is not object:
            assert '__slots__' in vars(klass), f'{klass.__name__} has no __slots__'


def test_event_instances_have_no_dict_and_are_immutable_and_hashable():
    ev = OptionEvent(None, '-x', 1)
    assert isinstance(ev, Event)
    assert not hasattr(ev, '__dict__')
    assert isinstance(hash(ev), int)
    with pytest.raises(dataclasses.FrozenInstanceError):
        ev.values = 2


def test_error_event_hierarchy():
    error_subclasses = {
        'AmbiguousOptionEvent', 'WrongArgCountEvent', 'InvalidValueEvent',
        'DuplicateEvent', 'NoMatchEvent', 'AtFileErrorEvent',
        'SubparserUnknownEvent', 'RequiredMissingEvent', 'MutexViolationEvent',
        'MutexRequiredEvent',
    }
    for name in error_subclasses:
        assert issubclass(getattr(saxargparse, name), ErrorEvent), name
    assert issubclass(MutexRequiredEvent, RequiredMissingEvent)
    # Non-fatal notifications are events, but deliberately not errors.
    for cls in (WarningEvent, UnknownOptionEvent, UnknownPositionalEvent):
        assert issubclass(cls, Event)
        assert not issubclass(cls, ErrorEvent)


def test_stream_yields_only_events_between_start_and_end():
    child = Parser(prog='t go', add_help=False)
    child.add_argument('--fast', flag=True)
    root = Parser(prog='t', add_help=False)
    root.add_argument('-v', flag=True)
    root.add_argument('--num', type=int, default=3)
    root.add_argument('--req', required=True)
    root.add_argument('name', nargs='?')
    root.add_subparsers(dest='cmd').add_parser('go', child)

    argv_cases = [
        [],                                    # required missing + defaults
        ['-v', 'x', '--req', 'r'],             # options, positional, defaults
        ['--num', 'abc', '--req', 'r'],        # invalid value
        ['--bogus', '--req', 'r', 'a', 'b'],   # unknown option / positional
        ['--req', 'r', 'go', '--fast'],        # subparser start/end
        ['--req', 'r', 'nope'],                # unknown positional / subcommand
    ]
    kinds = set()
    for argv in argv_cases:
        evs = list(root.iter_events(argv))
        assert all(isinstance(e, Event) for e in evs), argv
        assert isinstance(evs[0], StartEvent), argv
        assert isinstance(evs[-1], EndEvent), argv
        kinds.update(type(e).__name__ for e in evs)

    # Sanity: the cases above really exercised several event families.
    assert {'OptionEvent', 'PositionalEvent', 'DefaultEvent', 'InvalidValueEvent',
            'RequiredMissingEvent', 'UnknownOptionEvent',
            'SubparserStartEvent', 'SubparserEndEvent'} <= kinds


def test_event_base_class_is_abstract():
    with pytest.raises(TypeError, match='abstract'):
        Event()


@pytest.mark.parametrize('cls', sorted((c for n, c in _module_event_classes().items() if n != 'Event'),
                                       key=lambda c: c.__name__))
def test_every_concrete_event_still_instantiates_copies_and_replaces(cls):
    # The abstract guard lives in Event.__init__, which subclasses never call.
    import copy
    import pickle
    fields = [f for f in dataclasses.fields(cls) if f.init]
    ev = cls(**{f.name: None for f in fields})
    assert isinstance(ev, Event)
    assert copy.copy(ev) == ev and copy.deepcopy(ev) == ev
    assert pickle.loads(pickle.dumps(ev)) == ev
    if fields:
        assert dataclasses.replace(ev, **{fields[0].name: 1}) != ev
