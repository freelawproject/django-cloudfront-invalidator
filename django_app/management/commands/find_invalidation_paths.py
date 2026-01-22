"""
Django management command to find CloudFront invalidation paths based on changed files.

This command analyzes Django URL patterns, builds a dependency graph of Python files,
and traces changed files to determine which URLs need to be invalidated.

Handles corner cases including:
- Custom URL converters
- Django REST Framework routers and ViewSets
- Complex regex patterns (character classes, optional groups)
- TemplateResponse with template lists
- RedirectView endpoints
- Dynamic template selection (get_template_names)
- Context processor changes
- Split settings modules
"""

import ast
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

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
        url_view_map, redirect_urls = self._build_url_view_map()
        self.log(f"  Found {len(url_view_map)} view URL patterns")
        self.log(f"  Found {len(redirect_urls)} redirect URL patterns")

        # Phase 2: Build dependency graph
        self.log("Phase 2: Building dependency graph...")
        dependency_graph, settings_files = self._build_dependency_graph()
        self.log(f"  Analyzed {len(dependency_graph)} Python files")
        self.log(f"  Identified {len(settings_files)} settings files")

        # Phase 3: Extract template references
        self.log("Phase 3: Extracting template references...")
        template_view_map = self._extract_template_references(url_view_map)
        self.log(f"  Found {len(template_view_map)} template -> view mappings")

        # Phase 4: Identify context processors
        self.log("Phase 4: Identifying context processors...")
        context_processors = self._get_context_processors()
        self.log(f"  Found {len(context_processors)} context processors")

        # Phase 5: Trace changed files to URLs
        self.log("Phase 5: Tracing changed files to URLs...")
        affected_urls = self._trace_changed_files(
            changed_files,
            url_view_map,
            redirect_urls,
            dependency_graph,
            template_view_map,
            context_processors,
            settings_files,
        )
        self.log(f"  Found {len(affected_urls)} affected URL patterns")

        # Phase 6: Convert URLs to CloudFront paths
        self.log("Phase 6: Converting URLs to CloudFront paths...")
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

    def _build_url_view_map(self) -> Tuple[Dict[str, List[str]], Set[str]]:
        """
        Build a mapping of view functions/classes to their URL patterns.

        Returns:
            Tuple of:
            - Dict mapping view identifiers to lists of URL patterns
            - Set of redirect URL patterns (no view, but valid endpoints)
        """
        resolver = get_resolver()
        url_view_map = defaultdict(list)
        redirect_urls = set()

        self._extract_url_patterns(resolver, "", url_view_map, redirect_urls)

        return dict(url_view_map), redirect_urls

    def _extract_url_patterns(
        self,
        resolver: URLResolver,
        prefix: str,
        url_view_map: Dict[str, List[str]],
        redirect_urls: Set[str],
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
                self._extract_url_patterns(
                    pattern, full_pattern, url_view_map, redirect_urls
                )
            elif isinstance(pattern, URLPattern):
                # Check if it's a redirect view
                if self._is_redirect_view(pattern):
                    redirect_urls.add(full_pattern)
                else:
                    # Get the view identifier
                    view_id = self._get_view_identifier(pattern)
                    if view_id:
                        url_view_map[view_id].append(full_pattern)

    def _is_redirect_view(self, pattern: URLPattern) -> bool:
        """Check if a URL pattern uses RedirectView."""
        callback = pattern.callback
        if callback is None:
            return False

        # Check for RedirectView class
        if hasattr(callback, "view_class"):
            view_class = callback.view_class
            # Check class name and common redirect view patterns
            class_name = view_class.__name__
            if "Redirect" in class_name:
                return True
            # Check if it inherits from RedirectView
            try:
                from django.views.generic import RedirectView

                if issubclass(view_class, RedirectView):
                    return True
            except ImportError:
                pass

        return False

    def _get_view_identifier(self, pattern: URLPattern) -> Optional[str]:
        """Get a unique identifier for a view function or class."""
        callback = pattern.callback

        if callback is None:
            return None

        # Handle class-based views (including DRF ViewSets)
        if hasattr(callback, "view_class"):
            view_class = callback.view_class
            return f"{view_class.__module__}.{view_class.__name__}"

        # Handle DRF ViewSet actions
        if hasattr(callback, "cls"):
            # This is a ViewSet action
            viewset_class = callback.cls
            return f"{viewset_class.__module__}.{viewset_class.__name__}"

        # Handle function-based views
        if hasattr(callback, "__module__") and hasattr(callback, "__name__"):
            return f"{callback.__module__}.{callback.__name__}"

        # Handle wrapped views (e.g., decorators)
        if hasattr(callback, "__wrapped__"):
            wrapped = callback.__wrapped__
            if hasattr(wrapped, "__module__") and hasattr(wrapped, "__name__"):
                return f"{wrapped.__module__}.{wrapped.__name__}"

        # Handle partial functions (common in DRF)
        if hasattr(callback, "func"):
            func = callback.func
            if hasattr(func, "__module__") and hasattr(func, "__name__"):
                return f"{func.__module__}.{func.__name__}"

        return None

    # =========================================================================
    # Phase 2: Build Dependency Graph
    # =========================================================================

    def _build_dependency_graph(self) -> Tuple[Dict[str, Set[str]], Set[str]]:
        """
        Build a reverse dependency graph of Python files.

        Returns:
            Tuple of:
            - Dict mapping file paths to sets of files that import them
            - Set of settings file paths (for special handling)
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

        # Identify settings files (files in settings/ directory or named settings.py)
        settings_files = set()
        for file_path in python_files:
            if "settings" in file_path.parts or file_path.name == "settings.py":
                settings_files.add(str(file_path))

        # Build reverse dependency graph
        reverse_deps = defaultdict(set)

        for file_path in python_files:
            try:
                imports, has_star_import = self._extract_imports_with_star_detection(
                    file_path
                )
                file_str = str(file_path)

                for imported_module in imports:
                    # Find the file that provides this module
                    imported_file = self._resolve_import(imported_module, module_to_file)
                    if imported_file:
                        reverse_deps[imported_file].add(file_str)

                        # Handle star imports from settings
                        if has_star_import and imported_file in settings_files:
                            # This file depends on all files in the settings package
                            for settings_file in settings_files:
                                if settings_file != file_str:
                                    reverse_deps[settings_file].add(file_str)

            except Exception as e:
                self.log(f"  Warning: Could not parse {file_path}: {e}")

        return dict(reverse_deps), settings_files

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

    def _extract_imports_with_star_detection(
        self, file_path: Path
    ) -> Tuple[Set[str], bool]:
        """
        Extract all imports from a Python file and detect star imports.

        Returns:
            Tuple of (set of imported modules, whether file has star imports)
        """
        imports = set()
        has_star_import = False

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
                        # Check for star import
                        for alias in node.names:
                            if alias.name == "*":
                                has_star_import = True
                            else:
                                imports.add(f"{node.module}.{alias.name}")

        except SyntaxError:
            pass  # Skip files with syntax errors

        return imports, has_star_import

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
        if len(parts) > 1:
            file_path = base_dir / "/".join(parts[:-1]) / f"{parts[-1]}.py"
            if file_path.exists():
                return file_path
        # Try direct path
        file_path = base_dir / "/".join(parts) + ".py"
        if file_path.exists():
            return file_path
        # Try as a package
        file_path = base_dir / "/".join(parts) / "__init__.py"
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
                            templates.update(self._extract_template_value(node.value))

                # Look for render() and TemplateResponse() calls
                elif isinstance(node, ast.Call):
                    templates.update(self._extract_templates_from_call(node))

                # Look for class attribute definitions
                elif isinstance(node, ast.ClassDef):
                    for item in node.body:
                        if isinstance(item, ast.Assign):
                            for target in item.targets:
                                if (
                                    isinstance(target, ast.Name)
                                    and target.id == "template_name"
                                ):
                                    templates.update(
                                        self._extract_template_value(item.value)
                                    )

                    # Look for get_template_names method
                    for item in node.body:
                        if isinstance(item, ast.FunctionDef):
                            if item.name == "get_template_names":
                                templates.update(
                                    self._extract_templates_from_function(item)
                                )

        except SyntaxError:
            pass

        return templates

    def _extract_template_value(self, node: ast.AST) -> Set[str]:
        """Extract template name(s) from an AST value node."""
        templates = set()

        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            templates.add(node.value)
        elif isinstance(node, ast.List):
            # Handle template lists: ["template1.html", "template2.html"]
            for elt in node.elts:
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                    templates.add(elt.value)

        return templates

    def _extract_templates_from_call(self, node: ast.Call) -> Set[str]:
        """Extract template references from a function call."""
        templates = set()
        func = node.func

        # Check function name
        func_name = None
        if isinstance(func, ast.Name):
            func_name = func.id
        elif isinstance(func, ast.Attribute):
            func_name = func.attr

        # Handle render(request, 'template.html', ...) or
        # render(request, ['t1.html', 't2.html'], ...)
        if func_name == "render":
            if len(node.args) >= 2:
                templates.update(self._extract_template_value(node.args[1]))

        # Handle TemplateResponse(request, 'template.html', ...) or
        # TemplateResponse(request, ['t1.html', 't2.html'], ...)
        elif func_name == "TemplateResponse":
            if len(node.args) >= 2:
                templates.update(self._extract_template_value(node.args[1]))

        # Handle loader.get_template('template.html')
        elif func_name == "get_template":
            if len(node.args) >= 1:
                templates.update(self._extract_template_value(node.args[0]))

        return templates

    def _extract_templates_from_function(self, func_node: ast.FunctionDef) -> Set[str]:
        """Extract template names from a get_template_names method."""
        templates = set()

        for node in ast.walk(func_node):
            # Look for return statements with lists
            if isinstance(node, ast.Return) and node.value:
                if isinstance(node.value, ast.List):
                    for elt in node.value.elts:
                        if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                            templates.add(elt.value)
                # Handle f-strings and formatted strings (best effort)
                elif isinstance(node.value, ast.Constant) and isinstance(
                    node.value.value, str
                ):
                    templates.add(node.value.value)

            # Look for string constants that look like templates
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if node.value.endswith((".html", ".htm", ".txt")):
                    templates.add(node.value)

        return templates

    # =========================================================================
    # Phase 4: Get Context Processors
    # =========================================================================

    def _get_context_processors(self) -> Set[str]:
        """Get the list of context processor module paths."""
        from django.conf import settings

        context_processors = set()

        try:
            templates_config = getattr(settings, "TEMPLATES", [])
            for config in templates_config:
                options = config.get("OPTIONS", {})
                processors = options.get("context_processors", [])
                for processor in processors:
                    # Extract module path (everything before the last dot)
                    if "." in processor:
                        module_path = processor.rsplit(".", 1)[0]
                        context_processors.add(module_path)
        except Exception:
            pass

        return context_processors

    # =========================================================================
    # Phase 5: Trace Changed Files to URLs
    # =========================================================================

    def _trace_changed_files(
        self,
        changed_files: List[str],
        url_view_map: Dict[str, List[str]],
        redirect_urls: Set[str],
        dependency_graph: Dict[str, Set[str]],
        template_view_map: Dict[str, Set[str]],
        context_processors: Set[str],
        settings_files: Set[str],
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

        # Get all URLs for "invalidate all templates" scenarios
        all_urls = set()
        for urls in url_view_map.values():
            all_urls.update(urls)
        all_urls.update(redirect_urls)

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

            # Check if this is a context processor file - affects ALL templates
            module = self._file_to_module(changed_path, base_dir)
            if module and module in context_processors:
                self.log(f"    -> Context processor change: invalidating all URLs")
                affected_urls.update(all_urls)
                continue

            # Check if this is a settings file - could affect everything
            if changed_str in settings_files:
                self.log(f"    -> Settings change: invalidating all URLs")
                affected_urls.update(all_urls)
                continue

            if self._is_static_file(changed_path, base_dir):
                # Static files map directly
                static_path = self._get_static_url_path(changed_path, base_dir)
                if static_path:
                    affected_urls.add(static_path)
                    self.log(f"    -> Static: {static_path}")
                continue

            if self._is_template(changed_path):
                # Templates -> find views that use them -> URLs
                template_names = self._get_template_names_for_file(changed_path, base_dir)
                for template_name in template_names:
                    if template_name in template_view_map:
                        for view_id in template_view_map[template_name]:
                            if view_id in url_view_map:
                                affected_urls.update(url_view_map[view_id])
                                self.log(f"    -> Template view: {view_id}")
                continue

            if self._is_url_config(changed_path):
                # URL config changes - get URLs defined in this file
                affected = self._get_urls_from_file(changed_path, url_view_map)
                affected_urls.update(affected)
                # Also include redirects that might be defined here
                affected_urls.update(redirect_urls)
                self.log(f"    -> URL config: {len(affected)} URLs + redirects")
                continue

            if changed_path.suffix == ".py":
                # Python file - check if it's a view or trace through deps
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
        name = path.name
        return (
            "migrations" in parts
            or "tests" in parts
            or "test" in parts
            or name.startswith("test_")
            or name == "conftest.py"
            or "__pycache__" in parts
            or ".git" in parts
        )

    def _is_static_file(self, path: Path, base_dir: Path) -> bool:
        """Check if a file is a static file."""
        from django.conf import settings

        parts = path.parts

        # Check standard static directories
        if "static" in parts:
            return True

        # Check STATICFILES_DIRS
        staticfiles_dirs = getattr(settings, "STATICFILES_DIRS", [])
        for static_dir in staticfiles_dirs:
            static_path = Path(static_dir)
            try:
                path.relative_to(static_path)
                return True
            except ValueError:
                pass

        # Check for assets directories (common pattern)
        if "assets" in parts and path.suffix in (
            ".css",
            ".js",
            ".png",
            ".jpg",
            ".gif",
            ".svg",
            ".woff",
            ".woff2",
            ".ttf",
            ".eot",
        ):
            return True

        return False

    def _is_template(self, path: Path) -> bool:
        """Check if a file is a template."""
        parts = path.parts
        # Check for templates directory
        if "templates" in parts:
            return True
        # Check for cotton components (django-cotton)
        if "cotton" in parts:
            return True
        # Check for common template extensions in non-standard locations
        if path.suffix in (".html", ".htm") and "static" not in parts:
            return True
        return False

    def _is_url_config(self, path: Path) -> bool:
        """Check if a file is a URL configuration."""
        return path.name == "urls.py"

    def _get_static_url_path(self, path: Path, base_dir: Path) -> Optional[str]:
        """Get the URL path for a static file."""
        from django.conf import settings

        try:
            static_url = getattr(settings, "STATIC_URL", "/static/")
            # Ensure leading slash
            if not static_url.startswith("/"):
                static_url = "/" + static_url

            # Find 'static' in the path or check STATICFILES_DIRS
            parts = path.parts

            # Try standard static directory
            static_idx = None
            for i, part in enumerate(parts):
                if part == "static":
                    static_idx = i
                    break

            if static_idx is not None:
                relative_parts = parts[static_idx + 1 :]
                return static_url.rstrip("/") + "/" + "/".join(relative_parts)

            # Try STATICFILES_DIRS
            staticfiles_dirs = getattr(settings, "STATICFILES_DIRS", [])
            for static_dir in staticfiles_dirs:
                static_path = Path(static_dir)
                try:
                    relative = path.relative_to(static_path)
                    return static_url.rstrip("/") + "/" + str(relative)
                except ValueError:
                    pass

            # Try assets directory (CourtListener pattern)
            if "assets" in parts:
                assets_idx = parts.index("assets")
                # Check for static-global or similar
                remaining = parts[assets_idx + 1 :]
                if remaining and remaining[0].startswith("static"):
                    return static_url.rstrip("/") + "/" + "/".join(remaining[1:])

        except Exception:
            pass

        return None

    def _get_template_names_for_file(
        self, path: Path, base_dir: Path
    ) -> Set[str]:
        """Get possible template names for a template file."""
        templates = set()
        parts = path.parts

        # Find 'templates' directory and get relative path
        template_idx = None
        for i, part in enumerate(parts):
            if part == "templates":
                template_idx = i
                break

        if template_idx is not None:
            # Standard template path
            template_name = "/".join(parts[template_idx + 1 :])
            templates.add(template_name)
            # Also try without leading app directory
            if len(parts) > template_idx + 2:
                templates.add("/".join(parts[template_idx + 2 :]))

        # Handle cotton components
        if "cotton" in parts:
            cotton_idx = parts.index("cotton")
            templates.add("/".join(parts[cotton_idx:]))

        return templates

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
    # Phase 6: Convert URLs to CloudFront Paths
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

        # Remove regex anchors
        pattern = pattern.replace("^", "")
        pattern = pattern.rstrip("$")

        # === Step 1: Handle regex named groups FIRST ===
        # These contain <name> which would be incorrectly matched by Django converters
        # Use a function to iteratively replace named groups (handles nested parens)
        pattern = self._replace_named_groups(pattern)

        # === Step 2: Handle non-capturing optional groups (?:...)? ===
        # These may contain nested named groups that are now wildcards
        pattern = self._replace_optional_groups(pattern)

        # === Step 3: Handle Django path converters ===
        # Standard converters: <int:pk>, <slug:name>, <str:name>, <uuid:id>, <path:rest>
        pattern = re.sub(r"<\w+:\w+>", "*", pattern)
        # Converters with custom names (e.g., <blank-slug:_>)
        pattern = re.sub(r"<[\w-]+:\w+>", "*", pattern)
        # Simple converters without type: <pk> (but not inside regex constructs)
        pattern = re.sub(r"<\w+>", "*", pattern)

        # === Step 4: Handle remaining regex patterns ===
        # Character classes with quantifiers: [v34]+, [0-9]+, [a-z]+
        pattern = re.sub(r"\[[^\]]+\]\+", "*", pattern)
        pattern = re.sub(r"\[[^\]]+\]\*", "*", pattern)
        pattern = re.sub(r"\[[^\]]+\]\?", "*", pattern)
        pattern = re.sub(r"\[[^\]]+\]", "*", pattern)

        # \d and \w patterns with quantifiers
        pattern = re.sub(r"\\d\{\d+\}", "*", pattern)
        pattern = re.sub(r"\\d\+", "*", pattern)
        pattern = re.sub(r"\\d\*", "*", pattern)
        pattern = re.sub(r"\\w\{\d+\}", "*", pattern)
        pattern = re.sub(r"\\w\+", "*", pattern)
        pattern = re.sub(r"\\w\*", "*", pattern)

        # .+ and .* only when preceded by ( or start of pattern (actual regex)
        # Avoid matching literal URL dots followed by our wildcards
        pattern = re.sub(r"(?<=\()\.\+", "*", pattern)
        pattern = re.sub(r"(?<=\()\.\*", "*", pattern)

        # === Step 5: Handle optional trailing slash /? ===
        pattern = re.sub(r"/\?", "/", pattern)

        # === Step 6: Clean up ===
        pattern = pattern.replace("\\", "")

        # Remove remaining empty or simple parentheses
        pattern = re.sub(r"\(\)", "", pattern)
        pattern = re.sub(r"\(\*\)", "*", pattern)

        # Handle optional wildcard markers: *? -> *
        pattern = pattern.replace("*?", "*")

        # Collapse multiple consecutive wildcards (but not */* which is valid)
        while "**" in pattern:
            pattern = pattern.replace("**", "*")

        # Clean up double slashes
        while "//" in pattern:
            pattern = pattern.replace("//", "/")

        return pattern

    def _replace_named_groups(self, pattern: str) -> str:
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

    def _replace_optional_groups(self, pattern: str) -> str:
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
