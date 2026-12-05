"""Base class opens a bracket; subclass extends via tagging. Same rule
as arg groups: begin can't be reopened, but tag can join after the
span closes."""
from saxargparse import SAXHandler, argument
from saxargparse._handler import mutex_group


class Base(SAXHandler):
    @mutex_group.begin('mode', required=True)
    @argument('--fast', flag=True, help='fast mode')
    def _fast(self, ev):
        self.mode = 'fast'

    @argument('--slow', flag=True, help='slow mode')
    def _slow(self, ev):
        self.mode = 'slow'
    # class boundary closes the 'mode' bracket


class Prod(Base):
    @mutex_group('mode', required=True)      # tag-into-begin: allowed
    @argument('--turbo', flag=True, help='turbo mode (prod only)')
    def _turbo(self, ev):
        self.mode = 'turbo'

    @argument('--region', metavar='NAME', help='AWS region')
    def _region(self, ev):
        self.region = ev.values


if __name__ == '__main__':
    print(Prod()._compile().format_help())
    print()
    for argv in (['--fast'], ['--turbo'], ['--fast', '--turbo'], []):
        p = Prod()
        try:
            p.parse(argv)
            print(f'{argv!r:22} → mode={p.mode!r}')
        except Exception as e:
            print(f'{argv!r:22} → {e}')