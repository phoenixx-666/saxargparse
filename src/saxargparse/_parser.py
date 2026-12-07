# SPDX-License-Identifier: MIT
from dataclasses import dataclass, field
import re
import sys

from ._constants import (
    SUPPRESS, OPTIONAL, ZERO_OR_MORE, ONE_OR_MORE, PARSER, REMAINDER,
    ArgumentError, Namespace, _prog_name, _get_action_name,
)
from ._action import Action, HelpAction, VersionAction, make_action
from ._events import (
    StartEvent, OptionEvent, PositionalEvent, DefaultEvent,
    HelpRequestedEvent, VersionRequestedEvent,
    ErrorEvent, AmbiguousOptionEvent, WrongArgCountEvent,
    InvalidValueEvent, DuplicateEvent, NoMatchEvent, AtFileErrorEvent,
    RequiredMissingEvent, MutexViolationEvent, MutexRequiredEvent,
    SubparserStartEvent, SubparserEndEvent, SubparserUnknownEvent,
    WarningEvent,
    UnknownOptionEvent, UnknownPositionalEvent, EndEvent,
)
from ._formatter import HelpFormatter
from ._recognizer import (
    _nargs_bounds, get_values, match_argument, match_arguments_partial,
    get_value,
)


@dataclass
class ArgGroup:
    id: str
    name: str
    title: str
    description: str | None = None
    actions: list['Action'] = field(default_factory=list)


@dataclass
class MutexGroup:
    id: str
    name: str | None
    required: bool
    arg_group_id: str | None = None
    actions: list['Action'] = field(default_factory=list)

    @property
    def _group_actions(self) -> list['Action']:
        return self.actions


class SubParsersAction(Action):
    """Positional action dispatching to a child Parser by name."""

    class _ChoicesPseudoAction(Action):
        def __init__(self, name, aliases, help):
            metavar = name
            if aliases:
                metavar += ' (%s)' % ', '.join(aliases)
            super().__init__(
                option_strings=[],
                dest=name,
                help=help,
                metavar=metavar,
            )

    def __init__(self, *, dest=SUPPRESS, required=False,
                 metavar=None, help=None):
        self._parsers: dict[str, 'Parser'] = {}
        self._canonical_of: dict[str, str] = {}
        self._canonical_names: list[str] = []
        self._explicit_metavar = metavar
        self._subactions: list[SubParsersAction._ChoicesPseudoAction] = []
        super().__init__(
            option_strings=[],
            dest=dest,
            nargs=PARSER,
            required=required,
            metavar=metavar,
            help=help,
        )

    def add_parser(self, name, child_parser, *, aliases=(),
                   help=None, deprecated=False):
        if name in self._parsers:
            raise ValueError(f'duplicate subparser {name!r}')
        for alias in aliases:
            if alias in self._parsers:
                raise ValueError(f'duplicate subparser alias {alias!r}')
        self._parsers[name] = child_parser
        self._canonical_of[name] = name
        for alias in aliases:
            self._parsers[alias] = child_parser
            self._canonical_of[alias] = name
        self._canonical_names.append(name)
        if help is not None:
            self._subactions.append(
                self._ChoicesPseudoAction(name, aliases, help))
        if self._explicit_metavar is None:
            self.metavar = '{%s}' % ','.join(self._canonical_names)

    def _get_subactions(self):
        return self._subactions


class Parser:
    def __init__(self, prog=None, *, usage=None, description=None,
                 epilog=None, prefix_chars='-', fromfile_prefix_chars=None,
                 argument_default=None, allow_abbrev=True,
                 add_help=True, eager_help=True,
                 formatter_class=HelpFormatter,
                 color=True):
        self.prog = prog or _prog_name()
        self.usage = usage
        self.description = description
        self.epilog = epilog
        self.prefix_chars = prefix_chars
        self.fromfile_prefix_chars = fromfile_prefix_chars
        self.argument_default = argument_default
        self.allow_abbrev = allow_abbrev
        self.add_help = add_help
        self.eager_help = eager_help
        self.formatter_class = formatter_class
        self.color = color

        self._actions: list[Action] = []
        self._option_string_actions: dict[str, list[Action]] = {}
        self._defaults: dict[str, object] = {}
        self._negative_number_matcher = re.compile(r'-\.?\d')
        self._has_negative_number_optionals: list[bool] = []

        self._arg_groups: dict[str, ArgGroup] = {
            '__positionals__': ArgGroup(
                id='__positionals__', name='positional arguments',
                title='positional arguments'),
            '__options__': ArgGroup(
                id='__options__', name='options', title='options'),
        }
        self._arg_group_name_index: dict[str, str] = {}   # name -> id (user groups only)
        self._arg_group_order: list[str] = ['__positionals__', '__options__']
        self._mutex_groups: dict[str, MutexGroup] = {}
        self._subparsers_action: SubParsersAction | None = None

        if add_help:
            self.add_action(HelpAction(['-h', '--help']))

    # ---------------------------------------------------------------- add
    def add_argument(self, *args, _group=None, _mutex=None, **kwargs) -> Action:
        if 'action' in kwargs:
            raise TypeError(
                "'action=' is not supported: one value kind. For flags "
                "use flag=True; for repeats write the handler body "
                "(or single=True to forbid repeats)."
            )
        if 'const' in kwargs:
            raise TypeError(
                "'const=' is not supported: use flag=True for the zero-arg "
                "form and a second @argument for the value form."
            )
        chars = self.prefix_chars
        if not args or len(args) == 1 and args[0][0] not in chars:
            if args and 'dest' in kwargs:
                raise TypeError('dest supplied twice for positional, '
                                'did you mean metavar?')
            kwargs = self._get_positional_kwargs(*args, **kwargs)
        else:
            kwargs = self._get_optional_kwargs(*args, **kwargs)

        if 'default' not in kwargs:
            dest = kwargs['dest']
            if dest in self._defaults:
                kwargs['default'] = self._defaults[dest]
            elif self.argument_default is not None:
                kwargs['default'] = self.argument_default

        return self.add_action(make_action(**kwargs), group=_group, mutex=_mutex)

    def add_action(self, action: Action, *, group: str | None = None,
                   mutex: str | None = None) -> Action:
        if not action.option_strings and action.nargs == 0:
            raise ValueError('nargs=0 / flag=True is invalid for '
                             'positional arguments')
        self._actions.append(action)
        for opt in action.option_strings:
            bucket = self._option_string_actions.setdefault(opt, [])
            for other in bucket:
                if _nargs_bounds(action.nargs) == _nargs_bounds(other.nargs):
                    raise ArgumentError(
                        action,
                        f'conflicting option string: {opt} '
                        f'(same nargs as {_get_action_name(other)})',
                    )
            bucket.append(action)
        for opt in action.option_strings:
            if self._negative_number_matcher.match(opt):
                if not self._has_negative_number_optionals:
                    self._has_negative_number_optionals.append(True)
        if group is None:
            key = '__options__' if action.option_strings else '__positionals__'
        else:
            if group not in self._arg_groups:
                raise ValueError(f'unknown arg group id {group!r}')
            key = group
        self._arg_groups[key].actions.append(action)
        if mutex is not None:
            mg = self._mutex_groups.get(mutex)
            if mg is None:
                raise ValueError(f'unknown mutex group id {mutex!r}')
            mg.actions.append(action)
        return action

    def add_arg_group(self, *, id, name=None, title=None,
                      description=None) -> ArgGroup:
        if not id:
            raise ValueError('arg group id is required')
        if id in self._arg_groups:
            raise ValueError(f'duplicate arg group id {id!r}')
        if id.startswith('__') and id.endswith('__'):
            raise ValueError(
                'arg group ids starting and ending with __ are reserved')
        if name is not None and name in self._arg_group_name_index:
            raise ValueError(f'duplicate arg group name {name!r}')
        group = ArgGroup(
            id=id,
            name=name if name is not None else id,
            title=title if title is not None else (name if name is not None else id),
            description=description,
        )
        self._arg_groups[id] = group
        if name is not None:
            self._arg_group_name_index[name] = id
        self._arg_group_order.append(id)
        return group

    def add_mutex_group(self, *, id, name=None, required=False,
                        arg_group_id=None) -> MutexGroup:
        if not id:
            raise ValueError('mutex group id is required')
        if id in self._mutex_groups:
            raise ValueError(f'duplicate mutex group id {id!r}')
        if arg_group_id is not None and arg_group_id not in self._arg_groups:
            raise ValueError(
                f'unknown arg group id {arg_group_id!r} for mutex group')
        mg = MutexGroup(
            id=id, name=name, required=required,
            arg_group_id=arg_group_id,
        )
        self._mutex_groups[id] = mg
        return mg

    def add_subparsers(self, *, dest=SUPPRESS, required=False,
                       title=None, description=None,
                       metavar=None, help=None) -> SubParsersAction:
        if self._subparsers_action is not None:
            raise ValueError('only one subparsers group per parser')
        action = SubParsersAction(
            dest=dest, required=required,
            metavar=metavar, help=help,
        )
        self._subparsers_action = action
        self._actions.append(action)
        if title is not None or description is not None:
            gid = '__subparsers__'
            group = ArgGroup(
                id=gid,
                name=title or 'subcommands',
                title=title or 'subcommands',
                description=description,
            )
            self._arg_groups[gid] = group
            self._arg_group_order.append(gid)
            group.actions.append(action)
        else:
            self._arg_groups['__positionals__'].actions.append(action)
        return action

    # ---- copy helpers
    def _get_positional_kwargs(self, dest, **kwargs):
        if 'required' in kwargs:
            raise TypeError("'required' is an invalid argument for positionals")
        nargs = kwargs.get('nargs')
        if nargs == 0:
            raise ValueError('nargs for positionals must be != 0')
        lo, _ = _nargs_bounds(nargs)
        if lo > 0:
            kwargs['required'] = True
        return dict(kwargs, dest=dest, option_strings=[])

    def _get_optional_kwargs(self, *args, **kwargs):
        chars = self.prefix_chars
        option_strings = []
        for s in args:
            if s[0] not in chars:
                raise ValueError(f'invalid option string {s!r}: must start '
                                 f'with a character {chars!r}')
            option_strings.append(s)
        dest = kwargs.pop('dest', None)
        if dest is None:
            priority = 0
            for s in option_strings:
                if len(s) <= 2:
                    if priority < 1:
                        dest = s.lstrip(chars); priority = 1
                elif s[1] not in chars:
                    if priority < 2:
                        dest = s.lstrip(chars); priority = 2
                else:
                    dest = s.lstrip(chars); break
            if not dest:
                raise TypeError(f'dest= is required for options like '
                                f'{repr(option_strings)[1:-1]}')
            dest = dest.replace('-', '_')
        return dict(kwargs, dest=dest, option_strings=option_strings)

    def _parse_optional(self, arg_string):
        if not arg_string or arg_string[0] not in self.prefix_chars:
            return None
        if arg_string in self._option_string_actions:
            return [(a, arg_string, None, None)
                    for a in self._option_string_actions[arg_string]]
        if len(arg_string) == 1:
            return None
        option_string, sep, explicit_arg = arg_string.partition('=')
        if sep and option_string in self._option_string_actions:
            return [(a, option_string, sep, explicit_arg)
                    for a in self._option_string_actions[option_string]]
        option_tuples = self._get_option_tuples(arg_string)
        if option_tuples:
            return option_tuples
        if self._negative_number_matcher.match(arg_string):
            if not self._has_negative_number_optionals:
                return None
        if ' ' in arg_string:
            return None
        return [(None, arg_string, None, None)]

    def _get_option_tuples(self, option_string):
        result = []
        chars = self.prefix_chars
        if option_string[0] in chars and option_string[1] in chars:
            if self.allow_abbrev:
                opt, sep, explicit = option_string.partition('=')
                if not sep:
                    sep = explicit = None
                for s, actions in self._option_string_actions.items():
                    if s.startswith(opt):
                        for a in actions:
                            result.append((a, s, sep, explicit))
        elif option_string[0] in chars and option_string[1] not in chars:
            opt, sep, explicit = option_string.partition('=')
            if not sep:
                sep = explicit = None
            short_opt = option_string[:2]
            short_explicit = option_string[2:]
            for s, actions in self._option_string_actions.items():
                if s == short_opt:
                    for a in actions:
                        result.append((a, s, '', short_explicit))
                elif self.allow_abbrev and s.startswith(opt):
                    for a in actions:
                        result.append((a, s, sep, explicit))
        else:
            raise ArgumentError(None,
                                f'unexpected option string: {option_string}')
        return result

    def _read_args_from_files(self, arg_strings):
        new = []
        for s in arg_strings:
            if not s or s[0] not in self.fromfile_prefix_chars:
                new.append(s); continue
            try:
                with open(s[1:], encoding=sys.getfilesystemencoding(),
                          errors=sys.getfilesystemencodeerrors()) as f:
                    inner = []
                    for line in f.read().splitlines():
                        inner.extend(self.convert_arg_line_to_args(line))
                    new.extend(self._read_args_from_files(inner))
            except OSError as err:
                raise ArgumentError(None, str(err))
        return new

    def convert_arg_line_to_args(self, arg_line):
        return [arg_line]

    # ---------------------------------------------------------------- eager
    def _prescan_help_version(self, args):
        """Find the first --help / --version before '--'. Exact matches
        only; bundled short flags are expanded."""
        if not args:
            return None

        help_actions: dict[str, HelpAction] = {}
        version_actions: dict[str, VersionAction] = {}
        for opt, actions in self._option_string_actions.items():
            for a in actions:
                if isinstance(a, HelpAction):
                    help_actions[opt] = a
                    break
                if isinstance(a, VersionAction):
                    version_actions[opt] = a
                    break

        if not help_actions and not version_actions:
            return None

        for token in args:
            if token == '--':
                break

            if token in help_actions:
                return HelpRequestedEvent(help_actions[token])
            if token in version_actions:
                a = version_actions[token]
                return VersionRequestedEvent(a, a.version)

            if (len(token) > 2
                    and token[0] in self.prefix_chars
                    and token[1] not in self.prefix_chars
                    and '=' not in token):
                for i in range(1, len(token)):
                    single = token[0] + token[i]
                    if single in help_actions:
                        return HelpRequestedEvent(help_actions[single])
                    if single in version_actions:
                        a = version_actions[single]
                        return VersionRequestedEvent(a, a.version)
                    if single in self._option_string_actions:
                        if any(a.nargs != 0
                               for a in self._option_string_actions[single]):
                            break            # rest is this option's value
                    else:
                        break                # unknown; normal parse reports it
        return None

    # ---------------------------------------------------------------- parse
    def iter_events(self, args=None):
        if args is None:
            args = sys.argv[1:]
        else:
            args = list(args)

        yield StartEvent(self)

        if self.fromfile_prefix_chars is not None:
            try:
                args = self._read_args_from_files(args)
            except ArgumentError as err:
                yield AtFileErrorEvent(None, err.message)
                yield EndEvent([])
                return

        # classify
        option_indices: dict[int, list] = {}
        parts: list[str] = []
        i = 0
        while i < len(args):
            s = args[i]
            if s == '--':
                parts.append('-'); i += 1
                while i < len(args):
                    parts.append('A'); i += 1
                break
            opt = self._parse_optional(s)
            if opt is None:
                parts.append('A')
            else:
                option_indices[i] = opt
                parts.append('O')
            i += 1
        pattern = ''.join(parts)

        if self.eager_help:
            hv = self._prescan_help_version(args)
            if hv is not None:
                yield hv
                yield EndEvent([])
                return

        extras: list[str] = []
        seen_actions: set[Action] = set()
        warned: set[tuple[Action, str]] = set()

        # Build mutex maps
        mutex_of: dict[Action, MutexGroup] = {}
        for mg in self._mutex_groups.values():
            for a in mg.actions:
                mutex_of[a] = mg
        mutex_used: dict[str, Action] = {}       # mg id -> Action that fired

        def fire(action, values, option_string=None):
            if isinstance(action, HelpAction):
                yield HelpRequestedEvent(action); return
            if isinstance(action, VersionAction):
                yield VersionRequestedEvent(action, action.version); return
            if action.single and action in seen_actions:
                yield DuplicateEvent(action, 'may only be given once')
                return

            # Mutex violation check
            mg = mutex_of.get(action)
            if mg is not None:
                prior = mutex_used.get(mg.id)
                if prior is not None and prior is not action:
                    name_part = (f' (mutually exclusive group: {mg.name!r})'
                                 if mg.name else '')
                    msg = (f'not allowed with argument '
                           f'{_get_action_name(prior)}{name_part}')
                    wrapped = (OptionEvent(action, option_string, values)
                               if option_string is not None
                               else PositionalEvent(action, values))
                    yield MutexViolationEvent(
                        action, msg,
                        prior=prior,
                        group_id=mg.id,
                        group_name=mg.name,
                        offender_event=wrapped,
                    )
                    return
                mutex_used[mg.id] = action

            if action.deprecated:
                key = option_string or action.dest
                if (action, key) not in warned:
                    warned.add((action, key))
                    if option_string:
                        msg = f"option '{option_string}' is deprecated"
                    else:
                        msg = f"argument '{action.dest}' is deprecated"
                    yield WarningEvent(action, msg)
            seen_actions.add(action)
            if option_string is not None:
                yield OptionEvent(action, option_string, values)
            else:
                yield PositionalEvent(action, values)

        def consume_optional(start):
            tuples = option_indices[start]
            opt_strings = {t[1] for t in tuples}
            if len(opt_strings) > 1:
                matches = ', '.join(sorted(opt_strings))
                yield AmbiguousOptionEvent(
                    None,
                    f'ambiguous option: {args[start]} could match {matches}',
                    option_string=args[start],
                    matches=tuple(sorted(opt_strings)),
                )
                return start + 1
            if tuples[0][0] is None:
                extras.append(args[start])
                yield UnknownOptionEvent(args[start])
                return start + 1

            # -------- single-handler path: use original argparse logic
            if len(tuples) == 1:
                action, option_string, sep, explicit = tuples[0]
                action_tuples: list[tuple] = []
                while True:
                    if explicit is not None:
                        try:
                            arg_count = match_argument(action, 'A')
                        except ArgumentError as err:
                            yield WrongArgCountEvent(action, err.message)
                            return start + 1
                        chars = self.prefix_chars
                        if (arg_count == 0 and option_string[1] not in chars
                                and explicit != ''):
                            if sep or explicit[0] in chars:
                                yield WrongArgCountEvent(
                                    action,
                                    f'ignored explicit argument {explicit!r}')
                                return start + 1
                            action_tuples.append((action, [], option_string))
                            char = option_string[0]
                            option_string = char + explicit[0]
                            if option_string in self._option_string_actions:
                                action = self._option_string_actions[
                                    option_string][0]
                                explicit = explicit[1:]
                                if not explicit:
                                    sep = explicit = None
                                elif explicit[0] == '=':
                                    sep = '='; explicit = explicit[1:]
                                else:
                                    sep = ''
                            else:
                                extras.append(char + explicit)
                                return start + 1
                        elif arg_count == 1:
                            action_tuples.append(
                                (action, [explicit], option_string))
                            break
                        else:
                            yield WrongArgCountEvent(
                                action,
                                f'ignored explicit argument {explicit!r}')
                            return start + 1
                    else:
                        next_start = start + 1
                        try:
                            arg_count = match_argument(action,
                                                    pattern[next_start:])
                        except ArgumentError as err:
                            yield WrongArgCountEvent(action, err.message)
                            return start + 1
                        stop = next_start + arg_count
                        action_tuples.append((action,
                                            args[next_start:stop],
                                            option_string))
                        start = stop
                        break
                for a, raw, opt in action_tuples:
                    try:
                        values = get_values(a, raw)
                    except ArgumentError as err:
                        yield InvalidValueEvent(a, err.message); return start
                    if values is not SUPPRESS:
                        yield from fire(a, values, opt)
                return start if explicit is None else start + 1

            # multi-handler: longest match, ties → source order
            best = None
            for order, (action, opt_string, sep, explicit) in enumerate(tuples):
                if action is None:
                    continue
                if explicit is not None:
                    try:
                        arg_count = match_argument(action, 'A')
                    except ArgumentError:
                        continue
                    if arg_count == 0:
                        # flag with explicit value: rejected (can't bundle
                        # or add value to a flag). Fall through to another.
                        continue
                    elif arg_count == 1:
                        trial = (1, -order, action, opt_string, [explicit])
                    else:
                        continue
                else:
                    next_start = start + 1
                    try:
                        arg_count = match_argument(action,
                                                   pattern[next_start:])
                    except ArgumentError:
                        continue
                    stop = next_start + arg_count
                    trial = (arg_count, -order, action, opt_string,
                             args[next_start:stop])
                if best is None or trial[:2] > best[:2]:
                    best = trial

            if best is None:
                yield NoMatchEvent(
                    tuples[0][0],
                    f'{args[start]}: expected arguments')
                return start + 1

            arg_count, _, action, opt_string, raw = best
            try:
                values = get_values(action, raw)
            except ArgumentError as err:
                yield InvalidValueEvent(action, err.message)
                return start + 1 + arg_count
            if values is not SUPPRESS:
                yield from fire(action, values, opt_string)
            return start + 1 + arg_count

        def fire_subparser(action, raw):
            seen_actions.add(action)
            if not raw:
                if action.required:
                    canonical = action._canonical_names
                    yield SubparserUnknownEvent(
                        None,
                        f'a subcommand is required; choose from: '
                        f'{", ".join(canonical)}',
                        name='',
                        choices=tuple(canonical),
                    )
                return
            name = raw[0]
            child_args = raw[1:]
            child_parser = action._parsers.get(name)
            if child_parser is None:
                canonical = action._canonical_names
                yield SubparserUnknownEvent(
                    None,
                    f'unknown subcommand: {name!r}; choose from: '
                    f'{", ".join(canonical)}',
                    name=name,
                    choices=tuple(canonical),
                )
                return
            canonical = action._canonical_of[name]
            yield SubparserStartEvent(action, name, canonical, child_parser)
            child_extras: list[str] = []
            for ev in child_parser.iter_events(child_args):
                if isinstance(ev, EndEvent):
                    child_extras = ev.extras
                yield ev
            yield SubparserEndEvent(name, canonical, child_extras)
            extras.extend(child_extras)

        # ---- consume_positionals (unchanged — single handler per slot)
        positionals = [a for a in self._actions if not a.option_strings]

        def consume_positionals(start):
            counts = match_arguments_partial(positionals, pattern[start:])
            for action, n in zip(positionals, counts):
                raw = args[start:start + n]
                if action.nargs == PARSER:
                    if pattern[start] == '-':
                        raw.remove('--')
                elif action.nargs != REMAINDER:
                    if pattern.find('-', start, start + n) >= 0:
                        raw.remove('--')
                start += n
                if isinstance(action, SubParsersAction):
                    yield from fire_subparser(action, raw)
                    continue
                try:
                    values = get_values(action, raw)
                except ArgumentError as err:
                    yield InvalidValueEvent(action, err.message); return start
                if values is not SUPPRESS:
                    yield from fire(action, values)
            positionals[:] = positionals[len(counts):]
            return start

        start = 0
        max_opt = max(option_indices) if option_indices else -1
        while start <= max_opt:
            nxt = start
            while nxt <= max_opt and nxt not in option_indices:
                nxt += 1
            if start != nxt:
                end = yield from consume_positionals(start)
                if end > start:
                    start = end; continue
                start = end
            if start not in option_indices:
                strings = args[start:nxt]
                extras.extend(strings)
                for s in strings:
                    yield UnknownPositionalEvent(s)
                start = nxt
            start = yield from consume_optional(start)

        end = yield from consume_positionals(start)
        for s in args[end:]:
            extras.append(s)
            yield UnknownPositionalEvent(s)

        for action in self._actions:
            if action in seen_actions or action.default is SUPPRESS:
                continue
            if isinstance(action, SubParsersAction):
                continue
            value = action.default
            if isinstance(value, str):
                value = get_value(action, value)
            yield DefaultEvent(action, value)

        missing = [a for a in self._actions
                   if a.required and a not in seen_actions]
        if missing:
            names = ', '.join(_get_action_name(a) for a in missing)
            yield RequiredMissingEvent(
                None,
                f'the following arguments are required: {names}',
                actions=tuple(missing),
            )

        for mg in self._mutex_groups.values():
            if mg.required and mg.id not in mutex_used:
                visible = [a for a in mg.actions if a.help is not SUPPRESS]
                names = ', '.join(_get_action_name(a) for a in visible)
                name_part = f' (group: {mg.name!r})' if mg.name else ''
                yield MutexRequiredEvent(
                    None,
                    f'one of the arguments {names} is required{name_part}',
                    group_id=mg.id,
                    group_name=mg.name,
                    actions=tuple(visible),
                )

        yield EndEvent(extras)

    # ---------------------------------------------------------------- fold
    def _fold_events(self, target, args=None):
        """Fold iter_events into target. Returns the extras list.

        Shared by parse_into, parse_args, parse_known_args. Does NOT
        check extras or call __post_init__ — those are per-method policy.

        Raises ArgumentError on any ErrorEvent, SystemExit(0) on help/version.
        Raises NotImplementedError if the parser has multi-handler options.
        """
        # Multi-handler options write incompatible types to the same dest;
        # attribute-based folding can't give a coherent result.
        for opt, actions in self._option_string_actions.items():
            if len(actions) > 1:
                raise NotImplementedError(
                    f'multi-handler options are not supported by '
                    f'attribute-based parsing; {opt!r} maps to '
                    f'{len(actions)} handlers. '
                    f'Use SAXParser with method bodies.'
                )

        extras: list[str] = []
        for ev in self.iter_events(args):
            if isinstance(ev, (OptionEvent, PositionalEvent)):
                self._apply(target, ev.action, ev.values,
                            getattr(ev, 'option_string', None))
            elif isinstance(ev, DefaultEvent):
                if not hasattr(target, ev.action.dest):
                    setattr(target, ev.action.dest, ev.value)
            elif isinstance(ev, SubparserStartEvent):
                if ev.action.dest is not SUPPRESS:
                    setattr(target, ev.action.dest, ev.canonical_name)
            elif isinstance(ev, HelpRequestedEvent):
                sys.stdout.write(self.format_help())
                raise SystemExit(0)
            elif isinstance(ev, VersionRequestedEvent):
                sys.stdout.write((ev.version or '') + '\n')
                raise SystemExit(0)
            elif isinstance(ev, WarningEvent):
                sys.stderr.write(f'{self.prog}: warning: {ev.message}\n')
            elif isinstance(ev, ErrorEvent):
                raise ArgumentError(ev.action, ev.message)
            elif isinstance(ev, EndEvent):
                extras = ev.extras       # last EndEvent wins (top-level)
        return extras

    def parse_into(self, target, args=None):
        """Fold the event stream into `target` using argparse semantics.

        - OptionEvent / PositionalEvent → setattr(target, dest, values)
        - DefaultEvent → setattr if absent
        - SubparserStartEvent → setattr(target, dest, canonical_name)
        - WarningEvent → write to stderr
        - HelpRequestedEvent / VersionRequestedEvent → print + SystemExit(0)
        - ErrorEvent → raise ArgumentError
        - Non-empty EndEvent.extras → raise ArgumentError
        - Calls target.__post_init__() once at end if defined

        `target` can be a class (instantiated) or an instance (mutated).
        Multi-handler options raise NotImplementedError.
        """
        if isinstance(target, type):
            target = target()
        extras = self._fold_events(target, args)
        if extras:
            raise ArgumentError(
                None,
                f'unrecognized arguments: {" ".join(extras)}',
            )
        if hasattr(target, '__post_init__'):
            target.__post_init__()
        return target

    def parse_args(self, args=None, namespace=None):
        """Parse args into a Namespace. Mirrors argparse's parse_args.

        Returns a Namespace. Raises ArgumentError on any parse error,
        including unrecognized tokens.

        Unlike ``parse_into``, this method does **not** call
        ``namespace.__post_init__()`` — it's argparse-compatible, no magic.
        Use ``parse_into(Config, args)`` when you want dataclass validation.

        Pass ``namespace=`` to mutate an existing Namespace instead of
        creating a fresh one.
        """
        if namespace is None:
            namespace = Namespace()
        extras = self._fold_events(namespace, args)
        if extras:
            raise ArgumentError(
                None,
                f'unrecognized arguments: {" ".join(extras)}',
            )
        return namespace

    def parse_known_args(self, args=None, namespace=None):
        """Parse args, returning (Namespace, extras).

        Mirrors argparse's parse_known_args. Unrecognized tokens go into
        the returned extras list; all other parse errors raise ArgumentError.
        """
        if namespace is None:
            namespace = Namespace()
        extras = self._fold_events(namespace, args)
        return namespace, extras

    def _apply(self, target, action, values, option_string):
        if action.nargs == 0:
            neg = bool(option_string) and option_string.startswith('--no-')
            setattr(target, action.dest, not neg)
            return
        setattr(target, action.dest, values)

    # ---------------------------------------------------------------- format
    def _get_formatter(self, file=None):
        formatter = self.formatter_class(prog=self.prog)
        if hasattr(formatter, '_set_color'):
            formatter._set_color(self.color, file=file)
        return formatter

    def format_usage(self, formatter=None):
        if formatter is None:
            formatter = self._get_formatter()
        formatter.add_usage(self.usage, self._actions,
                            list(self._mutex_groups.values()), None)
        return formatter.format_help()

    def format_help(self, formatter=None):
        if formatter is None:
            formatter = self._get_formatter()

        # usage
        formatter.add_usage(self.usage, self._actions,
                            list(self._mutex_groups.values()), None)

        # description
        formatter.add_text(self.description)

        for gid in self._arg_group_order:
            group = self._arg_groups[gid]
            formatter.start_section(group.title)
            if group.description:
                formatter.add_text(group.description)
            formatter.add_arguments(group.actions)
            formatter.end_section()

        # epilog
        formatter.add_text(self.epilog)

        return formatter.format_help()
