#!/bin/bash
# Check PR labels for invalidate-none or invalidate-all

set -e

# Default to analyze
ACTION="analyze"
SKIPPED="false"

# Only check labels if this is a PR event
if [ -n "$GITHUB_EVENT_PATH" ]; then
    # Try to get labels from the event payload
    LABELS=$(jq -r '.pull_request.labels[]?.name // empty' "$GITHUB_EVENT_PATH" 2>/dev/null || echo "")

    if [ -z "$LABELS" ] && [ -n "$GITHUB_REF" ]; then
        # Fallback: use gh CLI to get labels
        PR_NUMBER=$(echo "$GITHUB_REF" | grep -oE '[0-9]+' || echo "")
        if [ -n "$PR_NUMBER" ]; then
            LABELS=$(gh pr view "$PR_NUMBER" --json labels --jq '.labels[].name' 2>/dev/null || echo "")
        fi
    fi

    echo "Found labels: $LABELS"

    # Check for special labels
    if echo "$LABELS" | grep -qx "invalidate-none"; then
        ACTION="none"
        SKIPPED="true"
        echo "Found 'invalidate-none' label - will skip invalidation"
    elif echo "$LABELS" | grep -qx "invalidate-all"; then
        ACTION="all"
        echo "Found 'invalidate-all' label - will invalidate all paths"
    fi
fi

echo "action=$ACTION" >> "$GITHUB_OUTPUT"
echo "skipped=$SKIPPED" >> "$GITHUB_OUTPUT"
echo "Determined action: $ACTION"
