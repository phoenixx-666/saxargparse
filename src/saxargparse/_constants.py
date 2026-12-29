# SPDX-License-Identifier: PSF-2.0
# Copyright (c) 2001 Python Software Foundation; All Rights Reserved
# Adapted from CPython Lib/argparse.py — see NOTICE for changes.
"""Shared constants and utility classes.

Copied or adapted from CPython's :mod:`argparse` under PSF-2.0. The
PSF-derived content lives in :func:`_get_action_name`,
:class:`ArgumentError`, :class:`ArgumentTypeError`, :class:`Namespace`,
and :func:`_prog_name`. The constants (:data:`SUPPRESS`, :data:`OPTIONAL`,
etc.) are trivial values included for API compatibility.

**Why not reuse argparse directly?** The recognizer, formatter, and
these utilities are copied rather than imported because the package
must not depend on a specific CPython version's argparse — the API
has changed between 3.11 and 3.15, and downstream users' argparse
could be any of those. The copies freeze the semantics at the version
we support, and the provenance headers preserve attribution.
"""

from gettext import gettext as _

#: Sentinel meaning "omit from help" / "no default" / "no dest".
#:
#: Checked with ``is``, not ``==`` — argparse's convention, preserved
#: here so a user who writes ``help='==SUPPRESS=='`` as a string
#: literal does **not** accidentally hide the action. The constant
#: must be the exact object from this module::
#:
#:     from saxargparse import SUPPRESS
#:     add_argument('--hidden', help=SUPPRESS)   # hides
#:     add_argument('--hidden', help='==SUPPRESS==')  # shows the literal string
#:
#: Same rule applies to :attr:`Action.default` and :attr:`Action.dest`
#: when they equal ``SUPPRESS``.
SUPPRESS = '==SUPPRESS=='

#: ``nargs='?'`` — zero or one argument. Same as ``'0-1'``.
OPTIONAL = '?'

#: ``nargs='*'`` — zero or more arguments.
ZERO_OR_MORE = '*'

#: ``nargs='+'`` — one or more arguments.
ONE_OR_MORE = '+'

#: ``nargs='A...'`` — subparser-style consumption. Internal; not
#: user-facing. Used by :class:`~saxargparse.SubParsersAction` to
#: match the subcommand token plus everything after it.
PARSER = 'A...'

#: ``nargs='...'`` — remainder. Consumes all remaining tokens verbatim,
#: including tokens that look like options. Useful for "pass everything
#: after -- to the child process" patterns.
REMAINDER = '...'


def _get_action_name(argument):
    """Return the display name of an action for error messages.

    Mirrors ``argparse._get_action_name``. Given an :class:`Action`,
    produces the label argparse would use in ``argument <name>:
    <message>``:

    - Options → ``'/'.join(option_strings)`` (e.g. ``'--foo/-f'``)
    - Positionals with a metavar → the metavar, with ``nargs``-aware
      rendering for tuple metavars
    - Positionals without a metavar → the ``dest``
    - Actions with choices only → ``'{a,b,c}'``
    - ``None`` → ``None`` (used for stream-level errors that don't
      point at a specific action)

    Public enough to document because it's called by
    :class:`ArgumentError` for every error message, and by custom
    ``on_error`` overrides that want argparse-identical formatting.

    Args:
        argument: An :class:`~saxargparse.Action`, or ``None``.

    Returns:
        A string suitable for the ``argument <name>:`` prefix, or
        ``None`` if no name can be derived.
    """
    if argument is None:
        return None
    if argument.option_strings:
        return '/'.join(argument.option_strings)
    if argument.metavar not in (None, SUPPRESS):
        metavar = argument.metavar
        if not isinstance(metavar, tuple):
            return metavar
        # %-formatting kept on purpose: it formats a tuple, exactly as CPython does.
        if argument.nargs == ZERO_OR_MORE and len(metavar) == 2:
            return '%s[, %s]' % metavar  # noqa: UP031
        if argument.nargs == ONE_OR_MORE:
            return '%s[, %s]' % metavar  # noqa: UP031
        return ', '.join(metavar)
    if argument.dest not in (None, SUPPRESS):
        return argument.dest
    if argument.choices:
        return f'{{{",".join(map(str, argument.choices))}}}'
    return None


class ArgumentError(Exception):
    """A parse-time error tied to a specific argument (or to none).

    The default :meth:`SAXParser.on_error <saxargparse.SAXParser.on_error>`
    raises this on any :class:`ErrorEvent` it doesn't have a specific
    hook for. ``parse_args`` / ``parse_known_args`` / ``parse_into``
    also raise it directly on error events.

    The exception stores two pieces separately:

    - ``argument_name`` — the display name (``'--foo/-f'``), or
      ``None`` for stream-level errors (ambiguous abbreviation, unknown
      subcommand, unrecognized tokens).
    - ``message`` — the human-readable description, e.g. ``'expected
      one argument'`` or ``"invalid int value: 'abc'"``.

    ``str(exc)`` combines them into argparse's format::

        argument --foo/-f: expected one argument
        unrecognized arguments: --bogus

    The split matters for custom error handlers: to inspect the raw
    message without the prefix, use ``exc.message``; to render the
    standard form, use ``str(exc)``.

    Attributes:
        argument_name: The display name, or ``None``.
        message: The raw message without the ``argument <name>:`` prefix.
    """

    def __init__(self, argument, message):
        """Construct an error bound to an action.

        Args:
            argument: The :class:`~saxargparse.Action` the error is
                about, or ``None`` for stream-level errors. Passed to
                :func:`_get_action_name` to compute
                :attr:`argument_name`.
            message: The error message without the argument prefix.
                Pass the ``ev.message`` from an
                :class:`~saxargparse.ErrorEvent` for consistent
                formatting with the parser's own errors.
        """
        self.argument_name = _get_action_name(argument)
        self.message = message

    def __str__(self):
        """Render in argparse's ``argument <name>: <message>`` format.

        When :attr:`argument_name` is ``None``, renders just
        :attr:`message` — matching argparse's treatment of errors that
        aren't tied to a specific action.
        """
        if self.argument_name is None:
            fmt = '%(message)s'
        else:
            fmt = _('argument %(argument_name)s: %(message)s')
        return fmt % {'message': self.message,
                      'argument_name': self.argument_name}


class ArgumentTypeError(Exception):
    """Signal that a ``type=`` converter rejected its input.

    Raise this from a ``type=`` callable to produce a clean,
    user-facing :class:`InvalidValueEvent`::

        def positive_int(s):
            n = int(s)
            if n <= 0:
                raise ArgumentTypeError(f'must be positive, got {n}')
            return n

        add_argument('--jobs', type=positive_int)

    On ``--jobs -1``, the parser catches the exception and yields
    :class:`~saxargparse.InvalidValueEvent` with
    ``message='must be positive, got -1'``. The traceback never reaches
    the user.

    **Contrast with ``ValueError`` / ``TypeError``:** those also produce
    :class:`InvalidValueEvent`, but with a generic ``invalid <type>
    value: '<raw>'`` message. :class:`ArgumentTypeError` is the way to
    supply your own message — argparse's convention, preserved here.
    """


class Namespace:
    """Argparse-compatible attribute container.

    The return type of :meth:`Parser.parse_args
    <saxargparse.Parser.parse_args>` and the first element of
    :meth:`Parser.parse_known_args <saxargparse.Parser.parse_known_args>`'s
    tuple. Also accepted as a ``namespace=`` argument to either method,
    and as a ``target=`` to :meth:`Parser.parse_into
    <saxargparse.Parser.parse_into>`.

    Constructed with keyword arguments, all of which become attributes::

        from saxargparse import Namespace
        ns = Namespace(port=8080, verbose=True)
        ns.port          # 8080
        'port' in ns     # True
        Namespace(port=8080) == ns   # False (verbose differs)

    **Equality, containment, and repr.** ``__eq__`` compares
    ``vars()`` — two namespaces are equal iff they carry the same
    attributes with the same values. ``__contains__`` checks the
    attribute name. ``__repr__`` renders ``Namespace(a=1, b='x')``,
    matching argparse's format exactly so printed output from a
    migrated script looks identical.

    **Not** ``argparse.Namespace`` re-exported — this is an independent
    implementation with the same shape. That's deliberate: it lets
    :class:`Namespace` add methods (a future ``from_dataclass``
    constructor, say) without affecting users of stdlib argparse, and
    it keeps the library's only ``import argparse`` confined to the
    verbatim-copied recognizer/formatter files.
    """

    def __init__(self, **kwargs):
        """Create a namespace with ``kwargs`` as attributes.

        Each ``key=value`` becomes ``namespace.key = value``. No
        validation, no defaults — an empty ``Namespace()`` has no
        attributes at all.
        """
        for name in kwargs:
            setattr(self, name, kwargs[name])

    def __eq__(self, other):
        """Compare by attribute dict — two namespaces are equal iff
        ``vars()`` matches.

        Returns ``NotImplemented`` for non-:class:`Namespace` operands
        so Python falls through to the other side (and ultimately to
        ``False`` for things like ``ns == {}``). Matches argparse.
        """
        if not isinstance(other, Namespace):
            return NotImplemented
        return vars(self) == vars(other)

    def __contains__(self, key):
        """Support ``'port' in ns`` — attribute-name membership."""
        return key in self.__dict__

    def __repr__(self):
        """Render as ``Namespace(a=1, b='x')`` — argparse's format."""
        args, star_args = [], {}
        for name, value in vars(self).items():
            if name.isidentifier():
                args.append(f'{name}={value!r}')
            else:
                star_args[name] = value
        if star_args:
            args.append(f'**{star_args!r}')
        return f'Namespace({", ".join(args)})'


def _prog_name(prog=None):
    """Derive the program name shown in ``usage:`` when ``prog=None``.

    Adapted from CPython's ``_prog_name`` (3.12+). Returns ``prog``
    unchanged if given; otherwise inspects ``sys.argv[0]`` and
    ``__main__.__spec__`` to pick a sensible default:

    - Plain script → ``os.path.basename(sys.argv[0])``
    - Module executed as main → ``python -m <modname>``
    - Directory or ZIP → ``python <path>``

    Handles the ``python -m package`` case where ``sys.argv[0]`` is the
    full path to the module's ``__main__.py`` rather than the module
    name, by reading ``__main__.__spec__``.

    Args:
        prog: Explicit program name, or ``None`` to auto-detect.

    Returns:
        The program name string to use in usage and error messages.
    """
    import os
    import sys
    if prog is not None:
        return prog
    arg0 = sys.argv[0]
    try:
        modspec = sys.modules['__main__'].__spec__
    except (KeyError, AttributeError):
        modspec = None
    if modspec is None:
        return os.path.basename(arg0)
    if modspec.name != '__main__' and arg0 != modspec.origin:
        return os.path.basename(arg0)
    py = os.path.basename(sys.executable)
    if modspec.name != '__main__':
        modname = modspec.name.removesuffix('.__main__')
        return f'{py} -m {modname}'
    return f'{py} {arg0}'
