# Override parent conftest to avoid database dependencies
import pytest


@pytest.fixture(autouse=True)
def no_db() -> None:
    pass
