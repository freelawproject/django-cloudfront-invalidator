"""Pytest configuration for Django invalidator tests."""

import os
import sys
from pathlib import Path

import django
import pytest

# Add the sample project to the path before anything else
sample_project_path = Path(__file__).parent / "fixtures" / "sample_django_project"
sys.path.insert(0, str(sample_project_path))

# Configure Django settings
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "myproject.settings")


def pytest_configure():
    """Configure Django before tests run."""
    django.setup()


@pytest.fixture
def sample_project_dir():
    """Return the path to the sample Django project."""
    return Path(__file__).parent / "fixtures" / "sample_django_project"
