#!/bin/bash
# ---------------------------------------------------------------------------
# OPTIONAL "zero-touch" VM setup. Paste this into the VM's start-up script box:
#   AWS EC2   : Launch instance -> Advanced details -> User data
#   Azure VM  : Create VM -> Advanced -> Custom data
#   GCP VM    : Create instance -> Advanced -> Automation -> Startup script
# The VM boots, downloads the project from GitHub and starts the website.
#
# 1. The repository must be PUBLIC so the VM can clone it without a password.
# 2. If you fork it, change REPO_URL below to your fork.
# ---------------------------------------------------------------------------
REPO_URL="https://github.com/trynayash/dscc-cloudshelf.git"

apt-get update -y
apt-get install -y git
rm -rf /root/dscc-cloudshelf
git clone --depth 1 "$REPO_URL" /root/dscc-cloudshelf
bash /root/dscc-cloudshelf/deploy/vm/setup_vm.sh /root/dscc-cloudshelf/app \
  > /var/log/cloudshelf-setup.log 2>&1
