from saxargparse import SAXHandler, argument, help
from saxargparse._action import HelpAction


def test_no_double_help():
    class CLI(SAXHandler):
        @argument('files', nargs='+')
        def _files(self, ev):
            self.files = ev.values

    p = CLI()._compile()
    help_actions = [a for a in p._actions if isinstance(a, HelpAction)]
    assert len(help_actions) == 1, \
        f'expected 1 HelpAction, got {len(help_actions)}'
    assert help_actions[0].option_strings == ['-h', '--help']


def test_stacked_decorator_order():
    class CLI(SAXHandler):
        @argument('--foo')
        @argument('--bar')
        def _foobar(self, ev):
            pass

    p = CLI()._compile()
    opts = [a.option_strings[0] for a in p._actions
            if not isinstance(a, HelpAction) and a.option_strings]
    assert opts == ['--foo', '--bar'], \
        f'source order not preserved: {opts}'


def test_custom_help_suppresses_auto():
    class CLI(SAXHandler):
        @help('-x', help_text='custom help')
        def _h(self, ev):
            pass

    p = CLI()._compile()
    help_actions = [a for a in p._actions if isinstance(a, HelpAction)]
    assert len(help_actions) == 1, \
        f'expected exactly the user-declared help, got {len(help_actions)}'
    assert help_actions[0].option_strings == ['-x']
