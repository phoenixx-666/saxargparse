"""Override on_error: don't crash, collect errors, continue parsing."""
from saxargparse import SAXParser, argument


class Lenient(SAXParser):
    PROG = 'lenient'

    @argument('--port', type=int, help='port number')
    def _port(self, ev):
        self.port = ev.values

    @argument('--mode', choices=['fast', 'slow'], help='mode')
    def _mode(self, ev):
        self.mode = ev.values

    def on_error(self, ev):
        self.errors = getattr(self, 'errors', [])
        self.errors.append(ev.message)


if __name__ == '__main__':
    cli = Lenient()
    cli.parse(['--port', 'abc', '--mode', 'medium', '--port', '8080'])
    print(f'port = {getattr(cli, "port", None)}')
    print(f'mode = {getattr(cli, "mode", None)}')
    print('errors:')
    for msg in getattr(cli, 'errors', []):
        print(f'  - {msg}')
