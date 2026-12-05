"""Print the formatter's output for a few configurations."""
from saxargparse import Parser


def show(label, argv=None):
    print(f'--- {label} ---')


def small():
    p = Parser(prog='tool', description='Process files.',
               epilog='See docs for details.')
    p.add_argument('files', nargs='+', metavar='FILE',
                   help='input files')
    p.add_argument('--verbose', '-v', flag=True,
                   help='increase verbosity')
    p.add_argument('--output', '-o', metavar='FILE',
                   help='write result to FILE (default: stdout)')
    return p


def multi_handler():
    p = Parser(prog='color')
    p.add_argument('--color', flag=True, help='auto-detect color')
    p.add_argument('--color', metavar='WHEN', help='set color explicitly')
    return p


def with_choices():
    p = Parser(prog='mode')
    p.add_argument('--mode', choices=['fast', 'slow', 'auto'],
                   help='execution mode')
    p.add_argument('--level', type=int, default=1,
                   help='verbosity level (default: %(default)s)')
    return p


if __name__ == '__main__':
    for label, factory in (
        ('basic', small),
        ('multi-handler', multi_handler),
        ('choices + default interpolation', with_choices),
    ):
        print(f'=== {label} ===\n')
        p = factory()
        print(p.format_help())
        print()
