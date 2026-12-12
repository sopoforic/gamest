import logging

import pytest

from gamest import app


@pytest.mark.unit
def test_excepthook_logs_traceback(caplog):
    try:
        raise ValueError("something broke")
    except ValueError as e:
        with caplog.at_level(logging.CRITICAL, logger="gamest.app"):
            app.excepthook(type(e), e, e.__traceback__)

    assert "Traceback (most recent call last)" in caplog.text
    assert "ValueError: something broke" in caplog.text
