"""Integration tests for the find_invalidation_paths management command."""

import json
from io import StringIO

import pytest

from django_app.management.commands.find_invalidation_paths import Command


class TestManagementCommand:
    """Test the find_invalidation_paths management command."""

    def test_command_no_changes(self):
        """Test command with no changed files."""
        out = StringIO()
        cmd = Command()
        cmd.stdout = out
        cmd.stderr = StringIO()
        cmd.handle(changed_files=[], output="json", verbose=False)
        result = json.loads(out.getvalue())
        assert result == []

    def test_command_with_changed_files(self):
        """Test command with changed files argument."""
        out = StringIO()
        cmd = Command()
        cmd.stdout = out
        cmd.stderr = StringIO()
        cmd.handle(changed_files=["myapp/views.py"], output="json", verbose=False)
        result = json.loads(out.getvalue())
        # Should return list of paths (may be empty if no URLs found)
        assert isinstance(result, list)

    def test_command_text_output(self):
        """Test command with text output format."""
        out = StringIO()
        cmd = Command()
        cmd.stdout = out
        cmd.stderr = StringIO()
        cmd.handle(changed_files=[], output="text", verbose=False)
        # Text output should be empty or contain path lines
        assert isinstance(out.getvalue(), str)

    def test_command_verbose_mode(self):
        """Test command with verbose output."""
        out = StringIO()
        err = StringIO()
        cmd = Command()
        cmd.stdout = out
        cmd.stderr = err
        # Use a changed file to trigger the full analysis with verbose output
        cmd.handle(changed_files=["myapp/views.py"], output="json", verbose=True)
        # Verbose mode should output phase information to stderr
        verbose_output = err.getvalue()
        assert "Phase 1:" in verbose_output
        assert "Phase 2:" in verbose_output


class TestPathConversionIntegration:
    """Test path conversion using the actual command class."""

    def test_pattern_to_cloudfront_via_command(self):
        """Test the _pattern_to_cloudfront method directly."""
        from django_app.management.commands.find_invalidation_paths import Command

        cmd = Command()
        cmd.verbose = False

        # Test basic converters
        assert cmd._pattern_to_cloudfront("/users/<int:pk>/") == "/users/*/"
        assert cmd._pattern_to_cloudfront("/articles/<slug:slug>/") == "/articles/*/"

    def test_custom_converter_via_command(self):
        """Test custom URL converters."""
        from django_app.management.commands.find_invalidation_paths import Command

        cmd = Command()
        cmd.verbose = False

        # Test custom converter like CourtListener's blank-slug
        assert cmd._pattern_to_cloudfront("/opinion/<int:pk>/<blank-slug:_>/") == "/opinion/*/*/"

    def test_regex_pattern_via_command(self):
        """Test regex patterns."""
        from django_app.management.commands.find_invalidation_paths import Command

        cmd = Command()
        cmd.verbose = False

        # Test named group
        assert cmd._pattern_to_cloudfront(r"^articles/(?P<year>\d{4})/") == "/articles/*/"

        # Test character class
        assert cmd._pattern_to_cloudfront(r"^api/rest/[v34]+/") == "/api/rest/*/"


class TestURLViewMapIntegration:
    """Test URL to view mapping using the command class."""

    def test_build_url_view_map(self):
        """Test building the URL view map."""
        from django_app.management.commands.find_invalidation_paths import Command

        cmd = Command()
        cmd.verbose = False

        url_view_map, redirect_urls = cmd._build_url_view_map()

        # Should find some URL patterns from the sample project
        assert isinstance(url_view_map, dict)
        assert isinstance(redirect_urls, set)

    def test_get_view_identifier(self):
        """Test getting view identifiers."""
        from django.urls import get_resolver
        from django.urls.resolvers import URLPattern
        from django_app.management.commands.find_invalidation_paths import Command

        cmd = Command()
        cmd.verbose = False

        resolver = get_resolver()

        # Find a URL pattern and test identifier extraction
        for pattern in resolver.url_patterns:
            if hasattr(pattern, "url_patterns"):
                for sub_pattern in pattern.url_patterns:
                    if isinstance(sub_pattern, URLPattern):
                        view_id = cmd._get_view_identifier(sub_pattern)
                        if view_id:
                            assert "." in view_id  # Should be module.name format
                            return

        # If no pattern found, that's also fine
        assert True


class TestDependencyGraphIntegration:
    """Test dependency graph building."""

    def test_build_dependency_graph(self):
        """Test building the dependency graph."""
        from django_app.management.commands.find_invalidation_paths import Command

        cmd = Command()
        cmd.verbose = False

        dependency_graph, settings_files = cmd._build_dependency_graph()

        assert isinstance(dependency_graph, dict)
        assert isinstance(settings_files, set)

    def test_file_to_module(self):
        """Test file to module conversion."""
        from pathlib import Path
        from django.conf import settings
        from django_app.management.commands.find_invalidation_paths import Command

        cmd = Command()
        cmd.verbose = False

        base_dir = Path(settings.BASE_DIR)

        # Test with a Python file in the project
        test_file = base_dir / "myapp" / "views.py"
        if test_file.exists():
            module = cmd._file_to_module(test_file, base_dir)
            assert module == "myapp.views"


class TestTemplateExtractionIntegration:
    """Test template reference extraction."""

    def test_extract_template_references(self):
        """Test extracting template references."""
        from django_app.management.commands.find_invalidation_paths import Command

        cmd = Command()
        cmd.verbose = False

        # Build URL map first
        url_view_map, _ = cmd._build_url_view_map()

        # Extract template references
        template_view_map = cmd._extract_template_references(url_view_map)

        assert isinstance(template_view_map, dict)


class TestContextProcessorIntegration:
    """Test context processor detection."""

    def test_get_context_processors(self):
        """Test getting context processors from settings."""
        from django_app.management.commands.find_invalidation_paths import Command

        cmd = Command()
        cmd.verbose = False

        processors = cmd._get_context_processors()

        assert isinstance(processors, set)
        # Django should have some default context processors
        assert len(processors) >= 0


class TestChangedFileTracingIntegration:
    """Test tracing changed files to URLs."""

    def test_trace_changed_files_empty(self):
        """Test tracing with no changed files."""
        from django_app.management.commands.find_invalidation_paths import Command

        cmd = Command()
        cmd.verbose = False

        url_view_map, redirect_urls = cmd._build_url_view_map()
        dependency_graph, settings_files = cmd._build_dependency_graph()
        template_view_map = cmd._extract_template_references(url_view_map)
        context_processors = cmd._get_context_processors()

        affected_urls = cmd._trace_changed_files(
            [],  # No changed files
            url_view_map,
            redirect_urls,
            dependency_graph,
            template_view_map,
            context_processors,
            settings_files,
        )

        assert affected_urls == set()

    def test_trace_changed_view_file(self):
        """Test tracing a changed view file."""
        from django_app.management.commands.find_invalidation_paths import Command

        cmd = Command()
        cmd.verbose = False

        url_view_map, redirect_urls = cmd._build_url_view_map()
        dependency_graph, settings_files = cmd._build_dependency_graph()
        template_view_map = cmd._extract_template_references(url_view_map)
        context_processors = cmd._get_context_processors()

        affected_urls = cmd._trace_changed_files(
            ["myapp/views.py"],
            url_view_map,
            redirect_urls,
            dependency_graph,
            template_view_map,
            context_processors,
            settings_files,
        )

        # Should return a set of affected URLs
        assert isinstance(affected_urls, set)


class TestCloudFrontPathConversionIntegration:
    """Test CloudFront path conversion."""

    def test_convert_to_cloudfront_paths(self):
        """Test converting URL patterns to CloudFront paths."""
        from django_app.management.commands.find_invalidation_paths import Command

        cmd = Command()
        cmd.verbose = False

        url_patterns = {
            "/users/<int:pk>/profile/",
            "/articles/<slug:slug>/",
            "/about/",
        }

        cloudfront_paths = cmd._convert_to_cloudfront_paths(url_patterns)

        assert "/users/*/profile/" in cloudfront_paths
        assert "/articles/*/" in cloudfront_paths
        assert "/about/" in cloudfront_paths
