# examples/11_realistic_cli.py
"""A realistic small CLI combining features users reach for early:
typed options, a repeatable option, a required positional, defaults,
and one handler body that transforms its value."""

from dataclasses import dataclass, field
from pathlib import Path

from saxargparse import Parser


@dataclass
class HeadConfig:
    files: list[Path] = field(default_factory=list)
    lines: int = 10
    verbose: bool = False

    def validate(self):
        if self.lines <= 0:
            raise ValueError('--lines must be positive')


def build_parser() -> Parser:
    p = Parser(prog='head', add_help=False)
    p.add_argument('files', nargs='+', type=Path)
    p.add_argument('-n', '--lines', type=int, default=10)
    p.add_argument('-v', '--verbose', flag=True)
    return p


if __name__ == '__main__':
    for argv in (['a.txt'],
                 ['-n', '5', 'a.txt', 'b.txt'],
                 ['-v', '-n', '0', 'a.txt']):
        try:
            cfg = build_parser().parse_into(HeadConfig, argv)
            cfg.validate()
            print(f'{argv!r:30} → {cfg}')
        except Exception as e:
            print(f'{argv!r:30} → {type(e).__name__}: {e}')
