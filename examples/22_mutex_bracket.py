"""Bracketing: one required=, one begin, one end, many members.
The idiomatic shape for 3+ mutex members."""
from saxargparse import SAXHandler, argument
from saxargparse._handler import mutex_group


class CLI(SAXHandler):
    PROG = 'tool'

    @mutex_group.begin('verbosity', required=False)
    @argument('--quiet', '-q', flag=True, help='silent')
    def _quiet(self, ev):
        self.verbosity = 0

    @argument('--normal', flag=True, help='normal output')
    def _normal(self, ev):
        self.verbosity = 1

    @argument('--verbose', '-v', flag=True, help='verbose')
    def _verbose(self, ev):
        self.verbosity = 2

    @mutex_group.end()
    @argument('--debug', flag=True, help='debug output')
    def _debug(self, ev):
        self.verbosity = 3


if __name__ == '__main__':
    print(CLI()._compile().format_help())
    print()

    for argv in (['--quiet'], ['-v'], ['--normal'], ['-q', '-v']):
        c = CLI()
        try:
            c.parse(argv)
            print(f'{argv!r:15} → verbosity={c.verbosity}')
        except Exception as e:
            print(f'{argv!r:15} → {e}')