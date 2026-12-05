"""A mutex group living inside an arg group. The mutex renders only in
the usage line; the arg group renders as a normal section."""
from saxargparse import SAXHandler, argument
from saxargparse._handler import arg_group, mutex_group


class CLI(SAXHandler):
    PROG = 'tool'

    @arg_group.begin('Output', description='where to write')
    @mutex_group.begin('destination', required=True)
    @argument('--stdout', flag=True, help='write to stdout')
    def _stdout(self, ev):
        self.where = 'stdout'

    @argument('--file', '-f', metavar='PATH', help='write to PATH')
    def _file(self, ev):
        self.where = 'file'
        self.path = ev.values

    @mutex_group.end()
    @argument('--append', flag=True, help='append instead of overwrite')
    def _append(self, ev):
        self.append = True

    @arg_group.end()
    @argument('--dry-run', flag=True, help='do nothing')
    def _dry_run(self, ev):
        self.dry_run = True


if __name__ == '__main__':
    print(CLI()._compile().format_help())