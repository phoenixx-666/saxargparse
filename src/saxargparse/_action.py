# SPDX-License-Identifier: MIT
from collections.abc import Callable
from dataclasses import dataclass, field
from gettext import gettext as _
from typing import Any

from ._constants import SUPPRESS
from ._recognizer import _nargs_bounds


@dataclass(eq=False)
class Action:
    option_strings: list[str] = field(default_factory=list)
    dest: str = ''
    nargs: str | int | None = None
    default: Any = None
    type: Callable[[str], Any] | None = None
    choices: Any = None
    required: bool = False
    help: str | None = None
    metavar: Any = None
    deprecated: bool = False
    single: bool = False

    def format_usage(self) -> str:
        return self.option_strings[0]


class HelpAction(Action):
    def __init__(self, option_strings, *, help=None):
        super().__init__(
            option_strings=list(option_strings),
            dest=SUPPRESS, nargs=0, default=SUPPRESS,
            help=help or _('show this help message and exit'),
        )


class VersionAction(Action):
    def __init__(self, option_strings, *, version=None, help=None):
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
    # flag=True is pure sugar for nargs=0
    if flag:
        if nargs is not None:
            raise ValueError('flag=True and nargs= are mutually exclusive')
        nargs = 0

    # validate nargs shape eagerly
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
