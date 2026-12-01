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
class RequiredMissingEvent(ErrorEvent):
    actions: tuple[Action, ...] = ()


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
    | ErrorEvent | AmbiguousOptionEvent | WrongArgCountEvent
    | InvalidValueEvent | DuplicateEvent | NoMatchEvent | AtFileErrorEvent
    | RequiredMissingEvent
    | WarningEvent | UnknownOptionEvent | UnknownPositionalEvent
    | EndEvent
)
