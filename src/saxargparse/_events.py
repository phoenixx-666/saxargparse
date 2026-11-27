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
class ErrorEvent:
    action: Action | None
    message: str


@dataclass(frozen=True, slots=True)
class EndEvent:
    extras: list[str] = field(default_factory=list)


Event = (
    StartEvent | OptionEvent | PositionalEvent | DefaultEvent
    | HelpRequestedEvent | VersionRequestedEvent | ErrorEvent | EndEvent
)