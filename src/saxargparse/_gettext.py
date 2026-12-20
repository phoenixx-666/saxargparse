# SPDX-License-Identifier: MIT
"""``ngettext`` that tolerates non-integer counts.

``_recognizer`` (adapted from CPython) formats "expected N arguments" with
``ngettext(..., action.nargs)``. In CPython ``nargs`` is an ``int`` there, but
saxargparse also accepts range specs such as ``'2+'`` and ``'2-4'``, which are
strings. :mod:`gettext` deprecates non-integer counts (a warning since Python
3.13, and a ``TypeError`` whenever a translation catalog is active), so a
range spec is mapped to a count that selects the plural form, which is what
it always means.
"""
from gettext import ngettext as _ngettext


def ngettext(msgid1: str, msgid2: str, n: object) -> str:
    """Like :func:`gettext.ngettext`, but a non-integer ``n`` selects the plural."""
    return _ngettext(msgid1, msgid2, n if isinstance(n, int) else 2)
