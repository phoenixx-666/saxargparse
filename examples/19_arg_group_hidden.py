"""A group with all-suppressed members vanishes from help entirely.
Useful for deprecated / internal flags you want functional but hidden."""
from saxargparse import SAXHandler, argument, SUPPRESS
from saxargparse._handler import arg_group


class CLI(SAXHandler):
    PROG = 'tool'

    @argument('file', help='input file')
    def _file(self, ev):
        self.file = ev.values

    @arg_group('Output')
    @argument('-o', '--output', metavar='FILE', help='write to FILE')
    def _output(self, ev):
        self.output = ev.values

    @arg_group('Debug', description='internal flags')
    @argument('--trace', flag=True, help=SUPPRESS)
    def _trace(self, ev):
        self.trace = True

    @arg_group('Debug')
    @argument('--profile', flag=True, help=SUPPRESS)
    def _profile(self, ev):
        self.profile = True


if __name__ == '__main__':
    c = CLI()
    c.parse(['--trace', 'input.txt'])
    print(f'parsed: file={c.file!r}, trace={c.trace}')
    print()
    print(c._compile().format_help())