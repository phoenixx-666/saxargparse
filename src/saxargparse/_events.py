# SPDX-License-Identifier: MIT
"""Frozen dataclasses describing the event stream emitted by ``Parser``.

``Parser.iter_events()`` yields these in strict ``argv`` order. A
``SAXParser`` consumes them and dispatches each to a hook or method
body; direct consumers iterate the stream themselves and ``match`` on
type. Every event is an instance of :class:`Event`.

**Stream contract**

- The stream always begins with :class:`StartEvent` and ends with
  :class:`EndEvent` — even on error, when one :class:`ErrorEvent`
  subclass is yielded between them.
- Action events (:class:`OptionEvent`, :class:`PositionalEvent`)
  interleave left-to-right over ``argv``. Positionals that span
  multiple tokens fire when their span ends, which may be after later
  options if the following token is also positional.
- Bundled short flags fire one :class:`OptionEvent` per character —
  ``-vvv`` produces three events, not one.
- :class:`DefaultEvent` fires after all action events, once per
  unseen action with a non-``SUPPRESS`` default.
- Required checks — :class:`RequiredMissingEvent` and
  :class:`MutexRequiredEvent` — fire after defaults, immediately
  before :class:`EndEvent`.
- :class:`HelpRequestedEvent` and :class:`VersionRequestedEvent`
  short-circuit the stream when eager help is on (default): the
  stream becomes ``[StartEvent, HelpRequestedEvent, EndEvent]``.

**Dispatch via SAXParser**

Each event type maps to a hook on :class:`~saxargparse.SAXParser`
(``on_option``, ``on_error``, ``on_subparser_start``, etc.).
:class:`ErrorEvent` subclasses route to specific hooks first
(``on_invalid_value``, ``on_mutex_violation``) then fall through to
:class:`~saxargparse.SAXParser.on_error`. :class:`WarningEvent` and
:class:`UnknownOptionEvent` are *not* ``ErrorEvent`` subclasses —
they're non-fatal notifications with their own hooks.

**Immutability**

Every event is ``@dataclass(frozen=True, slots=True)``: hashable,
immutable, and cheap to allocate. A handler that wants to record
"what happened" can append the event to a list without worrying about
later mutation.
"""

from dataclasses import dataclass, field
from typing import Any

from ._action import Action, HelpAction, VersionAction

# ---------------------------------------------------------------------------
# Base class
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class Event:
    """Base class of every event in the stream.

    Use it for annotations and ``isinstance`` checks when writing a
    generic consumer; match on the concrete subclasses for the details::

        def log(self, ev: Event) -> None:
            match ev:
                case OptionEvent(action, opt, values):
                    print(f'option {opt} = {values}')
                case EndEvent(extras) if extras:
                    print(f'unrecognized: {extras}')

    The hierarchy is open, so a type checker cannot verify that a
    ``match`` or ``isinstance`` chain covers every subclass. End such a
    chain with a fallback that raises, or ignores unknown events on
    purpose.

    The class is abstract: ``Event()`` raises :class:`TypeError`. It has
    no fields and exists only to be subclassed. It is a frozen, slotted
    dataclass so that its subclasses stay frozen and ``__dict__``-free: a
    plain base class would give every event instance a ``__dict__``
    again.
    """

    def __init__(self) -> None:
        # Every subclass dataclass generates its own __init__, so this runs
        # only for a direct Event(). Unlike a __new__ guard, it costs nothing
        # per event, and abc.ABC cannot do it without an abstract method.
        raise TypeError('Event is an abstract base class; '
                        'instantiate one of its subclasses')


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class StartEvent(Event):
    """First event of the stream.

    Fires once, before any :class:`OptionEvent` or
    :class:`PositionalEvent`. Useful for initializing per-parse state
    that later hooks expect to exist: counters, error accumulators,
    timing markers.

    ``SAXParser`` dispatches this to :meth:`~saxargparse.SAXParser.on_start`.

    Attributes:
        parser: The :class:`~saxargparse.Parser` producing this stream.
            Introspection only — ``parser.prog`` and ``parser.format_help()``
            are commonly read from hooks.
    """
    parser: Any


@dataclass(frozen=True, slots=True)
class EndEvent(Event):
    """Last event of the stream.

    Fires once, after all action events, defaults, and required checks.
    Even when an :class:`ErrorEvent` fired earlier, ``EndEvent`` still
    terminates the stream — consumers can rely on it to finalize.

    ``SAXParser`` dispatches this to :meth:`~saxargparse.SAXParser.on_end`.

    Attributes:
        extras: Unrecognized ``argv`` tokens — unknown options and
            surplus positionals. Empty list when everything was
            consumed. ``SAXParser`` consumers see this in ``on_end``;
            ``parse_known_args()`` returns it directly.
    """
    extras: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Action events
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class OptionEvent(Event):
    """A declared option fired.

    One event per option occurrence. ``-vvv`` produces three
    :class:`OptionEvent` instances, each with ``values == []`` (for a
    ``flag=True`` action) — the handler accumulates.

    ``SAXParser`` dispatches to the ``@argument``-decorated method bound
    to ``action``.

    Attributes:
        action: The matched :class:`~saxargparse.Action`. Use
            ``action.dest`` for the attribute name, ``action.kind`` /
            ``action.nargs`` for dispatch decisions.
        option_string: The exact spelling used — ``'-v'`` vs
            ``'--verbose'``. Useful when multiple option strings map to
            one action and behaviour varies by spelling.
        values: The converted value. A scalar for ``nargs=None``, a
            list for any range ``nargs`` (``'+'``, ``'*'``, ``'2+'``,
            ``'2-4'``, ``'0-1'``, ``'?'``), an empty list for
            ``flag=True`` (i.e. ``nargs=0``).
    """
    action: Action
    option_string: str
    values: Any


@dataclass(frozen=True, slots=True)
class PositionalEvent(Event):
    """A positional captured its span.

    Fires once per positional action, after its tokens have been
    consumed. For a positional followed by an option, fires before the
    option. For a positional that spans to end-of-``argv``, fires
    after the last option — this is argparse's buffer-to-end-of-stream
    behaviour, not a bug.

    ``SAXParser`` dispatches to the ``@argument``-decorated method
    bound to ``action``.

    Attributes:
        action: The matched :class:`~saxargparse.Action`.
        values: The converted value(s) — same scalar/list rules as
            :class:`OptionEvent`.
    """
    action: Action
    values: Any


@dataclass(frozen=True, slots=True)
class DefaultEvent(Event):
    """A default applied for an action not seen in ``argv``.

    Fires **once per unseen action** with a non-``SUPPRESS`` default,
    after all explicit events, before any required check. Actions that
    fired explicitly never produce a :class:`DefaultEvent`.

    ``SAXParser`` dispatches to :meth:`~saxargparse.SAXParser.on_default`,
    **not** to the action's method body. Defaults and explicit use are
    separate paths — an ``@argument`` method only runs when the user
    actually typed the option.

    Attributes:
        action: The unseen :class:`~saxargparse.Action`.
        value: The default value — already converted via ``type=`` when
            the default was a string.
    """
    action: Action
    value: Any


# ---------------------------------------------------------------------------
# Help and version
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HelpRequestedEvent(Event):
    """``-h`` / ``--help`` fired.

    With eager help (default), this short-circuits the stream: no
    other action events fire, even if ``--help`` appears after a
    would-be error. The full stream is
    ``[StartEvent, HelpRequestedEvent, EndEvent]``.

    ``SAXParser`` dispatches to the ``@help``-decorated method body if
    one exists, falling back to :meth:`~saxargparse.SAXParser.on_help`
    (which prints help and raises ``SystemExit(0)``).

    Attributes:
        action: The :class:`~saxargparse.HelpAction` that fired.
    """
    action: HelpAction


@dataclass(frozen=True, slots=True)
class VersionRequestedEvent(Event):
    """``--version`` fired.

    Same eager short-circuit as :class:`HelpRequestedEvent`: the stream
    becomes ``[StartEvent, VersionRequestedEvent, EndEvent]``.

    ``SAXParser`` dispatches to the ``@version``-decorated method body
    if one exists, falling back to
    :meth:`~saxargparse.SAXParser.on_version` (which prints the version
    and raises ``SystemExit(0)``).

    Attributes:
        action: The :class:`~saxargparse.VersionAction` that fired.
        version: The resolved version string, from ``@version(version=)``
            or the handler's ``VERSION`` class attribute. ``None`` only
            if neither was set.
    """
    action: VersionAction
    version: str | None


# ---------------------------------------------------------------------------
# Subparsers
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SubparserStartEvent(Event):
    """A subcommand fired, before the child's :class:`StartEvent`.

    ``SAXParser`` writes ``canonical_name`` to the parent's ``dest``
    attribute (and to the sink when ``sink is not self``), pushes the
    child handler onto the dispatch stack, then dispatches the child's
    events. After the child finishes, :class:`SubparserEndEvent` pops
    the stack.

    Attributes:
        action: The dispatching :class:`~saxargparse.SubParsersAction`.
        name: The name as typed — may be an alias
            (``'v'`` for ``'verify'``).
        canonical_name: The resolved canonical name — always the value
            written to ``action.dest``. ``'v'`` resolves to ``'verify'``.
        parser: The child :class:`~saxargparse.Parser`. Introspection
            only — useful for reading ``parser.format_help()`` or
            ``parser.description`` in a custom
            ``on_subparser_start`` hook.
    """
    action: Any
    name: str
    canonical_name: str
    parser: Any


@dataclass(frozen=True, slots=True)
class SubparserEndEvent(Event):
    """A subcommand completed, after the child's :class:`EndEvent`.

    ``SAXParser`` pops the child handler off the dispatch stack first,
    then fires :meth:`~saxargparse.SAXParser.on_subparser_end` on the
    parent. ``on_end`` of the child has already fired by this point —
    the ordering is LIFO:

    - ``on_end`` of the child
    - ``SubparserEndEvent`` (parent's ``on_subparser_end``)
    - later events, eventually the parent's ``on_end``

    Attributes:
        name: The name as typed — may be an alias.
        canonical_name: The resolved canonical name.
        extras: The child's unrecognized tokens. Already merged into
            the parent's extras by ``SAXParser`` — the parent's
            :class:`EndEvent` will carry them too.
    """
    name: str
    canonical_name: str
    extras: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ErrorEvent(Event):
    """Base class for every parse-time error.

    Not yielded directly — subclass instances are. Each subclass
    carries the specific context (offending option, raw value,
    conflicting action) that a hook can use to customize the error
    path.

    ``SAXParser`` dispatches each subclass to its specific hook
    (``on_invalid_value``, ``on_mutex_violation``, etc.), falling
    through to :meth:`~saxargparse.SAXParser.on_error` — whose default
    raises :class:`~saxargparse.ArgumentError`.

    Override ``on_error`` to continue past errors, log them, or
    translate them; override a specific hook to react to one kind
    without touching the others.

    Attributes:
        action: The action that caused the error. ``None`` for
            stream-level errors (ambiguous abbreviation, unknown
            subcommand, unrecognized arguments).
        message: Human-readable description. Already formatted — pass
            to :class:`~saxargparse.ArgumentError` as-is.
    """
    action: Action | None
    message: str


@dataclass(frozen=True, slots=True)
class AmbiguousOptionEvent(ErrorEvent):
    """An abbreviated option matched more than one full option.

    Fired when ``allow_abbrev`` is on and ``--fo`` matches both
    ``--foo`` and ``--foobar``. The parser cannot decide, so it
    surfaces the candidates.

    ``on_ambiguous_option`` hook.

    Attributes:
        option_string: The ambiguous token as typed (``'--fo'``).
        matches: The full option strings it could expand to —
            ``('--foo', '--foobar')``.
    """
    option_string: str = ''
    matches: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class WrongArgCountEvent(ErrorEvent):
    """An option received the wrong number of arguments.

    Covers three situations:

    - An option requiring one value at end-of-argv (``expected one argument``).
    - ``--flag=value`` where ``--flag`` is a flag (``ignored explicit argument``).
    - A range violation (``expected 2+ arguments`` for ``nargs='2+'``).

    ``on_wrong_arg_count`` hook.
    """


@dataclass(frozen=True, slots=True)
class InvalidValueEvent(ErrorEvent):
    """A value failed ``type=`` conversion or ``choices=`` validation.

    Fired for ``--port abc`` (``type=int``) and ``--mode medium``
    (``choices=['fast', 'slow']``). The offending action did not fire;
    no handler body runs. Recovery via ``on_invalid_value`` is common
    when you want a warn-and-continue policy.

    ``on_invalid_value`` hook.

    Attributes:
        raw: The raw token as typed before conversion. Reserved for
            custom error messages; ``message`` already includes it in
            the standard form.
    """
    raw: str = ''


@dataclass(frozen=True, slots=True)
class DuplicateEvent(ErrorEvent):
    """A ``single=True`` action fired a second time.

    The action's first occurrence fired normally. The second
    occurrence is **replaced** by this event — the offending handler
    body never runs, and no side effect leaks from the duplicate.

    ``on_duplicate`` hook.
    """


@dataclass(frozen=True, slots=True)
class NoMatchEvent(ErrorEvent):
    """Multi-handler dispatch failed — no candidate matched.

    Fired when an option string has multiple handlers (different
    ``nargs`` bounds) and none of them can consume the following
    tokens. E.g. ``--color=x`` when only the flag handler exists.

    ``on_no_match`` hook.
    """


@dataclass(frozen=True, slots=True)
class AtFileErrorEvent(ErrorEvent):
    """An ``@file`` include could not be read.

    Fired when ``fromfile_prefix_chars='@'`` and the referenced file
    does not exist or is not readable. Fires **before** any action
    events — the stream becomes
    ``[StartEvent, AtFileErrorEvent, EndEvent]``.

    ``on_at_file_error`` hook.
    """


@dataclass(frozen=True, slots=True)
class SubparserUnknownEvent(ErrorEvent):
    """A subcommand token matched no registered subparser.

    Also fires when ``SUBPARSERS_REQUIRED = True`` and ``argv``
    provides no subcommand at all — in that case ``name`` is ``''``
    and ``choices`` lists the available subcommands.

    ``on_subparser_unknown`` hook.

    Attributes:
        name: The token as typed, or ``''`` for the missing-subcommand
            case.
        choices: The registered canonical subcommand names. Used to
            build the ``choose from: ...`` part of the default message.
    """
    name: str = ''
    choices: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RequiredMissingEvent(ErrorEvent):
    """One or more ``required=True`` actions did not fire.

    Fires after all :class:`DefaultEvent` instances, immediately
    before :class:`EndEvent`. ``ev.actions`` carries every missing
    action so a custom hook can present them collectively or
    individually.

    ``on_required_missing`` hook.

    Attributes:
        actions: Every action whose ``required=True`` and which never
            fired. Tuple, not list, because the event is frozen.
    """
    actions: tuple[Action, ...] = ()


@dataclass(frozen=True, slots=True)
class MutexViolationEvent(ErrorEvent):
    """A mutex group member fired after another member already fired.

    The offending action's normal event is **replaced** by this
    event — the offending handler never runs. This is the parser's
    structural guarantee: a mutex violation cannot produce side
    effects from the illegal action.

    The default ``on_mutex_violation`` raises
    :class:`~saxargparse.ArgumentError`, matching argparse. Override it
    to implement "last wins": dispatch ``offender_event`` and the
    second handler runs as though the conflict hadn't occurred.

    ``on_mutex_violation`` hook.

    Attributes:
        prior: The action whose earlier firing occupies the mutex
            slot. Use ``_get_action_name(prior)`` for a display name.
        group_id: The violated :class:`~saxargparse.MutexGroup` id.
        group_name: The group's display name for error messages, or
            ``None`` for id-only groups (which use argparse's standard
            wording).
        offender_event: The :class:`OptionEvent` or
            :class:`PositionalEvent` that *would* have fired. Carries
            already-converted values, so re-dispatching it is safe.
    """
    prior: Action | None = None
    group_id: str = ''
    group_name: str | None = None
    offender_event: OptionEvent | PositionalEvent | None = None


@dataclass(frozen=True, slots=True)
class MutexRequiredEvent(RequiredMissingEvent):
    """A ``required=True`` mutex group had no member fire.

    Subclasses :class:`RequiredMissingEvent`, so a single
    ``on_required_missing`` override catches both kinds. Narrow with
    ``isinstance(ev, MutexRequiredEvent)`` when the distinction
    matters (e.g. a different message format).

    Attributes:
        group_id: The mutex group's id.
        group_name: The group's display name, or ``None``.
    """
    group_id: str = ''
    group_name: str | None = None


# ---------------------------------------------------------------------------
# Non-fatal notifications
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WarningEvent(Event):
    """A ``deprecated=True`` action fired for the first time.

    **Not** an :class:`ErrorEvent` — dispatches to
    :meth:`~saxargparse.SAXParser.on_warning`, not to ``on_error``.
    Parse continues. The default ``on_warning`` writes to stderr.

    At most one :class:`WarningEvent` fires per ``(action, option_string)``
    pair. ``-l --legacy`` on an action with both spellings produces
    two events (one per spelling); ``--legacy --legacy`` produces one.

    Attributes:
        action: The deprecated action.
        message: Pre-formatted message — ``"option '--legacy' is
            deprecated"`` or ``"argument 'oldarg' is deprecated"``.
    """
    action: Action | None
    message: str


@dataclass(frozen=True, slots=True)
class UnknownOptionEvent(Event):
    """An unrecognized option-like token was seen.

    **Not** an :class:`ErrorEvent`. The token still goes into
    :attr:`EndEvent.extras`; the event is a notification, not a
    failure. Default ``on_unknown_option`` is silent. Override to
    raise, log, or filter:

    .. code-block:: python

       def on_unknown_option(self, ev):
           if not ev.option_string.startswith('--plugin-'):
               raise ArgumentError(None, f'unrecognized option: {ev.option_string}')

    Attributes:
        option_string: The unrecognized token as typed.
    """
    option_string: str


@dataclass(frozen=True, slots=True)
class UnknownPositionalEvent(Event):
    """An extra positional token was seen beyond what declared positionals consumed.

    **Not** an :class:`ErrorEvent`. The token goes into
    :attr:`EndEvent.extras`. Default ``on_unknown_positional`` is
    silent. Same override pattern as :class:`UnknownOptionEvent`.

    Attributes:
        token: The unrecognized token as typed.
    """
    token: str
