"""Two patterns for custom help/version output."""
import sys
from saxargparse import SAXHandler, argument, help, version


# Pattern 1: keep the auto-added -h/--help and --version, override on_help
class ViaHooks(SAXHandler):
    PROG = 'via-hooks'
    VERSION = '1.0.0'

    def on_help(self, ev):
        print(f'{self.PROG}: custom help (from on_help)')
        raise SystemExit(0)

    def on_version(self, ev):
        print(f'{self.PROG}: version {self.VERSION}')
        raise SystemExit(0)

    @argument('files', nargs='+')
    def _files(self, ev):
        self.files = ev.values


# Pattern 2: declare your own flags via @help / @version
class ViaDecorators(SAXHandler):
    PROG = 'via-decorators'

    @help('-?', help_text='show custom help')
    def _custom_help(self, ev):
        print(f'{self.PROG}: custom help (from @help(-?))')
        raise SystemExit(0)

    @version('--ver', version='2.0.0', help_text='show version')
    def _custom_version(self, ev):
        print(f'{self.PROG}: version {ev.version}')
        raise SystemExit(0)


if __name__ == '__main__':
    for label, handler, argv in (
        ('on_help override', ViaHooks(), ['--help']),
        ('@help decorator', ViaDecorators(), ['-?']),
        ('on_version override', ViaHooks(), ['--version']),
        ('@version decorator', ViaDecorators(), ['--ver']),
    ):
        print(f'--- {label} ---')
        try:
            handler.parse(argv)
        except SystemExit as e:
            print(f'  (SystemExit {e.code})')
        print()