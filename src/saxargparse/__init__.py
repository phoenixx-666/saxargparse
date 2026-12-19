# SPDX-License-Identifier: MIT
"""Event-driven (SAX-style) command-line argument parsing.

Where :mod:`argparse` builds a namespace, saxargparse turns ``argv`` into
a stream of events — one per option, positional, default, error, and so
on — that your code can handle as they arrive. It is organised in layers:

* :class:`Parser` — the low-level engine. :meth:`Parser.iter_events`
  yields the events; :meth:`Parser.parse_into` folds them into an object
  with argparse semantics.
* :class:`SAXParser` — the declarative layer. Decorate methods with
  :func:`argument`, :func:`arg_group` and friends; each method handles
  its option's events, and ``on_*`` hooks handle the rest.
* :class:`ArgumentParser` — an argparse-flavoured facade over
  :class:`Parser`. See its docstring for where it differs from argparse.
"""
from ._constants import (
    SUPPRESS, OPTIONAL, ZERO_OR_MORE, ONE_OR_MORE, PARSER, REMAINDER,
    ArgumentError, ArgumentTypeError, Namespace,
)
from ._action import Action, HelpAction, VersionAction, make_action
from ._events import (
    Event, StartEvent, OptionEvent, PositionalEvent, DefaultEvent,
    HelpRequestedEvent, VersionRequestedEvent,
    ErrorEvent, AmbiguousOptionEvent, WrongArgCountEvent,
    InvalidValueEvent, DuplicateEvent, NoMatchEvent, AtFileErrorEvent,
    RequiredMissingEvent, MutexViolationEvent, MutexRequiredEvent, WarningEvent,
    SubparserStartEvent, SubparserEndEvent, SubparserUnknownEvent,
    UnknownOptionEvent, UnknownPositionalEvent, EndEvent,
)
from ._parser import Parser, ArgGroup, MutexGroup, SubParsersAction
from ._sax import SAXParser, argument, help, version, arg_group, mutex_group
from ._compat import ArgumentParser

__all__ = [
    'SUPPRESS', 'OPTIONAL', 'ZERO_OR_MORE', 'ONE_OR_MORE', 'PARSER',
    'REMAINDER', 'ArgumentError', 'ArgumentTypeError', 'Namespace',
    'Action', 'HelpAction', 'VersionAction', 'make_action',
    'StartEvent', 'OptionEvent', 'PositionalEvent', 'DefaultEvent',
    'HelpRequestedEvent', 'VersionRequestedEvent', 'ErrorEvent',
    'AmbiguousOptionEvent', 'WrongArgCountEvent',
    'EndEvent', 'Event',
    'Parser', 'SAXParser', 'ArgumentParser', 'argument', 'help', 'version',
    'ArgGroup', 'MutexGroup',
    'MutexViolationEvent', 'MutexRequiredEvent',
    'InvalidValueEvent', 'DuplicateEvent', 'NoMatchEvent', 'AtFileErrorEvent',
    'RequiredMissingEvent', 'WarningEvent',
    'UnknownOptionEvent', 'UnknownPositionalEvent',
    'SubParsersAction',
    'SubparserStartEvent', 'SubparserEndEvent', 'SubparserUnknownEvent',
    'argument', 'arg_group', 'mutex_group',
]
