# Consuming events directly

`SAXParser.parse()` is one way to consume the event stream. `iter_events()`
is the other — the raw primitive, useful when you want a custom fold or
a side-effect-heavy consumer.

The reference for the [`Event`](../reference/events.md) types lists every
class and field. This page is about **what to build with them**.

## When to reach for `iter_events()`

Three situations:

1. **Folding into something other than a `Namespace` or dataclass.** A
   dict, an argparse-compatible object, a tree, a protocol buffer — any
   target with attribute- or key-based storage.
2. **Two-pass processing.** Validate every token first, then act. Useful
   when "start processing" has side effects that should wait until the
   full argv is known-good.
3. **Forwarding to another consumer.** Plugin dispatch, RPC bridging, or
   a dispatcher that hands each event to a different handler based on
   destination.

For the one-shot "parse args, get results" case, `SAXParser.parse()` or
`Parser.parse_args()` is shorter and clearer. `iter_events()` is the
escape hatch for everything else.

## Pattern: dict target

```python
from saxargparse import Parser, OptionEvent, PositionalEvent, DefaultEvent, EndEvent

p = Parser(prog='tool')
p.add_argument('files', nargs='+')
p.add_argument('-v', '--verbose', flag=True)

result = {}
for ev in p.iter_events(['-v', 'a.txt']):
    if isinstance(ev, (OptionEvent, PositionalEvent)):
        result[ev.action.dest] = ev.values
    elif isinstance(ev, DefaultEvent):
        result.setdefault(ev.action.dest, ev.value)
    elif isinstance(ev, EndEvent) and ev.extras:
        raise SystemExit(f'unrecognized: {ev.extras}')

# result == {'files': ['a.txt'], 'verbose': True}
```

Three things this shows:

- **Defaults are opt-in.** `DefaultEvent` only fires for actions the
  parser didn't see. `setdefault` makes the "explicit value wins" rule
  visible.
- **Extras only appear at `EndEvent`.** There's no `UnknownOptionEvent`
  *and* an extras accumulator — the extras list is built up during the
  parse and delivered once at the end. If you want incremental
  unknown-token notification, hook `UnknownOptionEvent` too.
- **Action is the key.** `ev.action.dest` is the attribute name, so
  `result` looks like a `Namespace` on the surface.

## Pattern: two-pass validation

A CLI that "does something irreversible" wants to validate every token
before acting. Two passes:

```python
p = Parser(prog='deploy')
p.add_argument('target')
p.add_argument('--force', flag=True)
p.add_argument('--config', required=True)

# Pass 1: collect all events. Validate without acting.
events = list(p.iter_events(['prod', '--config', 'c.toml']))

errors = [ev for ev in events if isinstance(ev, ErrorEvent)]
if errors:
    for ev in errors:
        print(f'error: {ev.message}', file=sys.stderr)
    raise SystemExit(1)

# Pass 2: act on the events. No new errors possible.
for ev in events:
    if isinstance(ev, OptionEvent) or isinstance(ev, PositionalEvent):
        if ev.action.dest == 'target':
            deploy(ev.values)
```

The first pass is a "dry run" that catches every error. The second acts
with confidence that nothing will fail. This is strictly better than
wrapping `parse()` in `try/except` for interactive CLIs — the user sees
all errors at once, and the irreversible side effects only happen after
full validation.

`list(p.iter_events(...))` is safe because the parser doesn't mutate
state between events. Each `iter_events()` call is independent.

## Pattern: forward unknown tokens to a second parser

A plugin host that owns `--plugin-*` options:

```python
host = Parser(add_help=False)
host.add_argument('file')

plugin = Parser(add_help=False)
plugin.add_argument('--plugin-foo')
plugin.add_argument('--plugin-bar', flag=True)

ns, extras = host.parse_known_args(['main.txt', '--plugin-foo', 'x'])
# ns.file == 'main.txt'
# extras == ['--plugin-foo', 'x']

plugin_ns, remaining = plugin.parse_known_args(extras)
# plugin_ns.plugin_foo == 'x'
# remaining == []
```

The two `parse_known_args` calls compose because each one extracts what
it understands and passes the rest forward. No custom event handling
needed — the parser's own "extras accumulation" is the mechanism.

For a proper plugin registry, do the same but loop:

```python
for plugin in registry.values():
    ns, extras = plugin.parse_known_args(extras)
    if not extras:
        break
```

If `extras` survives every plugin, `parse_args` at the end will raise
"unrecognized arguments" — which is the right behavior. If it doesn't,
every plugin's dest lands somewhere.

## Pattern: audit log

A CLI that wants to record every option occurrence for audit purposes:

```python
class AuditLog:
    def __init__(self):
        self.entries = []

    def record(self, ev):
        if isinstance(ev, (OptionEvent, PositionalEvent)):
            self.entries.append({
                'dest': ev.action.dest,
                'option': getattr(ev, 'option_string', None),
                'values': ev.values,
            })

log = AuditLog()
for ev in parser.iter_events(argv):
    log.record(ev)
```

The event stream is append-only, so the audit log is a strict recording
of what happened in order. No deduplication, no "last value wins" — if
the user passed `--tag a --tag b`, the audit log has two entries.
`parse_args` on the same argv would have one (`tags == ['a', 'b']` or
last-wins depending on handler body — see the reference).

For a security-sensitive CLI, this is the difference between "what did
the user want?" (final state) and "what did the user do?" (audit log).
Both are worth recording, and the event stream is the only place both
are available.

## Pattern: forwarding events to a SAXParser

`SAXParser.parse()` is implemented as `iter_events()` + dispatch. You
can do the same — wrap a `SAXParser` in a custom consumer:

```python
handler = MyHandler()
for ev in parser.iter_events(argv):
    if isinstance(ev, ErrorEvent):
        log_error(ev)
        continue
    handler._dispatch(ev)
```

The `_dispatch` method is private, but it's stable in practice — it's
the single entry point `parse()` uses. If you want to layer logging,
metrics, or tracing on top of a handler without subclassing, this is
the hook.

**Caveat:** `_dispatch` reads `self._stack` for subparser state. If the
events include `SubparserStartEvent` / `SubparserEndEvent`, the handler
expects to be the one driving those transitions. Don't interleave events
from two parsers into one handler — the stack bookkeeping will get
confused.

## Pattern: splitting the event stream

Two parsers, one argv, one split:

```python
option_parser = Parser(add_help=False)
option_parser.add_argument('-v', '--verbose', flag=True)

positional_parser = Parser(add_help=False)
positional_parser.add_argument('files', nargs='+')

# Run the option parser first — it collects only options
_, remaining = option_parser.parse_known_args(argv)

# Then the positional parser — it consumes the leftovers
ns, extras = positional_parser.parse_known_args(remaining)
```

This is exactly `parse_intermixed_args`'s job, but `iter_events()` lets
you express it directly when the split is more complex (e.g.
`--flag`-specific routing).

## The dispatch table

For reference, the full event-to-hook mapping that `SAXParser._dispatch`
implements:

| Event | Hook (default behavior) |
|---|---|
| `StartEvent` | `on_start` (no-op) |
| `EndEvent` | `on_end` (no-op) |
| `OptionEvent` / `PositionalEvent` | the bound `@argument` method |
| `DefaultEvent` | `on_default` (no-op) |
| `HelpRequestedEvent` | `@help` body or `on_help` (prints, exits) |
| `VersionRequestedEvent` | `@version` body or `on_version` (prints, exits) |
| `SubparserStartEvent` | `on_subparser_start` (no-op) |
| `SubparserEndEvent` | `on_subparser_end` (no-op) |
| `WarningEvent` | `on_warning` (stderr) |
| `UnknownOptionEvent` | `on_unknown_option` (silent) |
| `UnknownPositionalEvent` | `on_unknown_positional` (silent) |
| `ErrorEvent` and subclasses | specific `on_*` hook, falling through to `on_error` (raises) |

If you implement your own consumer instead of using `SAXParser`, this
table is what you'd reimplement — either as a chain of `isinstance`
checks (like `_dispatch`) or a `match` statement.

## When not to use events

Two cases where `iter_events()` is the wrong tool:

1. **Simple "parse these args, get a dict/Namespace/Config" tasks.**
   `parse_args()` / `parse_into()` do the same thing in one call with
   less code.
2. **`parse_known_args()`'s behavior.** If "collect unknowns" is all
   you need, `parse_known_args` is built for that. The event-level
   equivalent is longer.

`iter_events()` earns its keep when the **structure of processing** is
nonstandard — multiple passes, custom targets, forwarding, audit
logging. For the standard cases, the higher-level APIs are clearer.

## See also

- [`Event` reference](../reference/events.md) — every event type and
  its fields.
- [`Parser` reference](../reference/parser.md) — `iter_events`,
  `parse_into`, `parse_args`, `parse_known_args`.
- [Structuring a SAXParser](handlers.md) — the handler-driven path.
