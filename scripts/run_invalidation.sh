#!/bin/bash
# Run CloudFront invalidation with the discovered paths

set -e

PATHS="${PATHS:-[]}"
DRY_RUN="${DRY_RUN:-false}"
DISTRIBUTION_ID="${DISTRIBUTION_ID}"

# Parse the JSON paths array
# Handle empty or no paths case
if [ "$PATHS" = "[]" ] || [ -z "$PATHS" ]; then
    echo "No paths to invalidate"
    echo "invalidation_id=" >> "$GITHUB_OUTPUT"
    exit 0
fi

# Convert JSON array to space-separated paths for AWS CLI
# e.g., ["/path1", "/path2"] -> "/path1" "/path2"
PATH_ARGS=$(echo "$PATHS" | jq -r '.[]' | tr '\n' ' ')

if [ -z "$PATH_ARGS" ]; then
    echo "No valid paths found in: $PATHS"
    echo "invalidation_id=" >> "$GITHUB_OUTPUT"
    exit 0
fi

echo "Paths to invalidate: $PATH_ARGS"

# Count paths - CloudFront has limits
PATH_COUNT=$(echo "$PATHS" | jq '. | length')
WILDCARD_COUNT=$(echo "$PATHS" | jq '[.[] | select(contains("*"))] | length')

echo "Total paths: $PATH_COUNT"
echo "Wildcard paths: $WILDCARD_COUNT"

# CloudFront allows max 15 wildcard paths per invalidation
if [ "$WILDCARD_COUNT" -gt 15 ]; then
    echo "Warning: CloudFront allows max 15 wildcard paths per invalidation."
    echo "Consider using 'invalidate-all' label instead, or splitting invalidations."
fi

# CloudFront allows max 3000 paths per invalidation
if [ "$PATH_COUNT" -gt 3000 ]; then
    echo "Warning: CloudFront allows max 3000 paths per invalidation."
    echo "Will truncate to first 3000 paths."
    PATHS=$(echo "$PATHS" | jq '.[0:3000]')
    PATH_ARGS=$(echo "$PATHS" | jq -r '.[]' | tr '\n' ' ')
fi

if [ "$DRY_RUN" = "true" ]; then
    echo "DRY RUN: Would create invalidation with paths:"
    echo "$PATHS" | jq -r '.[]'
    echo "invalidation_id=dry-run" >> "$GITHUB_OUTPUT"
    exit 0
fi

# Create the invalidation
# Build the paths array for the AWS CLI
INVALIDATION_PATHS=$(echo "$PATHS" | jq -c '{Quantity: length, Items: .}')

echo "Creating CloudFront invalidation..."
RESULT=$(aws cloudfront create-invalidation \
    --distribution-id "$DISTRIBUTION_ID" \
    --invalidation-batch "{\"CallerReference\": \"github-action-$(date +%s)\", \"Paths\": $INVALIDATION_PATHS}" \
    --query 'Invalidation.Id' \
    --output text)

echo "invalidation_id=$RESULT" >> "$GITHUB_OUTPUT"
echo "Created invalidation: $RESULT"
