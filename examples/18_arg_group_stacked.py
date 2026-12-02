"""Stacked @argument decorators (one handler, several option strings)
all join the same group. The `ev.option_string` tells you which fired."""
from saxargparse import SAXHandler, argument
from saxargparse._handler import arg_group


class CLI(SAXHandler):
    PROG = 'tool'

    @arg_group('Verbosity', description='how loud')
    @argument('-v', '--verbose', flag=True, help='verbose')
    @argument('-q', '--quiet', flag=True, help='quiet')
    @argument('-s', '--silent', flag=True, help='silent')
    def _verbosity(self, ev):
        self.verbosity = ev.option_string.lstrip('-')


if __name__ == '__main__':
    for argv in (['-v'], ['--quiet'], ['-s']):
        c = CLI()
        c.parse(argv)
        print(f'{argv} → verbosity={c.verbosity!r}')
    print()
    print(CLI()._compile().format_help())