"""Range nargs (``'2+'``, ``'2-4'``) must never reach ``gettext`` as a string."""
import gettext
import struct
import warnings

import pytest

from saxargparse import Parser, WrongArgCountEvent, _gettext


def _wrong_count_message(nargs, argv):
    p = Parser(prog='t', add_help=False)
    p.add_argument('--opt', nargs=nargs)
    events = [e for e in p.iter_events(argv) if isinstance(e, WrongArgCountEvent)]
    assert len(events) == 1, events
    return events[0].message


def _write_mo(path, messages):
    """Write a minimal GNU .mo catalog (stdlib only)."""
    items = sorted(messages.items())
    ids = b''.join(k.encode() + b'\0' for k, _ in items)
    strs = b''.join(v.encode() + b'\0' for _, v in items)
    n = len(items)
    key_off, val_off = 28 + 16 * n, 28 + 16 * n + len(ids)
    ktab, vtab, k, v = [], [], 0, 0
    for key, val in items:
        ktab += [len(key.encode()), key_off + k]
        vtab += [len(val.encode()), val_off + v]
        k += len(key.encode()) + 1
        v += len(val.encode()) + 1
    header = struct.pack('<7I', 0x950412DE, 0, n, 28, 28 + 8 * n, 0, 0)
    path.write_bytes(header + struct.pack(f'<{2 * n}I', *ktab)
                     + struct.pack(f'<{2 * n}I', *vtab) + ids + strs)


@pytest.mark.parametrize('n, expected', [(1, 1), (3, 3), (True, True), ('2+', 2), ('2-4', 2)])
def test_shim_only_ever_passes_an_int_to_gettext(monkeypatch, n, expected):
    seen = []
    monkeypatch.setattr(_gettext, '_ngettext',
                        lambda a, b, count: seen.append(count) or (a if count == 1 else b))
    _gettext.ngettext('one', 'many', n)
    assert seen == [expected]
    assert all(isinstance(c, int) for c in seen)


@pytest.mark.parametrize('nargs, argv, message', [
    ('2+', ['--opt', 'a'], 'expected 2+ arguments'),
    ('2-4', ['--opt', 'a'], 'expected 2-4 arguments'),
    (3, ['--opt', 'a'], 'expected 3 arguments'),
    (1, ['--opt'], 'expected 1 argument'),
])
def test_wrong_count_messages_without_warnings(nargs, argv, message):
    with warnings.catch_warnings():
        warnings.simplefilter('error')      # gettext's DeprecationWarning (3.13+)
        assert _wrong_count_message(nargs, argv) == message


@pytest.mark.parametrize('nargs, argv, message', [
    ('2+', ['--opt', 'a'], 'PLURAL 2+'),
    ('2-4', ['--opt', 'a'], 'PLURAL 2-4'),
    (3, ['--opt', 'a'], 'PLURAL 3'),
    (1, ['--opt'], 'SINGULAR 1'),
])
def test_wrong_count_messages_with_active_translation_catalog(
        tmp_path, monkeypatch, nargs, argv, message):
    # With a catalog installed, gettext raises TypeError for a str count
    # (on every Python version), instead of merely warning.
    mo = tmp_path / 'xx' / 'LC_MESSAGES' / 'messages.mo'
    mo.parent.mkdir(parents=True)
    _write_mo(mo, {
        '': 'Content-Type: text/plain; charset=UTF-8\nPlural-Forms: nplurals=2; plural=(n != 1);\n',
        'expected %s argument\0expected %s arguments': 'SINGULAR %s\0PLURAL %s',
    })
    monkeypatch.setenv('LANGUAGE', 'xx')
    previous = gettext.bindtextdomain('messages')
    gettext.bindtextdomain('messages', str(tmp_path))
    try:
        assert _wrong_count_message(nargs, argv) == message
    finally:
        gettext.bindtextdomain('messages', previous)
