# SubParsersAction

The action that dispatches to child parsers by name. Users don't
construct this directly — `Parser.add_subparsers()` creates it, and
`SAXParser`'s walker populates it via `.add_parser()`.

::: saxargparse._parser.SubParsersAction
    options:
      members:
        - add_parser
        - _get_subactions