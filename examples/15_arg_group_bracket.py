"""Bracketing: one description, one begin, one end, many members.
Use this when a group has 3+ members."""
from saxargparse import SAXHandler, argument
from saxargparse._handler import arg_group


class CLI(SAXHandler):
    PROG = 'tool'

    @arg_group.begin('Output', description='where to write results')
    @argument('-o', '--output', metavar='FILE', help='write to FILE')
    def _output(self, ev):
        self.output = ev.values

    @argument('--stdout', flag=True, help='write to stdout')
    def _stdout(self, ev):
        self.stdout = True

    @argument('--stderr', flag=True, help='write to stderr')
    def _stderr(self, ev):
        self.stderr = True

    @arg_group.end()
    @argument('--dry-run', flag=True, help='do nothing')
    def _dry_run(self, ev):
        self.dry_run = True


if __name__ == '__main__':
    print(CLI()._compile().format_help())