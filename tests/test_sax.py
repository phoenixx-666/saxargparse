"""Consistency tests for the declarative decorators."""

import inspect

from saxargparse import make_action
from saxargparse._sax import argument


def test_argument_signature_matches_make_action():
    """Every kwarg in make_action is a named param on @argument."""
    factory_kw = {
        p.name for p in inspect.signature(make_action).parameters.values()
        if p.kind == inspect.Parameter.KEYWORD_ONLY
        and p.name != 'option_strings'
    }
    decorator_kw = {
        p.name for p in inspect.signature(argument).parameters.values()
        if p.kind == inspect.Parameter.KEYWORD_ONLY
    }
    assert decorator_kw == factory_kw, (
        f'missing on @argument: {factory_kw - decorator_kw}; '
        f'extra on @argument: {decorator_kw - factory_kw}'
    )
