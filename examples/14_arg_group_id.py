"""id= separates the lookup key from the display name. Tag by either."""
from saxargparse import SAXHandler, argument
from saxargparse._handler import arg_group


class CLI(SAXHandler):
    PROG = 'tool'

    @arg_group('Logging options', id='log', description='how noisy')
    @argument('-v', '--verbose', flag=True, help='verbose')
    def _v(self, ev):
        self.verbose = True

    @arg_group('log')       # joins by id
    @argument('-q', '--quiet', flag=True, help='quiet')
    def _q(self, ev):
        self.quiet = True

    @arg_group('Logging options')  # joins by name — same group
    @argument('-d', '--debug', flag=True, help='debug')
    def _d(self, ev):
        self.debug = True


if __name__ == '__main__':
    p = CLI()._compile()
    print(p.format_help())
    print('group id in parser:', list(p._arg_groups))
    print('Logging options has:', [a.option_strings[0]
                                   for a in p._arg_groups['log'].actions])