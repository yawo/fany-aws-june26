from __future__ import annotations

import pytest
from fany_config import get_settings
from fany_llm import get_client
from fany_llm.router import reset_client_cache


def test_get_client_base_url_matches_category_env() -> None:
    reset_client_cache()
    get_settings.cache_clear()
    client = get_client("fast_extract")
    assert "mock-fast" in str(client.base_url)
    client_j = get_client("judgment")
    assert "mock-judgment" in str(client_j.base_url)
    client_c = get_client("critical_flag")
    assert "mock-critical" in str(client_c.base_url)


def test_get_client_unknown_category_raises() -> None:
    with pytest.raises(ValueError):
        get_client("bogus")


def test_get_client_caches_per_category() -> None:
    reset_client_cache()
    a = get_client("fast_extract")
    b = get_client("fast_extract")
    assert a is b
