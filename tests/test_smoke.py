"""Smoke test: prove the workspace imports the shared packages."""

from __future__ import annotations


def test_imports() -> None:
    import fany_config
    import fany_llm
    import fany_obs

    assert hasattr(fany_config, "get_settings")
    assert hasattr(fany_llm, "chat_complete")
    assert hasattr(fany_obs, "build_health_app")
