import sys

from ._action import Action, HelpAction, VersionAction
from ._constants import ArgumentError
from ._events import (
    StartEvent, OptionEvent, PositionalEvent, DefaultEvent,
    HelpRequestedEvent, VersionRequestedEvent,
    ErrorEvent, AmbiguousOptionEvent, WrongArgCountEvent,
    InvalidValueEvent, DuplicateEvent, NoMatchEvent, AtFileErrorEvent,
    RequiredMissingEvent, WarningEvent,
    UnknownOptionEvent, UnknownPositionalEvent, EndEvent,
)
from ._formatter import HelpFormatter
from ._parser import Parser


_ERROR_HOOKS = (
    (AmbiguousOptionEvent,   'on_ambiguous_option'),
    (WrongArgCountEvent,     'on_wrong_arg_count'),
    (InvalidValueEvent,      'on_invalid_value'),
    (DuplicateEvent,         'on_duplicate'),
    (NoMatchEvent,           'on_no_match'),
    (AtFileErrorEvent,       'on_at_file_error'),
    (RequiredMissingEvent,   'on_required_missing'),
)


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
            target.specs.insert(0, spec)   # stacked: top of source renders first
            return target
        return _ActionMethod(target, [spec])
    return deco


def argument(*args, **kwargs):
    return _make_decorator(_ArgumentSpec, args, kwargs)


def help(*option_strings, help_text=None):
    return _make_decorator(_HelpSpec, option_strings, help_text)


def version(*option_strings, version=None, help_text=None):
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
    PROG: str | None = None
    DESCRIPTION: str | None = None
    EPILOG: str | None = None
    VERSION: str | None = None
    USAGE: str | None = None
    FORMATTER: type[HelpFormatter] | None = None
    COLOR: bool = True
    AUTO_HELP: bool = True
    EAGER_HELP: bool = True

    def __init__(self, sink=None, parent=None):
        self.parent = parent
        self.sink = sink if sink is not None else self
        self._parser: Parser | None = None
        self._action_methods: dict[Action, object] = {}

    # ---- lifecycle hooks --------------------------------------------------
    def on_start(self, ev: StartEvent) -> None: ...
    def on_end(self, ev: EndEvent) -> None: ...

    def on_help(self, ev: HelpRequestedEvent) -> None:
        sys.stdout.write(self._parser.format_help())
        raise SystemExit(0)

    def on_version(self, ev: VersionRequestedEvent) -> None:
        sys.stdout.write((ev.version or '') + '\n')
        raise SystemExit(0)

    def on_default(self, ev: DefaultEvent) -> None:
        # Defaults do NOT dispatch to action methods; override here to see them.
        pass

    # ---- error hooks ------------------------------------------------------
    # Base hook — the fallback for every ErrorEvent subclass. Raises by
    # default, matching argparse.
    def on_error(self, ev: ErrorEvent) -> None:
        raise ArgumentError(ev.action, ev.message)

    # Per-subclass hooks. All default to on_error; override one to handle
    # only that kind without touching the rest.
    def on_ambiguous_option(self, ev: AmbiguousOptionEvent) -> None:
        self.on_error(ev)

    def on_wrong_arg_count(self, ev: WrongArgCountEvent) -> None:
        self.on_error(ev)

    def on_invalid_value(self, ev: InvalidValueEvent) -> None:
        self.on_error(ev)

    def on_duplicate(self, ev: DuplicateEvent) -> None:
        self.on_error(ev)

    def on_no_match(self, ev: NoMatchEvent) -> None:
        self.on_error(ev)

    def on_at_file_error(self, ev: AtFileErrorEvent) -> None:
        self.on_error(ev)

    def on_required_missing(self, ev: RequiredMissingEvent) -> None:
        self.on_error(ev)

    def on_warning(self, ev: WarningEvent) -> None:
        sys.stderr.write(f'{self._parser.prog}: warning: {ev.message}\n')

    # ---- unknown-token hooks --------------------------------------------
    # These fire for tokens that go into `extras`. Non-fatal by default;
    # raise here if you want strictness.
    def on_unknown_option(self, ev: UnknownOptionEvent) -> None:
        pass

    def on_unknown_positional(self, ev: UnknownPositionalEvent) -> None:
        pass

    # ---- dispatch ---------------------------------------------------------
    def _dispatch(self, ev) -> None:
        # unknown notifications (not ErrorEvent)
        if isinstance(ev, UnknownOptionEvent):
            return self.on_unknown_option(ev)
        if isinstance(ev, UnknownPositionalEvent):
            return self.on_unknown_positional(ev)
        if isinstance(ev, WarningEvent):
            return self.on_warning(ev)

        # errors: specific hook first, then on_error fallback
        if isinstance(ev, ErrorEvent):
            for cls, hook_name in _ERROR_HOOKS:
                if isinstance(ev, cls):
                    return getattr(self, hook_name)(ev)
            return self.on_error(ev)

        # lifecycle
        if isinstance(ev, StartEvent):
            return self.on_start(ev)
        if isinstance(ev, EndEvent):
            return self.on_end(ev)

        # defaults: dedicated hook (NOT action methods)
        if isinstance(ev, DefaultEvent):
            return self.on_default(ev)

        # help / version: user-declared @help/@version method first, then hook
        if isinstance(ev, (HelpRequestedEvent, VersionRequestedEvent)):
            method = self._action_methods.get(ev.action)
            if method is not None:
                return method(ev)
            if isinstance(ev, HelpRequestedEvent):
                return self.on_help(ev)
            return self.on_version(ev)

        # action events: method body if declared, else no-op
        if isinstance(ev, (OptionEvent, PositionalEvent)):
            method = self._action_methods.get(ev.action)
            if method is not None:
                method(ev)
            return

        raise TypeError(f'unexpected event {type(ev).__name__}')

    # ---- convenience ------------------------------------------------------
    def _compile(self, *, prog=None) -> Parser:
        if self._parser is not None:
            return self._parser
        parser = Parser(
            prog=prog or self.PROG,
            usage=self.USAGE,
            description=self.DESCRIPTION,
            epilog=self.EPILOG,
            add_help=False,
            eager_help=self.EAGER_HELP,
            formatter_class=self.FORMATTER or HelpFormatter,
            color=self.COLOR,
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
            return 1
        if hasattr(self.sink, '__post_init__'):
            self.sink.__post_init__()
        return 0


def _walk(handler: SAXHandler, parser: Parser) -> None:
    methods = _collect_action_methods(type(handler))

    # Pre-scan: does the user declare their own help / version?
    has_user_help = any(
        isinstance(spec, _HelpSpec)
        for m in methods for spec in m.specs
    )
    has_user_version = any(
        isinstance(spec, _VersionSpec)
        for m in methods for spec in m.specs
    )

    # Auto-add help / version FIRST (argparse convention: -h first)
    if handler.AUTO_HELP and not has_user_help:
        parser.add_action(HelpAction(['-h', '--help']))
    if handler.VERSION and not has_user_version:
        parser.add_action(VersionAction(['--version'],
                                        version=handler.VERSION))

    # User actions, in class-body order
    for m in methods:
        bound = m.func.__get__(handler)
        for spec in m.specs:
            action = spec.build(parser)
            handler._action_methods[action] = bound
