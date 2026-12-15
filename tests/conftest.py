import json
from pathlib import Path

import pytest
import soundfile as sf

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name: str) -> Path:
    return FIXTURES / name


def load(path: Path):
    data, _ = sf.read(path, dtype="float32")
    return data


def expected(key: str) -> dict:
    return json.loads((FIXTURES / "expected.json").read_text(encoding="utf-8"))[key]


@pytest.fixture
def fixture_wav() -> Path:
    return FIXTURES / "en_1.wav"
