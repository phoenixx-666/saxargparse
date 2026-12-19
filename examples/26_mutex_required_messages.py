"""Compare message formats across four combinations: named/unnamed,
violation/required. The (group: ...) suffix appears iff name was given."""
from saxargparse import SAXParser, argument, mutex_group


def make_cli(group_name=None):
    class CLI(SAXParser):
        PROG = 'tool'
    if group_name is None:
        def g():
            return mutex_group(id='mode', required=True)
    else:
        def g():
            return mutex_group(group_name, id='mode', required=True)

    CLI._fast = g()(argument('--fast', flag=True)(
        lambda self, ev: setattr(self, 'fast', True)))
    CLI._slow = g()(argument('--slow', flag=True)(
        lambda self, ev: setattr(self, 'slow', True)))
    return CLI


if __name__ == '__main__':
    for label, cls in (('unnamed', make_cli(None)),
                       ('named',   make_cli('output mode'))):
        print(f'--- {label} ---')
        p = cls()._compile()

        # violation
        try:
            p.parse_into(None, ['--fast', '--slow'])
        except Exception as e:
            print(f'  violation: {e}')

        # required
        try:
            p.parse_into(None, [])
        except Exception as e:
            print(f'  required:  {e}')
        print()
