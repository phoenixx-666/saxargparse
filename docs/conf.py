"""Sphinx configuration for saxargparse."""
from importlib.metadata import version as _version

project = 'saxargparse'
author = 'phoenixx-666'
copyright = '2026, phoenixx-666'
release = _version('saxargparse')

extensions = [
    'sphinx.ext.autodoc',
    'sphinx.ext.napoleon',  # Google-style "Args:" / "Returns:" sections
    'myst_parser',          # Markdown pages
]

myst_heading_anchors = 3
autodoc_member_order = 'bysource'
autodoc_default_options = {'show-inheritance': True}

exclude_patterns = ['_build']
html_theme = 'furo'
html_title = f'saxargparse {release}'
