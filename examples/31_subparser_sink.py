"""The sink pattern with subparsers. One dataclass flattens state
across the entire command tree, no per-subcommand result objects."""
from dataclasses import dataclass, field

from saxargparse import SAXHandler, argument


@dataclass
class Config:
    verbose: bool = False
    command: str = ''
    message: str = ''
    branch: str = ''


class Git(SAXHandler):
    PROG = 'git'
    SUBPARSERS_DEST = 'command'
    SUBPARSERS_REQUIRED = True

    @argument('-v', '--verbose', flag=True, help='verbose output')
    def _verbose(self, ev):
        self.sink.verbose = True

    class Commit(SAXHandler):
        name = 'commit'
        help = 'record changes'

        @argument('-m', '--message')
        def _message(self, ev):
            self.sink.message = ev.values

    class Checkout(SAXHandler):
        name = 'checkout'
        aliases = ['co']
        help = 'switch branches'

        @argument('branch')
        def _branch(self, ev):
            self.sink.branch = ev.values


if __name__ == '__main__':
    for argv in (['-v', 'commit', '-m', 'fix'],
                 ['checkout', 'main'],
                 ['-v', 'co', 'develop']):
        cfg = Config()
        Git(sink=cfg).parse(argv)
        print(f'{argv!r:35} → {cfg}')
