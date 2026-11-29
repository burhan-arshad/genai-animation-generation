import pytest

from shorts_agent import llm, store


@pytest.fixture(autouse=True)
def isolated_databases(tmp_path_factory, monkeypatch):
    """No test reads or writes your real usage.db or jobs.db."""
    d = tmp_path_factory.mktemp("db")
    monkeypatch.setattr(llm, "DB", d / "usage.db")
    monkeypatch.setattr(store, "DB", d / "jobs.db")