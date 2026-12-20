# Building a git-style CLI

Multi-command CLIs (`git commit`, `git push`, `kubectl get`, `docker
run`) are the canonical subparser use case. This page walks through the
full pattern — no `add_parser()`, no shared namespace, no string
plumbing.

The reference for [`SubParsersAction`](../reference/subparsers.md) has
the low-level details. This page is the design walkthrough.

## The shape

`git` has three levels: a top-level CLI, a group of commands
(`remote`), and leaf commands (`add`, `remove`). Each level is a class.

```python
from saxargparse import SAXParser, argument

class Git(SAXParser):
    PROG = 'git'
    SUBPARSERS_DEST = 'command'
    SUBPARSERS_REQUIRED = True

    # Top-level options — apply to every subcommand
    @argument('-v', '--verbose', flag=True)
    def _verbose(self, ev):
        self.verbose = True

    @argument('--no-pager', flag=True)
    def _no_pager(self, ev):
        self.no_pager = True

    class Commit(SAXParser):
        name = 'commit'
        help = 'record changes'

        @argument('-m', '--message', metavar='MSG')
        def _message(self, ev):
            self.message = ev.values

        @argument('-a', '--all', flag=True)
        def _all(self, ev):
            self.all = True

    class Push(SAXParser):
        name = 'push'
        help = 'update remote refs'
        aliases = ['p']

        @argument('remote', nargs='?')
        def _remote(self, ev):
            self.remote = ev.values

    class Remote(SAXParser):
        name = 'remote'
        help = 'manage remotes'

        SUBPARSERS_DEST = 'subcommand'
        SUBPARSERS_REQUIRED = True

        class Add(SAXParser):
            name = 'add'
            help = 'add a remote'

            @argument('name')
            def _name(self, ev):
                self.name = ev.values

            @argument('url')
            def _url(self, ev):
                self.url = ev.values

        class Remove(SAXParser):
            name = 'remove'
            aliases = ['rm']
            help = 'remove a remote'

            @argument('name')
            def _name(self, ev):
                self.name = ev.values
```

That's the full structure. No decorator on the subparser classes, no
`add_parser()` calls. Nested classes **are** subparsers.

## Why class nesting instead of `add_parser()`

Argparse requires imperative registration:

```python
subs = p.add_subparsers(dest='command')
commit = subs.add_parser('commit', help='record changes')
commit.add_argument('-m')
# ...
```

Three things wrong with that for a large CLI:

1. **The class body isn't the CLI.** The definitions live inside a
   `build_parser()` function; the CLI has no single source of truth.
2. **No inheritance.** Argparse's `parents=[]` is the only composition
   mechanism, and it's shared-namespace-based.
3. **Subcommands aren't independently testable.** `commit.parse_args()`
   isn't available — only the root parser is.

Class nesting fixes all three. Each class is the CLI for its level,
standalone-parsable, inheritable.

## Naming rules

The subcommand name comes from one of three places, in priority order:

1. **`name` attribute** on the class (own or inherited)
2. **Attribute name** — the enclosing class body's variable name
3. **Class name** — literal, no case transformation

```python
class Git(SAXParser):
    class Commit(SAXParser):
        name = 'commit'         # → 'commit'

    class Push(SAXParser):
        pass                    # → 'Push' (class name, not lowercased)

    p = PushParser              # → 'p' (attribute name)
```

Two conventions worth adopting:

- **Always set `name` explicitly.** The fallback exists for brevity, but
  explicit names are self-documenting and immune to accidental renames.
- **Opt out with `name = None`.** A nested helper class that subclasses
  `SAXParser` but shouldn't register as a subcommand:

  ```python
  class _AuthMixin(SAXParser):
      name = None
      def on_start(self, ev):
          self.authenticate()

  class Commit(_AuthMixin):
      name = 'commit'
      # inherits on_start from mixin
  ```

  `_AuthMixin` is skipped; `Commit` registers normally.

## Aliases

`aliases = ['p']` gives the subcommand a second spelling:

```python
class Push(SAXParser):
    name = 'push'
    aliases = ['p', 'up']
```

After that, `git push`, `git p`, and `git up` all dispatch to `Push`.

The **canonical** name (`'push'`) is what goes into `SUBPARSERS_DEST`,
regardless of which spelling the user typed:

```python
g = Git()
g.parse(['p'])
assert g.command == 'push'    # canonical, not 'p'
```

If you need the typed spelling — for logging or "did they use the alias?"
detection — read it from `SubparserStartEvent.name` in a custom
`on_subparser_start` hook. The event carries both `name` (typed) and
`canonical_name`.

## `SUBPARSERS_DEST` and `SUBPARSERS_REQUIRED`

These are the two attributes users set most often.

**`SUBPARSERS_DEST`**: the attribute name to write the chosen
subcommand's canonical name to. Default `SUPPRESS` — nothing is
recorded. Set to `'command'` to write `self.command`, `self.sink.command`,
or both (the `_dispatch` writes both when they differ).

**`SUBPARSERS_REQUIRED`**: `True` means argv must contain a subcommand.
Empty argv produces `SubparserUnknownEvent` → `ArgumentError`. Default
`False` — argv can be just options.

```python
class Git(SAXParser):
    SUBPARSERS_DEST = 'command'      # record which command ran
    SUBPARSERS_REQUIRED = True       # must pick one

    # ... subcommands
```

The other four attributes (`TITLE`, `DESCRIPTION`, `METAVAR`, `HELP`)
affect help rendering. Most CLIs set `TITLE` (so the subcommand list
gets its own section) and leave the others at defaults.

## Accessing parent state

Child handlers reach parent state via `self.parent`:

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
                print('verbose commit')
```

The **class-level default** (`verbose: bool = False`) is what makes
`self.parent.verbose` always defined. Without it, the attribute only
exists when `-v` was passed — non-verbose runs would `AttributeError`.

A three-level chain (`self.parent.parent`) works the same way. Each
level is reachable.

## Standalone testing

Any subparser is a normal `SAXParser`. It works standalone:

```python
def test_commit():
    c = Git.Commit()
    c.parse(['-m', 'fix bug'])
    assert c.message == 'fix bug'

def test_remote_add():
    r = Git.Remote.Add()
    r.parse(['origin', 'git@example.com:repo.git'])
    assert r.name == 'origin'
    assert r.url == 'git@example.com:repo.git'
```

No parent, no root parser, no argv manipulation. Each class is its own
test surface. This is the main practical win of class-nested subparsers
over `add_parser()` — testing individual subcommands doesn't require
constructing the full tree.

## Inheritance

Subclasses extend and override subparsers by name:

```python
class Base(SAXParser):
    class Commit(SAXParser):
        name = 'commit'
        help = 'record changes'
        @argument('-m', '--message')
        def _message(self, ev):
            self.message = ev.values


class Prod(Base):
    # Override: same name, subclass wins
    class Commit(Base.Commit):
        help = 'record changes (with audit log)'
        # inherits _message from Base.Commit
        @argument('--no-verify', flag=True)
        def _nv(self, ev):
            self.no_verify = True

    # Add: new subcommand
    class Reset(SAXParser):
        name = 'reset'
        help = 'reset HEAD'
```

`Prod` has both `commit` (from `Prod.Commit`) and `reset`. Base `Base`
still has only `commit`. The override-by-name rule is the same as method
override — a subclass with the same name shadows the base.

Two patterns worth noting:

- **Additive extension.** `class Prod(Base): class NewCmd(SAXParser):
  name = 'new-cmd'` — `Prod` gets all of `Base`'s subcommands plus
  `new-cmd`.
- **Replace a base subcommand.** `class Prod(Base): class Commit(Base.Commit): ...`
  — same `name`, new class, replaces `Base.Commit` in `Prod`.

## Help rendering

The parent's `--help` renders the subcommand list:

```
usage: git [-h] [-v] {commit,push,remote} ...

options:
  -h, --help             show this help message and exit
  -v, --verbose          verbose

commands:
  {commit,push,remote}
    commit               record changes
    push (p)             update remote refs
    remote               manage remotes
```

Each child's `--help` (`git commit --help`) renders that child's own
options and usage:

```
usage: git commit [-h] [-m MSG] [-a]

options:
  -h, --help             show this help message and exit
  -m MSG, --message MSG
  -a, --all
```

The `prog` for each child is auto-derived as `{parent_prog} {name}` —
`git commit`, `git remote`, `git remote add`. No manual `prog=`
passing needed.

## Common mistakes

**Multi-value positionals before subparsers.** Argparse's positional
matching is regex-based and greedy. A `nargs='+'` positional before
subparsers gets the **minimum** tokens (1), and the rest go to the
subparser:

```python
class CLI(SAXParser):
    @argument('files', nargs='+')       # ← consumes 1 token
    def _files(self, ev): ...

    class Do(SAXParser):
        name = 'do'
```

```bash
$ mycli a.txt b.txt do             # error: 'b.txt' is not a subcommand
$ mycli a.txt do                   # ✓
```

Fix: use `nargs=2` (exact) if you need multiple, or use repeated
options (`--input a --input b do ...`).

**Forgetting class-level defaults for parent state.** Covered above —
`verbose: bool = False` in the parent, or `self.parent.verbose` raises
on non-verbose runs.

**Putting options on the wrong level.** Parent options must come before
the subcommand; child options after:

```bash
$ git -v commit -m x            # ✓  -v is parent's, before 'commit'
$ git commit -v -m x            # ✗  -v unknown to Commit
$ git commit -m x               # ✓  -m is Commit's, after 'commit'
$ git -m x commit               # ✗  -m unknown to Git
```

To make an option available in both positions, declare it on both
classes (they'll have separate `Action` objects, but both write to the
same dest via `self.sink`).

**Using `name = None` on a subclass that should still register.**
`name = None` is the "opt out" sentinel. A subclass that inherits from
a subparser and wants a new name must set `name = 'new-name'`
explicitly; `name = None` would inherit-and-opt-out.

**Assuming `self.command` on the root handler is visible from children.**
It's on the parent, not the child. The child reads it via
`self.parent.command`. The reverse is also true — the child's state
(`self.message`) is not visible to the parent unless the parent holds
a reference to the child handler (`self._subhandlers['commit']`).

## See also

- [`SubParsersAction` reference](../reference/subparsers.md) — the
  low-level action.
- [`SAXParser` reference](../reference/sax-parser.md) — `SUBPARSERS_*`
  class attributes.
- [Structuring a SAXParser](handlers.md) — general handler patterns.
