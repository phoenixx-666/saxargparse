import sys

from ._action import Action, HelpAction, VersionAction
from ._constants import ArgumentError
from ._events import (
    StartEvent, OptionEvent, PositionalEvent, DefaultEvent,
    HelpRequestedEvent, VersionRequestedEvent, ErrorEvent, EndEvent,
)
from ._parser import Parser


# ------------------------------------------------------------- spec kinds
class _Spec:
    def build(self, parser: Parser) -> Action: ...


class _ArgumentSpec(_Spec):
    def __init__(self, args, kwargs):
        self.args, self.kwargs = args, kwargs

    def build(self, parser):
        return parser.add_argument(*self.args, **self.kwargs)


class _HelpSpec(_Spec):
    def __init__(self, option_strings, help_text):
        self.option_strings = option_strings
        self.help_text = help_text

    def build(self, parser):
        return parser.add_action(
            HelpAction(self.option_strings, help=self.help_text))


class _VersionSpec(_Spec):
    def __init__(self, option_strings, version, help_text):
        self.option_strings = option_strings
        self.version = version
        self.help_text = help_text

    def build(self, parser):
        return parser.add_action(
            VersionAction(self.option_strings,
                          version=self.version, help=self.help_text))


# ---------------------------------------------------------------- descriptor
class _ActionMethod:
    def __init__(self, func, specs=None):
        self.func = func
        self.specs: list[_Spec] = specs or []

    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, obj, objtype=None):
        return self.func.__get__(obj, objtype)


def _make_decorator(spec_cls, *args, **kwargs):
    spec = spec_cls(*args, **kwargs)
    def deco(target):
        if isinstance(target, _ActionMethod):
            # Stacked decorator: prepend so list order == source order
            # (top of source renders first).
            target.specs.insert(0, spec)
            return target
        return _ActionMethod(target, [spec])
    return deco


def argument(*args, **kwargs):
    """Declarative add_argument; stackable; one body may back several
    actions."""
    return _make_decorator(_ArgumentSpec, args, kwargs)


def help(*option_strings, help_text=None):
    """Declare a help action. Body (if any) fires on HelpRequestedEvent
    before on_help's default."""
    return _make_decorator(_HelpSpec, option_strings, help_text)


def version(*option_strings, version=None, help_text=None):
    """Declare a version action. version= or handler.VERSION provides the
    string."""
    return _make_decorator(_VersionSpec, option_strings, version, help_text)


def _collect_action_methods(cls):
    seen: set[int] = set()
    out: list[_ActionMethod] = []
    for base in reversed(cls.__mro__):
        for value in vars(base).values():
            if isinstance(value, _ActionMethod) and id(value) not in seen:
                seen.add(id(value))
                out.append(value)
    return out


class SAXHandler:
    """SAX consumer. `self.sink` is the destination for auto-bind (step 3);
    step 1 writes `self.x` in method bodies — `sink is self` by default."""

    PROG: str | None = None
    DESCRIPTION: str | None = None
    EPILOG: str | None = None
    VERSION: str | None = None

    # Policy flags for _walk's auto-add behaviour:
    #   AUTO_HELP = True   → add '-h', '--help' if no @help declared
    #   AUTO_HELP = False  → never auto-add (user is on their own)
    #   VERSION = "x.y.z"  → add '--version' if no @version declared
    AUTO_HELP: bool = True
    EAGER_HELP: bool = True

    def __init__(self, sink=None, parent=None):
        self.parent = parent
        self.sink = sink if sink is not None else self
        self._parser: Parser | None = None
        self._action_methods: dict[Action, object] = {}

    # hooks
    def on_start(self, ev: StartEvent) -> None: ...
    def on_end(self, ev: EndEvent) -> None: ...
    def on_error(self, ev: ErrorEvent) -> None:
        raise ArgumentError(ev.action, ev.message)
    def on_help(self, ev: HelpRequestedEvent) -> None:
        sys.stdout.write(self._parser.format_help())
        raise SystemExit(0)
    def on_version(self, ev: VersionRequestedEvent) -> None:
        sys.stdout.write((ev.version or '') + '\n')
        raise SystemExit(0)

    def _dispatch(self, ev) -> None:
        if isinstance(ev, StartEvent):
            self.on_start(ev); return
        if isinstance(ev, EndEvent):
            self.on_end(ev); return
        if isinstance(ev, ErrorEvent):
            self.on_error(ev); return

        method = self._action_methods.get(ev.action) \
            if hasattr(ev, 'action') else None
        if method is not None:
            method(ev); return

        if isinstance(ev, HelpRequestedEvent):
            self.on_help(ev); return
        if isinstance(ev, VersionRequestedEvent):
            self.on_version(ev); return
        if isinstance(ev, (OptionEvent, PositionalEvent, DefaultEvent)):
            return  # unbound; silently ignored (auto-bind lands in step 3)
        raise TypeError(f'unexpected event {type(ev).__name__}')

    def _compile(self, *, prog=None) -> Parser:
        if self._parser is not None:
            return self._parser
        parser = Parser(
            prog=prog or self.PROG,
            description=self.DESCRIPTION,
            epilog=self.EPILOG,
            # _walk owns help/version lifecycle for handler mode; the
            # raw Parser's auto-add would collide with @help / @version.
            add_help=False,
            eager_help=self.EAGER_HELP,
        )
        _walk(self, parser)
        self._parser = parser
        return parser

    def parse(self, args=None):
        for ev in self._compile().iter_events(args):
            self._dispatch(ev)
        return self.sink

    def main(self, argv=None) -> int:
        try:
            self.parse(argv)
        except SystemExit as e:
            code = e.code
            if code is None:
                return 0
            if isinstance(code, int):
                return code
            return 1                            # string/bool code → failure
        if hasattr(self.sink, '__post_init__'):
            self.sink.__post_init__()
        return 0

def _walk(handler: SAXHandler, parser: Parser) -> None:
    for m in _collect_action_methods(type(handler)):
        bound = m.func.__get__(handler)
        for spec in m.specs:
            action = spec.build(parser)
            handler._action_methods[action] = bound

    # Scan parser._actions (not just what @help/@version built) so a
    # manual `_walk(handler, preconfigured_parser)` doesn't double-add.
    if (handler.AUTO_HELP
            and not any(isinstance(a, HelpAction) for a in parser._actions)):
        parser.add_action(HelpAction(['-h', '--help']))

    if (handler.VERSION
            and not any(isinstance(a, VersionAction) for a in parser._actions)):
        parser.add_action(VersionAction(['--version'], version=handler.VERSION))
