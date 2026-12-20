# Decorators

Five decorators attach actions to `SAXParser` methods. Each is
auto-documented from its docstring below.

## `@argument`

::: saxargparse._sax.argument

## `@help`

::: saxargparse._sax.help

## `@version`

::: saxargparse._sax.version

## `@arg_group`

The `arg_group` object is a singleton with three entry points:
`@arg_group(name, ...)` for tagging, `@arg_group.begin(name, ...)` and
`@arg_group.end()` for bracketing.

::: saxargparse._sax.arg_group

## `@mutex_group`

Same three-mode structure as `@arg_group`, but the semantics are
mutual exclusion instead of a help section. Silent in `--help`;
renders `[-a | -b]` in usage.

::: saxargparse._sax.mutex_group