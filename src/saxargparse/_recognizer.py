"""Recognizer primitives copied from CPython's Lib/argparse.py (PSF-2.0).

Only the parts required for token classification, nargs matching, value
conversion and choice validation are retained. No argparse Action
subclasses; no registry; no Namespace mutation.

Do not reformat this file — the point of the verbatim copy is that
`diff` against upstream `argparse.py` stays tiny.
"""

import re
from gettext import gettext as _, ngettext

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
    type_func = action.type or str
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


def get_values(action, arg_strings):
    # — verbatim from ._get_values; the OPTIONAL branch is unreachable now
    #   (make_action rejects OPTIONAL), but kept as a defensive copy so a
    #   future re-introduction of '?' is a one-line change.
    if not arg_strings and action.nargs == OPTIONAL:
        value = (getattr(action, 'const', None)
                 if action.option_strings else action.default)
        if isinstance(value, str) and value is not SUPPRESS:
            value = get_value(action, value)
        return value
    if (not arg_strings and action.nargs == ZERO_OR_MORE
            and not action.option_strings):
        return action.default if action.default is not None else []
    if len(arg_strings) == 1 and action.nargs in (None, OPTIONAL):
        arg_string, = arg_strings
        v = get_value(action, arg_string)
        check_value(action, v)
        return v
    if action.nargs == REMAINDER:
        return [get_value(action, v) for v in arg_strings]
    if action.nargs == PARSER:
        v = [get_value(action, s) for s in arg_strings]
        check_value(action, v[0])
        return v
    if action.nargs == SUPPRESS:
        return SUPPRESS
    v = [get_value(action, s) for s in arg_strings]
    for item in v:
        check_value(action, item)
    return v
