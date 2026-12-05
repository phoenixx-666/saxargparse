"""The classic multi-command CLI. Each subcommand is a nested
SAXHandler subclass. `SUBPARSERS_DEST` records which command ran."""
from saxargparse import SAXHandler, argument


class Git(SAXHandler):
    PROG = 'git'
    SUBPARSERS_DEST = 'command'
    SUBPARSERS_REQUIRED = True
    SUBPARSERS_TITLE = 'commands'
    SUBPARSERS_DESCRIPTION = 'git operations'

    class Commit(SAXHandler):
        name = 'commit'
        help = 'record changes to the repository'

        @argument('-m', '--message', metavar='MSG', help='commit message')
        def _message(self, ev):
            self.message = ev.values

        def on_end(self, ev):
            print(f'commit: message={self.message!r}')

    class Push(SAXHandler):
        name = 'push'
        help = 'update remote refs'

        @argument('remote', nargs='?', metavar='REMOTE')
        def _remote(self, ev):
            self.remote = ev.values

        def on_end(self, ev):
            print(f'push: remote={getattr(self, "remote", "origin")!r}')

    class Status(SAXHandler):
        name = 'status'
        help = 'show working tree status'

        @argument('-s', '--short', flag=True, help='short format')
        def _short(self, ev):
            self.short = True

        def on_end(self, ev):
            print(f'status: short={getattr(self, "short", False)}')


if __name__ == '__main__':
    print('--- --help ---')
    print(Git()._compile().format_help())
    print('--- runtime ---')

    for argv in (['commit', '-m', 'fix bug'],
                 ['push'],
                 ['push', 'upstream'],
                 ['status', '-s']):
        g = Git()
        g.parse(argv)
        print(f'  command={g.command!r}')

    print('--- missing subcommand ---')
    try:
        Git().parse([])
    except Exception as e:
        print(f'  {e}')
