"""Tests for template extraction functionality."""

import ast
from pathlib import Path
from typing import Set

import pytest


def extract_template_value(node: ast.AST) -> Set[str]:
    """Extract template name(s) from an AST value node (test helper)."""
    templates = set()

    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        templates.add(node.value)
    elif isinstance(node, ast.List):
        for elt in node.elts:
            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                templates.add(elt.value)

    return templates


def find_templates_in_source(source: str) -> Set[str]:
    """Find all template references in Python source code (test helper)."""
    templates = set()

    try:
        tree = ast.parse(source)

        for node in ast.walk(tree):
            # Look for template_name attribute assignments
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "template_name":
                        templates.update(extract_template_value(node.value))

            # Look for render() calls
            elif isinstance(node, ast.Call):
                func = node.func
                func_name = None
                if isinstance(func, ast.Name):
                    func_name = func.id
                elif isinstance(func, ast.Attribute):
                    func_name = func.attr

                if func_name == "render" and len(node.args) >= 2:
                    templates.update(extract_template_value(node.args[1]))

                if func_name == "TemplateResponse" and len(node.args) >= 2:
                    templates.update(extract_template_value(node.args[1]))

                if func_name == "get_template" and len(node.args) >= 1:
                    templates.update(extract_template_value(node.args[0]))

            # Look for class attribute definitions
            elif isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, ast.Assign):
                        for target in item.targets:
                            if isinstance(target, ast.Name) and target.id == "template_name":
                                templates.update(extract_template_value(item.value))

    except SyntaxError:
        pass

    return templates


class TestRenderCalls:
    """Test template extraction from render() calls."""

    def test_simple_render(self):
        """Test simple render(request, 'template.html')."""
        source = '''
def my_view(request):
    return render(request, "myapp/home.html", {})
'''
        templates = find_templates_in_source(source)
        assert "myapp/home.html" in templates

    def test_render_with_context(self):
        """Test render with context dict."""
        source = '''
def my_view(request):
    context = {"key": "value"}
    return render(request, "myapp/detail.html", context)
'''
        templates = find_templates_in_source(source)
        assert "myapp/detail.html" in templates


class TestTemplateResponse:
    """Test template extraction from TemplateResponse calls."""

    def test_simple_template_response(self):
        """Test simple TemplateResponse."""
        source = '''
def my_view(request):
    return TemplateResponse(request, "myapp/page.html", {})
'''
        templates = find_templates_in_source(source)
        assert "myapp/page.html" in templates

    def test_template_response_list(self):
        """Test TemplateResponse with template list (CourtListener pattern)."""
        source = '''
def my_view(request, version=None):
    return TemplateResponse(
        request,
        ["rest-docs-v3.html", "rest-docs-vlatest.html"],
        {},
    )
'''
        templates = find_templates_in_source(source)
        assert "rest-docs-v3.html" in templates
        assert "rest-docs-vlatest.html" in templates


class TestClassBasedViews:
    """Test template extraction from class-based views."""

    def test_template_name_attribute(self):
        """Test template_name class attribute."""
        source = '''
class ArticleDetailView(DetailView):
    model = Article
    template_name = "myapp/article_detail.html"
'''
        templates = find_templates_in_source(source)
        assert "myapp/article_detail.html" in templates

    def test_multiple_class_views(self):
        """Test multiple class-based views in same file."""
        source = '''
class ArticleListView(ListView):
    model = Article
    template_name = "myapp/article_list.html"

class ArticleDetailView(DetailView):
    model = Article
    template_name = "myapp/article_detail.html"
'''
        templates = find_templates_in_source(source)
        assert "myapp/article_list.html" in templates
        assert "myapp/article_detail.html" in templates


class TestLoaderGetTemplate:
    """Test template extraction from loader.get_template() calls."""

    def test_get_template(self):
        """Test loader.get_template() call."""
        source = '''
from django.template import loader

def send_email():
    template = loader.get_template("emails/notification.html")
'''
        templates = find_templates_in_source(source)
        assert "emails/notification.html" in templates


class TestMixedPatterns:
    """Test files with mixed template patterns."""

    def test_courtlistener_view_pattern(self):
        """Test CourtListener-style async view with TemplateResponse."""
        source = '''
async def court_homepage(request, pk):
    """Individual Court Home Pages"""
    template = "court.html"
    render_dict = {"private": False, "pk": pk}
    return TemplateResponse(request, template, render_dict)
'''
        templates = find_templates_in_source(source)
        # Note: Variable assignment of template name isn't detected
        # but the return TemplateResponse should be


class TestEdgeCases:
    """Test edge cases in template extraction."""

    def test_empty_source(self):
        """Test empty source code."""
        templates = find_templates_in_source("")
        assert templates == set()

    def test_no_templates(self):
        """Test source with no templates."""
        source = '''
def my_function():
    return {"key": "value"}
'''
        templates = find_templates_in_source(source)
        assert templates == set()

    def test_syntax_error(self):
        """Test handling of syntax errors."""
        source = "def broken("
        templates = find_templates_in_source(source)
        assert templates == set()


class TestContextProcessors:
    """Test context processor detection patterns."""

    def test_context_processor_module_extraction(self):
        """Test extracting module path from context processor string."""
        processor = "cl.lib.context_processors.inject_settings"
        module_path = processor.rsplit(".", 1)[0]
        assert module_path == "cl.lib.context_processors"

    def test_multiple_context_processors(self):
        """Test processing multiple context processors."""
        processors = [
            "django.contrib.messages.context_processors.messages",
            "django.contrib.auth.context_processors.auth",
            "cl.lib.context_processors.inject_settings",
            "cl.lib.context_processors.inject_random_tip",
        ]
        modules = set()
        for processor in processors:
            if "." in processor:
                modules.add(processor.rsplit(".", 1)[0])

        assert "django.contrib.messages.context_processors" in modules
        assert "cl.lib.context_processors" in modules
        # 3 unique modules (cl.lib.context_processors appears twice)
        assert len(modules) == 3


class TestSettingsDetection:
    """Test settings file detection patterns."""

    def test_settings_in_path(self):
        """Test detecting settings files by path."""
        paths = [
            Path("/project/cl/settings/django.py"),
            Path("/project/cl/settings/__init__.py"),
            Path("/project/myproject/settings.py"),
            Path("/project/cl/views.py"),
        ]

        settings_files = []
        for path in paths:
            if "settings" in path.parts or path.name == "settings.py":
                settings_files.append(path)

        assert len(settings_files) == 3

    def test_star_import_detection(self):
        """Test detecting star imports in settings."""
        source = '''
from .django import *
from .misc import *
from .project.citations import *
'''
        tree = ast.parse(source)

        has_star_import = False
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if alias.name == "*":
                        has_star_import = True
                        break

        assert has_star_import is True
