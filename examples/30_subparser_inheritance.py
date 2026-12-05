"""Subparser trees compose via class inheritance.

Base defines two subcommands; Prod adds one and overrides another.
Use the same `name` to override, a new `name` to add."""
from saxargparse import SAXHandler, argument


class Git(SAXHandler):
    PROG = 'git'
    SUBPARSERS_DEST = 'command'
    SUBPARSERS_REQUIRED = True

    class Commit(SAXHandler):
        name = 'commit'
        help = 'record changes'

        @argument('-m', '--message')
        def _message(self, ev):
            self.message = ev.values

        def on_end(self, ev):
            print(f'  [base] commit: {getattr(self, "message", None)!r}')

    class Push(SAXHandler):
        name = 'push'
        help = 'update remote refs'


class ProdGit(Git):
    """Production git: overrides `commit`, adds `reset`."""

    class Commit(Git.Commit):
        # name inherited as 'commit' — this overrides Git.Commit
        help = 'record changes (with audit log)'

        @argument('--no-verify', flag=True)
        def _no_verify(self, ev):
            self.no_verify = True

        def on_end(self, ev):
            print(f'  [prod] commit: {getattr(self, "message", None)!r} '
                  f'no_verify={getattr(self, "no_verify", False)}')

    class Reset(SAXHandler):
        name = 'reset'
        help = 'reset current HEAD'

        @argument('--hard', flag=True)
        def _hard(self, ev):
            self.hard = True

        def on_end(self, ev):
            print(f'  [prod] reset: hard={getattr(self, "hard", False)}')


if __name__ == '__main__':
    print('--- ProdGit --help ---')
    print(ProdGit()._compile().format_help())
    print('--- runtime ---')

    for argv in (['commit', '-m', 'wip', '--no-verify'],
                 ['push'],
                 ['reset', '--hard']):
        g = ProdGit()
        g.parse(argv)
        print(f'  command={g.command!r}')

    print('--- base Git still has no reset ---')
    print(f'  Git subparsers: '
          f'{list(Git()._compile()._subparsers_action._parsers)}')
    print(f'  ProdGit subparsers: '
          f'{list(ProdGit()._compile()._subparsers_action._parsers)}')
