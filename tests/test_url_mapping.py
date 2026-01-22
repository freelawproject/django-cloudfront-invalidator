"""Tests for URL to view mapping functionality."""

import pytest


class TestUrlViewMapping:
    """Test the URL -> View mapping phase."""

    def test_build_url_view_map(self, django_setup):
        """Test that URL patterns are correctly mapped to views."""
        from django.urls import get_resolver

        resolver = get_resolver()
        assert resolver is not None

        # Check that we can iterate URL patterns
        patterns = list(resolver.url_patterns)
        assert len(patterns) > 0

    def test_function_view_mapping(self, django_setup):
        """Test that function-based views are correctly identified."""
        from django.urls import reverse

        # The home view should be accessible
        url = reverse("myapp:home")
        assert url == "/"

    def test_class_view_mapping(self, django_setup):
        """Test that class-based views are correctly identified."""
        from django.urls import reverse

        # The article list view should be accessible
        url = reverse("myapp:article-list")
        assert url == "/articles/"

    def test_parameterized_url_mapping(self, django_setup):
        """Test URL patterns with parameters."""
        from django.urls import reverse

        # Test slug parameter
        url = reverse("myapp:article-detail", kwargs={"slug": "test-article"})
        assert url == "/articles/test-article/"

        # Test int parameter
        url = reverse("myapp:user-profile", kwargs={"pk": 1})
        assert url == "/users/1/profile/"


class TestViewIdentifier:
    """Test view identifier extraction."""

    def test_get_function_view_identifier(self, django_setup):
        """Test getting identifier for function-based views."""
        from django.urls import get_resolver
        from django.urls.resolvers import URLPattern

        resolver = get_resolver()

        # Find a function-based view
        for pattern in resolver.url_patterns:
            if hasattr(pattern, "url_patterns"):
                for sub_pattern in pattern.url_patterns:
                    if isinstance(sub_pattern, URLPattern):
                        callback = sub_pattern.callback
                        if hasattr(callback, "__module__") and hasattr(
                            callback, "__name__"
                        ):
                            # Found a function view
                            assert callback.__module__ is not None
                            assert callback.__name__ is not None
                            return

    def test_get_class_view_identifier(self, django_setup):
        """Test getting identifier for class-based views."""
        from django.urls import get_resolver
        from django.urls.resolvers import URLPattern

        resolver = get_resolver()

        # Find a class-based view
        for pattern in resolver.url_patterns:
            if hasattr(pattern, "url_patterns"):
                for sub_pattern in pattern.url_patterns:
                    if isinstance(sub_pattern, URLPattern):
                        callback = sub_pattern.callback
                        if hasattr(callback, "view_class"):
                            # Found a class-based view
                            view_class = callback.view_class
                            assert view_class.__module__ is not None
                            assert view_class.__name__ is not None
                            return
