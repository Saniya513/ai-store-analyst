import pytest

from app.data import seed


@pytest.fixture(scope="session", autouse=True)
def sample_bank():
    """Load Sample Bank's made-up data once for the whole test run."""
    seed.main()
