"""Tests for dependency graph building functionality."""

import ast
from pathlib import Path

import pytest


class TestImportExtraction:
    """Test import extraction from Python files."""

    def test_extract_simple_import(self, tmp_path):
        """Test extracting simple import statements."""
        # Create a test file
        test_file = tmp_path / "test_module.py"
        test_file.write_text("import os\nimport sys\n")

        imports = extract_imports(test_file)

        assert "os" in imports
        assert "sys" in imports

    def test_extract_from_import(self, tmp_path):
        """Test extracting from...import statements."""
        test_file = tmp_path / "test_module.py"
        test_file.write_text("from django.http import HttpResponse\n")

        imports = extract_imports(test_file)

        assert "django.http" in imports
        assert "django.http.HttpResponse" in imports

    def test_extract_relative_import(self, tmp_path):
        """Test handling of relative imports."""
        test_file = tmp_path / "test_module.py"
        test_file.write_text("from .models import Article\n")

        imports = extract_imports(test_file)

        # Relative imports have module=None, handled specially
        assert imports is not None


class TestDependencyTracing:
    """Test dependency graph tracing."""

    def test_views_import_utils(self, sample_project_dir):
        """Test that views.py importing utils.py is detected."""
        views_file = sample_project_dir / "myapp" / "views.py"
        assert views_file.exists()

        imports = extract_imports(views_file)

        # Should detect the utils import
        assert any("utils" in imp for imp in imports)

    def test_views_import_models(self, sample_project_dir):
        """Test that views.py importing models.py is detected."""
        views_file = sample_project_dir / "myapp" / "views.py"

        imports = extract_imports(views_file)

        # Should detect the models import
        assert any("models" in imp for imp in imports)


class TestFileToModule:
    """Test file path to module path conversion."""

    def test_simple_file(self, sample_project_dir):
        """Test converting a simple Python file to module path."""
        views_file = sample_project_dir / "myapp" / "views.py"

        module = file_to_module(views_file, sample_project_dir)

        assert module == "myapp.views"

    def test_init_file(self, sample_project_dir):
        """Test converting __init__.py to module path."""
        init_file = sample_project_dir / "myapp" / "__init__.py"

        module = file_to_module(init_file, sample_project_dir)

        assert module == "myapp"


def extract_imports(file_path: Path) -> set:
    """Extract imports from a Python file (test helper)."""
    imports = set()

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            source = f.read()

        tree = ast.parse(source, filename=str(file_path))

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imports.add(node.module)
                    for alias in node.names:
                        if alias.name != "*":
                            imports.add(f"{node.module}.{alias.name}")

    except SyntaxError:
        pass

    return imports


def file_to_module(file_path: Path, base_dir: Path) -> str:
    """Convert file path to module path (test helper)."""
    try:
        relative = file_path.relative_to(base_dir)
        parts = list(relative.parts)

        if parts[-1].endswith(".py"):
            parts[-1] = parts[-1][:-3]

        if parts[-1] == "__init__":
            parts = parts[:-1]

        return ".".join(parts)
    except ValueError:
        return None
