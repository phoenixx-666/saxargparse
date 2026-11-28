import re
import sys

from ._constants import (
    SUPPRESS, OPTIONAL, ZERO_OR_MORE, ONE_OR_MORE, PARSER, REMAINDER,
    ArgumentError, Namespace, _prog_name, _get_action_name,
)
from ._action import Action, HelpAction, VersionAction, make_action
from ._events import (
    StartEvent, OptionEvent, PositionalEvent, DefaultEvent,
    HelpRequestedEvent, VersionRequestedEvent, ErrorEvent, EndEvent,
)
from ._recognizer import (
    _nargs_bounds, get_values, match_argument, match_arguments_partial,
    get_value,
)


class Parser:
    def __init__(self, prog=None, *, description=None, epilog=None,
                prefix_chars='-', fromfile_prefix_chars=None,
                argument_default=None, allow_abbrev=True,
                add_help=True, eager_help=True):
        self.prog = prog or _prog_name()
        self.description = description
        self.epilog = epilog
        self.prefix_chars = prefix_chars
        self.fromfile_prefix_chars = fromfile_prefix_chars
        self.argument_default = argument_default
        self.allow_abbrev = allow_abbrev
        self.add_help = add_help
        self.eager_help = eager_help          # ← new

        self._actions: list[Action] = []
        self._option_string_actions: dict[str, list[Action]] = {}
        self._defaults: dict[str, object] = {}
        self._negative_number_matcher = re.compile(r'-\.?\d')
        self._has_negative_number_optionals: list[bool] = []

        if add_help:
            self.add_action(HelpAction(['-h', '--help']))

    # ---------------------------------------------------------------- add
    def add_argument(self, *args, **kwargs) -> Action:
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

        return self.add_action(make_action(**kwargs))

    def add_action(self, action: Action) -> Action:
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
        return action

    # ---- copy helpers (unchanged from earlier)
    def _get_positional_kwargs(self, dest, **kwargs):
        if 'required' in kwargs:
            raise TypeError("'required' is an invalid argument for positionals")
        nargs = kwargs.get('nargs')
        if nargs == 0:
            raise ValueError('nargs for positionals must be != 0')
        if nargs not in (OPTIONAL, ZERO_OR_MORE, REMAINDER, SUPPRESS):
            if not (isinstance(nargs, str) and (nargs.endswith('+') or '-' in nargs)):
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

    # ---------------------------------------------------------------- parse
    def iter_events(self, args=None):
        if args is None:
            args = sys.argv[1:]
        else:
            args = list(args)

        yield StartEvent(self)                              # ← moved up

        if self.fromfile_prefix_chars is not None:
            try:
                args = self._read_args_from_files(args)
            except ArgumentError as err:
                yield ErrorEvent(None, err.message)         # ← new: becomes event
                yield EndEvent([])
                return

        # ---- classify
        option_indices: dict[int, list] = {}
        parts: list[str] = []
        i = 0
        while i < len(args):
            s = args[i]
            if s == '--':
                parts.append('-')
                i += 1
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

        # ---- eager help / version
        if self.eager_help:                                 # ← new
            hv = self._prescan_help_version(args)
            if hv is not None:
                yield hv
                yield EndEvent([])
                return

        extras: list[str] = []
        seen_actions: set[Action] = set()

        def fire(action, values, option_string=None):
            if isinstance(action, HelpAction):
                yield HelpRequestedEvent(action); return
            if isinstance(action, VersionAction):
                yield VersionRequestedEvent(action, action.version); return
            if action.single and action in seen_actions:
                yield ErrorEvent(action, 'may only be given once')   # ← fixed
                return
            seen_actions.add(action)
            if option_string is not None:
                yield OptionEvent(action, option_string, values)
            else:
                yield PositionalEvent(action, values)

        # ---- consume_optional
        def consume_optional(start):
            tuples = option_indices[start]
            opt_strings = {t[1] for t in tuples}
            if len(opt_strings) > 1:
                matches = ', '.join(sorted(opt_strings))
                yield ErrorEvent(None,
                                 f'ambiguous option: {args[start]} '
                                 f'could match {matches}')
                return start + 1
            if tuples[0][0] is None:
                extras.append(args[start]); return start + 1

            # -------- single-handler path: use original argparse logic
            if len(tuples) == 1:
                action, option_string, sep, explicit = tuples[0]
                action_tuples: list[tuple] = []
                while True:
                    if explicit is not None:
                        try:
                            arg_count = match_argument(action, 'A')
                        except ArgumentError as err:
                            yield ErrorEvent(action, err.message)
                            return start + 1
                        chars = self.prefix_chars
                        if (arg_count == 0 and option_string[1] not in chars
                                and explicit != ''):
                            if sep or explicit[0] in chars:
                                yield ErrorEvent(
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
                            yield ErrorEvent(
                                action,
                                f'ignored explicit argument {explicit!r}')
                            return start + 1
                    else:
                        next_start = start + 1
                        try:
                            arg_count = match_argument(action,
                                                       pattern[next_start:])
                        except ArgumentError as err:
                            yield ErrorEvent(action, err.message)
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
                        yield ErrorEvent(a, err.message); return start
                    if values is not SUPPRESS:
                        yield from fire(a, values, opt)
                return start if explicit is None else start + 1

            # -------- multi-handler path: longest match, tie → source order
            best = None  # (arg_count, -order, action, opt_string, raw)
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
                yield ErrorEvent(tuples[0][0],
                                 f'{args[start]}: expected arguments')
                return start + 1

            arg_count, _, action, opt_string, raw = best
            try:
                values = get_values(action, raw)
            except ArgumentError as err:
                yield ErrorEvent(action, err.message)
                return start + 1 + arg_count
            if values is not SUPPRESS:
                yield from fire(action, values, opt_string)
            return start + 1 + arg_count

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
                try:
                    values = get_values(action, raw)
                except ArgumentError as err:
                    yield ErrorEvent(action, err.message); return start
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
                extras.extend(args[start:nxt])
                start = nxt
            start = yield from consume_optional(start)

        end = yield from consume_positionals(start)
        extras.extend(args[end:])

        for action in self._actions:
            if action in seen_actions or action.default is SUPPRESS:
                continue
            value = action.default
            if isinstance(value, str):
                value = get_value(action, value)
            yield DefaultEvent(action, value)

        yield EndEvent(extras)

    def _prescan_help_version(self, args):
        """Find the first --help / --version before '--'. Returns the event or
        None. Exact matches only; bundled short flags are expanded.
        """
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

            # bundled short flags: -vh, -hv, -vvh; stop at a value-taking option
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
                            break                # rest is the value
                    else:
                        break                    # unknown; let normal parse error
        return None

    # ---- parse_into (unchanged; _apply handles list-valued nargs)
    def parse_into(self, target, args=None):
        if isinstance(target, type):
            target = target()

        # Multi-handler is not supported by parse_into — the flag form yields
        # True and the value form yields ['red'] on the same dest, so the
        # result is not type-stable. Use SAXHandler with method bodies.
        for opt, actions in self._option_string_actions.items():
            if len(actions) > 1:
                raise NotImplementedError(
                    f'parse_into does not support multi-handler options; '
                    f'{opt!r} maps to {len(actions)} handlers. '
                    f'Use SAXHandler with method bodies for that pattern.'
                )

        for ev in self.iter_events(args):
            if isinstance(ev, (OptionEvent, PositionalEvent)):
                self._apply(target, ev.action, ev.values,
                            getattr(ev, 'option_string', None))
            elif isinstance(ev, DefaultEvent):
                if not hasattr(target, ev.action.dest):
                    setattr(target, ev.action.dest, ev.value)
            elif isinstance(ev, HelpRequestedEvent):
                sys.stdout.write(self.format_help())
                raise SystemExit(0)
            elif isinstance(ev, VersionRequestedEvent):
                sys.stdout.write((ev.version or '') + '\n')
                raise SystemExit(0)
            elif isinstance(ev, ErrorEvent):
                raise ArgumentError(ev.action, ev.message)
            elif isinstance(ev, EndEvent):                  # ← new branch
                if ev.extras:
                    raise ArgumentError(
                        None,
                        f'unrecognized arguments: {" ".join(ev.extras)}',
                    )

        if hasattr(target, '__post_init__'):
            target.__post_init__()
        return target

    def _apply(self, target, action, values, option_string):
        try:
            if action.nargs == 0:
                neg = bool(option_string) and option_string.startswith('--no-')
                setattr(target, action.dest, not neg)
            else:
                setattr(target, action.dest, values)
        except (AttributeError, TypeError) as exc:
            raise ArgumentError(
                action,
                f'cannot set {action.dest!r} on {type(target).__name__}: {exc}',
            ) from exc

    def format_help(self) -> str:
        lines = [f'usage: {self.prog}']
        if self.description:
            lines += ['', self.description]
        if self._actions:
            lines += ['', 'options:']
            for action in self._actions:
                if action.help is SUPPRESS or not action.option_strings:
                    continue
                names = ', '.join(action.option_strings)
                lines.append(f'  {names:<24} {action.help or ""}')
        return '\n'.join(lines) + '\n'
