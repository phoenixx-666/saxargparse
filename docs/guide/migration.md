# Migrating from argparse

The [`ArgumentParser`](../reference/compat.md) facade gets you most of
the way for simple CLIs. For complex ones, the facade isn't enough —
you rewrite. This page is the walkthrough for both cases.

## Two paths

**Stay on the facade.** If your CLI fits inside argparse's "options,
positionals, groups, simple subparsers" surface, `ArgumentParser` is a
genuine drop-in. Change one import and you're done.

**Rewrite to `SAXParser`.** If you use `action='append'`, `count`,
`nargs='?'` with `const`, `parents=[]`, or any `parse_intermixed_args`,
the facade will raise at construction. That's intentional — a
faithful rewrite is shorter than the workarounds.

The decision tree:

| Your argparse code uses… | Facade? | Rewrite? |
|---|---|---|
| Plain options + positionals | ✅ Facade | — |
| `flag=True`-shaped `store_true` | ✅ Facade | — |
| `add_argument_group()` | ✅ Facade | — |
| `add_mutually_exclusive_group()` | ✅ Facade | — |
| `add_subparsers()` | ✅ Facade | — |
| `action='append'` / `'count'` | — | ✅ Rewrite |
| `const=` with `nargs='?'` | — | ✅ Rewrite |
| `parents=[...]` | — | ✅ Rewrite |
| `parse_intermixed_args` | — | ✅ Rewrite |
| `FileType` / `BooleanOptionalAction` | — | ✅ Rewrite |

Even for CLIs that stay on the facade, one behavior differs — errors
raise `ArgumentError` instead of calling `sys.exit(2)`. See the
[compat reference](../reference/compat.md#one-behavioural-difference-from-argparse)
for the `try / except` wrapper if you need the old behavior.

## Walkthrough: a realistic CLI

A backup tool. The argparse version first:

```python
import argparse
from pathlib import Path

def main():
    p = argparse.ArgumentParser(
        prog='backup',
        description='Back up files to a target directory.',
    )
    p.add_argument('sources', nargs='+', type=Path)
    p.add_argument('-d', '--dest', type=Path, required=True)
    p.add_argument('-j', '--jobs', type=int, default=1)
    p.add_argument('-v', '--verbose', action='store_true')

    overwrite = p.add_mutually_exclusive_group(required=True)
    overwrite.add_argument('--replace', action='store_true')
    overwrite.add_argument('--skip', action='store_true')

    subs = p.add_subparsers(dest='command', required=True)

    verify = subs.add_parser('verify', help='verify an archive')
    verify.add_argument('archive', type=Path)
    verify.add_argument('--deep', action='store_true')

    inspect = subs.add_parser('inspect', help='list contents')
    inspect.add_argument('archive', type=Path)

    args = p.parse_args()

    if args.verbose:
        print(f'backing up {args.sources} to {args.dest}')

    if args.command == 'verify':
        run_verify(args.archive, args.deep)
    elif args.command == 'inspect':
        run_inspect(args.archive)
```

### Step 1: replace `ArgumentParser`

```python
from saxargparse import SAXParser, argument
```

Delete the `argparse.ArgumentParser(...)` call; the class attributes
replace the constructor. Delete `p.add_argument(...)` calls; the
`@argument` decorators replace them. Delete the `args = p.parse_args()`
line; `parse()` returns `self.sink` (default `self`).

```python
from pathlib import Path
from saxargparse import SAXParser, argument, mutex_group

class Backup(SAXParser):
    PROG = 'backup'
    DESCRIPTION = 'Back up files to a target directory.'

    @argument('sources', nargs='+', type=Path)
    def _sources(self, ev):
        self.sources = ev.values

    @argument('-d', '--dest', type=Path, required=True)
    def _dest(self, ev):
        self.dest = ev.values

    @argument('-j', '--jobs', type=int, default=1)
    def _jobs(self, ev):
        self.jobs = ev.values

    @argument('-v', '--verbose', flag=True)
    def _verbose(self, ev):
        self.verbose = True

    @mutex_group('overwrite', required=True)
    @argument('--replace', flag=True)
    def _replace(self, ev):
        self.replace = True

    @mutex_group('overwrite', required=True)
    @argument('--skip', flag=True)
    def _skip(self, ev):
        self.skip = True

    class Verify(SAXParser):
        name = 'verify'
        help = 'verify an archive'

        @argument('archive', type=Path)
        def _archive(self, ev):
            self.archive = ev.values

        @argument('--deep', flag=True)
        def _deep(self, ev):
            self.deep = True

        def on_end(self, ev):
            run_verify(self.archive, getattr(self, 'deep', False))

    class Inspect(SAXParser):
        name = 'inspect'
        help = 'list contents'

        @argument('archive', type=Path)
        def _archive(self, ev):
            self.archive = ev.values

        def on_end(self, ev):
            run_inspect(self.archive)


def main():
    b = Backup()
    b.parse()
    if getattr(b, 'verbose', False):
        print(f'backing up {b.sources} to {b.dest}')
```

Two changes worth naming:

- **`action='store_true'` → `flag=True`.** Same semantics, one keyword
  shorter.
- **`add_argument_group` / `add_mutually_exclusive_group` → decorators.**
  The `@mutex_group('overwrite', required=True)` tag does the work.
  No intermediate proxy object.

### Step 2: replace the `if args.command ==` dispatch

The argparse version branches on `args.command`. The saxargparse version
puts the branch's body into the child's `on_end`. This is the biggest
structural change, and it's a good one:

```python
# Before (argparse):
if args.command == 'verify':
    run_verify(args.archive, args.deep)

# After (saxargparse):
class Verify(SAXParser):
    def on_end(self, ev):
        run_verify(self.archive, getattr(self, 'deep', False))
```

Why it's better:

- **No `args` reconstruction.** The child handler already has
  `self.archive` and `self.deep` — no need to unpack from a
  multi-level `Namespace`.
- **Testable in isolation.** `Backup.Verify().parse(['file.tar'])`
  runs the verify path with no parent and no `argparse` gymnastics.
- **The dispatch is structural.** Adding a third subcommand means adding
  a third class. No `if` chain to edit.

### Step 3: convert `getattr(args, ...)` patterns

The argparse version probably has `getattr(args, 'verbose', False)` calls
somewhere. Replace with class-level defaults:

```python
class Backup(SAXParser):
    verbose: bool = False
    jobs: int = 1

    # ... rest
```

Now `self.verbose` is always defined. Same defensive-`getattr` purpose,
one line per attribute instead of N call sites.

## `action='append'` → handler body

Argparse:

```python
p.add_argument('--tag', action='append', default=[])
# args.tag == ['a', 'b'] after --tag a --tag b
```

Saxargparse:

```python
@argument('--tag', metavar='TAG')
def _tag(self, ev):
    self.tags = getattr(self, 'tags', []) + [ev.values]
```

The handler runs once per occurrence; the list grows. `getattr(self,
'tags', [])` handles the first-occurrence case (no prior list) without
needing a default on the action.

## `action='count'` → handler body

Argparse:

```python
p.add_argument('-v', action='count', default=0)
# args.v == 2 after -vv
```

Saxargparse:

```python
@argument('-v', flag=True)
def _v(self, ev):
    self.v = getattr(self, 'v', 0) + 1
```

Same pattern. `-vvv` produces three `OptionEvent`s, the handler runs
three times, `self.v == 3`.

## `nargs='?'` with `const` → two handlers

Argparse:

```python
p.add_argument('--color', nargs='?', const='auto', metavar='WHEN')
# --color       → 'auto'
# --color red   → 'red'
# absent        → None
```

Saxargparse:

```python
@argument('--color', flag=True, help='auto-detect')
def _color_auto(self, ev):
    self.color = 'auto'

@argument('--color', metavar='WHEN', help='explicit')
def _color_set(self, ev):
    self.color = ev.values
```

Two methods, one option string. Dispatch picks the longest match:
`--color red` matches `_color_set` (1 token consumed); `--color` alone
matches `_color_auto` (0 tokens). The flag form and value form are
structurally distinct, so the mixed `--color=red` also works.

## `parents=[base]` → class inheritance

Argparse:

```python
common = argparse.ArgumentParser(add_help=False)
common.add_argument('-v', '--verbose', action='store_true')
common.add_argument('--config', type=Path)

app1 = argparse.ArgumentParser(parents=[common])
app1.add_argument('--app1-flag', action='store_true')

app2 = argparse.ArgumentParser(parents=[common])
app2.add_argument('--app2-flag', action='store_true')
```

Saxargparse:

```python
class Common(SAXParser):
    @argument('-v', '--verbose', flag=True)
    def _v(self, ev):
        self.verbose = True

    @argument('--config', type=Path)
    def _config(self, ev):
        self.config = ev.values


class App1(Common):
    @argument('--app1-flag', flag=True)
    def _a1(self, ev):
        self.app1_flag = True


class App2(Common):
    @argument('--app2-flag', flag=True)
    def _a2(self, ev):
        self.app2_flag = True
```

The inheritance version is strictly better:

- **Typed.** `App1().verbose` works; `parents=` in argparse shares a
  `Namespace` so type inference is lost.
- **Mutable-default-safe.** argparse's `parents=` copies actions, and
  a mutable default on a base parser can leak into derived parsers.
  Class inheritance has no such issue.
- **Override-friendly.** A subclass can shadow a base method by name
  (same attribute name = the subclass wins). argparse's `parents=`
  has no override mechanism.

## `parse_intermixed_args` → parse_args

If your argv requires intermixed options and positionals:

```bash
$ tool --flag1 file1 --flag2 file2  # requires intermixed
```

Saxargparse doesn't support intermixed ordering. Two options:

1. **Restructure argv.** `tool --flag1 --flag2 file1 file2` — options
   first, positionals after. Matches argparse's non-intermixed mode.
   Most CLIs accept this; document it as the canonical form.
2. **Custom consumer.** If you truly need intermixed, iterate
   `iter_events()` yourself (see [Consuming events](events.md)). The
   event stream is in strict argv order, so you can partition it
   manually.

The facade raises `NotImplementedError` on `parse_intermixed_args`,
which is the right response — silent divergence would be worse.

## Error handling

Argparse's default: `sys.exit(2)` on error, with usage printed to
stderr. Saxargparse's default: raise `ArgumentError`.

If your code calls `main()` and lets it exit:

```python
# Before (argparse):
if __name__ == '__main__':
    main()                      # exits 2 on error

# After (saxargparse):
if __name__ == '__main__':
    raise SystemExit(Backup().main())   # main() returns the code
```

`SAXParser.main()` wraps `parse()` in `try/except SystemExit` and
returns the exit code as an integer. The `raise SystemExit(...)` at
the top level is the standard idiom.

If your code catches the error:

```python
# Before (argparse):
try:
    args = p.parse_args()
except SystemExit:
    handle()

# After (saxargparse):
try:
    b = Backup()
    b.parse()
except ArgumentError as exc:
    print(f'error: {exc}', file=sys.stderr)
    sys.exit(2)
```

The exception type changes, the behavior is identical.

For partial-error recovery (interactive CLIs), override the specific
`on_error` hooks — see [Structuring a SAXParser](handlers.md#error-hooks-two-strategies).

## What not to migrate

Two things are easier to leave as-is:

1. **`argparse`-based libraries you import.** If a dependency takes an
   `ArgumentParser` instance, don't pass an `ArgumentParser` facade —
   the API surface differs too much. Wrap instead.
2. **One-off scripts under 50 lines.** The migration overhead isn't
   worth it for a 3-argument script. `ArgumentParser` from the facade
   is genuinely zero-cost; anything larger, `SAXParser` pays off.

## A migration checklist

1. Replace `import argparse` with `from saxargparse import SAXParser, argument` (or `ArgumentParser` if staying on the facade).
2. Convert the `ArgumentParser(...)` constructor into `SAXParser` class attributes (`PROG`, `DESCRIPTION`, `EPILOG`, `VERSION`).
3. Convert each `p.add_argument(...)` to an `@argument(...)` on a method.
4. Convert `action='store_true'` / `'store_false'` to `flag=True`.
5. Convert `action='append'` / `'count'` / `'store_const'` to handler-body accumulation.
6. Convert `add_argument_group()` to `@arg_group` (tag or bracket).
7. Convert `add_mutually_exclusive_group()` to `@mutex_group`.
8. Convert `add_subparsers()` + `add_parser()` to nested classes.
9. Convert `args.command ==` dispatch to child `on_end` methods.
10. Convert `getattr(args, x, default)` to class-level defaults on the handler.
11. Replace `parse_intermixed_args` with `parse_args` (and reorder argv).

Once done, `--help` output is byte-identical to the argparse version
(we use the same formatter), errors raise `ArgumentError`, and the
code is measurably shorter for anything over ~5 options.

## See also

- [`ArgumentParser` reference](../reference/compat.md) — the facade
  contract in full.
- [`SAXParser` reference](../reference/sax-parser.md) — the rewrite target.
- [Structuring a SAXParser](handlers.md) — patterns for the new style.
