import os

import pytest

from app.core.config import Settings
from app.repositories.mock import JsonCatalogueRepository


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch):
    for key in os.environ:
        if key.startswith("VOXLEDGER_"):
            monkeypatch.delenv(key)


@pytest.fixture
def settings():
    return Settings(_env_file=None)


@pytest.fixture
def catalogue(settings):
    return JsonCatalogueRepository(settings.catalogue_path)
