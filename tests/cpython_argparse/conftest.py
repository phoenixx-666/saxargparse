# The vendored CPython suite needs an ``argparse`` shim, so it must not be
# collected by pytest directly. Run it with tools/cpython_argparse.py
# (tests/test_cpython_argparse.py does that in a subprocess).
collect_ignore = ['test_argparse.py']
