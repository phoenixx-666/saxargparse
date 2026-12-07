# SPDX-License-Identifier: MIT
"""
Minimal stand-in for CPython's ``_colorize`` module, for Python < 3.13.

Only the API consumed by the argparse backport is provided:

    can_colorize(*, file=None) -> bool
    decolor(text) -> str
    get_theme(force_color=False) -> Theme        # Theme.argparse is the sub-theme

The theme mirrors the 3.13+ structure: a top-level object whose
``.argparse`` attribute holds the per-element ANSI color strings. On
Python 3.13+ the stdlib module is preferred if it appears earlier on
``sys.path``; the contract is identical either way.
"""

import os
import re
import sys

__all__ = ["can_colorize", "decolor", "get_theme"]


# ANSI stripping: standard CSI sequences (``\x1b[...m``, ``\x1b[2J``, ...)
# and OSC sequences (``\x1b]...\x07`` and ``\x1b]...\x1b\\``).
_ANSI_CSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_ANSI_OSC_RE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")


def decolor(text):
    """Return *text* with all ANSI escape sequences stripped.

    Mirrors ``_colorize.decolor``. Safe to call on strings that contain
    no escapes (returns the input unchanged).
    """
    return _ANSI_OSC_RE.sub("", _ANSI_CSI_RE.sub("", text))


def can_colorize(*, file=None):
    """Return True if ANSI escapes should be written to *file*.

    Honors the same environment variables as CPython 3.13+:

      * ``PYTHON_COLORS`` -- explicit on/off, highest precedence
      * ``NO_COLOR``      -- disables (https://no-color.org/)
      * ``FORCE_COLOR``   -- enables even for non-TTY streams
      * ``TERM=dumb``     -- disables

    When *file* is None, ``sys.stdout`` is used. Non-TTY streams are
    treated as colorless unless explicitly enabled above.
    """
    if file is None:
        file = sys.stdout

    py_colors = os.environ.get("PYTHON_COLORS")
    if py_colors is not None:
        return py_colors != "0"

    if "NO_COLOR" in os.environ:
        return False

    force = os.environ.get("FORCE_COLOR")
    if force is not None:
        return force != "0"

    if os.environ.get("TERM") == "dumb":
        return False

    try:
        return bool(file.isatty())
    except (AttributeError, ValueError):
        # AttributeError: file has no isatty (e.g. StringIO, None)
        # ValueError: file was already closed
        return False


class _ArgparseTheme:
    """ANSI strings for the argparse sub-theme.

    Every attribute referenced as ``formatter._theme.<name>`` in
    argparse.py must exist here. Values are plain strings; argparse
    splices them into f-strings and measures width via ``decolor``.
    """

    reset                = "\x1b[0m"

    # Usage block
    usage                = "\x1b[1;36m"   # bold cyan
    prog                 = "\x1b[1;32m"   # bold green
    prog_extra           = "\x1b[32m"     # green

    # Section headings ("options:", "positional arguments:")
    heading              = "\x1b[1;33m"   # bold yellow

    # Diagnostics (used by ArgumentParser.error / _warning)
    error                = "\x1b[1;31m"   # bold red
    message              = "\x1b[31m"     # red
    warning              = "\x1b[1;33m"   # bold yellow

    # Per-action help (left column, metavars, default suffix)
    action               = "\x1b[36m"     # cyan
    long_option          = "\x1b[36m"
    short_option         = "\x1b[36m"
    label                = "\x1b[36m"
    default              = "\x1b[2m"      # dim

    # Usage summary (the bits inside ``usage:``)
    summary_action       = "\x1b[36m"
    summary_long_option  = "\x1b[36m"
    summary_short_option = "\x1b[36m"
    summary_label        = "\x1b[36m"

    # %-interpolated values in help strings
    interpolated_value   = "\x1b[35m"     # magenta


class _ColorlessTheme:
    """A theme whose every public attribute is the empty string."""

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return ""


class Theme:
    """Top-level theme object, mirroring ``_colorize.Theme``.

    Only ``.argparse`` is populated; that is the only sub-theme
    argparse consumes.
    """

    def __init__(self, argparse_theme=None):
        self.argparse = argparse_theme if argparse_theme is not None else _ArgparseTheme()


_colorless_theme = Theme(_ColorlessTheme())


def get_theme(force_color=False):
    """Return a theme object with a colored ``.argparse`` sub-namespace.

    With ``force_color=True`` colors are returned unconditionally;
    argparse calls it that way only after an explicit
    ``can_colorize()`` check, so the two stay consistent.
    """
    if force_color or can_colorize():
        return Theme()
    return _colorless_theme
