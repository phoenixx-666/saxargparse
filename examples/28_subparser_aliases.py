"""Aliases let one subcommand answer to several spellings. The
SUBPARSERS_DEST always records the *canonical* name, never the alias."""
from saxargparse import SAXHandler, argument


class Git(SAXHandler):
    PROG = 'git'
    SUBPARSERS_DEST = 'command'
    SUBPARSERS_REQUIRED = True

    class Checkout(SAXHandler):
        name = 'checkout'
        aliases = ['co', 'sw']       # `git co`, `git sw`
        help = 'switch branches'

        @argument('branch', help='branch name')
        def _branch(self, ev):
            self.branch = ev.values

        def on_end(self, ev):
            print(f'checkout: branch={self.branch!r}')

    class Commit(SAXHandler):
        name = 'commit'
        aliases = ['ci']
        help = 'record changes'

        @argument('-m', '--message')
        def _message(self, ev):
            self.message = ev.values


if __name__ == '__main__':
    print('--- --help ---')
    print(Git()._compile().format_help())
    print('--- runtime ---')

    for argv in (['checkout', 'main'],
                 ['co', 'main'],           # alias
                 ['sw', 'develop'],        # alias
                 ['ci', '-m', 'wip']):     # alias
        g = Git()
        g.parse(argv)
        print(f'  typed={argv[0]!r}, canonical={g.command!r}')
