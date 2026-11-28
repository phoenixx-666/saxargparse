"""nargs ranges: '2+' and '2-4'."""
from saxargparse import SAXHandler, argument, ArgumentError


class Batch(SAXHandler):
    PROG = 'batch'

    @argument('--pair', nargs='2+', metavar='ITEM', help='2 or more')
    def _pair(self, ev):
        self.pair = ev.values

    @argument('--items', nargs='2-4', metavar='X', help='2 to 4')
    def _items(self, ev):
        self.items = ev.values


if __name__ == '__main__':
    for argv in (
        ['--pair', 'a', 'b'],
        ['--pair', 'a', 'b', 'c', 'd'],
        ['--pair', 'a'],
        ['--items', 'x', 'y', 'z'],
        ['--items', 'x', 'y', 'z', 'w'],
    ):
        b = Batch()
        try:
            b.parse(argv)
            print(f'OK   {argv!r:40} '
                  f'pair={getattr(b, "pair", None)} '
                  f'items={getattr(b, "items", None)}')
        except ArgumentError as e:
            print(f'FAIL {argv!r:40} {e}')