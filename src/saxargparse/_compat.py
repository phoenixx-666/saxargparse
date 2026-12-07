# SPDX-License-Identifier: MIT
"""Argparse-compatible facade over :class:`~saxargparse.Parser`.

This module exists for gradual migration from ``argparse``, not as a
recommended style for new code. See :class:`ArgumentParser` for the
compatibility contract: what works, what fails, and the one behavioural
difference that catches migrators off guard.

New code should use :class:`~saxargparse.SAXParser` (declarative) or
:class:`~saxargparse.Parser` (imperative) directly.
"""

from ._formatter import HelpFormatter
from ._parser import Parser


def _slug(title: str | None) -> str | None:
    """Turn a section title into a valid arg-group id."""
    if not title:
        return None
    return title.lower().replace(' ', '_').replace('-', '_')


# ---------------------------------------------------------------------------
# Argparse-shaped proxies
# ---------------------------------------------------------------------------

class _ArgGroupProxy:
    """Argparse-style argument group returned by ``add_argument_group()``.

    Wraps an :class:`~saxargparse.ArgGroup` so callers can use argparse's
    method-chaining idiom::

        g = p.add_argument_group('Logging', 'how noisy')
        g.add_argument('--verbose', flag=True)

    The proxy is what users see, but ``parser._arg_groups`` holds the
    underlying :class:`~saxargparse.ArgGroup` — inspect there for
    structure, use the proxy for mutation.
    """

    def __init__(self, parser: Parser, group) -> None:
        self._parser = parser
        self._group = group

    def add_argument(self, *args, **kwargs):
        """Register an action in this group.

        Forwards to ``parser.add_argument(..., _group=self._group.id)``.
        Accepts every kwarg :meth:`Parser.add_argument` accepts.
        """
        return self._parser.add_argument(*args, _group=self._group.id,
                                         **kwargs)

    def add_argument_group(self, *args, **kwargs):
        """Reject — argparse forbids nested argument groups.

        Raises:
            NotImplementedError: Always. Use flat ``add_argument_group()``
                calls on the parser instead.
        """
        raise NotImplementedError(
            'nested argument groups are not supported; use flat '
            'add_argument_group() calls or @arg_group in SAXParser')

    def add_mutually_exclusive_group(self, **kwargs):
        """Reject — mutex-in-arg-group is not reachable via this API.

        Raises:
            NotImplementedError: Always. Mutex groups nested inside arg
                groups are expressible via ``@mutex_group.begin`` in
                ``SAXParser``, but not via the argparse-shaped methods.
        """
        raise NotImplementedError(
            'mutex groups inside arg groups are supported via '
            '@mutex_group.begin in SAXParser but not via this API')


class _MutexGroupProxy:
    """Argparse-style mutex group returned by ``add_mutually_exclusive_group()``.

    Wraps a :class:`~saxargparse.MutexGroup` so callers can use argparse's
    idiom::

        g = p.add_mutually_exclusive_group(required=True)
        g.add_argument('--json', flag=True)
        g.add_argument('--yaml', flag=True)
    """

    def __init__(self, parser: Parser, group) -> None:
        self._parser = parser
        self._group = group

    def add_argument(self, *args, **kwargs):
        """Register an action in this mutex group.

        Forwards to ``parser.add_argument(..., _mutex=self._group.id)``.
        Accepts every kwarg :meth:`Parser.add_argument` accepts, minus
        the ones saxargparse doesn't implement (``action=``, ``const=``).
        """
        return self._parser.add_argument(*args, _mutex=self._group.id,
                                         **kwargs)


class _SubParsersProxy:
    """Argparse-style subparser dispatcher returned by ``add_subparsers()``.

    Wraps a :class:`~saxargparse.SubParsersAction` so callers can use
    argparse's idiom::

        subs = p.add_subparsers(dest='cmd', required=True)
        start = subs.add_parser('start', help='start an app')
        start.add_argument('target')

    ``add_parser()`` creates a fresh :class:`~saxargparse.Parser` for the
    subcommand, registers it with the underlying action, and returns it so
    further ``.add_argument()`` calls chain naturally.
    """

    def __init__(self, parser: Parser, action) -> None:
        self._parser = parser
        self._action = action

    def add_parser(self, name: str, *, help: str | None = None,
                   aliases=(), **kwargs) -> Parser:
        """Create and register a subparser.

        Mirrors ``argparse._SubParsersAction.add_parser``: builds a fresh
        :class:`Parser` whose ``prog`` is ``f'{parent.prog} {name}'``,
        registers it under ``name`` (and each alias), and returns it for
        chaining.

        Args:
            name: Subcommand name as typed on the command line. Written
                to the parent's ``dest`` when the subcommand fires.
            help: One-line description shown in the parent's ``--help``.
                Omit to exclude the subcommand from the choices list
                (still selectable, just not listed).
            aliases: Additional names that dispatch to the same parser.
                The canonical ``name`` — not the alias — goes to ``dest``.
            **kwargs: Forwarded to :class:`Parser`'s constructor. Common
                choices: ``description=``, ``epilog=``, ``usage=``,
                ``formatter_class=``, ``add_help=``.

        Returns:
            The newly created :class:`Parser`, ready for ``.add_argument()``.
        """
        child = Parser(
            prog=f'{self._parser.prog} {name}',
            add_help=kwargs.pop('add_help', True),
            **kwargs,
        )
        self._action.add_parser(name, child, help=help, aliases=aliases)
        return child


# ---------------------------------------------------------------------------
# The facade
# ---------------------------------------------------------------------------

class ArgumentParser(Parser):
    """Argparse-compatible facade over :class:`~saxargparse.Parser`.

    Matches ``argparse.ArgumentParser``'s public shape for the subset of
    features that ``saxargparse`` implements with equivalent semantics.
    Intended for gradual migration from argparse, not for new code.

    Usage::

        from saxargparse import ArgumentParser

        p = ArgumentParser(prog='tool', description='process files')
        p.add_argument('files', nargs='+', type=Path)
        p.add_argument('-v', '--verbose', flag=True)
        ns = p.parse_args()
        print(ns.files, ns.verbose)

    **What works** — matches argparse one-for-one:

    - Constructor signature (see :meth:`__init__` for excluded kwargs).
    - ``add_argument()`` with ``nargs=``, ``type=``, ``default=``,
      ``choices=``, ``help=``, ``metavar=``, ``required=``,
      ``deprecated=``, ``dest=``, ``single=``.
    - ``flag=True`` — our extension; sugar for ``nargs=0``. Replaces
      ``action='store_true'`` and ``action='store_false'``.
    - ``add_argument_group(title=, description=)`` → proxy with
      ``.add_argument()``.
    - ``add_mutually_exclusive_group(required=)`` → proxy with
      ``.add_argument()``.
    - ``add_subparsers(dest=, required=)`` → proxy with
      ``.add_parser(name, **kwargs)``.
    - ``parse_args(args=None, namespace=None)`` → :class:`Namespace`.
    - ``parse_known_args(args=None, namespace=None)`` →
      ``(Namespace, extras)``.
    - ``formatter_class=`` for custom help formatting.

    **What fails loudly** — everything argparse offers that saxargparse
    deliberately removes raises at construction or registration time, with
    a message that names the saxargparse equivalent:

    - ``add_argument(action='store_true')`` → ``TypeError``. Use
      ``flag=True``.
    - ``add_argument(action='append' | 'count' | 'extend' | ...)`` →
      ``TypeError``. Write a handler body.
    - ``add_argument(const=...)`` → ``TypeError``. Use two handlers on the
      same option string.
    - ``ArgumentParser(parents=[...])`` → ``NotImplementedError``. Use
      class inheritance (``class MyCLI(BaseCLI): ...``).
    - ``ArgumentParser(conflict_handler='resolve')`` →
      ``NotImplementedError``. Only ``'error'`` is supported.
    - ``parse_intermixed_args()`` → ``NotImplementedError``.
    - ``FileType``, ``BooleanOptionalAction`` → not exported; import
      fails.

    The failures are at construction or ``add_argument()`` time — not at
    ``parse_args()`` time. You get a parser that either works or tells you
    exactly how to rewrite the call; never one that silently misbehaves.

    **One behavioural difference from argparse** — parse errors raise
    :class:`~saxargparse.ArgumentError` instead of calling ``sys.exit(2)``.
    This matches the rest of ``saxargparse`` and keeps ``parse_args()``
    usable in tests without catching ``SystemExit``. If your argparse code
    relies on the exit, wrap in ``try / except ArgumentError``:

    .. code-block:: python

        try:
            ns = p.parse_args(argv)
        except ArgumentError as exc:
            print(f'error: {exc}', file=sys.stderr)
            sys.exit(2)

    ``--help`` and ``--version`` still call ``sys.exit(0)`` — that behavior
    is preserved.
    """

    def __init__(self, prog=None, usage=None, description=None,
                 epilog=None, parents=None, formatter_class=None,
                 prefix_chars='-', fromfile_prefix_chars=None,
                 argument_default=None, conflict_handler='error',
                 add_help=True, allow_abbrev=True, *, color=True):
        """Construct an argparse-compatible parser.

        All kwargs except ``color`` match ``argparse.ArgumentParser``'s
        signature. ``color`` is a saxargparse extension.

        Args:
            prog: Program name in the usage line. Auto-detected from
                ``sys.argv[0]`` when ``None``.
            usage: Override the auto-generated usage line.
            description: Text printed before the argument sections.
            epilog: Text printed after the argument sections.
            parents: **Rejected.** Use class inheritance.
            formatter_class: Help formatter class. Defaults to
                :class:`~saxargparse._formatter.HelpFormatter`.
            prefix_chars: Characters that mark options. Default ``'-'``.
            fromfile_prefix_chars: Characters that mark ``@file`` includes.
            argument_default: Default for actions without an explicit
                ``default=``.
            conflict_handler: **Only ``'error'`` is accepted.** Other
                values raise ``NotImplementedError``.
            add_help: Auto-add ``-h/--help``. Default ``True``.
            allow_abbrev: Allow ``--ver`` to match ``--verbose`` when
                unambiguous. Default ``True``.
            color: Enable ANSI colors in ``--help`` when the stream
                supports it. Default ``True``. Keyword-only.

        Raises:
            NotImplementedError: If ``parents`` is given or if
                ``conflict_handler != 'error'``. The message names the
                saxargparse equivalent.
        """
        if parents:
            raise NotImplementedError(
                "parents= is not supported in saxargparse; "
                "use class inheritance (class MyCLI(BaseCLI): ...) "
                "or nested subparsers instead")
        if conflict_handler != 'error':
            raise NotImplementedError(
                f"conflict_handler={conflict_handler!r} is not supported; "
                f"only 'error' is implemented")
        if formatter_class is None:
            formatter_class = HelpFormatter
        super().__init__(
            prog=prog, usage=usage, description=description, epilog=epilog,
            prefix_chars=prefix_chars,
            fromfile_prefix_chars=fromfile_prefix_chars,
            argument_default=argument_default,
            allow_abbrev=allow_abbrev, add_help=add_help,
            formatter_class=formatter_class, color=color,
        )

    def add_argument_group(self, *args, **kwargs):
        """Create a named argument group (section in ``--help``).

        Accepts either positional ``(title, description)`` or keyword
        ``title=`` / ``description=``. The section id is auto-derived
        from ``title`` (slugified); pass ``id=`` to override.

        Args:
            *args: Optional ``title``, then optional ``description``.
            **kwargs: ``title=``, ``description=``, ``id=``.

        Returns:
            :class:`_ArgGroupProxy` — a proxy with ``.add_argument()``
            that routes actions into this group.
        """
        title = args[0] if args else kwargs.pop('title', None)
        description = (args[1] if len(args) > 1
                       else kwargs.pop('description', None))
        gid = (kwargs.pop('id', None)
               or _slug(title)
               or f'_group_{len(self._arg_groups)}')
        group = super().add_arg_group(
            id=gid, title=title, description=description)
        return _ArgGroupProxy(self, group)

    def add_mutually_exclusive_group(self, **kwargs):
        """Create a mutually-exclusive group of options.

        Args:
            **kwargs: Only ``required=`` (bool) is accepted.

        Returns:
            :class:`_MutexGroupProxy` — a proxy with ``.add_argument()``
            that routes actions into this mutex group.
        """
        required = kwargs.pop('required', False)
        mid = f'_mutex_{len(self._mutex_groups)}'
        group = super().add_mutex_group(id=mid, required=required)
        return _MutexGroupProxy(self, group)

    def add_subparsers(self, **kwargs):
        """Create a subparser dispatcher.

        The returned proxy's ``.add_parser(name, **kwargs)`` builds and
        registers a fresh child :class:`Parser`, returning it for chaining.

        Args:
            **kwargs: All forwarded to
                :meth:`Parser.add_subparsers` — ``dest=``, ``required=``,
                ``title=``, ``description=``, ``metavar=``, ``help=``.

        Returns:
            :class:`_SubParsersProxy`.
        """
        action = super().add_subparsers(**kwargs)
        return _SubParsersProxy(self, action)

    def parse_intermixed_args(self, args=None, namespace=None):
        """Reject — intermixed parsing is not implemented.

        Raises:
            NotImplementedError: Always. Use ``parse_args`` — options
                must come before positionals, as in argparse's default
                (non-intermixed) mode.
        """
        raise NotImplementedError(
            'parse_intermixed_args is not implemented; '
            'use parse_args (options must come before positionals)')

    parse_known_intermixed_args = parse_intermixed_args
