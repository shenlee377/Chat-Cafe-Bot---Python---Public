import os
import pytest

# Basic fixtures for integration-style tests that expect parameters

@pytest.fixture
def base_url():
    # Prefer env override, fallback to local dev URL
    return os.getenv("TEST_BASE_URL", "http://localhost:5000")

@pytest.fixture
def username():
    # Non-sensitive default user for tests; can be overridden via env
    return os.getenv("TEST_USERNAME", "testuser@example.com")

@pytest.fixture
def password():
    # DO NOT put real secrets here; override in CI via env if needed
    return os.getenv("TEST_PASSWORD", "testpassword")

@pytest.fixture
def endpoint():
    # Provide a harmless default endpoint path
    return "/api/health"

@pytest.fixture
def description():
    return "健康檢查 API"
