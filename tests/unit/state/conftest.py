"""State unit tests use configured test identities without contacting STS."""

import pytest

from localstack.testing.config import TEST_AWS_ACCOUNT_ID, TEST_AWS_REGION_NAME


@pytest.fixture
def state_account_id() -> str:
    return TEST_AWS_ACCOUNT_ID


@pytest.fixture
def state_region_name() -> str:
    return TEST_AWS_REGION_NAME
