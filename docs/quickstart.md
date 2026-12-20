# Quickstart

A guided tour. Every example is runnable; every snippet is tested in the `examples/` suite.

## The declarative surface — `SAXParser`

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

# Validate after parse — __post_init__ ran at construction with defaults
if not cfg.files:
    raise ValueError('no files given')
```

For validation that must run automatically, use `SAXParser.on_end`
instead — it fires after all events, with the parsed values already
populated on the handler.

`SAXParser` compiles to a `Parser` on first `parse()`. Everything you
write as a method body runs on the corresponding event; everything you
write as a class attribute configures the compiled parser.

See:
- [SAXParser](reference/sax-parser.md) — full reference including all hooks.
- [Decorators](reference/decorators.md) — `@argument`, `@help`, `@version`, `@arg_group`, `@mutex_group`.
- [Subparsers](reference/subparsers.md) — the nested-class mechanism.

## The imperative surface — `Parser`

Same event stream, no handler class required:

```python
from saxargparse import Parser, Namespace

p = Parser(prog='tool')
p.add_argument('files', nargs='+')
p.add_argument('-v', '--verbose', flag=True)

ns = p.parse_args(['-v', 'a.txt'])
# Namespace(files=['a.txt'], verbose=True)
```

Or fill a dataclass:

```python
from dataclasses import dataclass, field

@dataclass
class Config:
    files: list[str] = field(default_factory=list)
    verbose: bool = False

cfg = p.parse_into(Config, ['-v', 'a.txt'])
```

Or iterate raw events:

```python
for ev in p.iter_events(['-v', 'a.txt']):
    print(ev)
```

See:
- [Parser](reference/parser.md) — every method.
- [Events](reference/events.md) — every event type.

## Errors are events

```python
class CLI(SAXParser):
    def on_invalid_value(self, ev):
        self.errors = getattr(self, 'errors', []) + [ev.message]
        # returning normally → parse continues
```

Override `on_error` for a catch-all policy, or one of the specific hooks
(`on_invalid_value`, `on_mutex_violation`, `on_duplicate`, …) for
targeted handling. Defaults raise `ArgumentError`, matching argparse.

See:
- [SAXParser hooks](reference/sax-parser.md#error-hooks)
- [Error events](reference/events.md#errors)

## Migrating from argparse

```python
from saxargparse import ArgumentParser

p = ArgumentParser(prog='tool')
p.add_argument('files', nargs='+')
p.add_argument('-v', '--verbose', flag=True)
ns = p.parse_args()
```

The facade matches argparse for a large subset, and raises
`NotImplementedError` or `TypeError` with actionable messages for
everything else. See [argparse compat](reference/compat.md).