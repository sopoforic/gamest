import pytest

from gamest.__about__ import __version__


@pytest.mark.unit
def test_version():
    assert __version__
