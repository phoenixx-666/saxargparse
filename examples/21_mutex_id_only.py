"""id-only mutex group: no name. Messages fall back to argparse's
bare wording (no '(group: ...)' suffix)."""
from saxargparse import SAXHandler, argument
from saxargparse._handler import mutex_group


class CLI(SAXHandler):
    PROG = 'tool'

    @mutex_group(id='out')
    @argument('--stdout', flag=True, help='write to stdout')
    def _stdout(self, ev):
        self.where = 'stdout'

    @mutex_group(id='out')
    @argument('--file', metavar='PATH', help='write to PATH')
    def _file(self, ev):
        self.where = 'file'
        self.path = ev.values


if __name__ == '__main__':
    for argv in (['--stdout'], ['--file', 'out.txt'],
                 ['--stdout', '--file', 'out.txt']):
        c = CLI()
        try:
            c.parse(argv)
            print(f'{argv!r:30} → where={c.where!r}')
        except Exception as e:
            print(f'{argv!r:30} → {e}')