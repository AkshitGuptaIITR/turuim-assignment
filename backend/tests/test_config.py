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


def test_spaces_around_values_are_removed(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GEMINI_API_KEY", " real-key ")
    monkeypatch.setenv("ANSWER_MODEL", " some-model ")
    settings = load_settings()
    assert settings.gemini_api_key.get_secret_value() == "real-key"
    assert settings.answer_model == "some-model"


def test_blank_model_name_stops_with_a_clear_message(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GEMINI_API_KEY", "real-key")
    monkeypatch.setenv("ANSWER_MODEL", "   ")
    with pytest.raises(SystemExit, match="ANSWER_MODEL"):
        load_settings()


@pytest.mark.parametrize("value", [None, "", "   "])
def test_missing_key_stops_with_a_clear_message(monkeypatch: pytest.MonkeyPatch, value: str | None):
    if value is None:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    else:
        monkeypatch.setenv("GEMINI_API_KEY", value)
    with pytest.raises(SystemExit, match="GEMINI_API_KEY"):
        load_settings()


def test_trace_payloads_is_off_by_default_and_can_be_enabled(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GEMINI_API_KEY", "real-key")
    assert load_settings().log_trace_payloads is False

    monkeypatch.setenv("LOG_TRACE_PAYLOADS", "true")
    assert load_settings().log_trace_payloads is True
