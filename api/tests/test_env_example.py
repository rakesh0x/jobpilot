from __future__ import annotations

from pathlib import Path

from dotenv import dotenv_values

from app.core.config import Settings

ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"


def test_env_example_lists_every_setting_and_parses():
    values = dotenv_values(ENV_EXAMPLE)
    assert set(values) == set(Settings.model_fields)
    Settings(_env_file=ENV_EXAMPLE)


def test_env_example_has_no_comments_parsed_as_values():
    assert not [k for k, v in dotenv_values(ENV_EXAMPLE).items() if v and v.lstrip().startswith("#")]
