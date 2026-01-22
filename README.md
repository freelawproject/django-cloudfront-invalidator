# Django CloudFront Invalidator

A GitHub Action that analyzes PR changes in Django projects and automatically creates CloudFront cache invalidations for affected URLs.

## Features

- **Smart URL Analysis**: Traces changed files through your Django project to find affected URLs
- **Dependency Tracking**: Understands Python imports to catch indirect changes (e.g., changing a model that's used by a view)
- **Template Awareness**: Tracks which views use which templates, including template lists and dynamic selection
- **DRF Support**: Handles Django REST Framework ViewSets and routers
- **Context Processor Tracking**: Changes to context processors trigger full invalidation
- **Settings Awareness**: Detects split settings modules and star imports
- **Fast Paths**: Special labels for common scenarios (`invalidate-all`, `invalidate-none`)
- **uv Integration**: Uses `uv` for fast, reliable dependency installation
- **Caching**: Caches the virtual environment for faster subsequent runs

## Quick Start

1. Add the workflow to your repository:

```yaml
# .github/workflows/invalidate-cache.yml
name: CloudFront Cache Invalidation

on:
  pull_request:
    types: [closed]
    branches: [main]

jobs:
  invalidate-cache:
    if: github.event.pull_request.merged == true
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: freelawproject/django-cloudfront-invalidator@v1
        with:
          django-settings-module: 'myproject.settings'
          cloudfront-distribution-id: ${{ secrets.CLOUDFRONT_DISTRIBUTION_ID }}
        env:
          AWS_ACCESS_KEY_ID: ${{ secrets.AWS_ACCESS_KEY_ID }}
          AWS_SECRET_ACCESS_KEY: ${{ secrets.AWS_SECRET_ACCESS_KEY }}
```

2. Add the required secrets to your repository:
   - `AWS_ACCESS_KEY_ID`
   - `AWS_SECRET_ACCESS_KEY`
   - `CLOUDFRONT_DISTRIBUTION_ID`

## Inputs

| Input | Required | Default | Description |
|-------|----------|---------|-------------|
| `django-settings-module` | Yes | - | Django settings module path (e.g., `myproject.settings`) |
| `cloudfront-distribution-id` | Yes | - | CloudFront distribution ID |
| `working-directory` | No | `.` | Path to Django project root |
| `dry-run` | No | `false` | If true, only output paths without creating invalidation |
| `aws-region` | No | `us-east-1` | AWS region |

## Outputs

| Output | Description |
|--------|-------------|
| `invalidation-id` | The CloudFront invalidation ID (if created) |
| `paths` | JSON array of paths that were invalidated |
| `skipped` | Whether invalidation was skipped due to labels |

## PR Labels for Speed Control

Add these labels to PRs for special handling:

| Label | Behavior |
|-------|----------|
| `invalidate-none` | Skip all analysis and invalidation (fast exit) |
| `invalidate-all` | Skip analysis, invalidate `/*` (full cache clear) |

Both labels skip Python setup entirely, making them very fast.

## How It Works

1. **URL Mapping**: Walks Django's URL resolver to build a map of views to URL patterns
2. **Dependency Graph**: Parses all Python files to understand import relationships
3. **Template Tracking**: Finds which templates are used by which views
4. **Context Processor Detection**: Identifies context processors that affect all templates
5. **Change Tracing**: For each changed file:
   - View files → directly map to URLs
   - Templates → find views that use them → map to URLs
   - Models/utilities → find files that import them → recurse → map to URLs
   - URL configs → re-analyze affected patterns
   - Context processors → invalidate all URLs
   - Settings files → invalidate all URLs
6. **Path Conversion**: Converts Django URL patterns to CloudFront paths

### URL Pattern Conversion

| Django Pattern | CloudFront Path |
|---------------|-----------------|
| `/static/path/` | `/static/path/` |
| `/users/<int:pk>/` | `/users/*/` |
| `/api/<slug:name>/` | `/api/*/` |
| `/docs/<path:rest>/` | `/docs/*` |
| `/opinion/<int:pk>/<blank-slug:_>/` | `/opinion/*/*/` |
| `^api/rest/(?P<version>[v3]+)/` | `/api/rest/*/` |
| `^help/api/(?:v[34]/)?docs/` | `/help/api/*/docs/` |

### Supported Patterns

The invalidator handles many complex URL patterns:

- **Standard path converters**: `<int:pk>`, `<slug:name>`, `<str:value>`, `<uuid:id>`, `<path:rest>`
- **Custom converters**: `<blank-slug:_>`, `<my-converter:value>`
- **Regex named groups**: `(?P<year>\d{4})`
- **Character classes**: `[v34]+`, `[0-9]+`, `[a-z]+`
- **Optional segments**: `(?:prefix/)?`, `(segment)?`
- **Non-capturing groups**: `(?:...)`

### Template Detection

The invalidator finds templates referenced via:

- `render(request, 'template.html', ...)`
- `TemplateResponse(request, 'template.html', ...)`
- `TemplateResponse(request, ['t1.html', 't2.html'], ...)` (template lists)
- `template_name = 'template.html'` (class attribute)
- `loader.get_template('template.html')`
- `get_template_names()` method (best effort)

### Special File Handling

| File Type | Behavior |
|-----------|----------|
| `views.py` | Direct URL mapping |
| `urls.py` | Re-analyze URL patterns |
| `templates/*.html` | Find views using template → URLs |
| `settings/*.py` | Invalidate all URLs (conservative) |
| Context processor files | Invalidate all URLs |
| `migrations/*` | Ignored |
| `tests/*` | Ignored |
| Static files | Map directly to static URL |

## Using with django-environ

If your settings require environment variables (common with django-environ), pass them in the workflow:

```yaml
- uses: freelawproject/django-cloudfront-invalidator@v1
  with:
    django-settings-module: 'config.settings.production'
    cloudfront-distribution-id: ${{ secrets.CLOUDFRONT_DISTRIBUTION_ID }}
  env:
    AWS_ACCESS_KEY_ID: ${{ secrets.AWS_ACCESS_KEY_ID }}
    AWS_SECRET_ACCESS_KEY: ${{ secrets.AWS_SECRET_ACCESS_KEY }}
    # Your settings' required env vars
    DATABASE_URL: 'sqlite:///db.sqlite3'
    SECRET_KEY: 'not-used-but-required'
```

## Django REST Framework Support

The invalidator handles DRF patterns including:

- ViewSets registered with routers
- Versioned API endpoints (`/api/v3/`, `/api/v4/`)
- Nested routers
- Action decorators

## Python Version Detection

The action automatically detects your Python version from:
1. `.python-version` file
2. `pyproject.toml` (`requires-python` or `python` key)
3. Falls back to Python 3.11

## Limitations

- **Dynamic imports**: Cannot trace imports using `importlib.import_module()`
- **Dynamic templates**: F-string templates like `f"template-{version}.html"` are partially supported
- **Wildcard limit**: CloudFront allows max 15 wildcard paths per invalidation
- **Path limit**: CloudFront allows max 3000 paths per invalidation
- **Conditional URLs**: URLs added via `if settings.DEBUG` may not be detected in production

## Development

```bash
# Install dependencies
uv sync

# Run tests
uv run pytest

# Run tests with coverage
uv run pytest --cov

# Run tests verbosely
uv run pytest -v
```

## License

MIT
