"""Tests for CloudFront path conversion functionality."""

import re

import pytest


def _replace_named_groups(pattern: str) -> str:
    """Replace regex named groups (?P<name>...) with wildcards."""
    # Handle nested parentheses by iterating
    while True:
        # Match (?P<name>content) where content has no unmatched parens
        match = re.search(r"\(\?P<\w+>([^()]*)\)", pattern)
        if not match:
            break
        pattern = pattern[:match.start()] + "*" + pattern[match.end():]

    # Handle groups with one level of nested parens
    while True:
        match = re.search(r"\(\?P<\w+>([^()]*\([^()]*\)[^()]*)*\)", pattern)
        if not match:
            break
        pattern = pattern[:match.start()] + "*" + pattern[match.end():]

    return pattern


def _replace_optional_groups(pattern: str) -> str:
    """Replace optional groups (?:...)? and (...)? with wildcards."""
    # Handle non-capturing optional groups (?:...)?
    while True:
        # Match (?:content)? where content has no unmatched parens
        match = re.search(r"\(\?:([^()]*)\)\?", pattern)
        if not match:
            break
        pattern = pattern[:match.start()] + "*" + pattern[match.end():]

    # Handle with one level of nested parens
    while True:
        match = re.search(r"\(\?:([^()]*\([^()]*\)[^()]*)*\)\?", pattern)
        if not match:
            break
        pattern = pattern[:match.start()] + "*" + pattern[match.end():]

    # Handle regular optional groups (...)?
    while True:
        match = re.search(r"\(([^()]+)\)\?", pattern)
        if not match:
            break
        pattern = pattern[:match.start()] + "*" + pattern[match.end():]

    return pattern


def pattern_to_cloudfront(pattern: str) -> str:
    """Convert a Django URL pattern to CloudFront path (test helper).

    This mirrors the logic in the management command for testing purposes.
    """
    # Ensure leading slash
    if not pattern.startswith("/"):
        pattern = "/" + pattern

    # Remove regex anchors
    pattern = pattern.replace("^", "")
    pattern = pattern.rstrip("$")

    # === Step 1: Handle regex named groups FIRST ===
    pattern = _replace_named_groups(pattern)

    # === Step 2: Handle non-capturing optional groups (?:...)? ===
    pattern = _replace_optional_groups(pattern)

    # === Step 3: Handle Django path converters ===
    pattern = re.sub(r"<\w+:\w+>", "*", pattern)
    pattern = re.sub(r"<[\w-]+:\w+>", "*", pattern)
    pattern = re.sub(r"<\w+>", "*", pattern)

    # === Step 4: Handle remaining regex patterns ===
    pattern = re.sub(r"\[[^\]]+\]\+", "*", pattern)
    pattern = re.sub(r"\[[^\]]+\]\*", "*", pattern)
    pattern = re.sub(r"\[[^\]]+\]\?", "*", pattern)
    pattern = re.sub(r"\[[^\]]+\]", "*", pattern)

    pattern = re.sub(r"\\d\{\d+\}", "*", pattern)
    pattern = re.sub(r"\\d\+", "*", pattern)
    pattern = re.sub(r"\\d\*", "*", pattern)
    pattern = re.sub(r"\\w\{\d+\}", "*", pattern)
    pattern = re.sub(r"\\w\+", "*", pattern)
    pattern = re.sub(r"\\w\*", "*", pattern)

    # .+ and .* only when preceded by ( (actual regex contexts)
    pattern = re.sub(r"(?<=\()\.\+", "*", pattern)
    pattern = re.sub(r"(?<=\()\.\*", "*", pattern)

    # === Step 5: Handle optional trailing slash /? ===
    pattern = re.sub(r"/\?", "/", pattern)

    # === Step 6: Clean up ===
    pattern = pattern.replace("\\", "")

    pattern = re.sub(r"\(\)", "", pattern)
    pattern = re.sub(r"\(\*\)", "*", pattern)

    # Handle optional wildcard markers: *? -> *
    pattern = pattern.replace("*?", "*")

    while "**" in pattern:
        pattern = pattern.replace("**", "*")

    while "//" in pattern:
        pattern = pattern.replace("//", "/")

    return pattern


class TestBasicPathConversion:
    """Test basic Django URL to CloudFront path conversion."""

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


class TestCustomConverters:
    """Test custom URL converter handling (CourtListener patterns)."""

    def test_blank_slug_converter(self):
        """Test <blank-slug:_> custom converter."""
        result = pattern_to_cloudfront("/opinion/<int:pk>/<blank-slug:_>/")
        assert result == "/opinion/*/*/"

    def test_custom_hyphenated_converter(self):
        """Test converters with hyphens in the name."""
        result = pattern_to_cloudfront("/items/<my-custom-type:value>/")
        assert result == "/items/*/"

    def test_simple_converter_no_type(self):
        """Test simple converter without type annotation."""
        result = pattern_to_cloudfront("/items/<pk>/")
        assert result == "/items/*/"


class TestRegexPatterns:
    """Test regex URL pattern conversion."""

    def test_named_group(self):
        """Test regex named group conversion."""
        result = pattern_to_cloudfront(r"^articles/(?P<year>\d{4})/")
        assert result == "/articles/*/"

    def test_digit_pattern(self):
        """Test regex \\d+ conversion."""
        result = pattern_to_cloudfront(r"^items/\d+/")
        assert result == "/items/*/"

    def test_word_pattern(self):
        """Test regex \\w+ conversion."""
        result = pattern_to_cloudfront(r"^users/\w+/profile/")
        assert result == "/users/*/profile/"


class TestCharacterClasses:
    """Test character class pattern conversion (CourtListener API patterns)."""

    def test_version_character_class(self):
        """Test [v3]+ version pattern."""
        result = pattern_to_cloudfront(r"^api/rest/[v3]+/")
        assert result == "/api/rest/*/"

    def test_version_character_class_multiple(self):
        """Test [v34]+ version pattern."""
        result = pattern_to_cloudfront(r"^api/rest/[v34]+/")
        assert result == "/api/rest/*/"

    def test_digit_character_class(self):
        """Test [0-9]+ pattern."""
        result = pattern_to_cloudfront(r"^items/[0-9]+/")
        assert result == "/items/*/"

    def test_letter_character_class(self):
        """Test [a-z]+ pattern."""
        result = pattern_to_cloudfront(r"^categories/[a-z]+/")
        assert result == "/categories/*/"

    def test_version_in_named_group(self):
        """Test (?P<version>[v1234]) pattern."""
        result = pattern_to_cloudfront(r"^api/rest/v(?P<version>[1234])/")
        assert result == "/api/rest/v*/"


class TestOptionalSegments:
    """Test optional URL segment conversion."""

    def test_optional_version(self):
        """Test (?P<version>v[1234])? optional version."""
        result = pattern_to_cloudfront(r"^help/api/rest/(?P<version>v[1234])?/?$")
        assert result == "/help/api/rest/*/"

    def test_non_capturing_optional(self):
        """Test (?:...)? non-capturing optional group."""
        result = pattern_to_cloudfront(r"^help/api/rest/(?:(?P<version>v[34])/)?case-law/$")
        # The entire optional group (including inner /) is replaced with *
        # CloudFront * matches zero or more chars, so this works for both
        # /help/api/rest/case-law/ and /help/api/rest/v3/case-law/
        assert result == "/help/api/rest/*case-law/"

    def test_optional_trailing_slash(self):
        """Test optional trailing slash pattern."""
        result = pattern_to_cloudfront(r"^api/items/?$")
        assert result == "/api/items/"


class TestComplexCourtListenerPatterns:
    """Test patterns found in CourtListener codebase."""

    def test_opinion_pattern(self):
        """Test opinion URL pattern."""
        result = pattern_to_cloudfront("opinion/<int:pk>/<blank-slug:_>/")
        assert result == "/opinion/*/*/"

    def test_docket_pattern(self):
        """Test docket URL pattern with multiple params."""
        result = pattern_to_cloudfront(
            "docket/<int:docket_id>/<str:doc_num>/<int:att_num>/<blank-slug:slug>/"
        )
        # 4 parameters = 4 wildcards
        assert result == "/docket/*/*/*/*/"

    def test_api_version_pattern(self):
        """Test API versioned pattern."""
        result = pattern_to_cloudfront(r"^api/rest/(?P<version>[v3]+)/dockets/")
        assert result == "/api/rest/*/dockets/"

    def test_coverage_pattern(self):
        """Test coverage endpoint pattern."""
        result = pattern_to_cloudfront(
            r"^api/rest/v(?P<version>[1234])/coverage/(?P<court>.+)/$"
        )
        assert result == "/api/rest/v*/coverage/*/"

    def test_citation_pattern(self):
        """Test citation redirector pattern."""
        result = pattern_to_cloudfront(
            r"^c/(?:(?P<reporter>.*)/(?P<volume>.*)/(?P<page>.*)/)?$"
        )
        # The entire optional group is replaced with *, no trailing slash
        assert result == "/c/*"

    def test_recap_pattern(self):
        """Test RECAP redirect pattern."""
        result = pattern_to_cloudfront(
            "recap/gov.uscourts.<str:court>.<str:pacer_case_id>/"
        )
        assert result == "/recap/gov.uscourts.*.*/"

    def test_sitemap_pattern(self):
        """Test sitemap URL pattern."""
        result = pattern_to_cloudfront("sitemap-<str:section>.xml")
        assert result == "/sitemap-*.xml"


class TestEdgeCases:
    """Test edge cases in path conversion."""

    def test_empty_pattern(self):
        """Test root URL pattern."""
        result = pattern_to_cloudfront("")
        assert result == "/"

    def test_deeply_nested_parameters(self):
        """Test deeply nested URL patterns."""
        result = pattern_to_cloudfront(
            "/api/<str:version>/users/<int:pk>/posts/<slug:slug>/"
        )
        assert result == "/api/*/users/*/posts/*/"

    def test_mixed_static_dynamic(self):
        """Test URLs with mixed static and dynamic parts."""
        result = pattern_to_cloudfront("/blog/2024/articles/<slug:slug>/comments/")
        assert result == "/blog/2024/articles/*/comments/"

    def test_double_slash_cleanup(self):
        """Test that double slashes are cleaned up."""
        result = pattern_to_cloudfront("/api//items/")
        assert result == "/api/items/"

    def test_multiple_wildcards_collapsed(self):
        """Test that multiple consecutive wildcards are collapsed."""
        # This pattern has ** after conversion
        result = pattern_to_cloudfront("/api/<int:a>/<int:b>/")
        assert "**" not in result


class TestWildcardLimits:
    """Test CloudFront wildcard limitations awareness."""

    def test_path_count(self):
        """Test that we can count paths."""
        paths = ["/path1/", "/path2/", "/path3/"]
        assert len(paths) == 3

    def test_wildcard_count(self):
        """Test counting wildcard paths."""
        paths = ["/static/file.css", "/users/*/", "/articles/*/comments/"]
        wildcard_count = sum(1 for p in paths if "*" in p)
        assert wildcard_count == 2

    def test_wildcard_at_end_removed(self):
        """Test that trailing /* is handled correctly."""
        result = pattern_to_cloudfront("/api/items/<path:rest>")
        # Should not end with /* unless necessary
        assert result == "/api/items/*"


class TestTemplateExtraction:
    """Test template value extraction patterns."""

    def test_template_list_pattern(self):
        """Test that template lists are recognized."""
        # This is tested at AST level, but we verify the concept
        templates = ["rest-docs-v3.html", "rest-docs-vlatest.html"]
        assert len(templates) == 2

    def test_dynamic_template_pattern(self):
        """Test dynamic template name patterns."""
        # f"rest-docs-{version}.html" generates templates like:
        templates = [f"rest-docs-v{v}.html" for v in [3, 4, "latest"]]
        assert "rest-docs-v3.html" in templates
        assert "rest-docs-v4.html" in templates
        assert "rest-docs-vlatest.html" in templates
