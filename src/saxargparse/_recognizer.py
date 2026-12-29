# SPDX-License-Identifier: PSF-2.0
# Copyright (c) 2001 Python Software Foundation; All Rights Reserved
# Adapted from CPython Lib/argparse.py — see NOTICE for changes.
#
# Recognizer primitives copied from CPython's Lib/argparse.py (PSF-2.0).
# Only the parts required for token classification, nargs matching, value
# conversion and choice validation are retained. No argparse Action
# subclasses; no registry; no Namespace mutation.
#
# Do not reformat this file — the point of the verbatim copy is that
# `diff` against upstream `argparse.py` stays tiny.

import re
from gettext import gettext as _

from ._gettext import ngettext  # tolerates range nargs such as '2+'

from ._constants import (
    SUPPRESS, OPTIONAL, ZERO_OR_MORE, ONE_OR_MORE, PARSER, REMAINDER,
    ArgumentError, ArgumentTypeError,
)


# ---------------------------------------------------------------------------
# nargs bounds:  (lo, hi) — hi is None for unbounded
# ---------------------------------------------------------------------------
def _nargs_bounds(nargs):
    if nargs is None:            return (1, 1)
    if nargs == OPTIONAL:        return (0, 1)
    if nargs == ZERO_OR_MORE:    return (0, None)
    if nargs == ONE_OR_MORE:     return (1, None)
    if nargs == REMAINDER:       return (0, None)
    if nargs == PARSER:          return (1, None)
    if nargs == SUPPRESS:        return (0, 0)
    if isinstance(nargs, bool):
        raise ValueError(f'invalid nargs: {nargs!r}')
    if isinstance(nargs, int):
        if nargs < 0:
            raise ValueError(f'invalid nargs: {nargs!r}')
        return (nargs, nargs)
    if isinstance(nargs, str):
        if nargs.endswith('+'):
            lo = int(nargs[:-1])
            if lo < 0:
                raise ValueError(f'invalid nargs: {nargs!r}')
            return (lo, None)
        if '-' in nargs:
            lo_s, hi_s = nargs.split('-', 1)
            lo, hi = int(lo_s), int(hi_s)
            if lo < 0 or hi < lo:
                raise ValueError(f'invalid nargs: {nargs!r}')
            return (lo, hi)
        try:
            n = int(nargs)
            if n < 0:
                raise ValueError
            return (n, n)
        except ValueError:
            pass
    raise ValueError(f'invalid nargs: {nargs!r}')


# ---------------------------------------------------------------------------
# nargs pattern
# ---------------------------------------------------------------------------
def get_nargs_pattern(action):
    nargs = action.nargs
    option = action.option_strings

    if nargs is None:            return '([A])'   if option else '(-*A-*)'
    if nargs == OPTIONAL:        return '(A?)'    if option else '(-*A?-*)'
    if nargs == ZERO_OR_MORE:    return '(A*)'    if option else '(-*[A-]*)'
    if nargs == ONE_OR_MORE:     return '(A+)'    if option else '(-*A[A-]*)'
    if nargs == REMAINDER:       return '(.*)'
    if nargs == PARSER:          return '(A[AO]*)' if option else '(-*A[-AO]*)'
    if nargs == SUPPRESS:        return '()'      if option else '(-*)'

    lo, hi = _nargs_bounds(nargs)
    if lo == hi:
        quant = f'{{{lo}}}'
    elif hi is None:
        quant = f'{{{lo},}}'
    else:
        quant = f'{{{lo},{hi}}}'
    return f'([A]{quant})' if option else f'((?:-*A){quant}-*)'


def match_argument(action, arg_strings_pattern):
    # (unchanged)
    nargs_pattern = get_nargs_pattern(action)
    match = re.match(nargs_pattern, arg_strings_pattern)
    if match is None:
        nargs_errors = {
            None: _('expected one argument'),
            OPTIONAL: _('expected at most one argument'),
            ONE_OR_MORE: _('expected at least one argument'),
        }
        msg = nargs_errors.get(action.nargs)
        if msg is None:
            msg = ngettext('expected %s argument',
                           'expected %s arguments',
                           action.nargs) % action.nargs
        raise ArgumentError(action, msg)
    return len(match.group(1))


def match_arguments_partial(actions, arg_strings_pattern):
    # (unchanged)
    for i in range(len(actions), 0, -1):
        pattern = ''.join(get_nargs_pattern(a) for a in actions[:i])
        match = re.match(pattern, arg_strings_pattern)
        if match is not None:
            result = [len(s) for s in match.groups()]
            if (match.end() < len(arg_strings_pattern)
                    and arg_strings_pattern[match.end()] == 'O'):
                while result and not result[-1]:
                    del result[-1]
            return result
    return []


def get_value(action, arg_string):
    # (unchanged)
    type_func = getattr(action, '_type_func', None)
    if type_func is None:
        type_func = str if action.type is None else action.type
    if not callable(type_func):
        raise TypeError(f'{type_func!r} is not callable')
    try:
        return type_func(arg_string)
    except ArgumentTypeError as err:
        raise ArgumentError(action, str(err))
    except (TypeError, ValueError):
        name = getattr(action.type, '__name__', repr(action.type))
        raise ArgumentError(action,
                            f'invalid {name} value: {arg_string!r}')


def check_value(action, value, *, suggest=True):
    # (unchanged)
    if action.choices is None:
        return
    choices = action.choices
    if isinstance(choices, str):
        choices = iter(choices)
    if value not in choices:
        shown = ', '.join(repr(str(c)) for c in action.choices)
        msg = f'invalid choice: {str(value)!r} (choose from {shown})'
        if (suggest and isinstance(value, str)
                and all(isinstance(c, str) for c in action.choices)):
            import difflib
            close = difflib.get_close_matches(value, action.choices, 1)
            if close:
                msg = (f'invalid choice: {str(value)!r}, maybe you meant '
                       f'{close[0]!r}? (choose from {shown})')
        raise ArgumentError(action, msg)


def get_values(action, arg_strings, *, suggest=True):
    # Same logic as CPython 3.15's ArgumentParser._get_values.
    # optional argument produces a default when not present
    if not arg_strings and action.nargs == OPTIONAL:
        if action.option_strings:
            value = action.const
        else:
            value = action.default
        if isinstance(value, str) and value is not SUPPRESS:
            value = get_value(action, value)

    # when nargs='*' on a positional, if there were no command-line args,
    # use the default if it is anything other than None
    elif (not arg_strings and action.nargs == ZERO_OR_MORE
            and not action.option_strings):
        if action.default is not None:
            value = action.default
        else:
            value = []

    # single argument or optional argument produces a single value
    elif len(arg_strings) == 1 and action.nargs in [None, OPTIONAL]:
        arg_string, = arg_strings
        value = get_value(action, arg_string)
        check_value(action, value, suggest=suggest)

    # REMAINDER arguments convert all values, checking none
    elif action.nargs == REMAINDER:
        value = [get_value(action, v) for v in arg_strings]

    # PARSER arguments convert all values, but check only the first
    elif action.nargs == PARSER:
        value = [get_value(action, v) for v in arg_strings]
        check_value(action, value[0], suggest=suggest)

    # SUPPRESS argument does not put anything in the namespace
    elif action.nargs == SUPPRESS:
        value = SUPPRESS

    # all other types of nargs produce a list
    else:
        value = [get_value(action, v) for v in arg_strings]
        for v in value:
            check_value(action, v, suggest=suggest)

    return value