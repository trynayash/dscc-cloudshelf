#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Create a GOOGLE COMPUTE ENGINE VM (IaaS) and install CloudShelf on it.
#   Compute : e2-micro VM, Ubuntu 24.04
#   Network : VPC firewall rule allowing HTTP (tcp:80), external IP
#   Storage : 10 GB persistent disk (files + SQLite live here)
#
# Run in Google Cloud Shell, from the project folder:
#   bash deploy/gcp/create_vm.sh <PROJECT_ID> [ZONE]
# e2-micro is free-tier only in us-central1, us-east1, us-west1.
# ---------------------------------------------------------------------------
set -euo pipefail

PROJECT_ID="${1:?Usage: bash deploy/gcp/create_vm.sh <PROJECT_ID> [ZONE]}"
ZONE="${2:-us-central1-a}"
VM=cloudshelf-vm
HERE="$(cd "$(dirname "$0")/../.." && pwd)"

gcloud config set project "$PROJECT_ID" >/dev/null
gcloud services enable compute.googleapis.com

echo "==> 1/4 Firewall rule: allow HTTP to VMs tagged http-server"
if ! gcloud compute firewall-rules describe allow-http-cloudshelf >/dev/null 2>&1; then
  gcloud compute firewall-rules create allow-http-cloudshelf \
    --allow=tcp:80 --target-tags=http-server --source-ranges=0.0.0.0/0
fi

echo "==> 2/4 Creating VM $VM in $ZONE"
gcloud compute instances create "$VM" --zone="$ZONE" \
  --machine-type=e2-micro \
  --image-family=ubuntu-2404-lts-amd64 --image-project=ubuntu-os-cloud \
  --boot-disk-size=10GB --tags=http-server

echo "==> 3/4 Waiting for SSH, then copying the app"
for i in $(seq 1 20); do
  gcloud compute ssh "$VM" --zone="$ZONE" --command="true" --quiet >/dev/null 2>&1 && break
  echo "    VM still booting... ($i)"; sleep 10
done
gcloud compute scp --recurse --zone="$ZONE" \
  "$HERE/app" "$HERE/deploy/vm/setup_vm.sh" "$VM":~/

echo "==> 4/4 Installing Nginx + Gunicorn + app on the VM"
gcloud compute ssh "$VM" --zone="$ZONE" --command="sudo bash ~/setup_vm.sh ~/app"

IP="$(gcloud compute instances describe "$VM" --zone="$ZONE" \
  --format='value(networkInterfaces[0].accessConfigs[0].natIP)')"
echo
echo "Done! Open http://$IP/"
echo "Delete later with: gcloud compute instances delete $VM --zone=$ZONE"
