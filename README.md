# Django CloudFront Invalidator

A GitHub Action that analyzes PR changes in Django projects and automatically creates CloudFront cache invalidations for affected URLs.

## Features

- **Smart URL Analysis**: Traces changed files through your Django project to find affected URLs
- **Dependency Tracking**: Understands Python imports to catch indirect changes (e.g., changing a model that's used by a view)
- **Template Awareness**: Tracks which views use which templates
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
4. **Change Tracing**: For each changed file:
   - View files → directly map to URLs
   - Templates → find views that use them → map to URLs
   - Models/utilities → find files that import them → recurse → map to URLs
   - URL configs → re-analyze affected patterns
5. **Path Conversion**: Converts Django URL patterns to CloudFront paths (e.g., `/users/<int:pk>/` → `/users/*/`)

### URL Pattern Conversion

| Django Pattern | CloudFront Path |
|---------------|-----------------|
| `/static/path/` | `/static/path/` |
| `/users/<int:pk>/` | `/users/*/` |
| `/api/<slug:name>/` | `/api/*/` |
| `/docs/<path:rest>/` | `/docs/*` |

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

## Python Version Detection

The action automatically detects your Python version from:
1. `.python-version` file
2. `pyproject.toml` (`requires-python` or `python` key)
3. Falls back to Python 3.11

## Limitations

- **Dynamic imports**: Cannot trace imports using `importlib.import_module()`
- **Wildcard limit**: CloudFront allows max 15 wildcard paths per invalidation
- **Path limit**: CloudFront allows max 3000 paths per invalidation

## Development

```bash
# Install dependencies
uv sync

# Run tests
uv run pytest

# Run tests with coverage
uv run pytest --cov
```

## License

MIT
