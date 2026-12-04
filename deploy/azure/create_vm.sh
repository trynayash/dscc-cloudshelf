#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Create a MICROSOFT AZURE VM (IaaS) and install CloudShelf on it.
#   Compute : Standard_B1s VM, Ubuntu 24.04
#   Network : Network Security Group rule for port 80, static public IP
#   Storage : Managed OS disk (files + SQLite live here)
#
# Run in Azure Cloud Shell (Bash), from the project folder:
#   bash deploy/azure/create_vm.sh                 # default location centralindia
#   LOCATION=southindia bash deploy/azure/create_vm.sh
# ---------------------------------------------------------------------------
set -euo pipefail

LOCATION="${LOCATION:-centralindia}"
RG=cloudshelf-rg
VM=cloudshelf-vm
ADMIN=azureuser
HERE="$(cd "$(dirname "$0")/../.." && pwd)"

echo "==> 1/5 Resource group $RG in $LOCATION"
az group create --name "$RG" --location "$LOCATION" --output none

echo "==> 2/5 Creating the VM (this takes ~1 minute)"
az vm create --resource-group "$RG" --name "$VM" \
  --image Ubuntu2404 --size Standard_B1s \
  --admin-username "$ADMIN" --generate-ssh-keys \
  --public-ip-sku Standard --output none

echo "==> 3/5 Opening port 80 in the Network Security Group"
az vm open-port --resource-group "$RG" --name "$VM" --port 80 --priority 1010 --output none

IP="$(az vm show -d --resource-group "$RG" --name "$VM" --query publicIps -o tsv)"
SSH_OPTS=(-o StrictHostKeyChecking=no -o ConnectTimeout=10)

echo "==> 4/5 Copying the app to $IP"
for i in $(seq 1 20); do
  ssh "${SSH_OPTS[@]}" "$ADMIN@$IP" true >/dev/null 2>&1 && break
  echo "    VM still booting... ($i)"; sleep 10
done
scp "${SSH_OPTS[@]}" -r "$HERE/app" "$HERE/deploy/vm/setup_vm.sh" "$ADMIN@$IP":~/

echo "==> 5/5 Installing Nginx + Gunicorn + app on the VM"
ssh "${SSH_OPTS[@]}" "$ADMIN@$IP" "sudo bash ~/setup_vm.sh ~/app"

echo
echo "Done! Open http://$IP/"
echo "Delete everything later with: az group delete --name $RG --yes --no-wait"
