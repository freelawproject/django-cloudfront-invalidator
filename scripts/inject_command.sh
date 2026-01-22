#!/bin/bash
# Inject the find_invalidation_paths management command into the target Django project

set -e

ACTION_PATH="${ACTION_PATH:-$(dirname "$(dirname "$0")")}"
WORKING_DIR="${WORKING_DIR:-.}"

echo "Injecting management command from $ACTION_PATH into $WORKING_DIR"

# Find or create a suitable location for the management command
# We'll create a temporary app called 'cloudfront_invalidator' in the project

TARGET_APP_DIR="$WORKING_DIR/cloudfront_invalidator"
TARGET_MGMT_DIR="$TARGET_APP_DIR/management/commands"

# Create the directory structure
mkdir -p "$TARGET_MGMT_DIR"

# Create __init__.py files
touch "$TARGET_APP_DIR/__init__.py"
touch "$TARGET_APP_DIR/management/__init__.py"
touch "$TARGET_MGMT_DIR/__init__.py"

# Copy the management command
cp "$ACTION_PATH/django_app/management/commands/find_invalidation_paths.py" "$TARGET_MGMT_DIR/"

# Create a minimal apps.py
cat > "$TARGET_APP_DIR/apps.py" << 'EOF'
from django.apps import AppConfig


class CloudfrontInvalidatorConfig(AppConfig):
    name = 'cloudfront_invalidator'
    verbose_name = 'CloudFront Invalidator'
EOF

echo "Management command injected successfully"
echo "Note: The app 'cloudfront_invalidator' will be auto-discovered by Django"
