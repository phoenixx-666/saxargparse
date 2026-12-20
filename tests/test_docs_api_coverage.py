"""The Sphinx API reference documents exactly the public names."""
import re
from pathlib import Path

import pytest

import saxargparse

ROOT = Path(__file__).resolve().parent.parent
API = ROOT / 'docs' / 'api.rst'
README = ROOT / 'README.md'

needs_docs = pytest.mark.skipif(not API.exists(), reason='docs/ not available')


def _documented():
    pattern = r'^\.\. auto(?:class|function|data|exception)::\s+(\w+)\s*$'
    return re.findall(pattern, API.read_text(encoding='utf-8'), re.M)


@needs_docs
def test_every_public_name_is_documented():
    missing = sorted(set(saxargparse.__all__) - set(_documented()))
    assert missing == [], f'add to docs/api.rst: {missing}'


@needs_docs
def test_nothing_unexported_is_documented():
    extra = sorted(set(_documented()) - set(saxargparse.__all__))
    assert extra == [], f'documented but not in __all__: {extra}'


@needs_docs
def test_no_name_is_documented_twice():
    names = _documented()
    assert len(names) == len(set(names))


@pytest.mark.skipif(not README.exists(), reason='README.md not available')
def test_readme_has_the_markers_the_guide_page_includes():
    # docs/guide.md includes the README between these two markers.
    text = README.read_text(encoding='utf-8')
    assert text.count('<!-- docs:start -->') == 1
    assert text.count('<!-- docs:end -->') == 1
    assert text.index('<!-- docs:start -->') < text.index('<!-- docs:end -->')
