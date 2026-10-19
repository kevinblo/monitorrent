import os

import pytest

_known_failures_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'known_failures.txt')


def _read_known_failures():
    with open(_known_failures_path, encoding='utf-8') as f:
        return {line.strip() for line in f if line.strip() and not line.startswith('#')}


def pytest_collection_modifyitems(config, items):
    known_failures = _read_known_failures()
    marker = pytest.mark.xfail(reason='known failure, see tests/known_failures.txt', strict=False)
    for item in items:
        if item.nodeid in known_failures:
            item.add_marker(marker)
