#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Deploy CloudShelf to GOOGLE APP ENGINE (PaaS)
#   Compute  : App Engine Standard (python312, auto-scaling)
#   Storage  : Cloud Storage bucket   (uploaded files)
#   Database : Cloud Firestore        (file records)
#
# Run it in Google Cloud Shell (it already has gcloud), from the project folder:
#   bash deploy/gcp/deploy_app_engine.sh <PROJECT_ID> [REGION]
# Default region is asia-south1 (Mumbai).
# ---------------------------------------------------------------------------
set -euo pipefail

PROJECT_ID="${1:?Usage: bash deploy/gcp/deploy_app_engine.sh <PROJECT_ID> [REGION]}"
REGION="${2:-asia-south1}"
BUCKET="${PROJECT_ID}-cloudshelf"
APP_SA="${PROJECT_ID}@appspot.gserviceaccount.com"
HERE="$(cd "$(dirname "$0")/../.." && pwd)"

echo "==> 1/6 Selecting project $PROJECT_ID"
gcloud config set project "$PROJECT_ID" >/dev/null

echo "==> 2/6 Enabling APIs (App Engine, Firestore, Cloud Storage, Cloud Build)"
gcloud services enable appengine.googleapis.com firestore.googleapis.com \
  storage.googleapis.com cloudbuild.googleapis.com

echo "==> 3/6 Creating the App Engine application in $REGION (one-time)"
if ! gcloud app describe >/dev/null 2>&1; then
  gcloud app create --region="$REGION"
else
  echo "    App Engine app already exists"
fi

echo "==> 4/6 Creating the Firestore database (Native mode) in $REGION"
if ! gcloud firestore databases describe --database="(default)" >/dev/null 2>&1; then
  gcloud firestore databases create --location="$REGION" --type=firestore-native
else
  echo "    Firestore database already exists"
fi

echo "==> 5/6 Creating the Cloud Storage bucket gs://$BUCKET"
if ! gcloud storage buckets describe "gs://$BUCKET" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://$BUCKET" --location="$REGION" \
    --uniform-bucket-level-access
else
  echo "    Bucket already exists"
fi
# Let the App Engine service account use the bucket and Firestore (IAM).
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" \
  --member="serviceAccount:$APP_SA" --role="roles/storage.objectAdmin" >/dev/null
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:$APP_SA" --role="roles/datastore.user" \
  --condition=None >/dev/null

echo "==> 6/6 Deploying the app"
sed -i.bak "s|GCS_BUCKET: .*|GCS_BUCKET: \"$BUCKET\"|" "$HERE/app/app.yaml"
gcloud app deploy "$HERE/app/app.yaml" --version="${VERSION:-v1}" --quiet

URL="https://$(gcloud app describe --format='value(defaultHostname)')"
echo
echo "Done! Your app is live at: $URL"
echo "Useful demo commands:"
echo "  gcloud app logs tail -s default        # live request logs"
echo "  gcloud app versions list               # every deployed version"
echo "  gcloud storage ls gs://$BUCKET/uploads # files uploaded through the app"
