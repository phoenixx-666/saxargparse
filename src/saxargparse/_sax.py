# SPDX-License-Identifier: MIT
"""The declarative layer — :class:`SAXParser` and its decorators.

:class:`SAXParser` is a class you subclass. Each ``@argument`` decorator
on a method declares one action; each method body is the handler for
that action's events. The class compiles to a :class:`~saxargparse.Parser`
on first ``parse()`` call via :func:`_walk`, which reads the decorated
methods off the class, registers them on a fresh parser, and wires the
handler's ``_dispatch`` to them.

**The three-layer story**

1. **Decorators** (``@argument``, ``@help``, ``@version``,
   ``@arg_group``, ``@mutex_group``) attach metadata to methods without
   changing them. Each decorator returns an :class:`_ActionMethod`
   descriptor — a thin wrapper that holds the original function plus a
   list of :class:`_Spec` instances, one per decorator.

2. **The walker** (:func:`_walk`) runs once, at compile time. It walks
   the class's MRO, resolves group membership, detects subparser
   classes, and calls ``Parser.add_argument`` / ``add_action`` /
   ``add_arg_group`` / ``add_mutex_group`` / ``add_subparsers`` to
   build the underlying parser.

3. **The dispatch model** runs at parse time. ``SAXParser.parse()``
   iterates ``iter_events()`` and hands each event to ``_dispatch``,
   which routes :class:`ErrorEvent` subclasses to their specific
   hooks, non-error notifications to their hooks, defaults to
   ``on_default``, help/version to ``on_help``/``on_version`` (or the
   ``@help``/``@version`` method body), action events to the bound
   ``@argument`` method, and subparser start/end to the handler stack.

**Why decorators on methods, not descriptors on class attributes?**

An earlier design proposed ``verbose = Argument('-v', '--verbose', flag=True)``
as a class-level descriptor (Typer-style). It was rejected because:

- Method bodies are where the *behavior* lives. Separating declaration
  (attribute) from behavior (method) means two registries, two
  lookups, two test surfaces.
- Stacking is natural on methods (``@argument('-v') @argument('-q') def
  _verbosity``) but impossible on class-level descriptors without a
  metaclass.
- Subparsers, groups, and mutex groups are all naturally expressed as
  decorators on methods too. Uniformity beats elegance in one case.

The decorator approach won.

**Group namespace objects.** ``arg_group`` and ``mutex_group`` are
singletons of :class:`_ArgGroupNamespace` / :class:`_MutexGroupNamespace`,
each callable as the tagging form and with ``.begin()`` / ``.end()``
methods for bracket mode. They are not classes you instantiate — you
never write ``arg_group(...)`` expecting an instance back. See each
namespace class's docstring for the three usage modes.
"""

import copy
import sys
import types
from collections.abc import Callable
from typing import Any

from ._action import Action, HelpAction, VersionAction
from ._constants import SUPPRESS, ArgumentError
from ._events import (
    AmbiguousOptionEvent,
    AtFileErrorEvent,
    DefaultEvent,
    DuplicateEvent,
    EndEvent,
    ErrorEvent,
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
from ._formatter import HelpFormatter
from ._parser import Parser

#: Ordered list of ``(error_event_class, hook_name)`` — dispatch tries
#: each in turn, falling through to ``on_error`` when none match.
#: Order matters: subclasses before base classes, ``MutexRequiredEvent``
#: before ``RequiredMissingEvent``.
_ERROR_HOOKS = (
    (AmbiguousOptionEvent,   'on_ambiguous_option'),
    (WrongArgCountEvent,     'on_wrong_arg_count'),
    (InvalidValueEvent,      'on_invalid_value'),
    (DuplicateEvent,         'on_duplicate'),
    (NoMatchEvent,           'on_no_match'),
    (AtFileErrorEvent,       'on_at_file_error'),
    (SubparserUnknownEvent,  'on_subparser_unknown'),
    (MutexViolationEvent,    'on_mutex_violation'),
    (MutexRequiredEvent,     'on_required_missing'),
    (RequiredMissingEvent,   'on_required_missing'),
)


# ---------------------------------------------------------------------------
# Spec kinds — one per decorator family
# ---------------------------------------------------------------------------

class _Spec:
    """Base for decorator metadata. One per decorator application.

    A method with three stacked ``@argument`` decorators carries three
    :class:`_ArgumentSpec` instances. :func:`_walk` calls
    :meth:`build` on each to produce one :class:`Action` per spec.
    """

    def build(self, parser: Parser, group: str | None = None,
              mutex: str | None = None) -> Action:
        """Construct and register the action on ``parser``."""
        ...


class _ArgumentSpec(_Spec):
    """Metadata captured by one ``@argument(...)`` application."""

    def __init__(self, args, kwargs):
        self.args, self.kwargs = args, kwargs

    def build(self, parser, group=None, mutex=None):
        return parser.add_argument(*self.args, _group=group, _mutex=mutex,
                                   **self.kwargs)


class _HelpSpec(_Spec):
    """Metadata captured by one ``@help(...)`` application."""

    def __init__(self, option_strings, help_text):
        self.option_strings = option_strings
        self.help_text = help_text

    def build(self, parser, group=None, mutex=None):
        if group is not None or mutex is not None:
            raise ValueError('@help cannot be used inside a group')
        return parser.add_action(
            HelpAction(self.option_strings, help=self.help_text))


class _VersionSpec(_Spec):
    """Metadata captured by one ``@version(...)`` application."""

    def __init__(self, option_strings, version, help_text):
        self.option_strings = option_strings
        self.version = version
        self.help_text = help_text

    def build(self, parser, group=None, mutex=None):
        if group is not None or mutex is not None:
            raise ValueError('@version cannot be used inside a group')
        return parser.add_action(
            VersionAction(self.option_strings,
                          version=self.version, help=self.help_text))


class _ArgGroupSpec:
    """Metadata captured by one ``@arg_group(...)`` / ``@arg_group.begin(...)``.

    Carries three fields with distinct purposes:

    - ``id``: lookup key. ``id=`` if given, else ``name``. A later tag
      can join by id (``@arg_group('log')``) or by name
      (``@arg_group('Logging options')``) — :func:`_walk` resolves
      either.
    - ``name``: display name for lookups and error messages.
    - ``title``: the actual heading rendered in ``--help``. Overrides
      ``name`` in the display.
    """

    def __init__(self, name, *, id=None, title=None, description=None):
        if name is None:
            raise ValueError('arg_group requires a name')
        self.name = name
        self.id = id if id is not None else name
        self.title = title
        self.description = description


class _MutexGroupSpec:
    """Metadata captured by one ``@mutex_group(...)`` / ``@mutex_group.begin(...)``.

    Mutex groups are silent in help, so there is no ``title``. ``name``
    is used only in error messages; ``None`` gives argparse-standard
    wording with no group suffix.
    """

    def __init__(self, name=None, *, id=None, required=False):
        if name is None and id is None:
            raise ValueError('mutex_group requires name or id')
        self.name = name
        self.id = id if id is not None else name
        self.required = required


# ---------------------------------------------------------------- descriptor
class _ActionMethod:
    """Descriptor wrapping one method plus its decorator metadata.

    A decorated method becomes a descriptor, not a plain function.
    This serves two purposes:

    1. **Stacking.** ``@argument('-v') @argument('-q') def _verbosity``
       — each decorator appends to ``specs`` rather than replacing the
       method. One method, two actions, one bound handler.

    2. **Registration-time metadata.** The walker reads ``specs``,
       ``tagged_group``, ``begin_group``, ``end_group``,
       ``tagged_mutex``, ``begin_mutex``, ``end_mutex`` to decide
       how to register each action. All metadata is on the descriptor,
       not the function — the user's method signature stays clean
       ``def handler(self, ev)``.

    ``__set_name__`` fires once per class body (Python calls it for
    every descriptor assigned in the namespace), storing ``owner``
    (the class) and ``name`` (the attribute name). Both are used by
    :func:`_collect_action_methods` for MRO walking and by error
    messages.
    """

    def __init__(self, func, specs=None):
        self.func = func
        self.specs: list[_Spec] = specs or []
        self.owner = None
        self.name = None
        self.tagged_group: _ArgGroupSpec | None = None
        self.begin_group: _ArgGroupSpec | None = None
        self.end_group: bool = False
        self.tagged_mutex: _MutexGroupSpec | None = None
        self.begin_mutex: _MutexGroupSpec | None = None
        self.end_mutex: bool = False

    def __set_name__(self, owner, name):
        self.owner = owner
        self.name = name

    def __get__(self, obj, objtype=None):
        return self.func.__get__(obj, objtype)


def _make_decorator(spec_cls, *args, **kwargs):
    """Factory for the ``@argument``-family decorators.

    Calls ``spec_cls(*args, **kwargs)`` once to capture the metadata,
    then returns a decorator that either appends the spec to an
    existing :class:`_ActionMethod` (stacking) or creates a new one
    around a bare function.
    """
    spec = spec_cls(*args, **kwargs)
    def deco(target):
        if isinstance(target, _ActionMethod):
            target.specs.insert(0, spec)
            return target
        return _ActionMethod(target, [spec])
    return deco


def _build_kwargs(*, dest, nargs, flag, type, choices, default, required,
                  help, metavar, deprecated, single) -> dict[str, Any]:
    """Assemble non-default kwargs for ``Parser.add_argument``."""
    kw: dict[str, Any] = {}
    if dest is not None:
        kw['dest'] = dest
    if nargs is not None:
        kw['nargs'] = nargs
    if flag:
        kw['flag'] = True
    if type is not None:
        kw['type'] = type
    if choices is not None:
        kw['choices'] = choices
    if default is not ...:
        kw['default'] = default
    if required:
        kw['required'] = True
    if help is not None:
        kw['help'] = help
    if metavar is not None:
        kw['metavar'] = metavar
    if deprecated:
        kw['deprecated'] = True
    if single:
        kw['single'] = True
    return kw


def argument(
    *args: str,
    dest: str | None = None,
    nargs: str | int | None = None,
    flag: bool = False,
    type: Callable[[str], Any] | None = None,
    choices: Any = None,
    default: Any = ...,
    required: bool = False,
    help: str | None = None,
    metavar: Any = None,
    deprecated: bool = False,
    single: bool = False,
) -> Callable[..., Any]:
    """Declare an action on a handler method.

    The primary decorator. The decorated method becomes the handler
    for the action. It receives one event —
    :class:`~saxargparse.OptionEvent` for options,
    :class:`~saxargparse.PositionalEvent` for positionals — and does
    whatever the CLI needs.

    Args:
        *args: One or more option strings (``'-v', '--verbose'``) for
            options, or a single destination name (``'file'``) for
            positionals. Order matters for options — the first entry
            drives the usage line, so declare short before long to
            match argparse's convention.
        dest: Attribute name on the sink. Inferred from ``*args`` when
            omitted — ``'--log-file'`` becomes ``'log_file'``,
            ``'-v'`` becomes ``'v'``. Must not be supplied for
            positionals (their single ``*args`` string is the dest).
        nargs: Argument count. See :attr:`~saxargparse.Action.nargs`
            for the full set of accepted values. ``None`` (default)
            means one value.
        flag: When ``True``, the action takes no value (sugar for
            ``nargs=0``). Mutually exclusive with an explicit
            ``nargs=``.
        type: Per-token converter. ``None`` (default) means ``str`` —
            no conversion.
        choices: Allowed values, checked after ``type=`` conversion.
        default: Value for :class:`~saxargparse.DefaultEvent` when the
            action doesn't fire. Omitted (``...``) means "use the
            parser's ``argument_default`` if any". Pass ``None``
            explicitly to suppress ``argument_default``.
        required: For options, "must fire at least once". Positionals
            get this auto-set from ``nargs``.
        help: Help text for ``--help``. :data:`~saxargparse.SUPPRESS`
            hides the action from the rendering entirely — it still
            parses, it just doesn't show up.
        metavar: Name shown in help in place of ``dest.upper()``. Can
            be a string (``'FILE'``) or a tuple for ``nargs > 1``
            (``('SRC', 'DST')`` for ``nargs=2``).
        deprecated: When ``True``, the first time this action fires
            with a given option string,
            :class:`~saxargparse.WarningEvent` is yielded. Non-fatal.
        single: When ``True``, the second occurrence yields
            :class:`~saxargparse.DuplicateEvent` and the handler body
            does **not** run for the second occurrence.

    Returns:
        A decorator that wraps the method as an ``_ActionMethod``
        descriptor. Stackable — a second ``@argument`` on the same
        method appends a spec rather than replacing. Multi-handler
        dispatch is also supported: two methods may share one option
        string if their ``nargs`` bounds differ.

    Example:
        Basic usage::

            class CLI(SAXParser):
                @argument('files', nargs='+', metavar='FILE')
                def _files(self, ev):
                    self.files = ev.values

                @argument('-v', '--verbose', flag=True)
                def _verbose(self, ev):
                    self.verbose = getattr(self, 'verbose', 0) + 1

        **Stacking.** Multiple ``@argument`` on one method share the
        body. Each spec becomes a separate
        :class:`~saxargparse.Action`; both dispatch to the same bound
        method. ``ev.option_string`` disambiguates::

            @argument('-v', '--verbose', flag=True, help='verbose')
            @argument('-q', '--quiet', flag=True, help='quiet')
            def _verbosity(self, ev):
                self.mode = ev.option_string.lstrip('-')

        Stacked decorators register in top-of-source order — the
        outermost decorator renders first in ``--help``. That matches
        how a reader scans the source.

        **Multi-handler.** Two methods can share one option string
        when their ``nargs`` bounds differ::

            @argument('--color', flag=True)
            def _color_auto(self, ev):
                self.color = 'auto'

            @argument('--color', metavar='WHEN')
            def _color_set(self, ev):
                self.color = ev.values

        Dispatch picks the longest match; ties go to first-declared.
        Same-``nargs`` handlers for one option string raise
        :class:`~saxargparse.ArgumentError` at compile time.
    """
    return _make_decorator(
        _ArgumentSpec, args,
        _build_kwargs(
            dest=dest, nargs=nargs, flag=flag, type=type,
            choices=choices, default=default, required=required,
            help=help, metavar=metavar, deprecated=deprecated,
            single=single,
        ),
    )


def help(*option_strings: str, help_text: str | None = None) -> Callable[..., Any]:
    """Declare a help action on a handler method.

    The method body, if present, fires on
    :class:`~saxargparse.HelpRequestedEvent` before
    :meth:`SAXParser.on_help <saxargparse.SAXParser.on_help>`'s default
    (print help, exit 0). Omit the body — or don't use the decorator at
    all — to accept the default.

    Args:
        *option_strings: Spellings for the help action —
            conventionally ``'-h', '--help'``. Any strings work;
            ``'-?'`` or ``'--help-me'`` are valid for non-standard
            flags.
        help_text: Help text shown in the rendering. ``None`` falls
            back to the standard ``'show this help message and exit'``.

    Returns:
        A decorator that wraps the method as an ``_ActionMethod``
        descriptor bound to the help action.

    Example:
        Custom help flag with a custom body::

            @help('-?', help_text='show custom help')
            def _custom_help(self, ev):
                print('my custom help')
                raise SystemExit(0)

    If no ``@help`` is declared and ``AUTO_HELP`` is ``True`` (default),
    ``-h/--help`` is auto-registered.

    ``@help`` cannot appear inside ``@arg_group`` or ``@mutex_group`` —
    help is a top-level option, not a member of a section.
    """
    return _make_decorator(_HelpSpec, option_strings, help_text)


def version(
    *option_strings: str,
    version: str | None = None,
    help_text: str | None = None,
) -> Callable[..., Any]:
    """Declare a version action on a handler method.

    ``version=`` overrides the handler's ``VERSION`` class attribute
    for this specific action. If neither is set, the version is ``None``
    and the default handler prints an empty line — set one of them.

    Args:
        *option_strings: Spellings for the version action —
            conventionally ``'--version'`` or ``'-V', '--version'``.
        version: The version string to print. Omit to fall back to
            the handler's ``VERSION`` class attribute.
        help_text: Help text shown in the rendering. ``None`` falls
            back to the standard ``"show program's version number and
            exit"``.

    Returns:
        A decorator that wraps the method as an ``_ActionMethod``
        descriptor bound to the version action.

    Example:
        Custom body::

            @version('--version', version='1.0.0')
            def _version(self, ev):
                print(f'mycli version {ev.version}')
                raise SystemExit(0)

    If ``VERSION`` is set and no ``@version`` is declared, ``--version``
    is auto-added.
    """
    return _make_decorator(_VersionSpec, option_strings, version, help_text)


# --------------------------------------------------------------- arg_group
def _apply_arg_group_tag(target, spec):
    """Attach ``spec`` as the tagged group of ``target``.

    Called by :meth:`_ArgGroupNamespace.__call__`. Rejects double
    tagging and any coexistence with bracket-mode decorators on the
    same method.
    """
    if isinstance(target, _ActionMethod):
        if target.tagged_group is not None:
            raise ValueError(
                f'{target.func.__qualname__}: @arg_group specified twice')
        if target.begin_group is not None or target.end_group:
            raise ValueError(
                f'{target.func.__qualname__}: @arg_group cannot coexist '
                f'with @arg_group.begin/end on the same method')
        target.tagged_group = spec
        return target
    m = _ActionMethod(target)
    m.tagged_group = spec
    return m


class _ArgGroupNamespace:
    """Namespace object for ``@arg_group`` decorators.

    ``arg_group`` is a singleton of this class. It has three entry
    points, corresponding to the three ways to declare an argument
    group:

    **1. Tagging** — ``@arg_group(name, ...)`` on each member:

        @arg_group('Logging', description='how noisy')
        @argument('-v', '--verbose', flag=True)
        def _verbose(self, ev): ...

        @arg_group('Logging')
        @argument('-q', '--quiet', flag=True)
        def _quiet(self, ev): ...

    The name is a lookup key — resolved by ``id`` first, then by
    ``name``. If nothing matches, a new group is created with
    ``id = id or name`` and ``name = name``. Subsequent tags with the
    same name or id join the existing group.

    **2. Bracketing** — ``@arg_group.begin(name, ...)`` /
    ``@arg_group.end()``:

        @arg_group.begin('Output', description='where to write')
        @argument('-o', '--output', metavar='FILE')
        def _output(self, ev): ...

        @argument('--stdout', flag=True)
        def _stdout(self, ev): ...

        @arg_group.end()
        @argument('--dry-run', flag=True)
        def _dry_run(self, ev): ...

    The bracket opens on ``begin`` and closes on ``end`` — that
    method is still inside the group. Any methods between them join
    without per-member tags. Class boundaries auto-close brackets,
    so a base class's open bracket doesn't leak into a subclass.

    **3. Mixed.** A tagged group and a bracketed group coexist as
    long as they're different groups. Tag-into-begin is allowed
    (the inheritance case); begin-into-tag is rejected.

    **Conflicts.** Same ``id`` with different ``name``, ``title``, or
    ``description`` raise at compile time. Same ``id`` where one use
    is tag and the other is begin raise. Same-body duplicates
    (``@arg_group`` twice on one method) raise at decoration time.
    """

    __name__ = 'arg_group'

    def __call__(
        self,
        name: str,
        *,
        id: str | None = None,
        title: str | None = None,
        description: str | None = None,
    ) -> Callable[..., Any]:
        """Tag the decorated method into a named argument group.

        The first positional argument is a lookup key — tried by
        ``id`` first, then by ``name``. If nothing matches, a new
        group is created with ``id = id or name``, ``name = name``.
        Subsequent tags with the same name or id join the existing
        group.

        Args:
            name: Display name for the group and lookup key for
                joining. Rendered as the section header when
                ``title`` is omitted.
            id: Short lookup key. Overrides ``name`` for joining and
                for the internal ``_arg_groups`` dict key. Useful
                when the display name is long
                (``'Logging options', id='log'``).
            title: Section header to render in ``--help``. Overrides
                ``name`` in the display. ``None`` renders ``name``.
            description: Text under the section header. ``None`` or
                empty renders no description line.

        Returns:
            A decorator that attaches the group metadata to the
            decorated method.

        See the class docstring for the full mechanism.
        """
        spec = _ArgGroupSpec(name, id=id, title=title, description=description)
        def deco(target):
            return _apply_arg_group_tag(target, spec)
        return deco

    def begin(
        self,
        name: str,
        *,
        id: str | None = None,
        title: str | None = None,
        description: str | None = None,
    ) -> Callable[..., Any]:
        """Open a bracket; subsequent methods join the group.

        The decorated method is the **first member** of the group.
        Every method between ``begin`` and ``end`` joins without
        per-member tags. The bracket auto-closes at the class
        boundary if no ``end()`` is placed.

        Args:
            name: Display name for the group and lookup key.
            id: Short lookup key. Defaults to ``name``.
            title: Section header for ``--help``. Defaults to ``name``.
            description: Text under the header. ``None`` renders no
                description line.

        Returns:
            A decorator that opens the bracket on the decorated method.

        Use :meth:`end` on the last member to close the bracket
        explicitly, or let the class boundary close it.
        """
        spec = _ArgGroupSpec(name, id=id, title=title, description=description)
        def deco(target):
            if not isinstance(target, _ActionMethod):
                raise TypeError(
                    '@arg_group.begin must stack above @argument / @positional')
            if target.begin_group is not None:
                raise ValueError(
                    f'{target.func.__qualname__}: '
                    f'@arg_group.begin specified twice')
            if target.tagged_group is not None or target.end_group:
                raise ValueError(
                    f'{target.func.__qualname__}: @arg_group.begin cannot '
                    f'coexist with @arg_group / @arg_group.end on the same '
                    f'method')
            target.begin_group = spec
            return target
        return deco

    def end(self) -> Callable[..., Any]:
        """Close the current bracket.

        Placed on the **last member** of the group — that method is
        still inside the group. ``end()`` on a method with no open
        bracket raises :class:`ValueError` at decoration time.
        """
        def deco(target):
            if not isinstance(target, _ActionMethod):
                raise TypeError(
                    '@arg_group.end must stack above @argument / @positional')
            if target.end_group:
                raise ValueError(
                    f'{target.func.__qualname__}: '
                    f'@arg_group.end specified twice')
            if target.tagged_group is not None or target.begin_group is not None:
                raise ValueError(
                    f'{target.func.__qualname__}: @arg_group.end cannot '
                    f'coexist with @arg_group / @arg_group.begin on the same '
                    f'method')
            target.end_group = True
            return target
        return deco


#: Singleton for ``@arg_group`` decorators. See :class:`_ArgGroupNamespace`.
arg_group = _ArgGroupNamespace()


# ------------------------------------------------------------- mutex_group
class _MutexGroupNamespace:
    """Namespace object for ``@mutex_group`` decorators.

    ``mutex_group`` is a singleton of this class. Structurally
    identical to :class:`_ArgGroupNamespace` but with different
    semantics — mutex groups don't render as help sections; they
    enforce at-most-one-member-fires (or exactly-one when ``required``).

    **Three modes**, same as ``@arg_group``:

    1. **Tagging** — ``@mutex_group(name, required=True)`` on each
       member. The name appears in error messages
       (``not allowed with argument --fast (mutually exclusive group: 'mode')``).
       Id-only form (``@mutex_group(id='mode', required=True)``) gives
       argparse-standard wording without the suffix.

    2. **Bracketing** — ``@mutex_group.begin('name')`` /
       ``@mutex_group.end()``. One ``required=`` declaration for the
       whole bracket.

    3. **Mixed.** Tag-into-begin allowed (inheritance case);
       begin-into-tag rejected.

    **Nesting rules.** A mutex group may live inside an arg group, but
    not inside another mutex group, and cannot span multiple arg
    groups.
    """

    __name__ = 'mutex_group'

    def __call__(
        self,
        name: str | None = None,
        *,
        id: str | None = None,
        required: bool = False,
    ) -> Callable[..., Any]:
        """Tag the decorated method into a mutually exclusive group.

        At most one member of a mutex group may fire. Violations
        produce :class:`~saxargparse.MutexViolationEvent`, which
        replaces the offending action's normal event — its handler
        never runs.

        Args:
            name: Display name for error messages. Appears in the
                violation message
                (``'not allowed with argument --fast (mutually
                exclusive group: "mode")'``). ``None`` gives
                argparse-standard wording without the group suffix.
            id: Short lookup key. Defaults to ``name``. At least one
                of ``name`` / ``id`` is required.
            required: When ``True``, at least one member must fire —
                :class:`~saxargparse.MutexRequiredEvent` fires before
                :class:`~saxargparse.EndEvent` otherwise.

        Returns:
            A decorator that attaches the mutex metadata to the
            decorated method.

        See the class docstring for the full mechanism.
        """
        spec = _MutexGroupSpec(name, id=id, required=required)
        def deco(target):
            if isinstance(target, _ActionMethod):
                if target.tagged_mutex is not None:
                    raise ValueError(
                        f'{target.func.__qualname__}: '
                        f'@mutex_group specified twice')
                if target.begin_mutex is not None or target.end_mutex:
                    raise ValueError(
                        f'{target.func.__qualname__}: @mutex_group cannot '
                        f'coexist with @mutex_group.begin/end on the same '
                        f'method')
                target.tagged_mutex = spec
                return target
            m = _ActionMethod(target)
            m.tagged_mutex = spec
            return m
        return deco

    def begin(
        self,
        name: str | None = None,
        *,
        id: str | None = None,
        required: bool = False,
    ) -> Callable[..., Any]:
        """Open a mutex bracket; subsequent methods join the group.

        The decorated method is the **first member**. Every method
        between ``begin`` and ``end`` joins without per-member tags.
        The bracket auto-closes at the class boundary if no ``end()``
        is placed.

        Args:
            name: Display name for error messages. ``None`` gives
                argparse-standard wording without the group suffix.
            id: Short lookup key. Defaults to ``name``. At least one
                of ``name`` / ``id`` is required.
            required: When ``True``, at least one member must fire.

        Returns:
            A decorator that opens the bracket on the decorated method.

        Use :meth:`end` on the last member, or let the class boundary
        close it.
        """
        spec = _MutexGroupSpec(name, id=id, required=required)
        def deco(target):
            if not isinstance(target, _ActionMethod):
                raise TypeError(
                    '@mutex_group.begin must stack above '
                    '@argument / @positional')
            if target.begin_mutex is not None:
                raise ValueError(
                    f'{target.func.__qualname__}: '
                    f'@mutex_group.begin specified twice')
            if target.tagged_mutex is not None or target.end_mutex:
                raise ValueError(
                    f'{target.func.__qualname__}: @mutex_group.begin cannot '
                    f'coexist with @mutex_group / @mutex_group.end on the '
                    f'same method')
            target.begin_mutex = spec
            return target
        return deco

    def end(self) -> Callable[..., Any]:
        """Close the current mutex bracket.

        Placed on the **last member** of the group. ``end()`` on a
        method with no open bracket raises :class:`ValueError` at
        decoration time.
        """
        def deco(target):
            if not isinstance(target, _ActionMethod):
                raise TypeError(
                    '@mutex_group.end must stack above @argument / @positional')
            if target.end_mutex:
                raise ValueError(
                    f'{target.func.__qualname__}: '
                    f'@mutex_group.end specified twice')
            if target.tagged_mutex is not None or target.begin_mutex is not None:
                raise ValueError(
                    f'{target.func.__qualname__}: @mutex_group.end cannot '
                    f'coexist with @mutex_group / @mutex_group.begin on the '
                    f'same method')
            target.end_mutex = True
            return target
        return deco


#: Singleton for ``@mutex_group`` decorators. See :class:`_MutexGroupNamespace`.
mutex_group = _MutexGroupNamespace()


# ------------------------------------------------------------- collection
def _collect_action_methods(cls: type) -> list[_ActionMethod]:
    """Return the class's action methods, base-first, one per attribute name.

    Each attribute name is resolved from its *most-derived* definition in
    ``cls.__mro__``:

    * **A decorated method** wins over everything below it. Re-applying
      ``@argument`` re-declares the option: the new declaration *and* the
      new handler replace the inherited ones.
    * **``None``** removes the option. The inherited declaration is
      dropped, so it does not appear in ``--help`` or match on ``argv``.
      A deeper subclass can bring it back by decorating the name again;
      a plain method defined *after* a removal is just an ordinary method
      and does not resurrect the option.
    * **A plain function** overriding a decorated method keeps the
      inherited declaration — flags, ``type``, ``nargs``, ``help``, group
      membership and its position in ``--help`` — and only replaces the
      handler body. ``super()`` reaches the inherited handler as usual.

    Methods are returned in base-first order of their *declarations*, so
    help output is rendered in a stable order.

    Raises:
        ValueError: If a decorated method is shadowed by something that
            is neither a plain function nor ``None`` (a property, a
            staticmethod, a constant, ...). ``SAXParser.__init_subclass__``
            calls this function, so the error surfaces at the ``class``
            statement.
    """
    mro = cls.__mro__
    declared = {name for base in mro for name, value in vars(base).items()
                if isinstance(value, _ActionMethod)}

    # name -> (index in the MRO of the class that declares it, method)
    resolved: dict[str, tuple[int, _ActionMethod]] = {}
    for name in declared:
        chain = [(i, vars(base)[name]) for i, base in enumerate(mro)
                 if name in vars(base)]            # most-derived first
        top_index, top = chain[0]
        if isinstance(top, _ActionMethod):
            resolved[name] = (top_index, top)
            continue
        if top is None:
            continue                                # option removed

        # A plain attribute shadows a declaration further down: find it.
        declaration = None
        for index, value in chain[1:]:
            if isinstance(value, _ActionMethod):
                declaration = (index, value)
                break
            if value is None:
                break                               # removed below: stays removed
        if declaration is None:
            continue                                # ordinary method of a removed option
        decl_index, decl = declaration
        if not isinstance(top, types.FunctionType):
            raise ValueError(
                f'{mro[top_index].__qualname__}.{name} shadows the decorated '
                f'method {mro[decl_index].__qualname__}.{name} with a '
                f'{type(top).__name__}. Define a plain method to override the '
                f'handler, re-apply the decorator to redeclare the option, or '
                f'set it to None to remove the option.')
        override = copy.copy(decl)                  # keep the declaration ...
        override.func = top                         # ... replace the handler
        resolved[name] = (decl_index, override)

    per_class: list[list[_ActionMethod]] = []
    for index, base in enumerate(mro):
        methods = [resolved[name][1] for name in vars(base)
                   if name in resolved and resolved[name][0] == index]
        if methods:
            per_class.append(methods)
    out: list[_ActionMethod] = []
    for methods in reversed(per_class):
        out.extend(methods)
    return out


# --------------------------------------------------------------- the parser
class SAXParser:
    """Declarative command-line parser — subclass it, decorate methods, call parse().

    The class **is** the CLI. Each ``@argument`` on a method declares
    one action; the method body handles that action's events. On first
    ``parse()``, the class compiles to a :class:`~saxargparse.Parser`
    via :func:`_walk` and dispatches every event to the appropriate
    hook or method body.

    .. code-block:: python

       class Greet(SAXParser):
           PROG = 'greet'

           @argument('name', help='who to greet')
           def _name(self, ev):
               self.name = ev.values

       g = Greet()
       g.parse(['world'])
       print(g.name)     # 'world'

    **State.** ``self`` is where parsed values live. ``self.name = ev.values``
    is the equivalent of ``namespace.name = ev.values`` — no dict, no
    ``vars()``, no ``getattr(args, ...)``. Class-level defaults
    (``verbose: bool = False``) provide defaults that survive when the
    option doesn't fire.

    **The ``sink`` pattern.** By default ``self.sink is self`` —
    attribute writes land on the handler. Pass ``sink=obj`` (or a
    parent handler, in subparsers) to route writes elsewhere. Subcommands
    inherit ``parent.sink`` so a flat dataclass accumulates state from
    the whole command tree.

    **Compilation is lazy.** ``Greet()`` is cheap. The first ``parse()``
    builds the underlying :class:`Parser`; subsequent calls reuse it.
    This means decoration errors (bad nargs, group conflicts) surface
    on first parse, not at class definition.

    **The dispatch model.** ``parse()`` iterates events, and each goes
    to exactly one destination:

    - ``StartEvent`` / ``EndEvent`` → ``on_start`` / ``on_end``
    - ``DefaultEvent`` → ``on_default`` (not the action method)
    - ``HelpRequestedEvent`` → ``@help`` body or ``on_help``
    - ``VersionRequestedEvent`` → ``@version`` body or ``on_version``
    - ``SubparserStartEvent`` / ``SubparserEndEvent`` → ``on_subparser_start`` /
      ``on_subparser_end`` (plus a push/pop on ``_stack``)
    - ``ErrorEvent`` subclasses → the specific ``on_*`` hook, falling
      through to ``on_error``
    - ``WarningEvent`` → ``on_warning``
    - ``UnknownOptionEvent`` / ``UnknownPositionalEvent`` → their
      specific hooks (non-fatal by default)
    - ``OptionEvent`` / ``PositionalEvent`` → the bound ``@argument``
      method
    """

    #: Program name in usage and error messages. ``None``
    #: auto-detects from ``sys.argv[0]``.
    PROG: str | None = None

    #: Text between the usage line and the argument sections. Supports
    #: ``%(prog)s`` interpolation.
    DESCRIPTION: str | None = None

    #: Text at the bottom of ``--help``.
    EPILOG: str | None = None

    #: Version string for auto-added ``--version``. When set, the
    #: version action is registered even without an explicit
    #: ``@version``.
    VERSION: str | None = None

    #: Override for the auto-generated usage line.
    USAGE: str | None = None

    #: Help formatter class. ``None`` uses the argparse-style
    #: :class:`~saxargparse._formatter.HelpFormatter`.
    FORMATTER: type[HelpFormatter] | None = None

    #: Enable ANSI colors in ``--help`` when the stream supports it.
    COLOR: bool = True

    #: Auto-add ``-h/--help`` if no ``@help`` is declared.
    AUTO_HELP: bool = True

    #: Scan argv for ``--help`` / ``--version`` before any other
    #: error. See :meth:`~saxargparse.Parser.iter_events`'s
    #: ``eager_help`` for the full mechanism.
    EAGER_HELP: bool = True

    #: Attribute written with the chosen subcommand's canonical name.
    #: ``SUPPRESS`` (default) means "don't record". See
    #: :class:`~saxargparse.SubParsersAction` and
    #: :class:`~saxargparse.SubparserStartEvent`.
    SUBPARSERS_DEST: str = SUPPRESS

    #: When ``True``, at least one subcommand must fire.
    SUBPARSERS_REQUIRED: bool = False

    #: Section heading for the subcommand group in ``--help``.
    SUBPARSERS_TITLE: str | None = None

    #: Text under the subcommand section heading.
    SUBPARSERS_DESCRIPTION: str | None = None

    #: Replacement for the auto-generated ``{cmd1,cmd2,...}`` metavar
    #: in the usage line.
    SUBPARSERS_METAVAR: str | None = None

    #: Help text on the subparser group line itself.
    SUBPARSERS_HELP: str | None = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        # Resolve the action methods now, so a misuse (for example shadowing
        # a decorated method with a property) fails at the ``class`` statement
        # instead of at the first parse().
        _collect_action_methods(cls)

    def __init__(self, sink=None, parent=None):
        """Construct a handler instance.

        Args:
            sink: Where ``self.sink.<dest>`` attribute writes go.
                ``None`` defaults to ``self`` (or ``parent.sink`` for
                subhandlers).
            parent: The parent handler for a subcommand, or ``None``
                for a top-level CLI. Children reach parent state via
                ``self.parent.<attr>``.
        """
        self.parent = parent
        if sink is not None:
            self.sink = sink
        elif parent is not None:
            self.sink = parent.sink
        else:
            self.sink = self
        self._parser: Parser | None = None
        self._action_methods: dict[Action, object] = {}
        self._subhandlers: dict[str, SAXParser] = {}
        self._stack: list[SAXParser] = [self]

    # ---- lifecycle hooks --------------------------------------------------
    def on_start(self, ev: StartEvent) -> None:
        """Called once before any action event.

        Default: no-op. Override to initialize per-parse state that
        hooks and method bodies expect to exist — counters, error
        accumulators, timing markers.
        """
        ...

    def on_end(self, ev: EndEvent) -> None:
        """Called once after all events, including required checks.

        For subparsers, fires **LIFO**: the child's ``on_end`` fires
        before the parent's. This lets a child finalize its own work
        while the parent's state is still live (via ``self.parent``).

        Default: no-op. ``ev.extras`` carries unrecognized tokens —
        override to warn, raise, or ignore them.
        """
        ...

    def on_help(self, ev: HelpRequestedEvent) -> None:
        """Called on ``-h`` / ``--help``.

        Default: writes ``parser.format_help()`` to stdout, then
        raises ``SystemExit(0)``. Override to suppress, redirect, or
        serve help over RPC (return normally instead of raising to
        continue parsing — useful when help is a query, not an exit).
        """
        sys.stdout.write(self._parser.format_help())
        raise SystemExit(0)

    def on_version(self, ev: VersionRequestedEvent) -> None:
        """Called on ``--version``.

        Default: writes ``ev.version`` to stdout, raises
        ``SystemExit(0)``. Same override guidance as :meth:`on_help`.
        """
        sys.stdout.write((ev.version or '') + '\n')
        raise SystemExit(0)

    def on_default(self, ev: DefaultEvent) -> None:
        """Called for each action's default when the action didn't fire.

        Default: no-op. **Defaults do not dispatch to ``@argument``
        method bodies** — this is the hook for them. The distinction
        matters for actions with side effects: a ``--verbose`` handler
        that does ``self.verbose += 1`` only runs when ``-v`` actually
        appeared on argv, not on the default. Override to see every
        default:

        .. code-block:: python

           def on_default(self, ev):
               print(f'default: {ev.action.dest} = {ev.value!r}')

        """
        pass

    # ---- subparser hooks --------------------------------------------------
    def on_subparser_start(self, ev: SubparserStartEvent) -> None:
        """Called on the parent before the child's :class:`StartEvent`.

        Fires after the parent has written ``canonical_name`` to
        ``SUBPARSERS_DEST`` and before the child handler is pushed
        onto the dispatch stack. Default: no-op. Override to
        cross-initialize the child (set attributes the child will read
        in its own ``on_start``) or to log dispatch decisions.
        """
        ...

    def on_subparser_end(self, ev: SubparserEndEvent) -> None:
        """Called on the parent after the child's :class:`EndEvent`.

        Fires after the child handler is popped off the stack. The
        child's ``on_end`` has already fired by this point.
        ``ev.extras`` carries the child's unrecognized tokens (also
        merged into the parent's :class:`EndEvent`). Default: no-op.
        """
        ...

    # ---- error hooks ------------------------------------------------------
    def on_error(self, ev: ErrorEvent) -> None:
        """The fallback hook for every :class:`ErrorEvent` subclass.

        Default: raises :class:`~saxargparse.ArgumentError`, matching
        argparse's ``sys.exit(2)`` behavior (except we raise instead
        of exiting — wrap in ``try/except ArgumentError`` for strict
        argparse parity).

        Override to continue past errors — return normally and the
        parser keeps processing subsequent argv:

        .. code-block:: python

           def on_error(self, ev):
               self.errors = getattr(self, 'errors', []) + [ev.message]
               # returning normally → parse continues

        The specific ``on_*`` hooks below all delegate here by
        default. Override one to handle only that kind.
        """
        raise ArgumentError(ev.action, ev.message)

    def on_ambiguous_option(self, ev: AmbiguousOptionEvent) -> None:
        """An abbreviated option matched multiple full options. Default: ``on_error``."""
        self.on_error(ev)

    def on_wrong_arg_count(self, ev: WrongArgCountEvent) -> None:
        """An option received the wrong number of arguments. Default: ``on_error``."""
        self.on_error(ev)

    def on_invalid_value(self, ev: InvalidValueEvent) -> None:
        """``type=`` conversion or ``choices=`` validation failed. Default: ``on_error``.

        Common override target for a warn-and-continue policy:
        ``on_invalid_value`` that appends to a list and returns lets
        the parse finish so all bad values are reported at once.
        """
        self.on_error(ev)

    def on_duplicate(self, ev: DuplicateEvent) -> None:
        """A ``single=True`` action fired twice. Default: ``on_error``."""
        self.on_error(ev)

    def on_no_match(self, ev: NoMatchEvent) -> None:
        """Multi-handler dispatch failed (no candidate matched). Default: ``on_error``."""
        self.on_error(ev)

    def on_at_file_error(self, ev: AtFileErrorEvent) -> None:
        """An ``@file`` include couldn't be read. Default: ``on_error``."""
        self.on_error(ev)

    def on_subparser_unknown(self, ev: SubparserUnknownEvent) -> None:
        """An unknown or missing subcommand. Default: ``on_error``."""
        self.on_error(ev)

    def on_mutex_violation(self, ev: MutexViolationEvent) -> None:
        """A mutex group member fired after another member already fired.

        Default: ``on_error`` (raises). The offending action's normal
        event was **replaced** by this event — its handler never ran.
        To implement "last wins", dispatch ``ev.offender_event``:

        .. code-block:: python

           def on_mutex_violation(self, ev):
               print(f'warning: {ev.message}; using last')
               self._dispatch(ev.offender_event)

        """
        self.on_error(ev)

    def on_required_missing(self, ev: RequiredMissingEvent) -> None:
        """One or more required actions (or a required mutex) didn't fire.

        Catches both :class:`RequiredMissingEvent` and
        :class:`MutexRequiredEvent` — narrow with ``isinstance`` for
        distinct handling. Default: ``on_error`` (raises).
        """
        self.on_error(ev)

    # ---- warning and unknown-token hooks ---------------------------------
    def on_warning(self, ev: WarningEvent) -> None:
        """A ``deprecated=True`` action fired for the first time.

        Default: writes to stderr, continues parsing. Override to log,
        silence, or escalate. One event per ``(action, option_string)``
        pair — repeat uses of the same spelling don't re-warn.
        """
        sys.stderr.write(f'{self._parser.prog}: warning: {ev.message}\n')

    def on_unknown_option(self, ev: UnknownOptionEvent) -> None:
        """An unrecognized option-like token. Default: silent.

        The token still goes into ``EndEvent.extras``. Override to
        raise :class:`~saxargparse.ArgumentError` for strictness, or
        to filter specific prefixes (e.g. ``--plugin-*``):

        .. code-block:: python

           def on_unknown_option(self, ev):
               if not ev.option_string.startswith('--plugin-'):
                   raise ArgumentError(None,
                       f'unrecognized option: {ev.option_string}')

        """
        pass

    def on_unknown_positional(self, ev: UnknownPositionalEvent) -> None:
        """A stray positional beyond declared positionals. Default: silent.

        Same ``extras`` semantics as :meth:`on_unknown_option`.
        """
        pass

    # ---- dispatch ---------------------------------------------------------
    def _dispatch(self, ev) -> None:
        """Route one event to its hook or method body.

        Called once per event from :meth:`parse`. ``top`` is the
        currently-active handler on the stack — the parent for events
        before any subparser fires, then the child, then back to the
        parent when the child finishes.
        """
        top = self._stack[-1]

        if isinstance(ev, UnknownOptionEvent):
            return top.on_unknown_option(ev)
        if isinstance(ev, UnknownPositionalEvent):
            return top.on_unknown_positional(ev)
        if isinstance(ev, WarningEvent):
            return top.on_warning(ev)

        if isinstance(ev, ErrorEvent):
            for cls, hook_name in _ERROR_HOOKS:
                if isinstance(ev, cls):
                    return getattr(top, hook_name)(ev)
            return top.on_error(ev)

        if isinstance(ev, SubparserStartEvent):
            if ev.action.dest is not SUPPRESS:
                setattr(top, ev.action.dest, ev.canonical_name)
                if top.sink is not top:
                    setattr(top.sink, ev.action.dest, ev.canonical_name)
            child = top._subhandlers.get(ev.name)
            if child is None:
                raise RuntimeError(
                    f'no handler for subparser {ev.name!r}')
            top.on_subparser_start(ev)
            self._stack.append(child)
            return

        if isinstance(ev, SubparserEndEvent):
            self._stack.pop()
            self._stack[-1].on_subparser_end(ev)
            return

        if isinstance(ev, StartEvent):
            return top.on_start(ev)
        if isinstance(ev, EndEvent):
            return top.on_end(ev)
        if isinstance(ev, DefaultEvent):
            return top.on_default(ev)

        if isinstance(ev, (HelpRequestedEvent, VersionRequestedEvent)):
            method = top._action_methods.get(ev.action)
            if method is not None:
                return method(ev)
            if isinstance(ev, HelpRequestedEvent):
                return top.on_help(ev)
            return top.on_version(ev)

        if isinstance(ev, (OptionEvent, PositionalEvent)):
            method = top._action_methods.get(ev.action)
            if method is not None:
                method(ev)
            return

        raise TypeError(f'unexpected event {type(ev).__name__}')

    # ---- convenience ------------------------------------------------------
    def _compile(self, *, prog=None) -> Parser:
        """Build and cache the underlying :class:`Parser`.

        Called lazily on first :meth:`parse`. Idempotent — subsequent
        calls return the cached parser.
        """
        if self._parser is not None:
            return self._parser
        parser = Parser(
            prog=prog or self.PROG,
            usage=self.USAGE,
            description=self.DESCRIPTION,
            epilog=self.EPILOG,
            add_help=False,
            eager_help=self.EAGER_HELP,
            formatter_class=self.FORMATTER or HelpFormatter,
            color=self.COLOR,
        )
        _walk(self, parser)
        self._parser = parser
        return parser

    def parse(self, args=None):
        """Parse ``args``, dispatch every event, return ``self.sink``.

        Args:
            args: Argument list. Defaults to ``sys.argv[1:]``.

        Returns:
            ``self.sink`` — the object accumulating parsed values.
            For the default sink (``sink is self``), this is the
            handler itself.

        Raises:
            ArgumentError: Propagated from any unhandled error hook
                (default behavior).
            SystemExit: From ``--help`` / ``--version`` (0), or from
                a user hook that chooses to exit.
        """
        self._stack = [self]
        try:
            for ev in self._compile().iter_events(args):
                self._dispatch(ev)
        finally:
            # An error (or SystemExit) inside a subparser would otherwise
            # leave the child's frame on the stack.
            self._stack = [self]
        return self.sink

    def main(self, argv=None) -> int:
        """Parse and return an exit code — convenient for ``__main__``.

        Wraps :meth:`parse` in a try/except for ``SystemExit``, returning
        the code as an integer.

        .. note::

           This method does **not** call ``sink.__post_init__()``.
           ``__post_init__`` is a dataclass protocol invoked automatically
           during construction — calling it again here would double-run
           construction-time validation. For post-parse validation,
           override :meth:`on_end` (which fires during ``parse()``) or
           inspect ``self.sink`` after this method returns.

        Args:
            argv: Argument list. Defaults to ``sys.argv[1:]``.

        Returns:
            An integer exit code. ``0`` for success, the ``SystemExit``
            code for explicit exits (help, version, user hooks), ``1``
            for a string-only ``SystemExit`` message (with the message
            printed to stderr).
        """
        try:
            self.parse(argv)
        except SystemExit as e:
            code = e.code
            if code is None:
                return 0
            if isinstance(code, int):
                return code
            sys.stderr.write(f'{code}\n')
            return 1
        return 0

    def format_help(self) -> str:
        """Return the ``--help`` text as a string.

        Compiles on first call. Same output as
        ``self._compile().format_help()``.
        """
        return self._compile().format_help()

    def format_usage(self) -> str:
        """Return the ``usage:`` line as a string.

        Compiles on first call. Same output as
        ``self._compile().format_usage()``.
        """
        return self._compile().format_usage()


_SENTINEL = object()


def _subparser_name(attr_name, cls):
    """Resolve a subparser class's subcommand name.

    Priority:

    1. ``cls.name`` — the class's own or inherited ``name`` attribute.
       If it's a string, use it. If it's ``None``, opt out (return
       ``None`` — the class won't register as a subcommand). Any other
       type raises :class:`TypeError`.
    2. Fallback: the attribute name as assigned in the enclosing
       class body. For ``inner = InnerParser``, that's ``'inner'``.
       For ``class Start(SAXParser):``, that's ``'Start'`` — the
       literal class name, no case transformation. Set ``name`` on
       the class for lowercase/kebab/snake.

    A subclass can override a base subparser by using the same
    ``name``; the walker's dict-keyed accumulation handles the rest.
    """
    name = getattr(cls, 'name', _SENTINEL)
    if name is _SENTINEL:
        return attr_name
    if name is None:
        return None
    if not isinstance(name, str):
        raise TypeError(
            f'subparser class {cls.__qualname__}: name must be str or None, '
            f'got {type(name).__name__}')
    return name


def _collect_subparsers(cls):
    """Return ``{name: SAXParser-subclass}`` for every nested subparser.

    Walks ``reversed(cls.__mro__)`` (base first) so a subclass's
    redefinition of the same name overrides the base's. Detects
    subparsers by ``isinstance(v, type) and issubclass(v, SAXParser)
    and v is not SAXParser`` — no decorator, no explicit marker. The
    opt-out is ``name = None`` on the class.

    Two classes with the same resolved name in one class body raise
    :class:`ValueError`. The same class object registered under two
    different attribute names (both resolving to distinct names) also
    raises, suggesting ``aliases=`` instead.
    """
    subparsers: dict[str, type] = {}
    origin: dict[str, type] = {}

    for base in reversed(cls.__mro__):
        for attr_name, value in vars(base).items():
            if not (isinstance(value, type)
                    and issubclass(value, SAXParser)
                    and value is not SAXParser):
                continue
            name = _subparser_name(attr_name, value)
            if name is None:
                continue
            prev_base = origin.get(name)
            prev_cls = subparsers.get(name)
            if (prev_base is not None
                    and prev_base is base
                    and prev_cls is not value):
                raise ValueError(
                    f'duplicate subparser name {name!r} in '
                    f'{base.__qualname__}: '
                    f'{prev_cls.__qualname__} vs {value.__qualname__}'
                )
            subparsers[name] = value
            origin[name] = base

    by_class: dict[type, list[str]] = {}
    for name, sub_cls in subparsers.items():
        by_class.setdefault(sub_cls, []).append(name)
    for sub_cls, names in by_class.items():
        if len(names) > 1:
            raise ValueError(
                f'subparser class {sub_cls.__qualname__} registered under '
                f'multiple names {names}; use aliases= instead'
            )

    return subparsers


def _walk(handler: SAXParser, parser: Parser) -> None:
    """Register the handler's actions, groups, and subparsers on ``parser``.

    The compile step. Runs once, from :meth:`SAXParser._compile`, on
    first ``parse()``. Three logical passes over the class's decorated
    methods:

    **Pass 0 — auto-help / auto-version.** If the class doesn't
    declare ``@help`` (or ``@version`` when ``VERSION`` is set), adds
    the standard actions first so they render at the top of ``--help``.
    Runs before any user actions to match argparse's ordering.

    **Pass 1 — group resolution.** Walks the methods in MRO order,
    resolving ``@arg_group`` / ``@mutex_group`` decorators to concrete
    group definitions. Handles three coordination problems:

    - **Bracket state** (``begin`` / ``end``) must be tracked across
      consecutive methods, and closed at class boundaries so a base
      class's open bracket doesn't leak.
    - **Tagging vs bracketing**: a group created by tagging can't be
      reopened by ``begin``, but a group created by ``begin`` can be
      extended by later tagging (the inheritance case).
    - **Conflict detection**: duplicate names in one class body,
      conflicting descriptions, mutex spanning arg groups.

    The result is ``membership[id(method)] -> group id`` for each
    method, plus ``defs`` (all discovered group definitions) for
    Pass 2.

    **Pass 2 — group creation.** Registers every discovered arg and
    mutex group on the parser via ``add_arg_group`` / ``add_mutex_group``,
    in first-appearance order. Groups not yet populated — that's
    Pass 3.

    **Pass 3 — action registration.** For each method, calls
    ``spec.build(parser, group=gid, mutex=mgid)`` once per spec
    (multiple specs = stacked decorators), then maps the resulting
    :class:`Action` back to the method for dispatch. Every action
    ends up in ``handler._action_methods``.

    **Subparser registration.** Before Pass 1, if the class contains
    any ``SAXParser`` subclasses (detected by :func:`_collect_subparsers`),
    builds a child parser for each, recursively invokes ``_walk`` on
    the child, and registers the pair on the parent's
    ``SubParsersAction``.
    """
    handler._parser = parser
    methods = _collect_action_methods(type(handler))

    # ---- Auto-help / auto-version (first, argparse order)
    has_user_help = any(
        isinstance(spec, _HelpSpec)
        for m in methods for spec in m.specs
    )
    has_user_version = any(
        isinstance(spec, _VersionSpec)
        for m in methods for spec in m.specs
    )
    if handler.AUTO_HELP and not has_user_help:
        parser.add_action(HelpAction(['-h', '--help']))
    if handler.VERSION and not has_user_version:
        parser.add_action(VersionAction(['--version'],
                                        version=handler.VERSION))

    # ---- Subparsers (after auto-help, before groups so usage order is right)
    subparsers = _collect_subparsers(type(handler))
    if subparsers:
        sa_action = parser.add_subparsers(
            dest=handler.SUBPARSERS_DEST,
            required=handler.SUBPARSERS_REQUIRED,
            title=handler.SUBPARSERS_TITLE,
            description=handler.SUBPARSERS_DESCRIPTION,
            metavar=handler.SUBPARSERS_METAVAR,
            help=handler.SUBPARSERS_HELP,
        )
        for name, sub_cls in subparsers.items():
            aliases = tuple(getattr(sub_cls, 'aliases', ()) or ())
            sub_help = getattr(sub_cls, 'help', None)
            sub_deprecated = getattr(sub_cls, 'deprecated', False)

            child_handler = sub_cls(parent=handler)
            child_parser = Parser(
                prog=f'{parser.prog} {name}',
                usage=getattr(sub_cls, 'USAGE', None),
                description=getattr(sub_cls, 'DESCRIPTION', None),
                epilog=getattr(sub_cls, 'EPILOG', None),
                add_help=False,
                eager_help=getattr(sub_cls, 'EAGER_HELP', True),
                formatter_class=getattr(sub_cls, 'FORMATTER', None) or HelpFormatter,
                color=getattr(sub_cls, 'COLOR', True),
            )
            _walk(child_handler, child_parser)

            sa_action.add_parser(
                name, child_parser,
                aliases=aliases, help=sub_help, deprecated=sub_deprecated,
            )
            handler._subhandlers[name] = child_handler
            for alias in aliases:
                handler._subhandlers[alias] = child_handler

    # ---- Pass 1: resolve arg + mutex groups and per-method memberships
    arg_defs: dict[str, _ArgGroupSpec] = {}
    arg_modes: dict[str, str] = {}
    arg_name_to_id: dict[str, str] = {}
    arg_membership: dict[int, str | None] = {}

    mutex_defs: dict[str, _MutexGroupSpec] = {}
    mutex_modes: dict[str, str] = {}
    mutex_name_to_id: dict[str, str] = {}
    mutex_arg_group: dict[str, str | None] = {}
    mutex_membership: dict[int, str | None] = {}

    def resolve_arg(spec, mode):
        """Resolve an arg-group spec to a concrete id, applying conflict checks."""
        if spec.id in arg_defs:
            existing = arg_defs[spec.id]
        elif spec.name in arg_name_to_id:
            existing = arg_defs[arg_name_to_id[spec.name]]
        else:
            arg_defs[spec.id] = spec
            arg_modes[spec.id] = mode
            arg_name_to_id[spec.name] = spec.id
            return spec.id
        if arg_modes[existing.id] == 'tag' and mode == 'begin':
            raise ValueError(
                f'arg group {existing.id!r} was created via @arg_group.tag; '
                f'cannot be reopened via @arg_group.begin')
        if spec.name != existing.name and spec.name != spec.id:
            raise ValueError(
                f'arg group {existing.id!r}: conflicting names '
                f'({existing.name!r} vs {spec.name!r})')
        if spec.title is not None and spec.title != existing.title:
            if existing.title != existing.name:
                raise ValueError(
                    f'arg group {existing.id!r}: conflicting titles '
                    f'({existing.title!r} vs {spec.title!r})')
            existing.title = spec.title
        if spec.description is not None:
            if existing.description is None:
                existing.description = spec.description
            elif existing.description != spec.description:
                raise ValueError(
                    f'arg group {existing.id!r}: conflicting descriptions '
                    f'({existing.description!r} vs {spec.description!r})')
        return existing.id

    def resolve_mutex(spec, mode, arg_group_id):
        """Resolve a mutex-group spec to a concrete id, applying conflict checks."""
        if spec.id in mutex_defs:
            existing = mutex_defs[spec.id]
        elif spec.name and spec.name in mutex_name_to_id:
            existing = mutex_defs[mutex_name_to_id[spec.name]]
        else:
            mutex_defs[spec.id] = spec
            mutex_modes[spec.id] = mode
            mutex_arg_group[spec.id] = arg_group_id
            if spec.name:
                mutex_name_to_id[spec.name] = spec.id
            return spec.id
        if mutex_modes[existing.id] == 'tag' and mode == 'begin':
            raise ValueError(
                f'mutex group {existing.id!r} was created via @mutex_group; '
                f'cannot be reopened via @mutex_group.begin')
        if spec.required != existing.required:
            raise ValueError(
                f'mutex group {existing.id!r}: conflicting required=')
        if arg_group_id != mutex_arg_group[existing.id]:
            raise ValueError(
                f'mutex group {existing.id!r} belongs to arg group '
                f'{mutex_arg_group[existing.id]!r}; cannot add from '
                f'{arg_group_id!r}')
        if spec.name is not None and spec.name != existing.name:
            if existing.name is not None:
                raise ValueError(
                    f'mutex group {existing.id!r}: conflicting names '
                    f'({existing.name!r} vs {spec.name!r})')
            existing.name = spec.name
        return existing.id

    current_arg = current_arg_owner = None
    current_mutex = current_mutex_owner = None
    last_owner = None

    for m in methods:
        if last_owner is not None and m.owner is not last_owner:
            current_arg = current_arg_owner = None
            current_mutex = current_mutex_owner = None
        last_owner = m.owner

        if m.begin_group is not None:
            if current_mutex is not None:
                raise ValueError(
                    f'{m.func.__qualname__}: close @mutex_group.begin'
                    f'({current_mutex!r}) before opening @arg_group.begin')
            gid = resolve_arg(m.begin_group, 'begin')
            current_arg = gid
            current_arg_owner = m.owner

        if m.begin_mutex is not None:
            if current_mutex is not None:
                raise ValueError(
                    f'{m.func.__qualname__}: nested @mutex_group.begin '
                    f'not allowed (already inside {current_mutex!r})')
            mgid = resolve_mutex(m.begin_mutex, 'begin', current_arg)
            current_mutex = mgid
            current_mutex_owner = m.owner

        if m.tagged_group is not None:
            if current_arg is not None:
                raise ValueError(
                    f'{m.func.__qualname__}: @arg_group cannot be used '
                    f'inside an open @arg_group.begin span')
            gid = resolve_arg(m.tagged_group, 'tag')
            arg_membership[id(m)] = gid
        elif current_arg is not None:
            arg_membership[id(m)] = current_arg
        else:
            arg_membership[id(m)] = None

        if m.tagged_mutex is not None:
            if current_mutex is not None:
                raise ValueError(
                    f'{m.func.__qualname__}: @mutex_group cannot be used '
                    f'inside an open @mutex_group.begin span')
            mgid = resolve_mutex(m.tagged_mutex, 'tag', current_arg)
            mutex_membership[id(m)] = mgid
        elif current_mutex is not None:
            mutex_membership[id(m)] = current_mutex
        else:
            mutex_membership[id(m)] = None

        if m.end_group:
            if current_mutex is not None:
                raise ValueError(
                    f'{m.func.__qualname__}: close @mutex_group.end() before '
                    f'@arg_group.end()')
            if current_arg is None:
                raise ValueError(
                    f'{m.func.__qualname__}: @arg_group.end with no '
                    f'matching @arg_group.begin')
            current_arg = current_arg_owner = None

        if m.end_mutex:
            if current_mutex is None:
                raise ValueError(
                    f'{m.func.__qualname__}: @mutex_group.end with no '
                    f'matching @mutex_group.begin')
            current_mutex = current_mutex_owner = None

    if current_mutex is not None and current_mutex_owner is type(handler):
        raise ValueError(
            f'unclosed @mutex_group.begin({current_mutex!r}): add '
            f'@mutex_group.end() or let the class boundary close it')
    if current_arg is not None and current_arg_owner is type(handler):
        raise ValueError(
            f'unclosed @arg_group.begin({current_arg!r}): add '
            f'@arg_group.end() or let the class boundary close it')

    # ---- Pass 2: create groups in first-appearance order
    for gid, spec in arg_defs.items():
        parser.add_arg_group(
            id=gid,
            name=spec.name if spec.name != gid else None,
            title=spec.title,
            description=spec.description,
        )
    for mgid, spec in mutex_defs.items():
        parser.add_mutex_group(
            id=mgid,
            name=spec.name,
            required=spec.required,
            arg_group_id=mutex_arg_group[mgid],
        )

    # ---- Pass 3: register actions
    for m in methods:
        bound = m.func.__get__(handler)
        gid = arg_membership[id(m)]
        mgid = mutex_membership[id(m)]
        for spec in m.specs:
            action = spec.build(parser, group=gid, mutex=mgid)
            handler._action_methods[action] = bound
