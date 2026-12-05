"""See the raw event stream for any argv. Handy for debugging."""
from saxargparse import Parser


def describe(ev):
    t = type(ev).__name__
    action = getattr(ev, 'action', None)
    if action is not None and hasattr(action, 'dest'):
        dest = action.dest
        if hasattr(ev, 'values'):
            return f'{t:<20} {dest:<10} {ev.values!r}'
        if hasattr(ev, 'value'):
            return f'{t:<20} {dest:<10} {ev.value!r}'
        return f'{t:<20} {dest}'
    return t


if __name__ == '__main__':
    p = Parser(prog='tool', add_help=False)
    p.add_argument('files', nargs='+')
    p.add_argument('--verbose', '-v', flag=True)
    p.add_argument('--output', '-o')

    for argv in (
        ['-v', '-o', 'out.txt', 'a.txt', 'b.txt'],
        ['-vv', 'one.txt'],
    ):
        print(f'argv = {argv!r}')
        for ev in p.iter_events(argv):
            print(f'  {describe(ev)}')
        print()
