"""Tag actions into a named group. Tagged actions render under their
own header, not under 'options:'."""
from saxargparse import SAXHandler, argument
from saxargparse._handler import arg_group


class CLI(SAXHandler):
    PROG = 'tool'

    @argument('file', help='input file')
    def _file(self, ev):
        self.file = ev.values

    @arg_group('Logging', description='how noisy to be')
    @argument('-v', '--verbose', flag=True, help='verbose output')
    def _v(self, ev):
        self.verbose = True

    @arg_group('Logging')
    @argument('-q', '--quiet', flag=True, help='silent mode')
    def _q(self, ev):
        self.quiet = True


if __name__ == '__main__':
    print(CLI()._compile().format_help())