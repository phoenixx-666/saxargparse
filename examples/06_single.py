"""single=True: at most one occurrence; duplicates are errors."""
from saxargparse import SAXHandler, argument, ArgumentError


class Cfg(SAXHandler):
    PROG = 'cfg'

    @argument('--config', '-c', single=True, help='at most one')
    def _config(self, ev):
        self.config = ev.values

    @argument('--verbose', '-v', flag=True, help='repeatable')
    def _verbose(self, ev):
        self.verbose = getattr(self, 'verbose', 0) + 1


if __name__ == '__main__':
    for argv in (
        ['--config', 'a.ini'],
        ['--config', 'a.ini', '--config', 'b.ini'],
        ['-v', '-v', '-v'],
    ):
        c = Cfg()
        try:
            c.parse(argv)
            print(f'OK   {argv!r:42} '
                  f'config={getattr(c, "config", None)!r} '
                  f'verbose={getattr(c, "verbose", None)}')
        except ArgumentError as e:
            print(f'FAIL {argv!r:42} {e}')