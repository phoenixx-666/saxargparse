"""Fill a dataclass directly; no SAXParser involved."""
from dataclasses import dataclass, field

from saxargparse import Parser


@dataclass
class Config:
    files: list[str] = field(default_factory=list)
    verbose: bool = False
    output: str | None = None

    def validate(self):
        if self.verbose and not self.output:
            raise ValueError('--verbose requires --output')


if __name__ == '__main__':
    p = Parser(prog='tool', add_help=False)
    p.add_argument('files', nargs='+')
    p.add_argument('--verbose', '-v', flag=True)
    p.add_argument('--output', '-o')

    for argv in (
        ['-v', '-o', 'out.txt', 'a.txt', 'b.txt'],
        ['-v', 'a.txt'],
    ):
        try:
            cfg = p.parse_into(Config, argv)
            cfg.validate()
            print(f'{argv!r:45} → {cfg}')
        except ValueError as e:
            print(f'{argv!r:45} → validate: {e}')
