# ArgumentParser

An argparse-compatible facade over `Parser`. Intended for gradual
migration from argparse, not as a recommended style for new code.

The full contract — what works, what fails loudly, and the one
behavioural difference (`ArgumentError` instead of `SystemExit`) — is
in the class docstring below.

::: saxargparse._compat.ArgumentParser
    options:
      members_order: source