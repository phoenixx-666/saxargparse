# SPDX-License-Identifier: MIT
from dataclasses import dataclass, field
from typing import Any

from ._action import Action, HelpAction, VersionAction


@dataclass(frozen=True, slots=True)
class StartEvent:
    parser: Any


@dataclass(frozen=True, slots=True)
class OptionEvent:
    action: Action
    option_string: str
    values: Any


@dataclass(frozen=True, slots=True)
class PositionalEvent:
    action: Action
    values: Any


@dataclass(frozen=True, slots=True)
class DefaultEvent:
    action: Action
    value: Any


@dataclass(frozen=True, slots=True)
class HelpRequestedEvent:
    action: HelpAction


@dataclass(frozen=True, slots=True)
class VersionRequestedEvent:
    action: VersionAction
    version: str | None


@dataclass(frozen=True, slots=True)
class SubparserStartEvent:
    action: Any                         # SubParsersAction
    name: str                           # as typed (may be alias)
    canonical_name: str                 # resolved canonical
    parser: Any                         # child Parser (introspection only)


@dataclass(frozen=True, slots=True)
class SubparserEndEvent:
    name: str                           # as typed
    canonical_name: str
    extras: list[str] = field(default_factory=list)


# ---- errors ---------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class ErrorEvent:
    action: Action | None
    message: str


@dataclass(frozen=True, slots=True)
class AmbiguousOptionEvent(ErrorEvent):
    option_string: str = ''
    matches: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class WrongArgCountEvent(ErrorEvent):
    pass


@dataclass(frozen=True, slots=True)
class InvalidValueEvent(ErrorEvent):
    raw: str = ''


@dataclass(frozen=True, slots=True)
class DuplicateEvent(ErrorEvent):
    pass


@dataclass(frozen=True, slots=True)
class NoMatchEvent(ErrorEvent):
    pass


@dataclass(frozen=True, slots=True)
class AtFileErrorEvent(ErrorEvent):
    pass


@dataclass(frozen=True, slots=True)
class SubparserUnknownEvent(ErrorEvent):
    name: str = ''
    choices: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RequiredMissingEvent(ErrorEvent):
    actions: tuple[Action, ...] = ()


@dataclass(frozen=True, slots=True)
class MutexViolationEvent(ErrorEvent):
    prior: Action | None = None
    group_id: str = ''
    group_name: str | None = None
    offender_event: OptionEvent | PositionalEvent | None = None


@dataclass(frozen=True, slots=True)
class MutexRequiredEvent(RequiredMissingEvent):
    group_id: str = ''
    group_name: str | None = None


# ---- non-fatal notifications ---------------------------------------------
@dataclass(frozen=True, slots=True)
class UnknownOptionEvent:
    option_string: str


@dataclass(frozen=True, slots=True)
class UnknownPositionalEvent:
    token: str


@dataclass(frozen=True, slots=True)
class WarningEvent:
    action: Action | None
    message: str


# ---- end -----------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class EndEvent:
    extras: list[str] = field(default_factory=list)


Event = (
    StartEvent | OptionEvent | PositionalEvent | DefaultEvent
    | HelpRequestedEvent | VersionRequestedEvent
    | SubparserStartEvent | SubparserEndEvent
    | ErrorEvent | AmbiguousOptionEvent | WrongArgCountEvent
    | InvalidValueEvent | DuplicateEvent | NoMatchEvent | AtFileErrorEvent
    | SubparserUnknownEvent
    | RequiredMissingEvent | MutexViolationEvent | MutexRequiredEvent
    | WarningEvent | UnknownOptionEvent | UnknownPositionalEvent
    | EndEvent
)
