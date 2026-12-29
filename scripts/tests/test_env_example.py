from pathlib import Path

ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"


def test_model_settings_are_declared_without_values():
    lines = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
    settings = dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))

    for name in ("MODEL_BASE_URL", "MODEL_NAME", "MODEL_API_KEY"):
        assert settings[name] == ""
