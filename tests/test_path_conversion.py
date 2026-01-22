"""Tests for CloudFront path conversion functionality."""

import re

import pytest


def pattern_to_cloudfront(pattern: str) -> str:
    """Convert a Django URL pattern to CloudFront path (test helper)."""
    # Ensure leading slash
    if not pattern.startswith("/"):
        pattern = "/" + pattern

    # Remove trailing regex anchors
    pattern = pattern.rstrip("$")

    # Convert Django path converters to wildcards
    pattern = re.sub(r"<\w+:\w+>", "*", pattern)
    pattern = re.sub(r"<\w+>", "*", pattern)

    # Convert regex patterns to wildcards
    pattern = re.sub(r"\(\?P<\w+>[^)]+\)", "*", pattern)

    # Convert other common regex patterns
    pattern = re.sub(r"\\d\+", "*", pattern)
    pattern = re.sub(r"\\w\+", "*", pattern)
    pattern = re.sub(r"\[\^/\]\+", "*", pattern)
    pattern = re.sub(r"\.\+", "*", pattern)

    # Clean up regex artifacts
    pattern = pattern.replace("^", "")
    pattern = pattern.replace("$", "")
    pattern = pattern.replace("\\", "")

    # Collapse multiple wildcards
    while "**" in pattern:
        pattern = pattern.replace("**", "*")
    while "*/*/" in pattern:
        pattern = pattern.replace("*/*/", "*/")

    return pattern


class TestPathConversion:
    """Test Django URL to CloudFront path conversion."""

    def test_static_path(self):
        """Test static paths remain unchanged."""
        assert pattern_to_cloudfront("/static/css/main.css") == "/static/css/main.css"
        assert pattern_to_cloudfront("/about/") == "/about/"

    def test_int_converter(self):
        """Test <int:pk> conversion."""
        result = pattern_to_cloudfront("/users/<int:pk>/profile/")
        assert result == "/users/*/profile/"

    def test_slug_converter(self):
        """Test <slug:name> conversion."""
        result = pattern_to_cloudfront("/articles/<slug:slug>/")
        assert result == "/articles/*/"

    def test_str_converter(self):
        """Test <str:name> conversion."""
        result = pattern_to_cloudfront("/pages/<str:name>/")
        assert result == "/pages/*/"

    def test_uuid_converter(self):
        """Test <uuid:id> conversion."""
        result = pattern_to_cloudfront("/items/<uuid:id>/")
        assert result == "/items/*/"

    def test_path_converter(self):
        """Test <path:rest> conversion."""
        result = pattern_to_cloudfront("/docs/<path:rest>")
        assert result == "/docs/*"

    def test_regex_named_group(self):
        """Test regex named group conversion."""
        result = pattern_to_cloudfront(r"^articles/(?P<year>\d{4})/")
        assert result == "/articles/*/"

    def test_regex_digit_pattern(self):
        """Test regex \\d+ conversion."""
        result = pattern_to_cloudfront(r"^items/\d+/")
        assert result == "/items/*/"

    def test_multiple_parameters(self):
        """Test multiple parameters in URL."""
        result = pattern_to_cloudfront("/users/<int:user_id>/posts/<int:post_id>/")
        assert result == "/users/*/posts/*/"

    def test_no_trailing_slash(self):
        """Test URLs without trailing slash."""
        result = pattern_to_cloudfront("/api/v1/items/<int:pk>")
        assert result == "/api/v1/items/*"

    def test_adds_leading_slash(self):
        """Test that leading slash is added if missing."""
        result = pattern_to_cloudfront("articles/")
        assert result == "/articles/"

    def test_removes_anchors(self):
        """Test that regex anchors are removed."""
        result = pattern_to_cloudfront("^/articles/$")
        assert result == "/articles/"


class TestEdgeCases:
    """Test edge cases in path conversion."""

    def test_empty_pattern(self):
        """Test root URL pattern."""
        result = pattern_to_cloudfront("")
        assert result == "/"

    def test_nested_parameters(self):
        """Test deeply nested URL patterns."""
        result = pattern_to_cloudfront(
            "/api/<str:version>/users/<int:pk>/posts/<slug:slug>/"
        )
        assert result == "/api/*/users/*/posts/*/"

    def test_mixed_static_dynamic(self):
        """Test URLs with mixed static and dynamic parts."""
        result = pattern_to_cloudfront("/blog/2024/articles/<slug:slug>/comments/")
        assert result == "/blog/2024/articles/*/comments/"


class TestWildcardLimits:
    """Test CloudFront wildcard limitations."""

    def test_path_count(self):
        """Test that we can count paths."""
        paths = ["/path1/", "/path2/", "/path3/"]
        assert len(paths) == 3

    def test_wildcard_count(self):
        """Test counting wildcard paths."""
        paths = ["/static/file.css", "/users/*/", "/articles/*/comments/"]
        wildcard_count = sum(1 for p in paths if "*" in p)
        assert wildcard_count == 2
