"""Shared pytest configuration.

Tests marked ``slow`` are skipped unless a marker expression is given explicitly
(for example ``pytest -m slow`` or ``pytest -m "slow or not slow"``).
"""

from __future__ import annotations

import pytest


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("markexpr"):
        return
    skip_slow = pytest.mark.skip(reason="slow test; run with -m slow")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip_slow)
