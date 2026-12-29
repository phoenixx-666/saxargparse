# saxargparse

[![PyPI](https://img.shields.io/pypi/v/saxargparse.svg)](https://pypi.org/project/saxargparse/)
[![Python versions](https://img.shields.io/pypi/pyversions/saxargparse.svg)](https://pypi.org/project/saxargparse/)
[![License](https://img.shields.io/badge/license-MIT%20AND%20PSF--2.0-blue.svg)](https://github.com/phoenixx-666/saxargparse/blob/master/LICENSE)

**SAX-style event-driven command line argument parsing for Python.**

<!-- docs:start -->

## What is saxargparse?

`saxargparse` is a command-line argument parser for Python. It covers the same ground as `argparse` — options, positionals, types, choices, help, version, subcommands, argument groups — with a different internal shape.

`argparse` parses argv behind the scenes and stores the result in a dictionary-like `Namespace` object. `saxargparse` emits a **stream of events** as it walks argv instead — you attach a **handler** (a class you write) and each event goes to the method or hook of your choice. Argument definitions are **decorators on those methods**, not imperative `add_argument()` calls.

If you've used `xml.etree.iterparse` over `xml.sax`, or `ast.walk` over
visitor classes — that's the shape.

**What it's good at:**

- **The event-driven model is fully flexible.** Each event fires its handler at the moment it's parsed — strict argv order, once per occurrence — and the handler can do anything at that moment: `open()` a file, apply a transform, log an entry, compose with prior state. Nothing collapses to a final `Namespace` unless you ask for it, so sequence-sensitive CLIs — build tools, config scripts, pipelines — work out of the box.

- **Each argument is a method.** `@argument('name') def _name(self, ev)` is the handler for that argument. Test it directly with `CLI().parse(['world'])` — no namespace to inspect, no subprocess to capture, no `sys.argv` patching.

- **`--help` is a return value.** `format_help()` returns the help text as a string. Print it, log it, serve it, or assert on it in a test — no `SystemExit` to catch.

- **Errors are events.** Every parse-time failure fires a typed event you can inspect. By default a failure raises `ArgumentError` (where argparse would print an error and exit with status 2); override one hook and the parse continues past the offending token.

- **Subparsers are nested classes.** `git commit` / `git push` are `class Commit(SAXParser)` / `class Push(SAXParser)` inside `class Git(SAXParser)`. Each subcommand is a full CLI — parsable standalone, subclassable, testable in isolation.

- **One option, several handlers.** Two methods may share `--color` when their `nargs` differ; dispatch picks the longest match. The "flag or value" pattern needs no `const=` workaround.

- **Gradual migration.** `from saxargparse import ArgumentParser` is a facade over `Parser` for code switching from argparse. Plain `add_argument` calls (`nargs=`, `type=`, `default=`, `choices=`, `help=` …) work unchanged. A few common idioms are deliberately removed — `action=` (including `store_true`; use `flag=True`), `const=`, `parents=` — and fail with a message naming the saxargparse replacement.

Classic argparse behavior is still available when you want it:
`Parser.parse_args()` returns a `Namespace`. It's one consumer of the
event stream among many, not the only shape the library offers.

## Install

```bash
pip install saxargparse
```

Python 3.11+.

## Quick start

```python
from saxargparse import SAXParser, argument

class Greet(SAXParser):
    PROG = 'greet'

    @argument('name', help='who to greet')
    def _name(self, ev):
        self.name = ev.values

    @argument('-v', '--verbose', flag=True, help='verbose output')
    def _verbose(self, ev):
        self.verbose = True

if __name__ == '__main__':
    g = Greet()
    g.parse()
    print(f'hello, {g.name}!')
```

```bash
$ python greet.py world
hello, world!

$ python greet.py --help
usage: greet [-h] [-v] name

positional arguments:
  name           who to greet

options:
  -h, --help     show this help message and exit
  -v, --verbose  verbose output
```

Three things stand out compared to argparse:

1. **The CLI is the class.** `Greet()` is both the definition and the parsed result.
2. **No namespace.** `self.name = ev.values` — no `args.name`, no `vars()`.
3. **Each action is a method.** Independently testable.

## The two parsers

`SAXParser` is the declarative surface — the class *is* the CLI.

`Parser` is the imperative engine — same event stream, no handler class required:

```python
from dataclasses import dataclass, field
from saxargparse import Parser

@dataclass
class Config:
    files: list[str] = field(default_factory=list)
    verbose: bool = False

p = Parser(prog='tool')
p.add_argument('files', nargs='+')
p.add_argument('-v', '--verbose', flag=True)

# Fill a dataclass:
cfg = p.parse_into(Config, ['-v', 'a.txt'])

# Or argparse-style — returns a Namespace:
ns = p.parse_args(['-v', 'a.txt'])

# Or argparse's known-args variant — returns (Namespace, extras):
ns, extras = p.parse_known_args(['-v', 'a.txt', '--bogus'])

# Or consume raw events:
for ev in p.iter_events(['-v', 'a.txt']):
    print(ev)
```

All four entry points share the same underlying event stream.

## Features

### Flags, values, repeats

```python
@argument('-v', '--verbose', flag=True)      # flag=True ≡ nargs=0
def _verbose(self, ev):
    self.verbose = getattr(self, 'verbose', 0) + 1     # count

@argument('--tag', metavar='TAG')
def _tag(self, ev):
    self.tags = getattr(self, 'tags', []) + [ev.values]  # append

@argument('files', nargs='+', metavar='FILE')
def _files(self, ev):
    self.files = ev.values                                # list[str]
```

No `action='append'`, `action='count'`, or `const=`. Those are handler-body concerns.

### Ranges

Any `nargs` shape argparse supports, plus ranges:

```python
@argument('--pair', nargs='2+')       # 2 or more
@argument('--items', nargs='2-4')     # 2 to 4 inclusive
@argument('--color', nargs='0-1')     # 0 or 1 values, delivered as a list
```

### Multi-handler options

One option string, several handlers. Dispatch picks the longest match; ties go to declaration order. This is how you express "flag or value" without `const`:

```python
@argument('--color', flag=True, help='auto-detect')
def _color_auto(self, ev):
    self.color = 'auto'

@argument('--color', metavar='WHEN', help='explicit')
def _color_set(self, ev):
    self.color = ev.values
```

```bash
$ mycli --color          # fires _color_auto → 'auto'
$ mycli --color always   # fires _color_set  → 'always'
$ mycli --color=always   # same
```

### Argument groups

Sections in `--help`:

```python
from saxargparse import arg_group

@arg_group('Logging', description='how noisy to be')
@argument('-v', '--verbose', flag=True)
def _v(self, ev): ...

@arg_group('Logging')
@argument('-q', '--quiet', flag=True)
def _q(self, ev): ...
```

Or bracket mode (one `begin` / `end`, N members):

```python
@arg_group.begin('Output', description='where to write')
@argument('-o', '--output', metavar='FILE')
def _output(self, ev): ...

@argument('--stdout', flag=True)
def _stdout(self, ev): ...

@arg_group.end()
@argument('--dry-run', flag=True)
def _dry_run(self, ev): ...
```

### Mutex groups

Exactly one of N, or at most one of N:

```python
from saxargparse import mutex_group

@mutex_group('output format', required=True)
@argument('--json', flag=True)
def _json(self, ev): self.format = 'json'

@mutex_group('output format', required=True)
@argument('--yaml', flag=True)
def _yaml(self, ev): self.format = 'yaml'
```

Renders `(--json | --yaml)` in the usage line. Silent in the `--help` body (matching argparse). Named groups append `(mutually exclusive group: 'output format')` to error messages; id-only groups use argparse's exact standard wording.

### Subparsers

Multi-command CLIs are nested `SAXParser` subclasses:

```python
class Git(SAXParser):
    PROG = 'git'
    SUBPARSERS_DEST = 'command'
    SUBPARSERS_REQUIRED = True

    @argument('-v', '--verbose', flag=True, help='global verbose')
    def _verbose(self, ev):
        self.verbose = True

    class Commit(SAXParser):
        name = 'commit'
        help = 'record changes'

        @argument('-m', '--message', metavar='MSG')
        def _message(self, ev):
            self.message = ev.values

    class Push(SAXParser):
        name = 'push'
        help = 'update remote refs'
        aliases = ['p']

    class Reset(SAXParser):
        name = 'reset'
        help = 'reset HEAD'
```

```bash
$ git -v commit -m 'fix bug'
$ git p                              # alias → 'push'
$ git commit --help                  # renders Commit's own help
```

Each subcommand is a normal `SAXParser` — it works standalone (`Git.Commit().parse([...])`) and inherits via class hierarchy:

```python
class ProdGit(Git):
    class Commit(Git.Commit):          # override by name
        help = 'record changes (with audit log)'

    class Deploy(SAXParser):           # add new subcommand
        name = 'deploy'
```

### Overriding and removing inherited options

A subclass can change an inherited option in three ways, depending on what it assigns to the method's name:

```python
class Base(SAXParser):
    @argument('--level', type=int, help='verbosity')
    def _level(self, ev):
        self.level = ev.values

class Audited(Base):
    def _level(self, ev):              # plain method: same option, new handler
        super()._level(ev)             # the inherited handler is still reachable
        self.audit.append(ev.values)

class Quiet(Base):
    _level = None                      # None: remove the option entirely

class Verbose(Base):
    @argument('--level', type=int, default=3)   # decorated: redeclare it
    def _level(self, ev):
        self.level = ev.values
```

- A **plain method** keeps the inherited declaration (flags, `type`, `nargs`, `help`, group membership, position in `--help`) and replaces only the handler.
- **`None`** removes the option: it disappears from `--help` and is no longer recognised. A deeper subclass can bring it back by decorating the name again.
- A **decorated method** redeclares the option, replacing both declaration and handler.

Removing options from a group simply shrinks it. An `arg_group` keeps its remaining options and disappears from `--help` once it has none. A `mutex_group` that loses a member keeps the rest, so if the group was `required=True` the one remaining option becomes required; a group that loses every member no longer applies.

Shadowing a decorated method with something else (a property, a constant, ...) raises `ValueError` as soon as the class is defined.

### Help formatting

The four stock argparse formatters are importable, along with `HelpFormatter` itself for your own subclasses:

```python
from saxargparse import SAXParser, RawTextHelpFormatter

class CLI(SAXParser):
    FORMATTER = RawTextHelpFormatter     # keep the line breaks in help texts
```

`Parser(formatter_class=...)` and the `ArgumentParser` facade accept the same classes. `RawDescriptionHelpFormatter` keeps line breaks in descriptions and epilogs, `RawTextHelpFormatter` keeps them everywhere, `ArgumentDefaultsHelpFormatter` appends `(default: …)` to each help text, and `MetavarTypeHelpFormatter` uses the type's name as the metavar. As in argparse, only the class names are public API; their methods are implementation details.

### Deprecation and `single`

```python
@argument('--legacy', flag=True, deprecated=True)
def _legacy(self, ev): ...
# fires WarningEvent on first use, once per option string

@argument('--config', single=True)
def _config(self, ev): ...
# fires DuplicateEvent on second occurrence
```

### Eager help

`--help` fires **before** any other parse error, even at the end of `argv`:

```bash
$ mycli --bad-flag --help
# prints help, no error about --bad-flag
```

Disable with `EAGER_HELP = False` on the class.

Help and version are found by a pre-scan of `argv` before the ordered parse, so they take priority over *every* other problem — including ones argparse would hit first because it processes tokens strictly left to right. For example, `--port abc --help` (invalid value), `--out --help` (an option that would consume `--help` as its value) and `nope --help` (unknown subcommand; the parent's help is shown) all print help here, where argparse reports an error. The scan stops at `--` and at the first subcommand name, which hands the rest of `argv` to that subcommand's own pre-scan.

### Error hooks

Every parse-time failure is an event with its own hook, all defaulting to `on_error` (which raises):

```python
import sys

from saxargparse import SAXParser

class CLI(SAXParser):
    def on_invalid_value(self, ev):
        self.errors = getattr(self, 'errors', []) + [ev.message]
        # returning normally → parse continues

    def on_unknown_option(self, ev):
        print(f'warning: unknown {ev.option_string}', file=sys.stderr)
```

| Event | Hook | Default |
|---|---|---|
| `AmbiguousOptionEvent` | `on_ambiguous_option` | raise |
| `WrongArgCountEvent` | `on_wrong_arg_count` | raise |
| `InvalidValueEvent` | `on_invalid_value` | raise |
| `DuplicateEvent` | `on_duplicate` | raise |
| `NoMatchEvent` | `on_no_match` | raise |
| `AtFileErrorEvent` | `on_at_file_error` | raise |
| `SubparserUnknownEvent` | `on_subparser_unknown` | raise |
| `MutexViolationEvent` | `on_mutex_violation` | raise |
| `RequiredMissingEvent` / `MutexRequiredEvent` | `on_required_missing` | raise |
| `WarningEvent` | `on_warning` | stderr, continue |
| `UnknownOptionEvent` | `on_unknown_option` | silent |
| `UnknownPositionalEvent` | `on_unknown_positional` | silent |

### Raw events

`Parser.iter_events()` yields the event stream directly. Useful for custom consumers, testing, or debugging:

```python
from saxargparse import OptionEvent, PositionalEvent, EndEvent

for ev in p.iter_events(['-v', 'a.txt', 'b.txt']):
    match ev:
        case OptionEvent(action, opt, values):
            print(f'option {opt} = {values}')
        case PositionalEvent(action, values):
            print(f'{action.dest} = {values}')
        case EndEvent(extras):
            print(f'extras: {extras}')
```

## Filling a dataclass

`Parser.parse_into(Config, argv)` folds the event stream into a dataclass without going through a handler class:

```python
from dataclasses import dataclass, field
from saxargparse import Parser

@dataclass
class Config:
    files: list[str] = field(default_factory=list)
    verbose: bool = False

p = Parser(prog='tool')
p.add_argument('files', nargs='+')
p.add_argument('-v', '--verbose', flag=True)

cfg = p.parse_into(Config, ['-v', 'a.txt'])
```

`parse_into` applies argparse semantics: last wins, defaults fill unset fields, `__post_init__` is **not** re-invoked after parsing — dataclasses call it at construction (with default values), before parsing happens. Validate parsed values after `parse_into` returns, or use `SAXParser.on_end` when you want automatic post-parse validation.

Multi-handler options raise `NotImplementedError` in `parse_into` — the two handlers write incompatible types to the same `dest`. Use `SAXParser` with method bodies for those.

## Migrating from argparse

`saxargparse` ships an **argparse-compatible facade** for gradual migration:

```python
from saxargparse import ArgumentParser

p = ArgumentParser(prog='tool', description='process files')
p.add_argument('files', nargs='+', help='input files')
p.add_argument('-v', '--verbose', flag=True, help='verbose')

ns = p.parse_args()
print(ns.files, ns.verbose)
```

It supports the subset of argparse's API that maps cleanly to saxargparse's model:

- `ArgumentParser(prog=, description=, epilog=)` — full constructor minus `parents=` / `conflict_handler='resolve'`
- `add_argument` with `nargs=`, `type=`, `default=`, `choices=`, `help=`, `metavar=`, `required=`, `dest=`, `deprecated=`, `single=`
- `flag=True` (our extension — replaces `action='store_true'`)
- `add_argument_group(title=, description=)` → proxy with `.add_argument()`
- `add_mutually_exclusive_group(required=)` → proxy with `.add_argument()`
- `add_subparsers(dest=)` → proxy with `.add_parser(name)`
- `parse_args()` → `Namespace`, `parse_known_args()` → `(Namespace, extras)`
- `formatter_class=` for custom help formatting

Everything from argparse that saxargparse intentionally removes raises a **loud, actionable error** at construction or `add_argument()` time — never a silent misbehaviour:

| Argparse idiom | Result |
|---|---|
| `action='store_true'` | `TypeError` — use `flag=True` |
| `action='append'` / `'count'` / `'store_const'` | `TypeError` — write a handler body |
| `nargs='?'` with `const=` | `TypeError` — use two handlers on one option string |
| `parents=[base]` | `NotImplementedError` — use class inheritance |
| `conflict_handler='resolve'` | `NotImplementedError` — only `'error'` |
| `parse_intermixed_args()` | `NotImplementedError` |
| `FileType` / `BooleanOptionalAction` | `ImportError` |

One behavioural difference from argparse: parse errors raise `ArgumentError` instead of calling `sys.exit(2)`. Wrap in `try / except ArgumentError` for the old behavior:

```python
import sys

from saxargparse import ArgumentError

try:
    ns = p.parse_args(argv)
except ArgumentError as exc:
    print(f'error: {exc}', file=sys.stderr)
    sys.exit(2)
```

`--help` and `--version` still call `SystemExit(0)` — unchanged.

**For new code**, prefer `SAXParser` (declarative) or `Parser` (imperative). The facade exists for migration, not as a recommended style.

## Comparison with argparse

| argparse | saxargparse |
|---|---|
| `ArgumentParser()` + `add_argument()` | `SAXParser` subclass with `@argument` decorators |
| `args = parser.parse_args()` returns `Namespace` | `handler.parse()` mutates the handler; `self.x` is your state. Or `ArgumentParser.parse_args()` for the argparse-shaped path |
| `action='store_true'` | `flag=True` |
| `action='append'` | handler body: `self.x = getattr(self, 'x', []) + [ev.values]` |
| `action='count'` | handler body: `self.x = getattr(self, 'x', 0) + 1` |
| `const=...` with `nargs='?'` | two handlers on the same option string |
| `parse_known_args()` | `parser.parse_known_args()` → `(Namespace, extras)` |
| `exit_on_error=False` | override `on_error` |
| `parents=[...]` | class inheritance |
| Custom `Action` subclasses | handler method bodies |
| `add_mutually_exclusive_group()` | `@mutex_group(...)`, or `ArgumentParser.add_mutually_exclusive_group()` |
| `add_subparsers()` + `add_parser()` | nested `SAXParser` subclasses, or `ArgumentParser.add_subparsers()` |

## Not implemented yet

- **`parse_intermixed_args`** — options and positionals must be ordered as argparse expects.
- **`parents=[...]` composition** — use class inheritance, which is strictly better (typed, IDE-navigable, no action-copying). The `ArgumentParser` facade raises `NotImplementedError`.
- **`conflict_handler='resolve'`** — only `'error'` is implemented.
- **`action='append'` / `'count'` / `'store_const'` / `'extend'`** — express as handler bodies or multi-handler patterns.
- **`FileType`, `BooleanOptionalAction`** — not exported.

## Design notes

A few choices that differ from argparse, and why:

- **Events, not namespaces.** The primary interfaces (`SAXParser`, `Parser.iter_events`) don't write into a `Namespace` — the parser owns no state, and handlers build their own targets. `--help` is testable without subprocess gymnastics; each argument is independently testable; `parse_into(Config)` and handler-methods coexist on the same event stream. The `ArgumentParser` facade and `Parser.parse_args()` add a `Namespace`-shaped API on top, but they're opt-in.
- **Per-action dispatch.** One event per action per occurrence. `-vvv` fires three `OptionEvent`s; the handler decides whether to increment, append, or ignore.
- **Per-action granularity over per-value.** `nargs='+'` produces one event with `values=[...]`, not N events. This matches how argparse's `Action.__call__` receives a list and how multi-value options are naturally consumed.
- **Errors are events.** Every parse-time failure fires an event a handler can inspect, override, or continue past. argparse's `parse_args` raises immediately; `SAXParser.parse()` does too *by default*, but every error is granularly recoverable.
- **Subparsers via class nesting.** No factory functions, no `_UNRECOGNIZED_ARGS_ATTR` plumbing, no shared-namespace surprises. A child handler reaches parent state via `self.parent.verbose` — typed, IDE-navigable, tested in isolation.
- **Migration is a first-class concern.** The `ArgumentParser` facade covers the part of argparse that maps cleanly, and fails loudly — with a message naming the replacement — on everything else.

## Requirements

Python 3.11+ required. No runtime dependencies — stdlib only.

<!-- docs:end -->

## License

**MIT AND PSF-2.0.** Dual-licensed, split by origin:

- **Original code** — the `SAXParser` and `Parser` classes, the event model, the declarative decorator surface, the argparse-compat facade, tests, examples, and documentation — is under the **MIT License**. See [`LICENSE`](https://github.com/phoenixx-666/saxargparse/blob/master/LICENSE).
- **Code derived from CPython's `Lib/argparse.py`** — `_recognizer.py`, `_formatter.py`, and `_constants.py` — is under the **Python Software Foundation License Version 2**. See [`LICENSE-PSF`](https://github.com/phoenixx-666/saxargparse/blob/master/LICENSE-PSF).

[`NOTICE`](https://github.com/phoenixx-666/saxargparse/blob/master/NOTICE) documents the split and the adaptations made to the copied code. Both licenses are permissive; downstream users must comply with the terms of the license that covers each file. The SPDX expression for the whole distribution is `MIT AND PSF-2.0`.

If you use `saxargparse` in your own project, comply with MIT for the original code and retain the PSF copyright notice for the copied portions — that's it. No copyleft, no downstream restrictions.

## Development

```bash
git clone https://github.com/phoenixx-666/saxargparse
cd saxargparse
pip install -e ".[dev]"

# tests
./run-tests.sh               # plain pytest
./run-tests.sh c             # pytest + coverage + htmlcov/

# examples — runs all, reports failures at the end
./run-examples.sh

# docs (Sphinx) — same strictness as Read the Docs
pip install -e ".[docs]"
python -m sphinx -W --keep-going -b html docs docs/_build/html

# docs, live reload while editing (also watches the docstrings)
pip install sphinx-autobuild
sphinx-autobuild docs docs/_build/html --watch src
```

Contributions welcome. Bug reports and feature requests via [GitHub Issues](https://github.com/phoenixx-666/saxargparse/issues).
