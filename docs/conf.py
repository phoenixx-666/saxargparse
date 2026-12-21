"""Sphinx configuration for saxargparse."""
import os
from importlib.metadata import version as _version

project = 'saxargparse'
author = 'phoenixx-666'
copyright = '2026, phoenixx-666'
release = _version('saxargparse')

extensions = [
    'sphinx.ext.autodoc',
    'sphinx.ext.napoleon',  # Google-style "Args:" / "Returns:" sections
    'myst_parser',          # Markdown pages
    'sphinx.ext.intersphinx',
]

# Link standard-library types (for example collections.abc.Callable in a
# signature). This fetches objects.inv from docs.python.org at build time;
# to build offline, point SAXARGPARSE_PYTHON_INV at a local copy of it.
intersphinx_mapping = {
    'python': ('https://docs.python.org/3', os.environ.get('SAXARGPARSE_PYTHON_INV')),
}

# Every cross-reference must resolve: with -W, a docstring that points at
# something undocumented fails the build instead of silently losing its link.
nitpicky = True

myst_heading_anchors = 3
autodoc_member_order = 'bysource'
autodoc_default_options = {'show-inheritance': True}

exclude_patterns = ['_build']
html_theme = 'furo'
html_title = f'saxargparse {release}'
