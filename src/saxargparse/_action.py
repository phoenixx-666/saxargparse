# SPDX-License-Identifier: MIT
"""Argument definitions consumed by :class:`~saxargparse.Parser`.

An :class:`Action` is one row in a parser's action table: the option
strings, the destination name, the ``nargs`` shape, the type
converter, the help text — everything the recognizer needs to match
``argv`` and the formatter needs to render ``--help``.

**Why no ``Action.__call__``?**

Argparse gives each action a ``__call__`` that mutates the namespace:
``_StoreAction`` does ``setattr(ns, dest, values)``, ``_AppendAction``
does ``list.append``, ``_CountAction`` does ``+= 1``. That's how
argparse distinguishes "store" from "append" from "count" — six
subclasses, one behavioural method each.

``saxargparse`` splits that differently. The parser knows *what*
happened (option, values, occurrence); the handler decides *what it
means*. A ``flag=True`` option fires the same :class:`OptionEvent`
every time — the handler body does the ``+= 1``, or the ``append``,
or the ``setattr``. No ``_AppendAction`` / ``_CountAction`` /
``_StoreConstAction`` hierarchy is needed because those distinctions
are handler-body concerns now.

The two structural exceptions — help and version — become subclasses
because the parser must *intercept* them (stop parsing, fire a
different event, exit by default). Every other kind of action is a
plain :class:`Action` with different ``kwargs``.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from gettext import gettext as _
from typing import Any

from ._constants import SUPPRESS
from ._recognizer import _nargs_bounds


@dataclass(eq=False)
class Action:
    """One argument definition.

    Instances live in ``Parser._actions`` (declaration order) and
    ``Parser._option_string_actions`` (indexed by every option
    string). Events carry the fired :class:`Action` as ``ev.action``
    so handlers can read ``dest``, ``kind``, ``nargs`` — everything
    the parser knew when it matched.

    **Identity semantics.** ``eq=False`` means two :class:`Action`
    instances are equal iff they're the same object. This is what
    lets ``Action`` be used as a dict key in
    ``Parser._option_string_actions`` and
    ``SAXParser._action_methods`` without a custom ``__hash__``.
    Two actions with identical ``option_strings`` are still
    distinct — that's what multi-handler requires.

    **Construction.** Most users go through
    :func:`make_action`, :meth:`Parser.add_argument`, or
    ``@argument``. Direct ``Action(...)`` construction skips
    validation — ``nargs='5-2'`` won't be rejected here, but will
    blow up at parse time. Use :func:`make_action` (which
    :meth:`Parser.add_argument` calls internally) when you want
    eager validation.

    Attributes:
        option_strings: Option spellings, e.g. ``['-v', '--verbose']``.
            Empty list for positionals. Order matters: the first
            entry drives the usage line and the help-invocation
            column, so declare short before long
            (``'-v', '--verbose'``) to match argparse's convention.
        dest: Attribute name on the target — the ``self.<dest>``
            written by ``parse_into`` and ``parse_args``, and the
            ``self.<dest>`` that handler method bodies assign to.
            Inferred from ``option_strings`` when not given:
            ``'--log-file'`` becomes ``'log_file'``,
            ``'-v'`` becomes ``'v'``.
        nargs: Argument count.
            - ``None`` — one value (default).
            - ``int`` — exactly N values.
            - ``'?'`` — zero or one.
            - ``'*'`` — zero or more.
            - ``'+'`` — one or more.
            - ``'2+'`` — two or more (range extension).
            - ``'2-4'`` — between two and four inclusive (range extension).
            - ``'0-1'`` — zero or one value, always delivered as a list (range
              extension; ``'?'`` unwraps its value like argparse does).
            - ``'...'`` — remainder (consume all tokens verbatim).
            - ``'A...'`` — subparser-style (internal, not user-facing).

            Range strings with a positive minimum set
            ``required=True`` on positionals (the parser does this when
            the argument is added).
        default: Value for ``DefaultEvent`` when the action doesn't
            fire. ``SUPPRESS`` skips the default entirely (no event,
            no attribute written). Strings are converted via ``type=``
            before the event fires, so ``default='8080', type=int``
            yields ``DefaultEvent(action, 8080)``.
        type: Callable that converts each token. ``None`` means
            ``str`` — no conversion. Raise
            :class:`~saxargparse.ArgumentTypeError` from the
            callable to produce a clean :class:`InvalidValueEvent`;
            raising ``ValueError`` or ``TypeError`` produces the same
            event with a generic ``invalid <type> value`` message.
        choices: Iterable of allowed values, checked *after* ``type=``
            conversion. String choices render as ``{a,b,c}`` in help.
            Raise :class:`InvalidValueEvent` when the converted value
            is not in the iterable.
        required: For options, "must fire at least once". For
            positionals, auto-set from ``nargs`` (positive minimum
            means required). A missing required action yields
            :class:`RequiredMissingEvent` after all
            :class:`DefaultEvent` instances, before
            :class:`EndEvent`.
        help: Help text for ``--help``. ``SUPPRESS`` hides the action
            from the rendering entirely — it still parses, it just
            doesn't show up. Must be the :data:`SUPPRESS` constant,
            not the string literal ``'==SUPPRESS=='`` (identity check,
            not equality — same rule as argparse).
        metavar: Name shown in help in place of ``dest.upper()``. Can
            be a string (``'FILE'``) or a tuple for ``nargs > 1``
            (``('SRC', 'DST')`` for ``nargs=2``).
        deprecated: When ``True``, the first time this action fires
            with a given option string, :class:`WarningEvent` is
            yielded. Non-fatal. `--legacy` and `-l` on the same action
            warn separately; repeated use of one spelling warns once.
        single: When ``True``, the second occurrence yields
            :class:`DuplicateEvent` and the handler body does **not**
            run for the second occurrence. The first occurrence is
            unaffected. Structural guarantee against side effects from
            duplicate flags.
    """
    option_strings: list[str] = field(default_factory=list)
    dest: str = ''
    nargs: str | int | None = None
    const: Any = None
    default: Any = None
    type: Callable[[str], Any] | None = None
    choices: Any = None
    required: bool = False
    help: str | None = None
    metavar: Any = None
    deprecated: bool = False
    single: bool = False

    def _get_kwargs(self) -> list[tuple[str, Any]]:
        names = ['option_strings', 'dest', 'nargs', 'const', 'default', 'type',
                 'choices', 'required', 'help', 'metavar', 'deprecated']
        return [(name, getattr(self, name)) for name in names]

    def __repr__(self) -> str:
        args = ', '.join(f'{name}={value!r}' for name, value in self._get_kwargs())
        return f'{type(self).__name__}({args})'

    def __call__(self, parser: Any, namespace: Any, values: Any,
                 option_string: str | None = None) -> None:
        """Apply the argument to ``namespace`` (argparse's action protocol).

        Subclass and override this to define a custom action for the
        :class:`~saxargparse.ArgumentParser` facade. The event-driven API
        (``Parser``, ``SAXParser``) never calls it.
        """
        raise NotImplementedError('.__call__() not defined')

    def format_usage(self) -> str:
        """Return the option string used in the usage line.

        The usage line renders one entry per action — for
        multi-spelling options, it's the *first* option string.
        Declaring short before long (``'-v', '--verbose'``) yields
        ``[-v]`` in usage, matching argparse's convention.

        Returns:
            ``option_strings[0]`` for options. Positionals have no
            option strings and don't call this method — the usage
            formatter uses the metavar directly.
        """
        return self.option_strings[0]


class HelpAction(Action):
    """A help action — fires :class:`HelpRequestedEvent` instead of a normal option.

    :class:`HelpAction` is a subclass, not a ``kind`` flag, because
    the parser must **intercept** it: help short-circuits the stream
    (with eager help on by default), so it can't flow through the
    normal option-matching path. ``isinstance(action, HelpAction)`` is
    the only way to detect this, and it's used by:

    - The eager-help pre-scan (``Parser._prescan_help_version``)
    - The auto-help logic in ``_walk`` (skip adding ``-h`` if the user
      declared ``@help``)

    ``dest`` is ``SUPPRESS`` and ``nargs`` is ``0`` — the action never
    writes to a namespace. The recognizer yields
    :class:`HelpRequestedEvent` before any state mutation, and the
    default handler prints help and raises ``SystemExit(0)``.

    Attributes:
        help: The help text — defaults to ``'show this help message
            and exit'``, matching argparse.
    """

    def __init__(self, option_strings, *, help=None):
        """Construct a help action.

        Args:
            option_strings: Spellings — conventionally
                ``['-h', '--help']``. Any strings work; ``--help-me``
                is valid if you want a non-standard flag.
            help: Help text. ``None`` falls back to the standard
                ``'show this help message and exit'``.
        """
        super().__init__(
            option_strings=list(option_strings),
            dest=SUPPRESS, nargs=0, default=SUPPRESS,
            help=help or _('show this help message and exit'),
        )


class VersionAction(Action):
    """A version action — fires :class:`VersionRequestedEvent` instead of a normal option.

    Same interception reasoning as :class:`HelpAction`: the parser
    stops, fires a dedicated event, and the default handler prints
    the version and raises ``SystemExit(0)``. Subclassed (not
    ``kind``-flagged) so ``isinstance`` detection works in the
    eager-version pre-scan and the auto-version logic.

    ``dest`` is ``SUPPRESS`` and ``nargs`` is ``0``.

    Attributes:
        version: The version string to print. ``None`` falls back to
            the handler's ``VERSION`` class attribute at parse time.
        help: The help text — defaults to ``"show program's version
            number and exit"``, matching argparse.
    """

    def __init__(self, option_strings, *, version=None, help=None):
        """Construct a version action.

        Args:
            option_strings: Spellings — conventionally
                ``['--version']`` or ``['-V', '--version']``.
            version: The version string. Omit to use the handler's
                ``VERSION`` class attribute.
            help: Help text. ``None`` falls back to the standard
                ``"show program's version number and exit"``.
        """
        super().__init__(
            option_strings=list(option_strings),
            dest=SUPPRESS, nargs=0, default=SUPPRESS,
            help=help or _("show program's version number and exit"),
        )
        self.version = version


def make_action(*, option_strings, dest, nargs=None, default=None,
                type=None, choices=None, required=False,
                help=None, metavar=None, deprecated=False,
                single=False, flag=False) -> Action:
    """Validate kwargs and construct an :class:`Action`.

    The factory behind :meth:`Parser.add_argument` and ``@argument``.
    Does two things :class:`Action`'s constructor doesn't:

    1. **Validates ``nargs`` eagerly** via ``_nargs_bounds``. Malformed
       ranges (``'5-2'``, ``'-3'``, ``'abc'``) raise
       ``ValueError`` here, at declaration time, not at parse time.
    2. **Applies ``flag=True`` sugar** — converts to ``nargs=0`` and
       enforces mutual exclusion with an explicit ``nargs=``.

    Also enforces positional invariants: ``nargs=0`` / ``flag=True``
    on a positional raise ``ValueError`` (a positional with no tokens
    can never match), as does ``single=True`` on a positional (a
    positional fires at most once by construction).

    .. note::

       **Removed kwargs from argparse.** Two argparg kwargs are
       rejected by :meth:`Parser.add_argument` *before* reaching this
       function: ``action=`` (no ``store`` / ``append`` / ``count``
       kinds — write a handler body) and ``const=`` (use two handlers
       on one option string). See the module docstring for the
       rationale.

    Args:
        option_strings: Option spellings. Empty list for positionals.
        dest: Destination name. Required — inference from
            ``option_strings`` happens in the
            parser when the argument is added, not here.
        nargs: Argument count. Accepts the full range documented on
            :attr:`Action.nargs`. Mutually exclusive with ``flag=True``.
        default: Value for ``DefaultEvent`` when the action doesn't
            fire. ``SUPPRESS`` skips.
        type: Per-token converter. ``None`` means ``str``.
        choices: Allowed values, checked after ``type=``.
        required: Must fire at least once (options) — positionals get
            this auto-set by the parser when the
            argument is added.
        help: Help text. ``SUPPRESS`` hides the action.
        metavar: Replacement for ``dest.upper()`` in help. Tuple for
            ``nargs > 1``.
        deprecated: Emit :class:`WarningEvent` on first use.
        single: Emit :class:`DuplicateEvent` on second occurrence.
        flag: When ``True``, sugar for ``nargs=0``. The user-facing
            way to declare "this option takes no value". Mutually
            exclusive with an explicit ``nargs=``.

    Returns:
        A validated :class:`Action`. Plain :class:`Action` (not
        :class:`HelpAction` / :class:`VersionAction`) — those have
        their own constructors.

    Raises:
        ValueError: If ``flag=True`` is combined with an explicit
            ``nargs=``; if ``nargs`` is malformed per
            ``_nargs_bounds``; if ``nargs=0`` / ``flag=True`` is used
            on a positional; if ``single=True`` is used on a
            positional.

    Example:
        Validate eagerly before adding to a parser::

            from saxargparse import make_action, Parser

            action = make_action(
                option_strings=['--port'],
                dest='port',
                type=int,
                default=8080,
                help='TCP port',
            )
            Parser().add_action(action)

        Most users write the equivalent via
        :meth:`Parser.add_argument` or ``@argument``; this form
        exists for framework code and unit tests.
    """
    if flag:
        if nargs is not None:
            raise ValueError('flag=True and nargs= are mutually exclusive')
        nargs = 0

    _nargs_bounds(nargs)

    if not option_strings:
        if nargs == 0:
            raise ValueError('nargs=0 / flag=True is invalid for positionals')
        if single:
            raise ValueError('single=True is only meaningful for optionals')

    return Action(
        option_strings=list(option_strings),
        dest=dest, nargs=nargs, default=default, type=type,
        choices=choices, required=required, help=help, metavar=metavar,
        deprecated=deprecated, single=single,
    )
