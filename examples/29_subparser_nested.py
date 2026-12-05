"""Nested subparsers: `git remote add`, `git remote remove`, etc.
Each level has its own SUBPARSERS_DEST, so the whole chain of
chosen commands is available."""
from saxargparse import SAXHandler, argument


class Git(SAXHandler):
    PROG = 'git'
    SUBPARSERS_DEST = 'command'
    SUBPARSERS_REQUIRED = True

    class Remote(SAXHandler):
        name = 'remote'
        help = 'manage remote repositories'

        SUBPARSERS_DEST = 'subcommand'
        SUBPARSERS_REQUIRED = True

        class Add(SAXHandler):
            name = 'add'
            help = 'add a remote'

            @argument('name', help='remote name')
            def _name(self, ev):
                self.name = ev.values

            @argument('url', help='remote URL')
            def _url(self, ev):
                self.url = ev.values

            def on_end(self, ev):
                print(f'  remote add: name={self.name!r} url={self.url!r}')

        class Remove(SAXHandler):
            name = 'remove'
            aliases = ['rm']
            help = 'remove a remote'

            @argument('name', help='remote name')
            def _name(self, ev):
                self.name = ev.values

            def on_end(self, ev):
                print(f'  remote remove: name={self.name!r}')

        class List(SAXHandler):
            name = 'list'
            aliases = ['ls']
            help = 'list remotes'

            def on_end(self, ev):
                print(f'  remote list')

    class Status(SAXHandler):
        name = 'status'
        help = 'show working tree status'


if __name__ == '__main__':
    print('--- git remote --help ---')
    # Navigate into the nested parser
    remote_parser = (Git()._compile()
                     ._subparsers_action._parsers['remote'])
    print(remote_parser.format_help())
    print('--- runtime ---')

    for argv in (['remote', 'add', 'origin', 'git@example.com:repo.git'],
                 ['remote', 'rm', 'old'],
                 ['remote', 'ls'],
                 ['status']):
        g = Git()
        g.parse(argv)
        print(f'  command={g.command!r}')
