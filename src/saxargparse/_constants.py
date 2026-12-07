# SPDX-License-Identifier: PSF-2.0
# Copyright (c) 2001 Python Software Foundation; All Rights Reserved
# Adapted from CPython Lib/argparse.py — see NOTICE for changes.
#
# Constants and utility classes copied or adapted from CPython's argparse.
# The PSF-2.0-licensed content lives in _get_action_name, ArgumentError,
# ArgumentTypeError, Namespace, and _prog_name.

from gettext import gettext as _

SUPPRESS = '==SUPPRESS=='
OPTIONAL = '?'
ZERO_OR_MORE = '*'
ONE_OR_MORE = '+'
PARSER = 'A...'
REMAINDER = '...'


def _get_action_name(argument):
    if argument is None:
        return None
    if argument.option_strings:
        return '/'.join(argument.option_strings)
    if argument.metavar not in (None, SUPPRESS):
        metavar = argument.metavar
        if not isinstance(metavar, tuple):
            return metavar
        if argument.nargs == ZERO_OR_MORE and len(metavar) == 2:
            return '%s[, %s]' % metavar
        if argument.nargs == ONE_OR_MORE:
            return '%s[, %s]' % metavar
        return ', '.join(metavar)
    if argument.dest not in (None, SUPPRESS):
        return argument.dest
    if argument.choices:
        return '{%s}' % ','.join(map(str, argument.choices))
    return None


class ArgumentError(Exception):
    def __init__(self, argument, message):
        self.argument_name = _get_action_name(argument)
        self.message = message

    def __str__(self):
        if self.argument_name is None:
            fmt = '%(message)s'
        else:
            fmt = _('argument %(argument_name)s: %(message)s')
        return fmt % dict(message=self.message,
                          argument_name=self.argument_name)


class ArgumentTypeError(Exception):
    pass


class Namespace:
    def __init__(self, **kwargs):
        for name in kwargs:
            setattr(self, name, kwargs[name])

    def __eq__(self, other):
        if not isinstance(other, Namespace):
            return NotImplemented
        return vars(self) == vars(other)

    def __contains__(self, key):
        return key in self.__dict__

    def __repr__(self):
        items = ', '.join(f'{k}={v!r}' for k, v in vars(self).items())
        return f'Namespace({items})'


def _prog_name(prog=None):
    import os, sys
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
