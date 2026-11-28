"""Stacked decorators (one body, multiple options) and inheritance."""
from saxargparse import SAXHandler, argument
from saxargparse._action import HelpAction, VersionAction


class Base(SAXHandler):
    @argument('--verbose', '-v', flag=True, help='increase verbosity')
    def _verbose(self, ev):
        self.verbose = getattr(self, 'verbose', 0) + 1

    @argument('--output', '-o', metavar='FILE', help='write to FILE')
    def _output(self, ev):
        self.output = ev.values


class Child(Base):
    @argument('--user', '-u', metavar='NAME', help='user name')
    @argument('--login', '-l', metavar='NAME', help='login name')
    def _identity(self, ev):
        self.identity = ev.values


if __name__ == '__main__':
    c = Child()
    c.main(['-v', '-u', 'alice', '-o', 'out.txt'])
    print(f'verbose={c.verbose}, identity={c.identity!r}, output={c.output!r}')

    p = Child()._compile()
    opts = [a.option_strings[0] for a in p._actions
            if a.option_strings
            and not isinstance(a, (HelpAction, VersionAction))]
    print(f'option order: {opts}')