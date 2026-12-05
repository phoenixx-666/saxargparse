"""Override on_mutex_violation for "last wins" semantics. The wrapped
event (`ev.offender_event`) carries the value; dispatching it applies
the offender without re-running conversion."""
from saxargparse import SAXHandler, argument
from saxargparse._handler import mutex_group


class LastWins(SAXHandler):
    PROG = 'tool'

    @mutex_group('output', required=True)
    @argument('--stdout', flag=True)
    def _stdout(self, ev):
        self.where = 'stdout'

    @mutex_group('output', required=True)
    @argument('--file', metavar='PATH')
    def _file(self, ev):
        self.where = 'file'
        self.path = ev.values

    def on_mutex_violation(self, ev):
        # log it, then apply the offender anyway — "last wins"
        print(f'warning: {ev.message}; using --{ev.action.dest} instead')
        self._dispatch(ev.offender_event)


if __name__ == '__main__':
    c = LastWins()
    c.parse(['--stdout', '--file', 'out.txt'])
    print(f'where = {c.where!r}, path = {c.path!r}')