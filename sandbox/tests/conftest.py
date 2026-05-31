import pytest

from sandbox.config import Config


@pytest.fixture(autouse=True)
def restore_ai_behavior_mode():
    original_mode = Config.AI_BEHAVIOR_MODE
    try:
        yield
    finally:
        Config.AI_BEHAVIOR_MODE = original_mode
