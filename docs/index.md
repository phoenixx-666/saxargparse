# saxargparse

SAX-style event-driven command line argument parsing for Python.

Two parsers, one event model:

- **`SAXParser`** — declarative. Subclass it, decorate methods with
  `@argument`. The class **is** the CLI.
- **`Parser`** — imperative. Register actions with `add_argument()`,
  consume events with `iter_events()`, or fill a dataclass with
  `parse_into()`.

Both emit the same event stream. Classic argparse behavior is one
consumer among many.

## Install

```bash
pip install saxargparse
```

Python 3.11+.

## Hello, world

```python
from saxargparse import SAXParser, argument

class Greet(SAXParser):
    PROG = 'greet'

    @argument('name', help='who to greet')
    def _name(self, ev):
        self.name = ev.values

if __name__ == '__main__':
    g = Greet()
    g.parse()
    print(f'hello, {g.name}!')
```

```bash
$ python greet.py world
hello, world!
$ python greet.py --help
usage: greet [-h] name
```

Three things stand out:

1. **The CLI is the class.** `Greet()` is the definition and the result.
2. **No namespace.** `self.name = ev.values` — no `args.name`, no `vars()`.
3. **Each action is a method.** Independently testable, IDE-navigable.

## Where next

- [Quickstart](quickstart.md) — a guided tour of the core features.
- [SAXParser reference](reference/sax-parser.md) — the declarative surface.
- [Parser reference](reference/parser.md) — the imperative engine.
- [Events reference](reference/events.md) — the full event taxonomy.
- [argparse compat](reference/compat.md) — migration story.