from saxargparse import SAXHandler, argument, help, version

class CLI(SAXHandler):
    PROG = 'tool'
    VERSION = '1.0.0'
    DESCRIPTION = 'Add integers to a file'

    @argument('files', nargs='+', metavar='FILE', help='input files')
    def _files(self, ev):
        self.files = ev.values

    @argument('--output', '-o', metavar='FILE', help='write to FILE')
    def _output(self, ev):
        self.output = ev.value

    @argument('--verbose', '-v', nargs=0, help='increase verbosity')
    def _verbose(self, ev):
        # fires per occurrence; single=False so -vv gives two events
        self.verbose = getattr(self, 'verbose', 0) + 1

    @argument('--tag', metavar='TAG', help='add a tag (repeatable)')
    def _tag(self, ev):
        self.tags = getattr(self, 'tags', []) + [ev.values]

    @argument('--config', single=True, metavar='FILE',
              help='first --config wins; repeats error')
    def _config(self, ev):
        self.config = ev.value


if __name__ == '__main__':
    cli = CLI()
    cli.main(['-vv', '--tag', 'a', '--tag', 'b', 'x.txt', 'y.txt'])
    print(cli.files, cli.output, cli.verbose, cli.tags)
    # ['x.txt', 'y.txt'] None 2 ['a', 'b']