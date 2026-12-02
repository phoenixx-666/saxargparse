"""Both modes coexist: bracket the noisy ones, tag the ones that don't
cluster. Use whichever reads better for each group."""
from saxargparse import SAXHandler, argument
from saxargparse._handler import arg_group


class CLI(SAXHandler):
    PROG = 'deploy'

    @argument('target', help='deployment target')
    def _target(self, ev):
        self.target = ev.values

    @arg_group.begin('Authentication', description='credentials')
    @argument('--user', metavar='NAME', help='username')
    def _user(self, ev):
        self.user = ev.values

    @argument('--token', metavar='TOKEN', help='API token')
    def _token(self, ev):
        self.token = ev.values

    @arg_group.end()
    @argument('--dry-run', flag=True, help='dry run')
    def _dry_run(self, ev):
        self.dry_run = True

    @arg_group('Output', description='verbosity of progress')
    @argument('--verbose', '-v', flag=True, help='show progress')
    def _verbose(self, ev):
        self.verbose = True

    @arg_group('Output')
    @argument('--quiet', '-q', flag=True, help='suppress progress')
    def _quiet(self, ev):
        self.quiet = True


if __name__ == '__main__':
    print(CLI()._compile().format_help())