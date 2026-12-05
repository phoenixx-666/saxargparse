"""Options live where you declare them.

`-v` is on the parent → must come BEFORE the subcommand.
`-m` is on Commit → comes AFTER.
This mirrors argparse exactly."""
from saxargparse import SAXHandler, argument


class Git(SAXHandler):
    PROG = 'git'
    SUBPARSERS_DEST = 'command'
    SUBPARSERS_REQUIRED = True

    # class-level defaults — always defined, even when the option
    # doesn't fire. Lets children access `self.parent.verbose` safely.
    verbose: bool = False
    no_pager: bool = False

    # global options — apply to every subcommand
    @argument('-v', '--verbose', flag=True, help='verbose output')
    def _verbose(self, ev):
        self.verbose = True

    @argument('--no-pager', flag=True, help='disable pager')
    def _no_pager(self, ev):
        self.no_pager = True

    class Commit(SAXHandler):
        name = 'commit'
        help = 'record changes'

        # commit-specific options — only valid after `commit`
        @argument('-m', '--message', metavar='MSG')
        def _message(self, ev):
            self.message = ev.values

        @argument('-a', '--all', flag=True, help='stage all changes')
        def _all(self, ev):
            self.all = True

        def on_end(self, ev):
            print(f'  commit: message={getattr(self, "message", None)!r}, '
                  f'all={getattr(self, "all", False)}, '
                  f'verbose={self.parent.verbose}, '
                  f'no_pager={self.parent.no_pager}')


if __name__ == '__main__':
    print('--- working argv forms ---')
    for argv in (
        ['commit', '-m', 'wip', '-a'],               # only commit options
        ['-v', 'commit', '-m', 'wip'],               # parent option first
        ['--no-pager', '-v', 'commit', '-m', 'wip'], # both parent first
    ):
        g = Git()
        g.parse(argv)
        print(f'  argv={argv!r}')

    print('--- failing form: parent option after subcommand ---')
    try:
        Git().parse(['commit', '-v', '-m', 'wip'])
    except Exception as e:
        print(f'  {e}')
