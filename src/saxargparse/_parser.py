# SPDX-License-Identifier: MIT
"""The imperative engine — :class:`Parser` and its auxiliary classes.

:class:`Parser` owns the parsing logic: it registers actions, matches
``argv``, converts values, and yields events. It does not own a
namespace — nothing is written unless a consumer
(:meth:`~Parser.parse_into`, :meth:`~Parser.parse_args`, or a
``SAXParser`` handler) asks for it.

For most users, the declarative :class:`~saxargparse.SAXParser` is the
right entry point. Reach for :class:`Parser` directly when:

- You want to fold results into a dataclass (``parse_into``).
- You want argparse-style ``Namespace`` output (``parse_args`` /
  ``parse_known_args``).
- You want to iterate raw events yourself (``iter_events``).
- You're writing framework code that builds parsers programmatically.

**Recognizer provenance.** The token classifier (``_parse_optional``,
``_get_option_tuples``) and the value/nargs logic (from
``_recognizer.py``) are adapted from CPython's ``argparse`` under
PSF-2.0 — see ``NOTICE``. The event-driven architecture in
``iter_events``, the ``SubParsersAction`` dispatch, ``parse_into`` /
``parse_args`` / ``parse_known_args``, and the group machinery are
original.
"""

import re
import sys
from dataclasses import dataclass, field

from ._action import Action, HelpAction, VersionAction, make_action
from ._constants import (
    PARSER,
    REMAINDER,
    SUPPRESS,
    ArgumentError,
    Namespace,
    _get_action_name,
    _prog_name,
)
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
from ._recognizer import (
    _nargs_bounds,
    get_value,
    get_values,
    match_argument,
    match_arguments_partial,
)


@dataclass
class ArgGroup:
    """A named section in ``--help``.

    Two built-in groups always exist on every parser —
    ``'__positionals__'`` and ``'__options__'`` — with the section
    titles ``'positional arguments'`` and ``'options'`` (matching
    argparse). User-declared groups (via ``@arg_group`` or
    ``add_arg_group``) render after them, in declaration order.

    Group membership is set at :class:`Action` registration time and
    cannot change afterward. An action belongs to exactly one
    :class:`ArgGroup` — its ``_group`` attribute doesn't exist; the
    group's ``actions`` list holds the membership.

    **Silent when empty.** A group with no visible actions (all with
    ``help=SUPPRESS``, or no actions at all) doesn't render its header.
    The two built-ins follow this rule too, so a parser with no
    positionals doesn't show a ``'positional arguments:'`` heading.

    Attributes:
        id: The lookup key in ``Parser._arg_groups``. Set to the
            explicit ``id=`` if given, else to the slugified title,
            else to a generated ``_group_N``. Never rendered.
        name: The display name for error messages and internal
            lookups. Same as ``title`` when no explicit override.
        title: The section heading rendered as ``title:`` in
            ``--help``. Overridable via ``title=`` on ``@arg_group``.
        description: Text under the heading. ``None`` or empty string
            renders no description line — the heading appears, the
            text is skipped.
        actions: Members, in declaration order. Mutated by
            :meth:`Parser.add_action`; read by ``format_help``.
    """
    id: str
    name: str
    title: str
    description: str | None = None
    actions: list['Action'] = field(default_factory=list)


@dataclass
class MutexGroup:
    """A mutually exclusive set of options.

    At most one member may fire. A violation produces
    :class:`MutexViolationEvent`, which replaces the offender's normal
    :class:`OptionEvent` — the offending handler never runs.

    **Silent in help.** Mutex groups do not render as a section in
    ``--help``. They appear only in the usage line, as
    ``[-a | -b]`` (optional) or ``(-a | -b)`` (required). This matches
    argparse's behaviour and keeps the help body focused on
    descriptions rather than constraints.

    **Message formatting depends on ``name``.** A named group appends
    ``(mutually exclusive group: 'name')`` to error messages. An
    id-only group uses argparse's exact standard wording with no
    suffix — so migrating code that relies on message matching keeps
    working.

    Attributes:
        id: The lookup key in ``Parser._mutex_groups``. Never
            rendered.
        name: The display name for error messages, or ``None`` for
            id-only groups. Set via the first positional argument
            to ``@mutex_group`` or ``add_mutex_group(name=)``.
        required: When ``True``, at least one member must fire.
            Missing-mutex produces :class:`MutexRequiredEvent` after
            all defaults, immediately before :class:`EndEvent`.
        arg_group_id: The enclosing :class:`ArgGroup`, or ``None``
            for top-level mutex groups. Members render under that
            group's section heading.
        actions: Members, in declaration order. Mutually exclusive.
    """
    id: str
    name: str | None
    required: bool
    arg_group_id: str | None = None
    actions: list['Action'] = field(default_factory=list)

    @property
    def _group_actions(self) -> list['Action']:
        """Alias for ``actions`` — needed by the copied ``HelpFormatter``."""
        return self.actions


class SubParsersAction(Action):
    """The action that dispatches to child parsers by name.

    A ``SubParsersAction`` is a positional in the parent's action
    table with ``nargs=PARSER``. When ``consume_positionals`` reaches
    it, the next token is the subcommand name; everything after goes
    to the matching child parser.

    Users don't construct this directly — :meth:`Parser.add_subparsers`
    creates it, and ``SAXParser``'s walker populates it via
    :meth:`add_parser`. The class is public because
    ``Parser._subparsers_action`` is inspectable and ``iter_events``
    constructs :class:`SubparserStartEvent` / :class:`SubparserEndEvent`
    around its dispatch.
    """

    class _ChoicesPseudoAction(Action):
        """A pseudo-action for help rendering — one row per subcommand.

        Rendered by the formatter's ``_iter_indented_subactions`` path
        (the ``_get_subactions`` hook) rather than as a normal action.
        Never fires at parse time.
        """

        def __init__(self, name, aliases, help):
            metavar = name
            if aliases:
                metavar += f' ({", ".join(aliases)})'
            super().__init__(
                option_strings=[],
                dest=name,
                help=help,
                metavar=metavar,
            )

    def __init__(self, *, dest=SUPPRESS, required=False,
                 metavar=None, help=None):
        """Construct an empty subparser action.

        Use :meth:`Parser.add_subparsers` rather than calling this
        directly. The constructor doesn't attach the action to a
        parser or set up the ``arg_group`` routing.

        Args:
            dest: Attribute name for the chosen subcommand's
                canonical name. ``SUPPRESS`` (default) means "don't
                record which command ran". Set to e.g. ``'command'``
                to write ``namespace.command`` on parse.
            required: When ``True``, ``argv`` must include a
                subcommand. Empty argv produces
                :class:`SubparserUnknownEvent` → ``ArgumentError``.
            metavar: Replacement for the ``{cmd1,cmd2}`` choices
                listing in usage. Auto-generated from registered
                subcommand names when ``None``.
            help: Help text for the subparser group line itself.
        """
        self._parsers: dict[str, Parser] = {}
        self._canonical_of: dict[str, str] = {}
        self._canonical_names: list[str] = []
        self._explicit_metavar = metavar
        self._subactions: list[SubParsersAction._ChoicesPseudoAction] = []
        super().__init__(
            option_strings=[],
            dest=dest,
            nargs=PARSER,
            required=required,
            metavar=metavar,
            help=help,
        )

    def add_parser(self, name, child_parser, *, aliases=(),
                   help=None, deprecated=False):
        """Register a child parser under ``name`` and each alias.

        Args:
            name: The canonical subcommand name as typed on the
                command line. This is the value written to ``dest``
                when the subcommand fires, regardless of which alias
                the user typed.
            child_parser: The :class:`Parser` for the subcommand.
                Typically built by the ``SAXParser`` walker, but any
                configured :class:`Parser` works.
            aliases: Additional spellings that dispatch to
                ``child_parser``. Aliases appear in help's
                pseudo-action metavar as ``'name (alias1, alias2)'``.
            help: One-line description shown in the parent's
                ``--help`` under the subcommand listing. Omit to skip
                the listing (the subcommand is still selectable, just
                not enumerated).
            deprecated: Reserved. Not yet wired to emit
                ``WarningEvent`` on selection — always silent for now.

        Raises:
            ValueError: If ``name`` or any alias is already
                registered. Names and aliases share one namespace —
                an alias can't collide with a canonical name.
        """
        if name in self._parsers:
            raise ValueError(f'duplicate subparser {name!r}')
        for alias in aliases:
            if alias in self._parsers:
                raise ValueError(f'duplicate subparser alias {alias!r}')
        self._parsers[name] = child_parser
        self._canonical_of[name] = name
        for alias in aliases:
            self._parsers[alias] = child_parser
            self._canonical_of[alias] = name
        self._canonical_names.append(name)
        if help is not None:
            self._subactions.append(
                self._ChoicesPseudoAction(name, aliases, help))
        if self._explicit_metavar is None:
            self.metavar = f'{{{",".join(self._canonical_names)}}}'

    def _get_subactions(self):
        """Return pseudo-actions for help rendering.

        Called by ``HelpFormatter._iter_indented_subactions`` — the
        formatter checks ``getattr(action, '_get_subactions', None)``
        and indents the result under the parent line. Returns an empty
        list when no subcommand supplied ``help=``.
        """
        return self._subactions


class Parser:
    """The imperative parser — the engine behind :class:`SAXParser`.

    Owns the action table, the group table, and the recognizer loop.
    Does **not** own a namespace: :meth:`iter_events` yields events
    without writing anything; only :meth:`parse_into` /
    :meth:`parse_args` / :meth:`parse_known_args` fold events into a
    target.

    **Construction.** Instantiate directly, then call
    :meth:`add_argument` / :meth:`add_arg_group` / :meth:`add_mutex_group`
    / :meth:`add_subparsers`. Every method returns something useful
    (the action, the group, the subparser proxy) so construction can
    chain.

    **Compilation is eager.** Unlike ``SAXParser`` (which builds a
    ``Parser`` lazily on first ``parse()``), a ``Parser`` is fully
    constructed as soon as ``__init__`` returns. Adding an action
    after parsing has started is possible but not recommended — the
    parser caches ``_option_string_actions`` eagerly.

    **Re-entrant.** A single ``Parser`` instance can parse multiple
    ``argv`` lists; state that varies per-parse (extras accumulator,
    ``seen_actions``) lives inside :meth:`iter_events`'s generator
    frame, not on the instance.
    """

    def __init__(self, prog=None, *, usage=None, description=None,
                 epilog=None, prefix_chars='-', fromfile_prefix_chars=None,
                 argument_default=None, allow_abbrev=True,
                 add_help=True, eager_help=True,
                 formatter_class=HelpFormatter,
                 color=True, suggest_on_error=True):
        """Construct a parser.

        All arguments are optional; the defaults produce an
        argparse-equivalent configuration. ``SAXParser``'s
        ``_compile()`` constructs one of these per handler using the
        handler's class attributes.

        Args:
            prog: Program name in usage and error messages.
                Auto-detected from ``sys.argv[0]`` and
                ``__main__.__spec__`` when ``None`` — see
                :func:`_prog_name`.
            usage: Override for the auto-generated usage line. Pass
                ``'%(prog)s [OPTS] <cmd>'`` for a custom format;
                ``%(prog)s`` interpolates to ``prog``.
            description: Text printed between the usage line and the
                first group section. Rendered by the formatter.
            epilog: Text printed after all groups. Same rendering
                path as ``description``.
            prefix_chars: Characters that mark options. Default
                ``'-'``. Change to e.g. ``'-+'`` to allow
                Windows-style ``/flag`` options alongside ``-flag``.
            fromfile_prefix_chars: Characters that mark ``@file``
                includes. When set, any token starting with one of
                these is replaced by the arguments parsed from that
                file's lines. See :meth:`convert_arg_line_to_args`
                for the line-splitting strategy.
            argument_default: Fallback default for every action
                registered without an explicit ``default=``. ``None``
                means "use ``None`` as the default", not "use the
                action's built-in default" — argparse's convention.
            allow_abbrev: When ``True``, unambiguous prefixes of long
                options match their full form (``--ver`` matches
                ``--verbose``). Ambiguous prefixes yield
                :class:`AmbiguousOptionEvent`. Set ``False`` to
                require exact matches only.
            add_help: When ``True`` (default), auto-registers
                ``-h/--help`` at the top of the action table.
                ``SAXParser`` sets this to ``False`` because
                ``_walk`` handles help registration itself.
            eager_help: When ``True``, ``iter_events`` scans argv for
                ``--help`` / ``--version`` **before** dispatching
                anything — so ``mycli --bad-flag --help`` prints help
                instead of erroring on ``--bad-flag``. Set ``False``
                for argparse's stricter left-to-right behaviour.
            formatter_class: Help formatter class. Defaults to the
                copied CPython ``HelpFormatter`` (argparse-identical
                output). Provide a subclass to customize rendering.
            color: Enable ANSI colors in help when the output stream
                supports it. Forwarded to the formatter's
                ``_set_color``.
        """
        self.prog = prog or _prog_name()
        self.usage = usage
        self.description = description
        self.epilog = epilog
        self.prefix_chars = prefix_chars
        self.fromfile_prefix_chars = fromfile_prefix_chars
        self.argument_default = argument_default
        self.allow_abbrev = allow_abbrev
        self.add_help = add_help
        self.eager_help = eager_help
        self._suggest_on_error = suggest_on_error
        self.formatter_class = formatter_class
        self.color = color

        self._actions: list[Action] = []
        self._option_string_actions: dict[str, list[Action]] = {}
        self._defaults: dict[str, object] = {}
        self._negative_number_matcher = re.compile(r'-\.?\d')
        self._has_negative_number_optionals: list[bool] = []

        self._arg_groups: dict[str, ArgGroup] = {
            '__positionals__': ArgGroup(
                id='__positionals__', name='positional arguments',
                title='positional arguments'),
            '__options__': ArgGroup(
                id='__options__', name='options', title='options'),
        }
        self._arg_group_name_index: dict[str, str] = {}
        self._arg_group_order: list[str] = ['__positionals__', '__options__']
        self._mutex_groups: dict[str, MutexGroup] = {}
        self._subparsers_action: SubParsersAction | None = None

        if add_help:
            self.add_action(HelpAction(['-h', '--help']))

    def add_argument(self, *args, _group=None, _mutex=None, **kwargs) -> Action:
        """Register an argument.

        Argparse-shaped: positional arguments get a single string
        (``add_argument('file')``); options get one or more option
        strings (``add_argument('-v', '--verbose')``). The ``dest`` is
        inferred for options from the first long option string, or
        set explicitly via ``dest=``.

        **Rejected kwargs.** ``action=`` and ``const=`` raise
        ``TypeError`` — saxargparse has one value kind, and
        ``append`` / ``count`` / ``store_const`` / ``store_true`` are
        handler-body concerns (see the module docstring of
        ``_action.py``). ``--color always`` vs ``--color`` is
        expressed as two ``add_argument`` calls with the same option
        string and different ``nargs``.

        Args:
            *args: For positionals, exactly one string: the ``dest``.
                For options, one or more option strings, each starting
                with a character from ``prefix_chars``. Order matters —
                short first (``'-v', '--verbose'``) for conventional
                usage/help rendering.
            _group: Internal. An :class:`ArgGroup` id to route the
                action into. Set by ``SAXParser``'s walker from
                ``@arg_group``. Users rarely pass this directly; use
                :meth:`add_arg_group` + ``_group=`` or the declarative
                decorators.
            _mutex: Internal. A :class:`MutexGroup` id. Same pattern
                as ``_group``.
            **kwargs: All the standard argparse kwargs except
                ``action=`` and ``const=`` — see
                :func:`make_action` for the full accepted set.

        Returns:
            The registered :class:`Action`. Useful for introspection
            or manual routing.

        Raises:
            TypeError: On ``action=`` or ``const=``; on ``dest=``
                supplied twice for a positional; on an option string
                missing a prefix char.
            ValueError: On invalid ``nargs`` (from
                :func:`make_action`); on an option string that
                conflicts with an existing action's option string
                (unless the nargs bounds differ, in which case both
                coexist as a multi-handler pair).
        """
        if 'action' in kwargs:
            raise TypeError(
                "'action=' is not supported: one value kind. For flags "
                "use flag=True; for repeats write the handler body "
                "(or single=True to forbid repeats)."
            )
        if 'const' in kwargs:
            raise TypeError(
                "'const=' is not supported: use flag=True for the zero-arg "
                "form and a second @argument for the value form."
            )
        chars = self.prefix_chars
        if not args or (len(args) == 1 and args[0][0] not in chars):
            if args and 'dest' in kwargs:
                raise TypeError('dest supplied twice for positional, '
                                'did you mean metavar?')
            kwargs = self._get_positional_kwargs(*args, **kwargs)
        else:
            kwargs = self._get_optional_kwargs(*args, **kwargs)

        if 'default' not in kwargs:
            dest = kwargs['dest']
            if dest in self._defaults:
                kwargs['default'] = self._defaults[dest]
            elif self.argument_default is not None:
                kwargs['default'] = self.argument_default

        return self.add_action(make_action(**kwargs), group=_group, mutex=_mutex)

    def add_action(self, action: Action, *, group: str | None = None,
                   mutex: str | None = None) -> Action:
        """Register a pre-built :class:`Action`.

        The lower-level registration path. ``add_argument`` builds the
        action via ``make_action`` and calls this; ``SAXParser``'s
        walker calls it directly for ``HelpAction`` / ``VersionAction``
        and for actions whose decorator kwargs have already been
        validated.

        **Conflict handling.** Two actions can share an option string
        iff their ``_nargs_bounds`` differ — that's multi-handler
        dispatch (``flag=True`` + ``nargs=1`` on ``--color``). Same
        nargs bounds on the same option string raise
        :class:`~saxargparse.ArgumentError` at registration time.

        **Group routing.** ``group=None`` (default) auto-routes by
        positionality: options go to ``'__options__'``, positionals to
        ``'__positionals__'``. Pass an explicit group id to route
        otherwise. ``SAXParser``'s walker always passes one — built-in
        groups are only reached when no ``@arg_group`` decorator
        applies.

        Args:
            action: The :class:`Action` to register.
            group: An :class:`ArgGroup` id. ``None`` means
                auto-routing.
            mutex: A :class:`MutexGroup` id. ``None`` means "not in a
                mutex group".

        Returns:
            The registered action, unchanged.

        Raises:
            ValueError: On ``nargs=0`` for a positional (invalid —
                positionals always consume at least zero tokens, but a
                ``nargs=0`` positional can't match); on an unknown
                ``group`` or ``mutex`` id.
            ArgumentError: On an option string conflict with an
                existing action of the same nargs bounds.
        """
        if not action.option_strings and action.nargs == 0:
            raise ValueError('nargs=0 / flag=True is invalid for '
                             'positional arguments')
        self._actions.append(action)
        for opt in action.option_strings:
            bucket = self._option_string_actions.setdefault(opt, [])
            for other in bucket:
                if _nargs_bounds(action.nargs) == _nargs_bounds(other.nargs):
                    raise ArgumentError(
                        action,
                        f'conflicting option string: {opt} '
                        f'(same nargs as {_get_action_name(other)})',
                    )
            bucket.append(action)
        for opt in action.option_strings:
            if (self._negative_number_matcher.match(opt)
                and not self._has_negative_number_optionals):
                self._has_negative_number_optionals.append(True)
        if group is None:
            key = '__options__' if action.option_strings else '__positionals__'
        else:
            if group not in self._arg_groups:
                raise ValueError(f'unknown arg group id {group!r}')
            key = group
        self._arg_groups[key].actions.append(action)
        if mutex is not None:
            mg = self._mutex_groups.get(mutex)
            if mg is None:
                raise ValueError(f'unknown mutex group id {mutex!r}')
            mg.actions.append(action)
        return action

    def add_arg_group(self, *, id, name=None, title=None,
                      description=None) -> ArgGroup:
        """Create a named :class:`ArgGroup`.

        Args:
            id: The lookup key in ``Parser._arg_groups``. Must be
                unique. Cannot start and end with ``__`` (that pattern
                is reserved for the two built-in groups).
            name: Display name. Defaults to ``id`` when omitted.
            title: Section heading in ``--help``. Defaults to
                ``name`` (or ``id`` when ``name`` is also ``None``).
            description: Text under the heading. ``None`` renders no
                description line.

        Returns:
            The created :class:`ArgGroup`. Registration order is
            preserved in ``_arg_group_order`` — that's the render
            order in ``--help``, after the two built-ins.

        Raises:
            ValueError: On a duplicate id; on a reserved
                ``__...__`` id; on a duplicate display name (names
                share a namespace across user groups).
        """
        if not id:
            raise ValueError('arg group id is required')
        if id in self._arg_groups:
            raise ValueError(f'duplicate arg group id {id!r}')
        if id.startswith('__') and id.endswith('__'):
            raise ValueError(
                'arg group ids starting and ending with __ are reserved')
        if name is not None and name in self._arg_group_name_index:
            raise ValueError(f'duplicate arg group name {name!r}')
        group = ArgGroup(
            id=id,
            name=name if name is not None else id,
            title=title if title is not None else (name if name is not None else id),
            description=description,
        )
        self._arg_groups[id] = group
        if name is not None:
            self._arg_group_name_index[name] = id
        self._arg_group_order.append(id)
        return group

    def add_mutex_group(self, *, id, name=None, required=False,
                        arg_group_id=None) -> MutexGroup:
        """Create a :class:`MutexGroup`.

        Args:
            id: The lookup key in ``Parser._mutex_groups``. Must be
                unique.
            name: Display name for error messages. ``None`` (default)
                means id-only — messages use argparse's standard
                wording without a group suffix.
            required: When ``True``, at least one member must fire.
                Missing-mutex yields :class:`MutexRequiredEvent` after
                defaults, before :class:`EndEvent`.
            arg_group_id: The enclosing :class:`ArgGroup`, or ``None``
                for a top-level mutex group. Members render under that
                group's heading. A mutex group cannot span multiple
                arg groups.

        Returns:
            The created :class:`MutexGroup`.

        Raises:
            ValueError: On a duplicate id; on an unknown
                ``arg_group_id``.
        """
        if not id:
            raise ValueError('mutex group id is required')
        if id in self._mutex_groups:
            raise ValueError(f'duplicate mutex group id {id!r}')
        if arg_group_id is not None and arg_group_id not in self._arg_groups:
            raise ValueError(
                f'unknown arg group id {arg_group_id!r} for mutex group')
        mg = MutexGroup(
            id=id, name=name, required=required,
            arg_group_id=arg_group_id,
        )
        self._mutex_groups[id] = mg
        return mg

    def add_subparsers(self, *, dest=SUPPRESS, required=False,
                       title=None, description=None,
                       metavar=None, help=None) -> SubParsersAction:
        """Create the :class:`SubParsersAction` for subcommand dispatch.

        Only one subparser group is allowed per parser — argparse's
        restriction, preserved here.

        The subparser action renders as a positional in
        ``'__positionals__'`` by default. When ``title`` or
        ``description`` is given, it becomes its own arg group instead,
        rendering as a named section in ``--help``.

        Args:
            dest: Attribute name for the chosen subcommand's
                canonical name. ``SUPPRESS`` (default) means no
                write.
            required: When ``True``, argv must include a subcommand.
            title: Section heading for the subcommand group. Passing
                this (or ``description``) moves the subparser action
                into its own arg group.
            description: Text under the section heading.
            metavar: Replacement for the auto-generated
                ``{cmd1,cmd2,...}`` choices listing.
            help: Help text for the subparser line itself.

        Returns:
            The created :class:`SubParsersAction`. Call
            ``.add_parser(name, child_parser, **kwargs)`` on it to
            register subcommands.

        Raises:
            ValueError: If a subparser group is already registered —
                only one per parser.
        """
        if self._subparsers_action is not None:
            raise ValueError('only one subparsers group per parser')
        action = SubParsersAction(
            dest=dest, required=required,
            metavar=metavar, help=help,
        )
        self._subparsers_action = action
        self._actions.append(action)
        if title is not None or description is not None:
            gid = '__subparsers__'
            group = ArgGroup(
                id=gid,
                name=title or 'subcommands',
                title=title or 'subcommands',
                description=description,
            )
            self._arg_groups[gid] = group
            self._arg_group_order.append(gid)
            group.actions.append(action)
        else:
            self._arg_groups['__positionals__'].actions.append(action)
        return action


    # ---- copy helpers
    def _get_positional_kwargs(self, dest, **kwargs):
        """Normalise kwargs for a positional argument.

        Sets ``required=True`` for positionals whose nargs minimum is
        positive (``None``, int, ``'2+'``, ``'2-4'``). Positionals with
        ``'?'``, ``'*'``, ``'...'``, or any ``'0-...'`` range are not
        required — they can match zero tokens.

        Rejects ``required=`` from the caller (positionals decide
        their own requiredness from ``nargs``).
        """
        if 'required' in kwargs:
            raise TypeError("'required' is an invalid argument for positionals")
        nargs = kwargs.get('nargs')
        if nargs == 0:
            raise ValueError('nargs for positionals must be != 0')
        lo, _ = _nargs_bounds(nargs)
        if lo > 0:
            kwargs['required'] = True
        return dict(kwargs, dest=dest, option_strings=[])

    def _get_optional_kwargs(self, *args, **kwargs):
        """Normalise kwargs for an option — validates prefix chars,
        infers ``dest`` from the first long option string.

        Dest inference priority: single-dash-long (``-foo``) beats
        short (``-f``) beats two-dash-long (``--foo``). Hyphens become
        underscores: ``'--log-file'`` → ``'log_file'``.
        """
        chars = self.prefix_chars
        option_strings = []
        for s in args:
            if s[0] not in chars:
                raise ValueError(f'invalid option string {s!r}: must start '
                                 f'with a character {chars!r}')
            option_strings.append(s)
        dest = kwargs.pop('dest', None)
        if dest is None:
            priority = 0
            for s in option_strings:
                if len(s) <= 2:
                    if priority < 1:
                        dest = s.lstrip(chars)
                        priority = 1
                elif s[1] not in chars:
                    if priority < 2:
                        dest = s.lstrip(chars)
                        priority = 2
                else:
                    dest = s.lstrip(chars)
                    break
            if not dest:
                raise TypeError(f'dest= is required for options like '
                                f'{repr(option_strings)[1:-1]}')
            dest = dest.replace('-', '_')
        return dict(kwargs, dest=dest, option_strings=option_strings)

    def _parse_optional(self, arg_string):
        """Classify one token as option, positional, or ``'--'``.

        Returns:
            One of the following:

            - ``None`` for a positional token (any of: not
              prefix-prefixed, single character, a lone negative
              number when no negative-number options exist, contains
              a space).
            - A list of ``(action, option_string, sep, explicit_arg)``
              tuples. Length 1 for exact match; length >1 for
              abbreviation ambiguity or multi-handler dispatch — the
              caller distinguishes by checking whether the option
              strings differ.
            - A list with a single ``(None, arg_string, None, None)``
              tuple for an unrecognized option-like token (starts with
              a prefix char, no match found).

        Adapted from CPython's ``ArgumentParser._parse_optional``.
        """
        if not arg_string or arg_string[0] not in self.prefix_chars:
            return None
        if arg_string in self._option_string_actions:
            return [(a, arg_string, None, None)
                    for a in self._option_string_actions[arg_string]]
        if len(arg_string) == 1:
            return None
        option_string, sep, explicit_arg = arg_string.partition('=')
        if sep and option_string in self._option_string_actions:
            return [(a, option_string, sep, explicit_arg)
                    for a in self._option_string_actions[option_string]]
        option_tuples = self._get_option_tuples(arg_string)
        if option_tuples:
            return option_tuples
        if (self._negative_number_matcher.match(arg_string)
                and not self._has_negative_number_optionals):
            return None
        if ' ' in arg_string:
            return None
        return [(None, arg_string, None, None)]

    def _get_option_tuples(self, option_string):
        """Resolve abbreviated options and bundled short flags.

        Called from ``_parse_optional`` when the full token isn't an
        exact option match. Two cases:

        - Two-prefix-char tokens (``--fo``): try every registered
          option string as a prefix (when ``allow_abbrev`` is on).
        - Single-prefix-char tokens (``-xyz``): resolve ``-x`` as a
          bundled short option, with ``-y`` and ``-z`` as either
          further bundled flags or an explicit argument (``-ofile``
          means ``-o=file``).

        Adapted from CPython's ``ArgumentParser._get_option_tuples``.
        """
        result = []
        chars = self.prefix_chars
        if option_string[0] in chars and option_string[1] in chars:
            if self.allow_abbrev:
                opt, sep, explicit = option_string.partition('=')
                if not sep:
                    sep = explicit = None
                for s, actions in self._option_string_actions.items():
                    if s.startswith(opt):
                        for a in actions:
                            result.append((a, s, sep, explicit))
        elif option_string[0] in chars and option_string[1] not in chars:
            opt, sep, explicit = option_string.partition('=')
            if not sep:
                sep = explicit = None
            short_opt = option_string[:2]
            short_explicit = option_string[2:]
            for s, actions in self._option_string_actions.items():
                if s == short_opt:
                    for a in actions:
                        result.append((a, s, '', short_explicit))
                elif self.allow_abbrev and s.startswith(opt):
                    for a in actions:
                        result.append((a, s, sep, explicit))
        else:
            raise ArgumentError(None,
                                f'unexpected option string: {option_string}')
        return result

    def _read_args_from_files(self, arg_strings):
        """Expand ``@file`` includes recursively.

        Called by ``iter_events`` when ``fromfile_prefix_chars`` is
        set. Each token starting with one of those characters is
        replaced by the lines of the referenced file, each line split
        via ``convert_arg_line_to_args``. Recursion handles
        ``@file`` within ``@file``.

        Raises ``ArgumentError`` (caught by ``iter_events``, converted
        to :class:`AtFileErrorEvent`) on file read failure.
        """
        new = []
        for s in arg_strings:
            if not s or s[0] not in self.fromfile_prefix_chars:
                new.append(s)
                continue
            try:
                with open(s[1:], encoding=sys.getfilesystemencoding(),
                          errors=sys.getfilesystemencodeerrors()) as f:
                    inner = []
                    for line in f.read().splitlines():
                        inner.extend(self.convert_arg_line_to_args(line))
                    new.extend(self._read_args_from_files(inner))
            except OSError as err:
                raise ArgumentError(None, str(err)) from err
        return new

    def convert_arg_line_to_args(self, arg_line):
        """Split one line from an ``@file`` into argv tokens.

        Called by ``_read_args_from_files`` for each line in a file
        included via ``fromfile_prefix_chars``. The default treats
        each line as exactly one argument — matching argparse's
        default behaviour. Override to support shell-style quoting,
        comma-separated values, or any other per-line structure.

        Returns:
            A list of argument strings. The list is spliced into the
            argv position where the ``@file`` token appeared.

        Example:
            Shell-quote-aware:

            .. code-block:: python

               import shlex
               class MyParser(Parser):
                   def convert_arg_line_to_args(self, line):
                       return shlex.split(line)

        """
        return [arg_line]

    # ---------------------------------------------------------------- eager
    def _prescan_help_version(self, args):
        """Scan argv for ``--help`` / ``--version`` before parsing.

        Runs when ``eager_help`` is on (default). Returns the first
        matching :class:`HelpRequestedEvent` or
        :class:`VersionRequestedEvent` found **before** any ``'--'``
        separator, so ``mycli --bad-flag --help`` prints help instead
        of erroring on ``--bad-flag``.

        Matches exact option strings only — ``--hel`` (abbreviation)
        does not trigger eager help; it falls through to normal parse
        and fires via abbreviation matching. Bundled short flags
        (``-vh``) are expanded: any short flag inside a bundle that
        maps to a help action fires eager help.

        Returns ``None`` when no help/version token is present.
        """
        if not args:
            return None

        help_actions: dict[str, HelpAction] = {}
        version_actions: dict[str, VersionAction] = {}
        for opt, actions in self._option_string_actions.items():
            for a in actions:
                if isinstance(a, HelpAction):
                    help_actions[opt] = a
                    break
                if isinstance(a, VersionAction):
                    version_actions[opt] = a
                    break

        if not help_actions and not version_actions:
            return None

        # Subparser names (canonical + aliases). Stop the scan at the first
        # subcommand so the child parser's own eager-help takes over.
        sp = self._subparsers_action
        subparser_names = set(sp._parsers) if sp is not None else None

        for token in args:
            if token == '--':
                break

            if subparser_names is not None and token in subparser_names:
                break

            if token in help_actions:
                return HelpRequestedEvent(help_actions[token])
            if token in version_actions:
                a = version_actions[token]
                return VersionRequestedEvent(a, a.version)

            # bundled short flags: -vh, -hv, -vvh; stop at a value-taking option
            if (len(token) > 2
                    and token[0] in self.prefix_chars
                    and token[1] not in self.prefix_chars
                    and '=' not in token):
                for i in range(1, len(token)):
                    single = token[0] + token[i]
                    if single in help_actions:
                        return HelpRequestedEvent(help_actions[single])
                    if single in version_actions:
                        a = version_actions[single]
                        return VersionRequestedEvent(a, a.version)
                    if (single not in self._option_string_actions
                        or any(a.nargs != 0 for a in self._option_string_actions[single])):
                        break
        return None

    # ---------------------------------------------------------------- parse
    def iter_events(self, args=None, *, intermixed=False):
        """Yield events as argv is consumed. **The streaming primitive.**

        The core loop that everything else builds on. Yields frozen
        :class:`~saxargparse.Event` instances in left-to-right argv
        order. With ``intermixed=True`` positionals may be freely mixed
        with options (argparse's ``parse_intermixed_args``): options are
        consumed first, then the remaining positionals. No mutation of any target — consumers fold events into
        a target themselves (``parse_into`` / ``parse_args``) or
        dispatch to hooks (``SAXParser``).

        **Stream contract** (summarised — see ``_events.py`` for the
        full spec):

        - Always begins with :class:`StartEvent`, ends with
          :class:`EndEvent`, even on error.
        - Action events interleave left-to-right. Bundled short flags
          produce one ``OptionEvent`` per character.
        - Positionals that span multiple tokens fire when their span
          ends — after the following option if the following token is
          also positional. This is argparse's buffer-to-end-of-stream
          behaviour.
        - :class:`DefaultEvent` fires after all explicit events, once
          per unseen action.
        - Required checks fire after defaults, immediately before
          ``EndEvent``.
        - Eager help/version short-circuits: the stream becomes
          ``[StartEvent, HelpRequestedEvent, EndEvent]``.

        **Errors don't stop iteration.** An :class:`ErrorEvent`
        subclass yields, then the loop continues — the next event
        (typically ``EndEvent``) follows. Consumers wanting strict
        behaviour (``parse_args``) raise on the first error event;
        consumers wanting lenient behaviour (a custom
        ``on_error`` override) inspect and continue.

        **Re-entrant.** Each call gets its own generator with its own
        per-parse state. Multiple simultaneous ``iter_events`` on the
        same ``Parser`` are safe.

        Args:
            args: Argument list to consume. Defaults to
                ``sys.argv[1:]`` when ``None``. The list is copied —
                iteration doesn't mutate the caller's list.

        Yields:
            Instances of :class:`~saxargparse.Event` subclasses, in
            ``argv`` order.

        Example:
            Fold into a dict instead of a ``Namespace``::

                cfg = {}
                for ev in parser.iter_events(['--port', '8080']):
                    if isinstance(ev, (OptionEvent, PositionalEvent)):
                        cfg[ev.action.dest] = ev.values
                    elif isinstance(ev, DefaultEvent):
                        cfg.setdefault(ev.action.dest, ev.value)
                    elif isinstance(ev, EndEvent):
                        if ev.extras:
                            print(f'unrecognized: {ev.extras}')
        """
        args = sys.argv[1:] if args is None else list(args)

        yield StartEvent(self)

        if self.fromfile_prefix_chars is not None:
            try:
                args = self._read_args_from_files(args)
            except ArgumentError as err:
                yield AtFileErrorEvent(None, err.message)
                yield EndEvent([])
                return

        # classify
        option_indices: dict[int, list] = {}
        parts: list[str] = []
        i = 0
        while i < len(args):
            s = args[i]
            if s == '--':
                parts.append('-')
                i += 1
                while i < len(args):
                    parts.append('A')
                    i += 1
                break
            opt = self._parse_optional(s)
            if opt is None:
                parts.append('A')
            else:
                option_indices[i] = opt
                parts.append('O')
            i += 1
        pattern = ''.join(parts)

        if self.eager_help:
            hv = self._prescan_help_version(args)
            if hv is not None:
                yield hv
                yield EndEvent([])
                return

        extras: list[str] = []
        extras_pattern: list[str] = []      # 'O' for unknown options (intermixed mode)
        seen_actions: set[Action] = set()
        warned: set[tuple[Action, str]] = set()

        # Build mutex maps
        mutex_of: dict[Action, MutexGroup] = {}
        for mg in self._mutex_groups.values():
            for a in mg.actions:
                mutex_of[a] = mg
        mutex_used: dict[str, Action] = {}       # mg id -> Action that fired

        def fire(action, values, option_string=None, used=True):
            """Emit the event for one matched action.

            Yields :class:`HelpRequestedEvent` or
            :class:`VersionRequestedEvent` for help/version actions, a
            :class:`DuplicateEvent` when a single-use action repeats, and
            otherwise an :class:`OptionEvent` (when ``option_string`` is
            given) or a :class:`PositionalEvent`.
            """
            if isinstance(action, HelpAction):
                yield HelpRequestedEvent(action)
                return
            if isinstance(action, VersionAction):
                yield VersionRequestedEvent(action, action.version)
                return
            if action.single and action in seen_actions:
                yield DuplicateEvent(action, 'may only be given once')
                return

            # Mutex violation check
            # An option always counts as used; a positional only when it
            # received arguments (argparse 3.14+).
            mg = mutex_of.get(action)
            if mg is not None and used:
                prior = mutex_used.get(mg.id)
                if prior is not None and prior is not action:
                    name_part = (f' (mutually exclusive group: {mg.name!r})'
                                 if mg.name else '')
                    msg = (f'not allowed with argument '
                           f'{_get_action_name(prior)}{name_part}')
                    wrapped = (OptionEvent(action, option_string, values)
                               if option_string is not None
                               else PositionalEvent(action, values))
                    yield MutexViolationEvent(
                        action, msg,
                        prior=prior,
                        group_id=mg.id,
                        group_name=mg.name,
                        offender_event=wrapped,
                    )
                    return
                mutex_used[mg.id] = action

            if action.deprecated and (option_string is not None or used):
                key = option_string or action.dest
                if (action, key) not in warned:
                    warned.add((action, key))
                    if option_string:
                        msg = f"option '{option_string}' is deprecated"
                    else:
                        msg = f"argument '{action.dest}' is deprecated"
                    yield WarningEvent(action, msg)
            seen_actions.add(action)
            if option_string is not None:
                yield OptionEvent(action, option_string, values)
            else:
                yield PositionalEvent(action, values)

        def consume_optional(start):
            """Process the option token at ``args[start]``.

            Yields the events for one option occurrence — including
            bundled short flags and ``--opt=value`` forms — or an error
            event (ambiguous, unknown, wrong argument count, invalid
            value). Returns the index of the next unprocessed token.
            """
            tuples = option_indices[start]
            opt_strings = {t[1] for t in tuples}
            if len(opt_strings) > 1:
                matches = ', '.join(sorted(opt_strings))
                yield AmbiguousOptionEvent(
                    None,
                    f'ambiguous option: {args[start]} could match {matches}',
                    option_string=args[start],
                    matches=tuple(sorted(opt_strings)),
                )
                return start + 1
            if tuples[0][0] is None:
                extras.append(args[start])
                extras_pattern.append('O')
                yield UnknownOptionEvent(args[start])
                return start + 1

            # -------- single-handler path: use original argparse logic
            if len(tuples) == 1:
                action, option_string, sep, explicit = tuples[0]
                action_tuples: list[tuple] = []
                while True:
                    if explicit is not None:
                        try:
                            arg_count = match_argument(action, 'A')
                        except ArgumentError as err:
                            yield WrongArgCountEvent(action, err.message)
                            return start + 1
                        chars = self.prefix_chars
                        if (arg_count == 0 and option_string[1] not in chars
                                and explicit != ''):
                            if sep or explicit[0] in chars:
                                yield WrongArgCountEvent(
                                    action,
                                    f'ignored explicit argument {explicit!r}')
                                return start + 1
                            action_tuples.append((action, [], option_string))
                            char = option_string[0]
                            option_string = char + explicit[0]
                            if option_string in self._option_string_actions:
                                action = self._option_string_actions[
                                    option_string][0]
                                explicit = explicit[1:]
                                if not explicit:
                                    sep = explicit = None
                                elif explicit[0] == '=':
                                    sep = '='
                                    explicit = explicit[1:]
                                else:
                                    sep = ''
                            else:
                                extras.append(char + explicit)
                                extras_pattern.append('O')
                                break      # still apply the flags parsed so far
                        elif arg_count == 1:
                            action_tuples.append(
                                (action, [explicit], option_string))
                            break
                        else:
                            yield WrongArgCountEvent(
                                action,
                                f'ignored explicit argument {explicit!r}')
                            return start + 1
                    else:
                        next_start = start + 1
                        try:
                            arg_count = match_argument(action,
                                                    pattern[next_start:])
                        except ArgumentError as err:
                            yield WrongArgCountEvent(action, err.message)
                            return start + 1
                        stop = next_start + arg_count
                        action_tuples.append((action,
                                            args[next_start:stop],
                                            option_string))
                        start = stop
                        break
                for a, raw, opt in action_tuples:
                    try:
                        values = get_values(a, raw, suggest=self._suggest_on_error)
                    except ArgumentError as err:
                        yield InvalidValueEvent(a, err.message)
                        return start
                    if values is not SUPPRESS:
                        yield from fire(a, values, opt)
                return start if explicit is None else start + 1

            # multi-handler: longest match, ties → source order
            best = None
            for order, (action, opt_string, _sep, explicit) in enumerate(tuples):
                if action is None:
                    continue
                if explicit is not None:
                    try:
                        arg_count = match_argument(action, 'A')
                    except ArgumentError:
                        continue
                    if arg_count == 0:
                        # flag with explicit value: rejected (can't bundle
                        # or add value to a flag). Fall through to another.
                        continue
                    elif arg_count == 1:
                        trial = (1, -order, action, opt_string, [explicit])
                    else:
                        continue
                else:
                    next_start = start + 1
                    try:
                        arg_count = match_argument(action,
                                                   pattern[next_start:])
                    except ArgumentError:
                        continue
                    stop = next_start + arg_count
                    trial = (arg_count, -order, action, opt_string,
                             args[next_start:stop])
                if best is None or trial[:2] > best[:2]:
                    best = trial

            if best is None:
                yield NoMatchEvent(
                    tuples[0][0],
                    f'{args[start]}: expected arguments')
                return start + 1

            arg_count, _, action, opt_string, raw = best
            try:
                values = get_values(action, raw, suggest=self._suggest_on_error)
            except ArgumentError as err:
                yield InvalidValueEvent(action, err.message)
                return start + 1 + arg_count
            if values is not SUPPRESS:
                yield from fire(action, values, opt_string)
            return start + 1 + arg_count

        def fire_subparser(action, raw):
            """Dispatch to the subcommand named by ``raw[0]``.

            Yields a :class:`SubparserUnknownEvent` when the name is
            missing (and required) or unknown. Otherwise yields a
            :class:`SubparserStartEvent`, every event of the child
            parser's own ``iter_events``, then a
            :class:`SubparserEndEvent`; the child's unrecognised tokens
            are added to this parser's ``extras``.
            """
            seen_actions.add(action)
            if not raw:
                if action.required:
                    canonical = action._canonical_names
                    yield SubparserUnknownEvent(
                        None,
                        f'a subcommand is required; choose from: '
                        f'{", ".join(canonical)}',
                        name='',
                        choices=tuple(canonical),
                    )
                return
            name = raw[0]
            child_args = raw[1:]
            child_parser = action._parsers.get(name)
            if child_parser is None:
                canonical = action._canonical_names
                yield SubparserUnknownEvent(
                    None,
                    f'unknown subcommand: {name!r}; choose from: '
                    f'{", ".join(canonical)}',
                    name=name,
                    choices=tuple(canonical),
                )
                return
            canonical = action._canonical_of[name]
            yield SubparserStartEvent(action, name, canonical, child_parser)
            child_extras: list[str] = []
            for ev in child_parser.iter_events(child_args):
                if isinstance(ev, EndEvent):
                    child_extras = ev.extras
                yield ev
            yield SubparserEndEvent(name, canonical, child_extras)
            extras.extend(child_extras)

        # ---- consume_positionals
        positionals = [a for a in self._actions if not a.option_strings]

        def consume_positionals(start):
            """Match remaining positionals against the tokens from ``start``.

            Yields one :class:`PositionalEvent` (or the subparser events)
            per matched action, or an :class:`InvalidValueEvent` on a bad
            value. Matched actions are removed from ``positionals``.
            Returns the index of the next unconsumed token.
            """
            counts = match_arguments_partial(positionals, pattern[start:])
            # counts may be shorter than positionals (only a prefix matched)
            for action, n in zip(positionals, counts, strict=False):
                raw = args[start:start + n]
                if action.nargs == PARSER:
                    if pattern[start] == '-':
                        raw.remove('--')
                elif (action.nargs != REMAINDER
                        and pattern.find('-', start, start + n) >= 0):
                    raw.remove('--')
                start += n
                if isinstance(action, SubParsersAction):
                    yield from fire_subparser(action, raw)
                    continue
                try:
                    values = get_values(action, raw, suggest=self._suggest_on_error)
                except ArgumentError as err:
                    yield InvalidValueEvent(action, err.message)
                    return start
                if values is not SUPPRESS:
                    yield from fire(action, values, used=bool(raw))
            positionals[:] = positionals[len(counts):]
            return start

        start = 0
        max_opt = max(option_indices) if option_indices else -1
        while start <= max_opt:
            nxt = start
            while nxt <= max_opt and nxt not in option_indices:
                nxt += 1
            if not intermixed and start != nxt:
                end = yield from consume_positionals(start)
                if end > start:
                    start = end
                    continue
                start = end
            if start not in option_indices:
                strings = args[start:nxt]
                extras.extend(strings)
                extras_pattern.extend(pattern[start:nxt])
                if not intermixed:
                    for s in strings:
                        yield UnknownPositionalEvent(s)
                start = nxt
            start = yield from consume_optional(start)

        if not intermixed:
            end = yield from consume_positionals(start)
            for s in args[end:]:
                extras.append(s)
                yield UnknownPositionalEvent(s)
        else:
            # Options are consumed first; every positional that is left over
            # (anywhere in argv) is then matched against the positionals.
            extras.extend(args[start:])
            extras_pattern.extend(pattern[start:])
            extras_pattern = ''.join(extras_pattern)
            args = [s for s, c in zip(extras, extras_pattern) if c != 'O']
            pattern = extras_pattern.replace('O', '')
            stop = yield from consume_positionals(0)
            # unknown options and unconsumed positionals stay in extras
            kept, leftover = [], []
            for s, c in zip(extras, extras_pattern):
                if c != 'O' and stop:
                    stop -= 1
                    continue
                kept.append(s)
                if c != 'O':
                    leftover.append(s)
            extras[:] = kept
            for s in leftover:
                yield UnknownPositionalEvent(s)

        for action in self._actions:
            if action in seen_actions or action.default is SUPPRESS:
                continue
            if isinstance(action, SubParsersAction):
                continue
            value = action.default
            if isinstance(value, str):
                value = get_value(action, value)
            yield DefaultEvent(action, value)

        missing = [a for a in self._actions
                   if a.required and a not in seen_actions]
        if missing:
            names = ', '.join(_get_action_name(a) for a in missing)
            yield RequiredMissingEvent(
                None,
                f'the following arguments are required: {names}',
                actions=tuple(missing),
            )

        for mg in self._mutex_groups.values():
            if mg.required and mg.id not in mutex_used:
                visible = [a for a in mg.actions if a.help is not SUPPRESS]
                names = ', '.join(_get_action_name(a) for a in visible)
                name_part = f' (group: {mg.name!r})' if mg.name else ''
                yield MutexRequiredEvent(
                    None,
                    f'one of the arguments {names} is required{name_part}',
                    group_id=mg.id,
                    group_name=mg.name,
                    actions=tuple(visible),
                )

        yield EndEvent(extras)

    # ---------------------------------------------------------------- fold
    def _fold_events(self, target, args=None):
        """Fold ``iter_events`` into ``target``. Returns the extras list.

        Shared engine behind :meth:`parse_into`, :meth:`parse_args`,
        and :meth:`parse_known_args`. Does **not** check extras or
        call ``__post_init__`` — those are per-method policy.

        Raises :class:`ArgumentError` on any :class:`ErrorEvent`,
        ``SystemExit(0)`` on ``--help`` / ``--version``. Raises
        :class:`NotImplementedError` up-front if the parser has
        multi-handler options (two handlers for one option string with
        different ``nargs``) — attribute-based folding can't
        reconcile the type mismatch (a flag writes ``True``, a value
        handler writes the value).
        """
        for opt, actions in self._option_string_actions.items():
            if len(actions) > 1:
                raise NotImplementedError(
                    f'multi-handler options are not supported by '
                    f'attribute-based parsing; {opt!r} maps to '
                    f'{len(actions)} handlers. '
                    f'Use SAXParser with method bodies.'
                )

        extras: list[str] = []
        for ev in self.iter_events(args):
            if isinstance(ev, (OptionEvent, PositionalEvent)):
                self._apply(target, ev.action, ev.values,
                            getattr(ev, 'option_string', None))
            elif isinstance(ev, DefaultEvent):
                if not hasattr(target, ev.action.dest):
                    setattr(target, ev.action.dest, ev.value)
            elif isinstance(ev, SubparserStartEvent):
                if ev.action.dest is not SUPPRESS:
                    setattr(target, ev.action.dest, ev.canonical_name)
            elif isinstance(ev, HelpRequestedEvent):
                sys.stdout.write(self.format_help())
                raise SystemExit(0)
            elif isinstance(ev, VersionRequestedEvent):
                sys.stdout.write((ev.version or '') + '\n')
                raise SystemExit(0)
            elif isinstance(ev, WarningEvent):
                sys.stderr.write(f'{self.prog}: warning: {ev.message}\n')
            elif isinstance(ev, ErrorEvent):
                raise ArgumentError(ev.action, ev.message)
            elif isinstance(ev, EndEvent):
                extras = ev.extras
        return extras

    def parse_into(self, target, args=None):
        """Fold the event stream into ``target`` using argparse semantics.

        ``target`` is the destination — a class (instantiated) or an
        instance (mutated). The full mapping:

        - :class:`OptionEvent` / :class:`PositionalEvent` →
          ``setattr(target, ev.action.dest, ev.values)``
        - :class:`DefaultEvent` → ``setattr`` only if the attribute is absent
        - :class:`SubparserStartEvent` → ``setattr(target, action.dest,
          canonical_name)`` when ``dest`` is not ``SUPPRESS``
        - :class:`WarningEvent` → write to stderr
        - :class:`HelpRequestedEvent` / :class:`VersionRequestedEvent`
          → print, then ``SystemExit(0)``
        - :class:`ErrorEvent` → raise :class:`ArgumentError`
        - ``EndEvent.extras`` non-empty → raise :class:`ArgumentError`
          with argparse's "unrecognized arguments" message

        .. note::

           ``target.__post_init__()`` is **not** called by this method.
           Dataclasses invoke it automatically during construction — with
           default values, before any parsing happens. To validate parsed
           values, call your own validation method on ``target`` after
           this method returns.

        Args:
            target: The destination. A class is instantiated
                (``Config()``); an instance is mutated in place.
            args: Argument list. Defaults to ``sys.argv[1:]``.

        Returns:
            The target, after mutation.

        Raises:
            ArgumentError: On any parse error, including
                unrecognized tokens in ``extras``.
            NotImplementedError: If the parser has multi-handler
                options.
        """
        if isinstance(target, type):
            target = target()
        extras = self._fold_events(target, args)
        if extras:
            raise ArgumentError(
                None,
                f'unrecognized arguments: {" ".join(extras)}',
            )
        return target

    def parse_args(self, args=None, namespace=None):
        """Parse args into a :class:`Namespace` — argparse-compatible.

        Mirrors ``argparse.ArgumentParser.parse_args`` except for one
        behavioural difference: **parse errors raise
        :class:`ArgumentError` instead of calling ``sys.exit(2)``.**
        This matches the rest of saxargparse and keeps ``parse_args``
        usable in tests without catching ``SystemExit``. Wrap in
        ``try / except ArgumentError`` for argparse-like exit:

        .. code-block:: python

           try:
               ns = parser.parse_args(argv)
           except ArgumentError as exc:
               print(f'error: {exc}', file=sys.stderr)
               sys.exit(2)

        ``--help`` and ``--version`` still call ``SystemExit(0)`` —
        that behaviour is preserved.

        **No ``__post_init__``.** This method is intentionally magic-free
        for argparse compatibility. Use :meth:`parse_into` with a
        dataclass target when you want the validation hook.

        Args:
            args: Argument list. Defaults to ``sys.argv[1:]``.
            namespace: Existing :class:`Namespace` to mutate.
                ``None`` (default) creates a fresh one.

        Returns:
            The populated :class:`Namespace` — either ``namespace``
            when provided, or a new one.

        Raises:
            ArgumentError: On any parse error, including
                unrecognized tokens.
            NotImplementedError: If the parser has multi-handler
                options.
        """
        if namespace is None:
            namespace = Namespace()
        extras = self._fold_events(namespace, args)
        if extras:
            raise ArgumentError(
                None,
                f'unrecognized arguments: {" ".join(extras)}',
            )
        return namespace

    def parse_known_args(self, args=None, namespace=None):
        """Parse args, returning ``(Namespace, extras)`` — argparse-compatible.

        Mirrors ``argparse.ArgumentParser.parse_known_args``:
        unrecognized tokens go into the returned extras list instead
        of raising. **All other parse errors still raise
        :class:`ArgumentError`** — invalid values, mutex violations,
        missing required options, and unknown subcommands are not
        recoverable via extras.

        The distinction is: "we don't know what these tokens mean"
        versus "these tokens are wrong". Only the first becomes
        extras.

        Like :meth:`parse_args`, this method does **not** call
        ``__post_init__``.

        Args:
            args: Argument list. Defaults to ``sys.argv[1:]``.
            namespace: Existing :class:`Namespace` to mutate.
                ``None`` creates a fresh one.

        Returns:
            A ``(Namespace, list[str])`` tuple. The list is empty when
            all tokens were recognized.

        Raises:
            ArgumentError: On any non-extras parse error.
            NotImplementedError: If the parser has multi-handler
                options.
        """
        if namespace is None:
            namespace = Namespace()
        extras = self._fold_events(namespace, args)
        return namespace, extras

    def _apply(self, target, action, values, option_string):
        """Write one action's result to the target.

        The bridge between event values and namespace attributes.
        Special-cases ``nargs=0`` (flag): a non-``--no-*`` flag writes
        ``True``; a ``--no-*`` prefixed spelling writes ``False``.
        Everything else writes ``values`` verbatim — the caller's
        destination handles the list-vs-scalar distinction by reading
        the attribute.
        """
        if action.nargs == 0:
            neg = bool(option_string) and option_string.startswith('--no-')
            setattr(target, action.dest, not neg)
            return
        setattr(target, action.dest, values)

    # ---------------------------------------------------------------- format
    def _get_formatter(self, file=None):
        """Instantiate the configured formatter class.

        Passes ``prog`` and applies ``_set_color(self.color)`` when
        supported. ``file=`` is forwarded for the color-capability
        check — a ``StringIO`` has no ``isatty()`` and colors are
        disabled for it.
        """
        formatter = self.formatter_class(prog=self.prog)
        if hasattr(formatter, '_set_color'):
            formatter._set_color(self.color, file=file)
        return formatter

    def format_usage(self, formatter=None):
        """Return the usage line as a string.

        The usage line is ``usage: <prog> [<optional1>] [<optional2>]
        <positional1> ...`` — argparse-style, honoring mutex groups as
        ``[-a | -b]`` (optional) or ``(-a | -b)`` (required).

        Args:
            formatter: Optional :class:`HelpFormatter` instance.
                ``None`` (default) creates one from the parser's
                ``formatter_class``.

        Returns:
            The usage text, including the trailing blank line
            (argparse convention).
        """
        if formatter is None:
            formatter = self._get_formatter()
        formatter.add_usage(self.usage, self._actions,
                            list(self._mutex_groups.values()), None)
        return formatter.format_help()

    def format_help(self, formatter=None):
        """Return the full ``--help`` text as a string.

        Sections rendered, in order:

        1. Usage line
        2. Description (if set)
        3. Each :class:`ArgGroup` in ``_arg_group_order`` — the two
           built-ins first, then user groups in declaration order.
           Empty groups (no visible actions) are skipped.
        4. Epilog (if set)

        Args:
            formatter: Optional :class:`HelpFormatter` instance.
                ``None`` creates one from the parser's
                ``formatter_class``.

        Returns:
            The complete help text as a string. Callers typically
                write it to stdout (``print(parser.format_help())``)
                or serve it over RPC — no implicit exit, no implicit
                I/O.
        """
        if formatter is None:
            formatter = self._get_formatter()

        formatter.add_usage(self.usage, self._actions,
                            list(self._mutex_groups.values()), None)
        formatter.add_text(self.description)

        for gid in self._arg_group_order:
            group = self._arg_groups[gid]
            formatter.start_section(group.title)
            if group.description:
                formatter.add_text(group.description)
            formatter.add_arguments(group.actions)
            formatter.end_section()

        formatter.add_text(self.epilog)
        return formatter.format_help()
