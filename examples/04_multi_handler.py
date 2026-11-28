"""One option, two handlers: pick by whether a value follows."""
from saxargparse import SAXHandler, argument


class Color(SAXHandler):
    PROG = 'color'
    color: str | None = None

    @argument('--color', flag=True, help='auto-detect color')
    def _color_auto(self, ev):
        self.color = 'auto'

    @argument('--color', help='set color explicitly')
    def _color_set(self, ev):
        self.color = ev.values


if __name__ == '__main__':
    for argv in (
        ['--color'],
        ['--color', 'red'],
        ['--color=blue'],
        ['--color', '--color', 'red'],
    ):
        c = Color()
        c.parse(argv)
        print(f'{argv!r:35} → color = {c.color!r}')