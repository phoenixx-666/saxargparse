"""Mutually exclusive options via tagging. Exactly one wins; both fire
an error."""
from saxargparse import SAXHandler, argument
from saxargparse._handler import mutex_group


class CLI(SAXHandler):
    PROG = 'tool'

    @argument('file', help='input file')
    def _file(self, ev):
        self.file = ev.values

    @mutex_group('output format', required=True)
    @argument('--json', flag=True, help='output JSON')
    def _json(self, ev):
        self.format = 'json'

    @mutex_group('output format', required=True)
    @argument('--yaml', flag=True, help='output YAML')
    def _yaml(self, ev):
        self.format = 'yaml'

    @mutex_group('output format', required=True)
    @argument('--text', flag=True, help='output text')
    def _text(self, ev):
        self.format = 'text'


if __name__ == '__main__':
    print(CLI()._compile().format_help())
    print()

    for argv in (['--json', 'a.txt'],
                 ['--yaml', 'a.txt'],
                 ['a.txt'],
                 ['--json', '--yaml', 'a.txt']):
        c = CLI()
        try:
            c.parse(argv)
            print(f'{argv!r:35} → format={c.format!r}')
        except Exception as e:
            print(f'{argv!r:35} → {type(e).__name__}: {e}')