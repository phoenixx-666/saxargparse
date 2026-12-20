# Structuring a SAXParser

The reference for [`SAXParser`](../reference/sax-parser.md) lists every
hook and attribute. This page is about *how to arrange them* — which
patterns read well, which don't, and why.

## What goes in the class body

The class body is the CLI. Every `@argument`-decorated method
contributes one action; every class attribute configures the compiled
parser. Two things follow from that:

- **Order matters for rendering.** Methods appear in `--help` in
  declaration order (within each group). A reader scrolling the help
  output should see the same order they'd get from scrolling the
  source.
- **Group them logically.** Related options want to be adjacent so
  the group tag (`@arg_group`) reads as a section rather than an
  arbitrary cut.

A typical layout:

```python
class CLI(SAXParser):
    PROG = 'tool'
    DESCRIPTION = 'process files'
    VERSION = '1.0.0'

    # positionals first — they're the mandatory arguments
    @argument('files', nargs='+', metavar='FILE')
    def _files(self, ev):
        self.files = ev.values

    # global options next
    @argument('-v', '--verbose', flag=True)
    def _verbose(self, ev):
        self.verbose = True

    # grouped options — one section per logical concern
    @arg_group('Output', description='where to write')
    @argument('-o', '--output', metavar='FILE')
    def _output(self, ev):
        self.output = ev.values

    @arg_group('Output')
    @argument('--stdout', flag=True)
    def _stdout(self, ev):
        self.stdout = True

    # subparsers last, after all parent-level options
    class Convert(SAXParser):
        name = 'convert'
        # ...
```

The subparser classes going last is stylistic — they'd render
correctly anywhere — but it keeps the parent-level options readable
without interleaved nested classes breaking the visual flow.

## State: `self` vs. `self.sink`

By default, `self.sink is self`. `self.verbose = ev.values` writes to
the handler and to the sink — they're the same object. That's the right
default for a leaf CLI.

Two cases where `sink=` matters:

**1. Flat dataclass target.** If you have a `Config` dataclass that
accumulates fields from parent and child handlers, pass it as the sink:

```python
@dataclass
class Config:
    verbose: bool = False
    files: list[str] = field(default_factory=list)

class CLI(SAXParser):
    def __init__(self, sink=None):
        super().__init__(sink=sink or Config())

    @argument('-v', '--verbose', flag=True)
    def _verbose(self, ev):
        self.sink.verbose = True
```

Now `CLI().parse(...)` returns the `Config`. No `self.verbose` exists
on the handler — only on the sink. This is the "handler is stateless,
state lives elsewhere" pattern.

**2. Subparser inheritance.** A child handler inherits `parent.sink`
automatically. You write `self.sink.files = ...` in the child and it
lands on the same `Config`. This is how a flat dataclass accumulates
across the whole command tree without any merging logic.

**When to choose which:**

| Use | Pattern |
|---|---|
| Single-class CLI, no subcommands | Default (`sink is self`) |
| Multi-class CLI with a flat `Config` | `sink=Config()` passed at the root |
| Per-class isolated state | `sink=self` set explicitly in `__init__` |
| Dataclass-with-validation | `sink=Config()`, plus `__post_init__` |

The third is rare — it's mostly useful when you're composing two
handlers that need independent state. The fourth is the most common:
`Config.__post_init__` becomes the place for cross-field validation
("verbose requires output").

## Class-level defaults

A boolean flag declared with `flag=True` only sets its attribute when
the flag actually fires. If you read it later (from `on_end`, from a
subparser's method body, from post-parse inspection), you need a
default:

```python
class CLI(SAXParser):
    verbose: bool = False
    dry_run: bool = False

    @argument('-v', '--verbose', flag=True)
    def _verbose(self, ev):
        self.verbose = True
```

Now `cli.verbose` is always defined, even with empty argv. Without the
class-level default, `cli.verbose` raises `AttributeError` on the
non-verbose run. This is the single most common gotcha for new users.

The same applies to `sink=Config()` targets — `@dataclass` gives you
defaults for free via `field(default=...)`, but a plain class with no
`__init__` doesn't.

## Lifecycle hooks in practice

`on_start` and `on_end` bracket the parse. They're useful for:

- **Timing.** `self._t0 = time.monotonic()` in `on_start`,
  `self._elapsed = time.monotonic() - self._t0` in `on_end`.
- **Error collection.** A handler that collects errors wants an empty
  list at `on_start`, and a final decision at `on_end`:

  ```python
  def on_start(self, ev):
      self.errors = []

  def on_invalid_value(self, ev):
      self.errors.append(ev.message)

  def on_end(self, ev):
      if self.errors:
          raise SystemExit(f'{len(self.errors)} bad values')
  ```

- **Cross-field validation** that isn't expressible in `__post_init__`
  (because the object isn't a dataclass, or because it needs handler
  context).

`on_end` is LIFO for subparsers — the child's `on_end` fires before
the parent's. That's the right ordering for "child finalizes its own
work while parent state is still live." A parent that wants to inspect
a child's result can do so in `on_end`; the child has already run by
that point.

## Error hooks: two strategies

The default `on_error` raises `ArgumentError` on every error event.
Two alternatives are common:

### Warn-and-continue

Override the *specific* hooks to log and return:

```python
def on_invalid_value(self, ev):
    print(f'warning: {ev.message}', file=sys.stderr)
    # returning normally → parse continues

def on_duplicate(self, ev):
    print(f'warning: {ev.message}', file=sys.stderr)
```

Each error event fires once, the parse continues to the next token,
and the handler's state is partially populated. At `on_end`, the user
sees all collected errors rather than just the first. This is
`click`'s default behavior, and it's the right choice for interactive
CLIs where the user can re-run with corrections.

### Collect-and-raise-on-end

Same idea, but raise once at `on_end`:

```python
def on_error(self, ev):
    self.errors = getattr(self, 'errors', []) + [ev.message]

def on_end(self, ev):
    if self.errors:
        raise ArgumentError(None, '\n'.join(self.errors))
```

Every error is collected, the parse completes, then a single
aggregated `ArgumentError` surfaces all of them at once. This is
better than warn-and-continue when errors are correlated — the user
gets the full picture in one round-trip instead of N.

### Which to pick

| CLI style | Strategy |
|---|---|
| Interactive (user can re-run) | Warn-and-continue |
| Batch / scripted | Collect-and-raise-on-end |
| Library entry point | Default (`on_error` raises immediately) |
| Strict validation | Default + validate in `__post_init__` |

The default is correct for library entry points: fail fast, let the
caller catch `ArgumentError`. Interactive CLIs should override.

## Subparser state access

Children read parent state via `self.parent`:

```python
class Git(SAXParser):
    verbose: bool = False

    @argument('-v', '--verbose', flag=True)
    def _verbose(self, ev):
        self.verbose = True

    class Commit(SAXParser):
        name = 'commit'

        def on_end(self, ev):
            if self.parent.verbose:
                print('verbose commit', file=sys.stderr)
```

Note the `verbose: bool = False` on `Git` — without it, the child's
`self.parent.verbose` raises on non-verbose runs. Same class-level
default rule as before, but the error is more surprising because it
happens across a class boundary.

The alternative — `getattr(self.parent, 'verbose', False)` — works
too, but it's worse: it silently swallows the "I misspelled
`verbose`" case. The class-level default makes the attribute typed,
documented, and IDE-navigable.

## Testing strategy

Each handler is independently testable:

```python
def test_commit_message():
    cli = Git.Commit()
    cli.parse(['-m', 'fix bug'])
    assert cli.message == 'fix bug'
```

The child parser works standalone — no parent needed, no `sys.argv`
manipulation, no subprocess. The `parse()` call is the entire
interface.

For a full-tree test, parse the root and inspect:

```python
def test_full_tree():
    cli = Git()
    cli.parse(['commit', '-m', 'wip'])
    assert cli.command == 'commit'
    commit = cli._subhandlers['commit']
    assert commit.message == 'wip'
```

`_subhandlers` is the introspection map. Not the prettiest API, but
it's what you need when the parsed values live on child handler
instances rather than on a flat `Config`.

## Anti-patterns

**Reading `sys.argv` directly in a handler body.** Use `self.parent.x`
or `self.sink.x`. `parse()` owns argv; handler bodies own semantics.

**Two handlers sharing an attribute name in a flat sink.** If
`Git.verbose` and `Git.Commit.verbose` both write `self.sink.verbose`,
the last one wins arbitrarily. Either use different dests or use
per-handler sinks (`sink=self` in each).

**Overriding `on_error` globally but forgetting `on_mutex_violation`.**
The default `on_mutex_violation` delegates to `on_error`, so a global
override covers it. But if you override `on_mutex_violation`
specifically to "last wins", the global `on_error` no longer applies
for that event. Both overrides are independent.

**Doing I/O in a handler body.** The handler is the parser's
consumer, not the program's main. Write to `self.<state>`, then act
on the state in `main()` after parse returns. This keeps handlers
testable (no subprocess capture needed) and keeps the parse phase
declarative.

## See also

- [`SAXParser` reference](../reference/sax-parser.md) — every hook and
  class attribute.
- [Decorators reference](../reference/decorators.md) — `@argument`,
  `@help`, `@version`, `@arg_group`, `@mutex_group`.
- [Migrating from argparse](migration.md) — before/after walkthrough.
