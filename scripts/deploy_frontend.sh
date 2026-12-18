#!/usr/bin/env bash
# Build the React app and publish it to the stack's frontend bucket, then refresh CloudFront.
# Run after `sam deploy` (it reads the bucket and distribution from the stack outputs):
#   bash scripts/deploy_frontend.sh
set -euo pipefail
export MSYS_NO_PATHCONV=1 # Git Bash: don't rewrite "/*" and other /-paths into Windows paths

STACK=${STACK:-asam-data-analysis}
REGION=${AWS_REGION:-us-east-1}

node -e 'process.exit(Number(process.versions.node.split(".")[0]) < 20 ? 1 : 0)' \
  || { echo "Node 20+ required (found $(node --version))" >&2; exit 1; }

output() {
  aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text
}
BUCKET=$(output FrontendBucketName)
DISTRIBUTION=$(output DistributionId)
SITE_URL=$(output SiteUrl)

cd "$(dirname "$0")/../frontend"
npm run build

# Vite puts content-hashed files in assets/: a changed file gets a new name, so they can be cached
# for a year. Old assets are kept, so a browser still running the previous version can lazy-load them.
aws s3 sync dist/assets "s3://$BUCKET/assets" --region "$REGION" --only-show-errors \
  --cache-control "public,max-age=31536000,immutable"
# Everything else (index.html, favicon) must be revalidated, so a deploy shows up immediately.
aws s3 sync dist "s3://$BUCKET" --region "$REGION" --only-show-errors --delete --exclude "assets/*" \
  --cache-control "no-cache"

aws cloudfront create-invalidation --distribution-id "$DISTRIBUTION" --paths "/*" \
  --query "Invalidation.Id" --output text >/dev/null
echo "Deployed: $SITE_URL"
