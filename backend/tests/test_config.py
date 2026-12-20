import pytest

from app.config import Settings, load_settings


@pytest.fixture(autouse=True)
def ignore_env_file(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setitem(Settings.model_config, "env_file", None)


def test_key_is_loaded_and_hidden_when_printed(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GEMINI_API_KEY", "real-key")
    settings = load_settings()
    assert settings.gemini_api_key.get_secret_value() == "real-key"
    assert "real-key" not in repr(settings)


@pytest.mark.parametrize("value", [None, ""])
def test_missing_key_stops_with_a_clear_message(monkeypatch: pytest.MonkeyPatch, value: str | None):
    if value is None:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    else:
        monkeypatch.setenv("GEMINI_API_KEY", value)
    with pytest.raises(SystemExit, match="GEMINI_API_KEY"):
        load_settings()
