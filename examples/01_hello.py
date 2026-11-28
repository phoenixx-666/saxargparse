"""The smallest useful CLI: one handler, one positional."""
from saxargparse import SAXHandler, argument


class Greet(SAXHandler):
    PROG = 'greet'

    @argument('name', help='who to greet')
    def _name(self, ev):
        self.name = ev.values


if __name__ == '__main__':
    g = Greet()
    g.main(['world'])
    print(f'hello, {g.name}!')