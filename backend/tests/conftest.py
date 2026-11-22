"""Shared test settings.

Older tests sign HQ (platform admin) tokens directly, without the /hq second
step, to exercise the HQ console itself. The two-step rule is therefore off by
default in tests and switched on explicitly in tests/test_v2_joining_hq.py,
which covers the /hq door end to end.
"""

import pytest

from app.core.config import settings


@pytest.fixture(autouse=True)
def _hq_two_step_off_by_default(monkeypatch, request):
    if request.node.get_closest_marker("hq_two_step") is None:
        monkeypatch.setattr(settings, "hq_two_factor_required", False)
    else:
        monkeypatch.setattr(settings, "hq_two_factor_required", True)


def pytest_configure(config):
    config.addinivalue_line("markers", "hq_two_step: run with the HQ two-step rule switched on")
