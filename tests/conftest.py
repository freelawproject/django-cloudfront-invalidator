"""Pytest configuration for Django invalidator tests."""

import os
import sys
from pathlib import Path

import pytest


@pytest.fixture(scope="session", autouse=True)
def django_setup():
    """Configure Django settings for tests."""
    # Add the sample project to the path
    sample_project_dir = Path(__file__).parent / "fixtures" / "sample_django_project"
    sys.path.insert(0, str(sample_project_dir))

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "myproject.settings")

    import django

    django.setup()


@pytest.fixture
def sample_project_dir():
    """Return the path to the sample Django project."""
    return Path(__file__).parent / "fixtures" / "sample_django_project"
