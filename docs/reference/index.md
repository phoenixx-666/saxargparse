# API Reference

Every public class and function in `saxargparse`, auto-generated from
the source code's docstrings.

## By category

### Parser classes

- [**`SAXParser`**](sax-parser.md) — declarative base class. Subclass,
  decorate methods, call `parse()`.
- [**`Parser`**](parser.md) — imperative engine. Register actions, fold
  events into a target, or iterate raw events.
- [**`ArgumentParser`**](compat.md) — argparse-compatible facade for
  gradual migration.

### Decorators

- [**`@argument`**](decorators.md#saxargparse._sax.argument),
  [**`@help`**](decorators.md#saxargparse._sax.help),
  [**`@version`**](decorators.md#saxargparse._sax.version) — attach
  actions to `SAXParser` methods.
- [**`@arg_group`**](decorators.md#saxargparse._sax.arg_group) — group
  actions into a help section. Has `.begin()` / `.end()` for bracket
  mode.
- [**`@mutex_group`**](decorators.md#saxargparse._sax.mutex_group) —
  mutually exclusive actions. Has `.begin()` / `.end()` for bracket
  mode.

### Data structures

- [**`Action`, `HelpAction`, `VersionAction`, `make_action`**](actions.md)
- [**`ArgGroup`, `MutexGroup`**](groups.md)
- [**`SubParsersAction`**](subparsers.md)

### Events

- [**All events**](events.md) — full taxonomy with attributes.

### Utilities

- [**`ArgumentError`, `ArgumentTypeError`, `Namespace`**](utilities.md)
- [**Constants**](utilities.md#constants) — `SUPPRESS`, `OPTIONAL`, etc.

## Stability

Everything documented here is public. Symbols beginning with `_` are
implementation details and may change between 0.x releases. The event
stream contract, however, is stable: event types, field names, and
ordering guarantees documented in [Events](events.md) will not break in
a patch or minor release.