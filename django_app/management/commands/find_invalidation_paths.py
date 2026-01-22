"""
Django management command to find CloudFront invalidation paths based on changed files.

This command analyzes Django URL patterns, builds a dependency graph of Python files,
and traces changed files to determine which URLs need to be invalidated.
"""

import ast
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from django.core.management.base import BaseCommand, CommandError
from django.urls import URLPattern, URLResolver, get_resolver


class Command(BaseCommand):
    help = "Find CloudFront invalidation paths based on changed files"

    def add_arguments(self, parser):
        parser.add_argument(
            "--changed-files",
            nargs="*",
            default=[],
            help="List of changed file paths",
        )
        parser.add_argument(
            "--output",
            choices=["json", "text"],
            default="json",
            help="Output format (default: json)",
        )
        parser.add_argument(
            "--verbose",
            action="store_true",
            help="Enable verbose output",
        )

    def handle(self, *args, **options):
        changed_files = options["changed_files"]
        output_format = options["output"]
        self.verbose = options["verbose"]

        if not changed_files:
            # No changes, nothing to invalidate
            self._output([], output_format)
            return

        self.log(f"Analyzing {len(changed_files)} changed files...")

        # Phase 1: Build URL -> View map
        self.log("Phase 1: Building URL -> View map...")
        url_view_map = self._build_url_view_map()
        self.log(f"  Found {len(url_view_map)} URL patterns")

        # Phase 2: Build dependency graph
        self.log("Phase 2: Building dependency graph...")
        dependency_graph = self._build_dependency_graph()
        self.log(f"  Analyzed {len(dependency_graph)} Python files")

        # Phase 3: Extract template references
        self.log("Phase 3: Extracting template references...")
        template_view_map = self._extract_template_references(url_view_map)
        self.log(f"  Found {len(template_view_map)} template -> view mappings")

        # Phase 4: Trace changed files to URLs
        self.log("Phase 4: Tracing changed files to URLs...")
        affected_urls = self._trace_changed_files(
            changed_files, url_view_map, dependency_graph, template_view_map
        )
        self.log(f"  Found {len(affected_urls)} affected URL patterns")

        # Phase 5: Convert URLs to CloudFront paths
        self.log("Phase 5: Converting URLs to CloudFront paths...")
        cloudfront_paths = self._convert_to_cloudfront_paths(affected_urls)
        self.log(f"  Generated {len(cloudfront_paths)} CloudFront paths")

        self._output(list(cloudfront_paths), output_format)

    def log(self, message: str):
        """Log a message if verbose mode is enabled."""
        if self.verbose:
            self.stderr.write(message)

    def _output(self, paths: List[str], output_format: str):
        """Output the paths in the requested format."""
        if output_format == "json":
            self.stdout.write(json.dumps(paths))
        else:
            for path in paths:
                self.stdout.write(path)

    # =========================================================================
    # Phase 1: Build URL -> View Map
    # =========================================================================

    def _build_url_view_map(self) -> Dict[str, List[str]]:
        """
        Build a mapping of view functions/classes to their URL patterns.

        Returns:
            Dict mapping view identifiers to lists of URL patterns
        """
        resolver = get_resolver()
        url_view_map = defaultdict(list)

        self._extract_url_patterns(resolver, "", url_view_map)

        return dict(url_view_map)

    def _extract_url_patterns(
        self,
        resolver: URLResolver,
        prefix: str,
        url_view_map: Dict[str, List[str]],
    ):
        """Recursively extract URL patterns from a resolver."""
        for pattern in resolver.url_patterns:
            # Build the full pattern path
            if hasattr(pattern, "pattern"):
                pattern_str = str(pattern.pattern)
            else:
                pattern_str = ""

            full_pattern = prefix + pattern_str

            if isinstance(pattern, URLResolver):
                # Recurse into nested resolvers (includes)
                self._extract_url_patterns(pattern, full_pattern, url_view_map)
            elif isinstance(pattern, URLPattern):
                # Get the view identifier
                view_id = self._get_view_identifier(pattern)
                if view_id:
                    url_view_map[view_id].append(full_pattern)

    def _get_view_identifier(self, pattern: URLPattern) -> Optional[str]:
        """Get a unique identifier for a view function or class."""
        callback = pattern.callback

        if callback is None:
            return None

        # Handle class-based views
        if hasattr(callback, "view_class"):
            view_class = callback.view_class
            return f"{view_class.__module__}.{view_class.__name__}"

        # Handle function-based views
        if hasattr(callback, "__module__") and hasattr(callback, "__name__"):
            return f"{callback.__module__}.{callback.__name__}"

        # Handle wrapped views (e.g., decorators)
        if hasattr(callback, "__wrapped__"):
            wrapped = callback.__wrapped__
            if hasattr(wrapped, "__module__") and hasattr(wrapped, "__name__"):
                return f"{wrapped.__module__}.{wrapped.__name__}"

        return None

    # =========================================================================
    # Phase 2: Build Dependency Graph
    # =========================================================================

    def _build_dependency_graph(self) -> Dict[str, Set[str]]:
        """
        Build a reverse dependency graph of Python files.

        Returns:
            Dict mapping file paths to sets of files that import them
        """
        from django.conf import settings

        # Get the project base directory
        base_dir = Path(settings.BASE_DIR)

        # Find all Python files
        python_files = list(base_dir.rglob("*.py"))

        # Build module path -> file path mapping
        module_to_file = {}
        for file_path in python_files:
            module_path = self._file_to_module(file_path, base_dir)
            if module_path:
                module_to_file[module_path] = str(file_path)

        # Build reverse dependency graph
        reverse_deps = defaultdict(set)

        for file_path in python_files:
            try:
                imports = self._extract_imports(file_path)
                file_str = str(file_path)

                for imported_module in imports:
                    # Find the file that provides this module
                    imported_file = self._resolve_import(
                        imported_module, module_to_file
                    )
                    if imported_file:
                        reverse_deps[imported_file].add(file_str)
            except Exception as e:
                self.log(f"  Warning: Could not parse {file_path}: {e}")

        return dict(reverse_deps)

    def _file_to_module(self, file_path: Path, base_dir: Path) -> Optional[str]:
        """Convert a file path to a Python module path."""
        try:
            relative = file_path.relative_to(base_dir)
            parts = list(relative.parts)

            # Remove .py extension
            if parts[-1].endswith(".py"):
                parts[-1] = parts[-1][:-3]

            # Handle __init__.py
            if parts[-1] == "__init__":
                parts = parts[:-1]

            if not parts:
                return None

            return ".".join(parts)
        except ValueError:
            return None

    def _extract_imports(self, file_path: Path) -> Set[str]:
        """Extract all imports from a Python file."""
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
                        # Also add the full paths of imported names
                        for alias in node.names:
                            if alias.name != "*":
                                imports.add(f"{node.module}.{alias.name}")

        except SyntaxError:
            pass  # Skip files with syntax errors

        return imports

    def _resolve_import(
        self, module_path: str, module_to_file: Dict[str, str]
    ) -> Optional[str]:
        """Resolve an import to a file path."""
        # Try exact match first
        if module_path in module_to_file:
            return module_to_file[module_path]

        # Try parent modules (for from X.Y import Z)
        parts = module_path.split(".")
        for i in range(len(parts) - 1, 0, -1):
            parent = ".".join(parts[:i])
            if parent in module_to_file:
                return module_to_file[parent]

        return None

    # =========================================================================
    # Phase 3: Extract Template References
    # =========================================================================

    def _extract_template_references(
        self, url_view_map: Dict[str, List[str]]
    ) -> Dict[str, Set[str]]:
        """
        Build a mapping of templates to the views that use them.

        Returns:
            Dict mapping template paths to sets of view identifiers
        """
        from django.conf import settings

        base_dir = Path(settings.BASE_DIR)
        template_view_map = defaultdict(set)

        # Get all view files from the URL map
        view_modules = set()
        for view_id in url_view_map.keys():
            module_parts = view_id.rsplit(".", 1)
            if module_parts:
                view_modules.add(module_parts[0])

        # Find Python files for view modules
        for module in view_modules:
            file_path = self._module_to_file(module, base_dir)
            if file_path and file_path.exists():
                templates = self._find_templates_in_file(file_path)
                for template in templates:
                    # Find which views in this file are registered
                    for view_id in url_view_map.keys():
                        if view_id.startswith(module + "."):
                            template_view_map[template].add(view_id)

        return dict(template_view_map)

    def _module_to_file(self, module_path: str, base_dir: Path) -> Optional[Path]:
        """Convert a module path to a file path."""
        parts = module_path.split(".")
        # Try as a file first
        file_path = base_dir / "/".join(parts[:-1]) / f"{parts[-1]}.py"
        if file_path.exists():
            return file_path
        # Try as a package
        file_path = base_dir / "/".join(parts) / "__init__.py"
        if file_path.exists():
            return file_path
        # Try direct path
        file_path = base_dir / "/".join(parts) + ".py"
        if file_path.exists():
            return file_path
        return None

    def _find_templates_in_file(self, file_path: Path) -> Set[str]:
        """Find all template references in a Python file."""
        templates = set()

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                source = f.read()

            tree = ast.parse(source, filename=str(file_path))

            for node in ast.walk(tree):
                # Look for template_name attribute assignments
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        if isinstance(target, ast.Name) and target.id == "template_name":
                            if isinstance(node.value, ast.Constant):
                                templates.add(node.value.value)

                # Look for render() calls
                elif isinstance(node, ast.Call):
                    func = node.func
                    if isinstance(func, ast.Name) and func.id == "render":
                        # render(request, 'template.html', ...)
                        if len(node.args) >= 2:
                            template_arg = node.args[1]
                            if isinstance(template_arg, ast.Constant):
                                templates.add(template_arg.value)
                    elif isinstance(func, ast.Attribute) and func.attr == "render":
                        # response.render() or similar
                        pass

                # Look for TemplateResponse instantiation
                elif isinstance(node, ast.Call):
                    func = node.func
                    if isinstance(func, ast.Name) and func.id == "TemplateResponse":
                        if len(node.args) >= 2:
                            template_arg = node.args[1]
                            if isinstance(template_arg, ast.Constant):
                                templates.add(template_arg.value)
                    elif isinstance(func, ast.Attribute) and func.attr == "TemplateResponse":
                        if len(node.args) >= 2:
                            template_arg = node.args[1]
                            if isinstance(template_arg, ast.Constant):
                                templates.add(template_arg.value)

                # Look for class attribute definitions
                elif isinstance(node, ast.ClassDef):
                    for item in node.body:
                        if isinstance(item, ast.Assign):
                            for target in item.targets:
                                if isinstance(target, ast.Name) and target.id == "template_name":
                                    if isinstance(item.value, ast.Constant):
                                        templates.add(item.value.value)

        except SyntaxError:
            pass

        return templates

    # =========================================================================
    # Phase 4: Trace Changed Files to URLs
    # =========================================================================

    def _trace_changed_files(
        self,
        changed_files: List[str],
        url_view_map: Dict[str, List[str]],
        dependency_graph: Dict[str, Set[str]],
        template_view_map: Dict[str, Set[str]],
    ) -> Set[str]:
        """
        Trace changed files to affected URL patterns.

        Returns:
            Set of affected URL patterns
        """
        from django.conf import settings

        base_dir = Path(settings.BASE_DIR)
        affected_urls = set()

        # Build view_module -> view_id mapping for quick lookup
        view_module_map = defaultdict(set)
        for view_id in url_view_map.keys():
            module = view_id.rsplit(".", 1)[0]
            view_module_map[module].add(view_id)

        for changed_file in changed_files:
            changed_path = Path(changed_file)

            # Make path absolute if needed
            if not changed_path.is_absolute():
                changed_path = base_dir / changed_path

            changed_str = str(changed_path)
            self.log(f"  Tracing: {changed_file}")

            # Check file type and trace accordingly
            if self._should_ignore(changed_path):
                self.log(f"    Ignored (migrations/tests)")
                continue

            if self._is_static_file(changed_path):
                # Static files map directly
                static_path = self._get_static_url_path(changed_path, base_dir)
                if static_path:
                    affected_urls.add(static_path)
                    self.log(f"    -> Static: {static_path}")
                continue

            if self._is_template(changed_path):
                # Templates -> find views that use them -> URLs
                template_name = self._get_template_name(changed_path, base_dir)
                if template_name and template_name in template_view_map:
                    for view_id in template_view_map[template_name]:
                        if view_id in url_view_map:
                            affected_urls.update(url_view_map[view_id])
                            self.log(f"    -> Template view: {view_id}")
                continue

            if self._is_url_config(changed_path):
                # URL config changes could affect any URL, be conservative
                # Just get the URLs defined in this file
                affected = self._get_urls_from_file(changed_path, url_view_map)
                affected_urls.update(affected)
                self.log(f"    -> URL config: {len(affected)} URLs")
                continue

            if changed_path.suffix == ".py":
                # Python file - check if it's a view or trace through deps
                module = self._file_to_module(changed_path, base_dir)

                # Direct view file
                if module and module in view_module_map:
                    for view_id in view_module_map[module]:
                        if view_id in url_view_map:
                            affected_urls.update(url_view_map[view_id])
                            self.log(f"    -> Direct view: {view_id}")

                # Trace through dependency graph
                affected_views = self._trace_dependencies(
                    changed_str, dependency_graph, view_module_map, base_dir
                )
                for view_id in affected_views:
                    if view_id in url_view_map:
                        affected_urls.update(url_view_map[view_id])
                        self.log(f"    -> Dependent view: {view_id}")

        return affected_urls

    def _should_ignore(self, path: Path) -> bool:
        """Check if a file should be ignored."""
        parts = path.parts
        return (
            "migrations" in parts
            or "tests" in parts
            or "test" in parts
            or path.name.startswith("test_")
            or path.name == "conftest.py"
        )

    def _is_static_file(self, path: Path) -> bool:
        """Check if a file is a static file."""
        parts = path.parts
        return "static" in parts

    def _is_template(self, path: Path) -> bool:
        """Check if a file is a template."""
        parts = path.parts
        return "templates" in parts or path.suffix in (".html", ".htm", ".txt")

    def _is_url_config(self, path: Path) -> bool:
        """Check if a file is a URL configuration."""
        return path.name == "urls.py"

    def _get_static_url_path(self, path: Path, base_dir: Path) -> Optional[str]:
        """Get the URL path for a static file."""
        from django.conf import settings

        try:
            # Find 'static' in the path
            parts = path.parts
            static_idx = None
            for i, part in enumerate(parts):
                if part == "static":
                    static_idx = i
                    break

            if static_idx is not None:
                relative_parts = parts[static_idx + 1 :]
                static_url = getattr(settings, "STATIC_URL", "/static/")
                return static_url + "/".join(relative_parts)

        except Exception:
            pass

        return None

    def _get_template_name(self, path: Path, base_dir: Path) -> Optional[str]:
        """Get the template name relative to template directories."""
        parts = path.parts
        template_idx = None
        for i, part in enumerate(parts):
            if part == "templates":
                template_idx = i
                break

        if template_idx is not None:
            return "/".join(parts[template_idx + 1 :])

        return None

    def _get_urls_from_file(
        self, path: Path, url_view_map: Dict[str, List[str]]
    ) -> Set[str]:
        """Get URLs that are defined in a specific urls.py file."""
        affected = set()

        try:
            with open(path, "r", encoding="utf-8") as f:
                source = f.read()

            # Look for view references in the file
            for view_id in url_view_map.keys():
                # Check if the view name appears in the file
                view_name = view_id.split(".")[-1]
                if view_name in source:
                    affected.update(url_view_map[view_id])

        except Exception:
            pass

        return affected

    def _trace_dependencies(
        self,
        changed_file: str,
        dependency_graph: Dict[str, Set[str]],
        view_module_map: Dict[str, Set[str]],
        base_dir: Path,
        visited: Optional[Set[str]] = None,
    ) -> Set[str]:
        """Trace dependencies to find affected views."""
        if visited is None:
            visited = set()

        if changed_file in visited:
            return set()

        visited.add(changed_file)
        affected_views = set()

        # Find files that depend on this file
        dependents = dependency_graph.get(changed_file, set())

        for dependent in dependents:
            dependent_path = Path(dependent)
            module = self._file_to_module(dependent_path, base_dir)

            if module and module in view_module_map:
                affected_views.update(view_module_map[module])

            # Recurse
            affected_views.update(
                self._trace_dependencies(
                    dependent, dependency_graph, view_module_map, base_dir, visited
                )
            )

        return affected_views

    # =========================================================================
    # Phase 5: Convert URLs to CloudFront Paths
    # =========================================================================

    def _convert_to_cloudfront_paths(self, url_patterns: Set[str]) -> Set[str]:
        """
        Convert Django URL patterns to CloudFront-compatible paths.

        Django patterns use path converters like <int:pk>, <slug:name>, etc.
        CloudFront uses * as a wildcard.
        """
        cloudfront_paths = set()

        for pattern in url_patterns:
            cf_path = self._pattern_to_cloudfront(pattern)
            cloudfront_paths.add(cf_path)

        return cloudfront_paths

    def _pattern_to_cloudfront(self, pattern: str) -> str:
        """Convert a single Django URL pattern to CloudFront path."""
        # Ensure leading slash
        if not pattern.startswith("/"):
            pattern = "/" + pattern

        # Remove trailing regex anchors
        pattern = pattern.rstrip("$")

        # Convert Django path converters to wildcards
        # <int:pk> -> *
        # <slug:name> -> *
        # <str:name> -> *
        # <uuid:id> -> *
        # <path:rest> -> * (note: path can contain slashes)
        pattern = re.sub(r"<\w+:\w+>", "*", pattern)
        pattern = re.sub(r"<\w+>", "*", pattern)

        # Convert regex patterns to wildcards
        # (?P<name>...) -> *
        pattern = re.sub(r"\(\?P<\w+>[^)]+\)", "*", pattern)

        # Convert other common regex patterns
        # \d+ -> *
        pattern = re.sub(r"\\d\+", "*", pattern)
        # \w+ -> *
        pattern = re.sub(r"\\w\+", "*", pattern)
        # [^/]+ -> *
        pattern = re.sub(r"\[\^/\]\+", "*", pattern)
        # .+ -> *
        pattern = re.sub(r"\.\+", "*", pattern)

        # Clean up any remaining regex artifacts
        pattern = pattern.replace("^", "")
        pattern = pattern.replace("$", "")
        pattern = pattern.replace("\\", "")

        # Collapse multiple consecutive wildcards
        while "**" in pattern:
            pattern = pattern.replace("**", "*")

        # Collapse */*/  to just */
        while "*/*/" in pattern:
            pattern = pattern.replace("*/*/", "*/")

        return pattern
