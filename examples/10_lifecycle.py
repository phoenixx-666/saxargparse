"""Lifecycle hooks and the sink= pattern."""
from dataclasses import dataclass

from saxargparse import SAXHandler, argument


@dataclass
class Settings:
    host: str = 'localhost'
    port: int = 8000
    debug: bool = False


class Server(SAXHandler):
    PROG = 'server'

    def __init__(self, settings=None):
        self.settings = settings or Settings()
        self._log = []
        super().__init__(sink=self.settings)

    def on_start(self, ev):
        self._log.append('parse start')

    def on_end(self, ev):
        self._log.append(f'parse end (extras={ev.extras})')

    @argument('--host')
    def _host(self, ev):
        self.sink.host = ev.values
        self._log.append(f'host={ev.values}')

    @argument('--port', type=int)
    def _port(self, ev):
        self.sink.port = ev.values
        self._log.append(f'port={ev.values}')

    @argument('--debug', flag=True)
    def _debug(self, ev):
        self.sink.debug = True
        self._log.append('debug=on')


if __name__ == '__main__':
    s = Server()
    s.parse(['--port', '9000', '--debug', '--host', '0.0.0.0'])
    print(f'settings: {s.settings}')
    print('log:')
    for line in s._log:
        print(f'  {line}')