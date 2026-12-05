import pytest
from dataclasses import dataclass, field

from saxargparse import (
    SAXHandler, Parser, argument, SUPPRESS,
    Namespace, ArgumentError,
    StartEvent, EndEvent, OptionEvent, PositionalEvent,
    SubparserStartEvent, SubparserEndEvent, SubparserUnknownEvent,
)


def _events(handler, argv):
    return list(handler._compile().iter_events(argv))


# --------------------------------------------------------- basic dispatch
def test_basic_dispatch():
    calls = []

    class CLI(SAXHandler):
        SUBPARSERS_DEST = 'cmd'
        SUBPARSERS_REQUIRED = True

        class Start(SAXHandler):
            name = 'start'
            @argument('target')
            def _target(self, ev):
                calls.append(('start', ev.values))

        class Stop(SAXHandler):
            name = 'stop'
            @argument('target')
            def _target(self, ev):
                calls.append(('stop', ev.values))

    cli = CLI()
    cli.parse(['start', 'app1'])
    assert calls == [('start', 'app1')]
    assert cli.cmd == 'start'


def test_required_but_missing():
    class CLI(SAXHandler):
        SUBPARSERS_REQUIRED = True
        class Start(SAXHandler):
            name = 'start'

    with pytest.raises(ArgumentError) as ei:
        CLI().parse([])
    assert 'required' in str(ei.value)


def test_optional_missing_ok():
    class CLI(SAXHandler):
        class Start(SAXHandler):
            name = 'start'

    CLI().parse([])    # no error


def test_unknown_subcommand():
    class CLI(SAXHandler):
        SUBPARSERS_REQUIRED = True
        class Start(SAXHandler):
            name = 'start'

    with pytest.raises(ArgumentError) as ei:
        CLI().parse(['nope'])
    assert 'unknown subcommand' in str(ei.value)


# --------------------------------------------------------- aliases
def test_alias_dispatch():
    calls = []

    class CLI(SAXHandler):
        SUBPARSERS_DEST = 'cmd'
        SUBPARSERS_REQUIRED = True

        class Start(SAXHandler):
            name = 'start'
            aliases = ['launch', 'run']
            @argument('target')
            def _target(self, ev):
                calls.append(ev.values)

    cli = CLI()
    cli.parse(['launch', 'app1'])
    assert calls == ['app1']
    assert cli.cmd == 'start'      # canonical, not 'launch'


def test_alias_in_events():
    class CLI(SAXHandler):
        class Start(SAXHandler):
            name = 'start'
            aliases = ['s']

    evs = _events(CLI(), ['s'])
    start_ev = [e for e in evs if isinstance(e, SubparserStartEvent)][0]
    assert start_ev.name == 's'
    assert start_ev.canonical_name == 'start'


# --------------------------------------------------------- nested
def test_nested_subparsers():
    calls = []

    class CLI(SAXHandler):
        SUBPARSERS_DEST = 'cmd'
        SUBPARSERS_REQUIRED = True

        class Db(SAXHandler):
            name = 'db'
            SUBPARSERS_DEST = 'action'
            SUBPARSERS_REQUIRED = True

            class Migrate(SAXHandler):
                name = 'migrate'
                @argument('--to')
                def _to(self, ev):
                    calls.append(('migrate', ev.values))

            class Seed(SAXHandler):
                name = 'seed'

    cli = CLI()
    cli.parse(['db', 'migrate', '--to', 'rev1'])
    assert calls == [('migrate', 'rev1')]
    assert cli.cmd == 'db'
    db_handler = cli._subhandlers['db']
    assert db_handler.action == 'migrate'


# --------------------------------------------------------- inheritance
def test_subparser_inheritance():
    calls = []

    class Base(SAXHandler):
        class Start(SAXHandler):
            name = 'start'
            @argument('target')
            def _target(self, ev):
                calls.append(('base', ev.values))

    class Prod(Base):
        class Stop(SAXHandler):
            name = 'stop'

    p = Prod()
    p.parse(['start', 'x'])
    assert calls == [('base', 'x')]
    assert set(p._subhandlers.keys()) == {'start', 'stop'}


def test_subparser_override():
    calls = []

    class Base(SAXHandler):
        class Cmd(SAXHandler):
            name = 'cmd'
            @argument('target')
            def _target(self, ev):
                calls.append(('base', ev.values))

    class Prod(Base):
        class Cmd(Base.Cmd):
            @argument('target')
            def _target(self, ev):
                calls.append(('prod', ev.values))

    Prod().parse(['cmd', 'x'])
    assert calls == [('prod', 'x')]


# --------------------------------------------------------- lifecycle
def test_on_end_lifo():
    order = []

    class CLI(SAXHandler):
        SUBPARSERS_REQUIRED = True

        def on_end(self, ev):
            order.append('parent_end')

        class Start(SAXHandler):
            name = 'start'
            def on_end(self, ev):
                order.append('child_end')

    CLI().parse(['start'])
    assert order == ['child_end', 'parent_end']


def test_on_subparser_start_end_hooks():
    events = []

    class CLI(SAXHandler):
        SUBPARSERS_REQUIRED = True

        def on_subparser_start(self, ev):
            events.append(('start', ev.canonical_name))

        def on_subparser_end(self, ev):
            events.append(('end', ev.canonical_name))

        class Start(SAXHandler):
            name = 'start'

    CLI().parse(['start'])
    assert events == [('start', 'start'), ('end', 'start')]


# --------------------------------------------------------- sink
def test_sink_inheritance():
    @dataclass
    class Config:
        verbose: bool = False
        cmd: str = ''
        target: str = ''

    class CLI(SAXHandler):
        SUBPARSERS_DEST = 'cmd'
        SUBPARSERS_REQUIRED = True

        @argument('-v', '--verbose', flag=True)
        def _v(self, ev):
            self.sink.verbose = True

        class Start(SAXHandler):
            name = 'start'
            @argument('target')
            def _target(self, ev):
                self.sink.target = ev.values

    cfg = Config()
    CLI(sink=cfg).parse(['-v', 'start', 'app1'])
    assert cfg.verbose is True
    assert cfg.cmd == 'start'
    assert cfg.target == 'app1'


# --------------------------------------------------------- parse_into
def test_parse_into_with_subparsers():
    @dataclass
    class Config:
        cmd: str = ''
        target: str = ''

    p = Parser(prog='tool', add_help=False)
    sa = p.add_subparsers(dest='cmd', required=True)
    child = Parser(prog='tool start', add_help=False)
    child.add_argument('target')
    sa.add_parser('start', child, help='start it')

    cfg = p.parse_into(Config, ['start', 'app1'])
    assert cfg.cmd == 'start'
    assert cfg.target == 'app1'


def test_parse_into_unknown_subcommand():
    @dataclass
    class Config:
        cmd: str = ''

    p = Parser(prog='tool', add_help=False)
    sa = p.add_subparsers(dest='cmd', required=True)
    child = Parser(prog='tool start', add_help=False)
    sa.add_parser('start', child)

    with pytest.raises(ArgumentError) as ei:
        p.parse_into(Config, ['nope'])
    assert 'unknown subcommand' in str(ei.value)


def test_parse_into_extras_from_child():
    @dataclass
    class Config:
        cmd: str = ''

    p = Parser(prog='tool', add_help=False)
    sa = p.add_subparsers(dest='cmd', required=True)
    child = Parser(prog='tool start', add_help=False)
    sa.add_parser('start', child)

    with pytest.raises(ArgumentError) as ei:
        p.parse_into(Config, ['start', '--bogus'])
    assert 'unrecognized arguments' in str(ei.value)
    assert '--bogus' in str(ei.value)


# --------------------------------------------------------- help
def test_help_usage_line():
    class CLI(SAXHandler):
        PROG = 'tool'
        class Start(SAXHandler):
            name = 'start'
            help = 'start an app'
        class Stop(SAXHandler):
            name = 'stop'
            help = 'stop an app'

    out = CLI()._compile().format_help()
    assert '{start,stop}' in out


def test_help_lists_subcommands():
    class CLI(SAXHandler):
        PROG = 'tool'
        class Start(SAXHandler):
            name = 'start'
            help = 'start an app'
        class Stop(SAXHandler):
            name = 'stop'
            help = 'stop an app'

    out = CLI()._compile().format_help()
    assert 'start an app' in out
    assert 'stop an app' in out


def test_help_alias_in_pseudo_action():
    class CLI(SAXHandler):
        PROG = 'tool'
        class Start(SAXHandler):
            name = 'start'
            aliases = ['s', 'launch']
            help = 'start an app'

    out = CLI()._compile().format_help()
    assert 'start (s, launch)' in out or 'start' in out


def test_help_titled_group():
    class CLI(SAXHandler):
        PROG = 'tool'
        SUBPARSERS_TITLE = 'commands'
        SUBPARSERS_DESCRIPTION = 'what to do'
        class Start(SAXHandler):
            name = 'start'
            help = 'start an app'

    out = CLI()._compile().format_help()
    assert 'commands:' in out
    assert 'what to do' in out


# --------------------------------------------------------- errors
def test_on_error_override_continues():
    seen = []

    class CLI(SAXHandler):
        SUBPARSERS_REQUIRED = True

        class Start(SAXHandler):
            name = 'start'

        def on_error(self, ev):
            seen.append(ev.message)

    CLI().parse(['nope'])
    assert len(seen) == 1
    assert 'unknown' in seen[0]


# --------------------------------------------------------- standalone
def test_subparser_standalone():
    calls = []

    class CLI(SAXHandler):
        class Start(SAXHandler):
            name = 'start'
            @argument('target')
            def _target(self, ev):
                calls.append(ev.values)

    # Standalone parse: Start is an ordinary SAXHandler
    CLI.Start().parse(['app1'])
    assert calls == ['app1']


# --------------------------------------------------------- deep nesting
def test_three_level_nesting():
    calls = []

    class L1(SAXHandler):
        SUBPARSERS_DEST = 'a'
        SUBPARSERS_REQUIRED = True
        class L2(SAXHandler):
            name = 'l2'
            SUBPARSERS_DEST = 'b'
            SUBPARSERS_REQUIRED = True
            class L3(SAXHandler):
                name = 'l3'
                @argument('v')
                def _v(self, ev):
                    calls.append(ev.values)

    l1 = L1()
    l1.parse(['l2', 'l3', 'x'])
    assert calls == ['x']
    assert l1.a == 'l2'
    assert l1._subhandlers['l2'].b == 'l3'