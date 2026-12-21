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
from ._action import Action, HelpAction, VersionAction, make_action
from ._compat import ArgumentParser
from ._constants import (
    ONE_OR_MORE,
    OPTIONAL,
    PARSER,
    REMAINDER,
    SUPPRESS,
    ZERO_OR_MORE,
    ArgumentError,
    ArgumentTypeError,
    Namespace,
)
from ._events import (
    AmbiguousOptionEvent,
    AtFileErrorEvent,
    DefaultEvent,
    DuplicateEvent,
    EndEvent,
    ErrorEvent,
    Event,
    HelpRequestedEvent,
    InvalidValueEvent,
    MutexRequiredEvent,
    MutexViolationEvent,
    NoMatchEvent,
    OptionEvent,
    PositionalEvent,
    RequiredMissingEvent,
    StartEvent,
    SubparserEndEvent,
    SubparserStartEvent,
    SubparserUnknownEvent,
    UnknownOptionEvent,
    UnknownPositionalEvent,
    VersionRequestedEvent,
    WarningEvent,
    WrongArgCountEvent,
)
from ._formatter import (
    ArgumentDefaultsHelpFormatter,
    HelpFormatter,
    MetavarTypeHelpFormatter,
    RawDescriptionHelpFormatter,
    RawTextHelpFormatter,
)
from ._parser import ArgGroup, MutexGroup, Parser, SubParsersAction
from ._sax import SAXParser, arg_group, argument, help, mutex_group, version

# Kept grouped by category rather than sorted.
__all__ = [  # noqa: RUF022
    'SUPPRESS', 'OPTIONAL', 'ZERO_OR_MORE', 'ONE_OR_MORE', 'PARSER',
    'REMAINDER', 'ArgumentError', 'ArgumentTypeError', 'Namespace',
    'Action', 'HelpAction', 'VersionAction', 'make_action',
    'HelpFormatter', 'RawDescriptionHelpFormatter', 'RawTextHelpFormatter',
    'ArgumentDefaultsHelpFormatter', 'MetavarTypeHelpFormatter',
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
    'arg_group', 'mutex_group',
]
