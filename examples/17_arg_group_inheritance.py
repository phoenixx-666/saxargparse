"""A base-class bracket auto-closes at the end of the base class body.
Subclass actions land in `options:` by default, which is what you want
unless you explicitly tag them."""
from saxargparse import SAXHandler, argument
from saxargparse._handler import arg_group


class Base(SAXHandler):
    @arg_group.begin('Logging', description='shared across subclasses')
    @argument('-v', '--verbose', flag=True, help='verbose')
    def _v(self, ev):
        self.verbose = True

    @argument('-q', '--quiet', flag=True, help='quiet')
    def _q(self, ev):
        self.quiet = True
    # no @arg_group.end() — class boundary closes the bracket


class Prod(Base):
    @argument('--region', metavar='NAME', help='AWS region')
    def _region(self, ev):
        self.region = ev.values

    # subclass can extend Logging by tagging
    @arg_group('Logging')
    @argument('--log-file', metavar='FILE', help='write log to FILE')
    def _log_file(self, ev):
        self.log_file = ev.values


if __name__ == '__main__':
    print(Prod()._compile().format_help())