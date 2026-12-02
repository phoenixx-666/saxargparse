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
    def build(self, parser: Parser, group: str | None = None) -> Action: ...


class _ArgumentSpec(_Spec):
    def __init__(self, args, kwargs):
        self.args, self.kwargs = args, kwargs

    def build(self, parser, group=None):
        return parser.add_argument(*self.args, _group=group, **self.kwargs)


class _HelpSpec(_Spec):
    def __init__(self, option_strings, help_text):
        self.option_strings = option_strings
        self.help_text = help_text

    def build(self, parser, group=None):
        if group is not None:
            raise ValueError('@help cannot be used inside an arg group')
        return parser.add_action(
            HelpAction(self.option_strings, help=self.help_text))


class _VersionSpec(_Spec):
    def __init__(self, option_strings, version, help_text):
        self.option_strings = option_strings
        self.version = version
        self.help_text = help_text

    def build(self, parser, group=None):
        if group is not None:
            raise ValueError('@version cannot be used inside an arg group')
        return parser.add_action(
            VersionAction(self.option_strings,
                          version=self.version, help=self.help_text))


class _ArgGroupSpec:
    def __init__(self, name, *, id=None, title=None, description=None):
        if name is None:
            raise ValueError('arg_group requires a name')
        self.name = name
        self.id = id if id is not None else name
        self.title = title            # None → falls back to name at creation
        self.description = description


# ---------------------------------------------------------------- descriptor
class _ActionMethod:
    def __init__(self, func, specs=None):
        self.func = func
        self.specs: list[_Spec] = specs or []
        self.owner = None
        self.name = None
        self.tagged_group: _ArgGroupSpec | None = None
        self.begin_group: _ArgGroupSpec | None = None
        self.end_group: bool = False

    def __set_name__(self, owner, name):
        self.owner = owner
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


def _apply_arg_group_tag(target, spec):
    if isinstance(target, _ActionMethod):
        if target.tagged_group is not None:
            raise ValueError(
                f'{target.func.__qualname__}: @arg_group specified twice')
        if target.begin_group is not None or target.end_group:
            raise ValueError(
                f'{target.func.__qualname__}: @arg_group cannot coexist '
                f'with @arg_group.begin/end on the same method')
        target.tagged_group = spec
        return target
    m = _ActionMethod(target)
    m.tagged_group = spec
    return m


class _ArgGroupNamespace:
    """Namespace for @arg_group decorators.

    Three entry points:

        @arg_group(name, ...)         — tag the decorated action into a group
        @arg_group.begin(name, ...)   — open a bracket; subsequent actions join
        @arg_group.end()              — close the current bracket
    """

    __name__ = 'arg_group'

    def __call__(self, name, *, id=None, title=None, description=None):
        spec = _ArgGroupSpec(name, id=id, title=title, description=description)
        def deco(target):
            return _apply_arg_group_tag(target, spec)
        return deco

    def begin(self, name, *, id=None, title=None, description=None):
        spec = _ArgGroupSpec(name, id=id, title=title, description=description)
        def deco(target):
            if not isinstance(target, _ActionMethod):
                raise TypeError(
                    '@arg_group.begin must stack above @argument / @positional')
            if target.begin_group is not None:
                raise ValueError(
                    f'{target.func.__qualname__}: '
                    f'@arg_group.begin specified twice')
            if target.tagged_group is not None or target.end_group:
                raise ValueError(
                    f'{target.func.__qualname__}: @arg_group.begin cannot '
                    f'coexist with @arg_group / @arg_group.end on the same '
                    f'method')
            target.begin_group = spec
            return target
        return deco

    def end(self):
        def deco(target):
            if not isinstance(target, _ActionMethod):
                raise TypeError(
                    '@arg_group.end must stack above @argument / @positional')
            if target.end_group:
                raise ValueError(
                    f'{target.func.__qualname__}: '
                    f'@arg_group.end specified twice')
            if target.tagged_group is not None or target.begin_group is not None:
                raise ValueError(
                    f'{target.func.__qualname__}: @arg_group.end cannot '
                    f'coexist with @arg_group / @arg_group.begin on the same '
                    f'method')
            target.end_group = True
            return target
        return deco


arg_group = _ArgGroupNamespace()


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

    # ---- Auto-help / auto-version (first, argparse order)
    has_user_help = any(
        isinstance(spec, _HelpSpec)
        for m in methods for spec in m.specs
    )
    has_user_version = any(
        isinstance(spec, _VersionSpec)
        for m in methods for spec in m.specs
    )
    if handler.AUTO_HELP and not has_user_help:
        parser.add_action(HelpAction(['-h', '--help']))
    if handler.VERSION and not has_user_version:
        parser.add_action(VersionAction(['--version'],
                                        version=handler.VERSION))

    # ---- Pass 1: resolve group definitions + per-method membership
    defs: dict[str, _ArgGroupSpec] = {}
    modes: dict[str, str] = {}                 # id -> 'tag' | 'begin'
    membership: dict[int, str | None] = {}     # id(_ActionMethod) -> group id
    name_to_id: dict[str, str] = {}

    def resolve(spec: _ArgGroupSpec, mode: str) -> str:
        """Returns the resolved group id. Creates the spec-def if new."""
        # 1) id lookup
        if spec.id in defs:
            existing = defs[spec.id]
        # 2) name lookup
        elif spec.name in name_to_id:
            existing = defs[name_to_id[spec.name]]
        else:
            # new group
            defs[spec.id] = spec
            modes[spec.id] = mode
            name_to_id[spec.name] = spec.id
            return spec.id

        # existing group: validate mode + title/description consistency
        if modes[existing.id] == 'tag' and mode == 'begin':
            raise ValueError(
                f'arg group {existing.id!r} was created via @arg_group.'
                f'{modes[existing.id]}; cannot be used via @arg_group.{mode}')
        if spec.name != existing.name and spec.name != spec.id:
            raise ValueError(
                f'arg group {existing.id!r}: conflicting names '
                f'({existing.name!r} vs {spec.name!r})')
        if spec.title is not None and spec.title != existing.title:
            if existing.title != existing.name:
                raise ValueError(
                    f'arg group {existing.id!r}: conflicting titles '
                    f'({existing.title!r} vs {spec.title!r})')
            existing.title = spec.title
        if spec.description is not None:
            if existing.description is None:
                existing.description = spec.description
            elif existing.description != spec.description:
                raise ValueError(
                    f'arg group {existing.id!r}: conflicting descriptions '
                    f'({existing.description!r} vs {spec.description!r})')
        return existing.id

    current: str | None = None
    current_owner = None
    last_owner = None

    for m in methods:
        # class boundary auto-closes any open bracket
        if last_owner is not None and m.owner is not last_owner:
            current = None
            current_owner = None
        last_owner = m.owner

        if m.begin_group is not None:
            gid = resolve(m.begin_group, 'begin')
            current = gid
            current_owner = m.owner

        if m.tagged_group is not None:
            if current is not None:
                raise ValueError(
                    f'{m.func.__qualname__}: @arg_group cannot be used '
                    f'inside an open @arg_group.begin span')
            gid = resolve(m.tagged_group, 'tag')
            membership[id(m)] = gid
        elif current is not None:
            membership[id(m)] = current
        else:
            membership[id(m)] = None

        if m.end_group:
            if current is None:
                raise ValueError(
                    f'{m.func.__qualname__}: @arg_group.end with no '
                    f'matching @arg_group.begin')
            current = None
            current_owner = None

    if current is not None:
        if current_owner is not type(handler):
            # bracket was opened in a base class; class boundary
            # closes it (semantically identical to the mid-loop close)
            pass
        else:
            raise ValueError(
                f'unclosed @arg_group.begin({current!r}): add '
                f'@arg_group.end() or let the class boundary close it')

    # ---- Pass 2: create groups in the parser (first-appearance order)
    for gid, spec in defs.items():
        parser.add_arg_group(
            id=gid,
            name=spec.name if spec.name != gid else None,
            title=spec.title,
            description=spec.description,
        )

    # ---- Pass 3: register actions, routed to their group
    for m in methods:
        bound = m.func.__get__(handler)
        gid = membership[id(m)]
        for spec in m.specs:
            action = spec.build(parser, group=gid)
            handler._action_methods[action] = bound
