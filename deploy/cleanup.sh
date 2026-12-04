#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Delete what the demo created so nothing keeps billing after the presentation.
# Run each section in the matching cloud shell.
# ---------------------------------------------------------------------------

cat <<'EOF'
Google Cloud (Cloud Shell):
  gcloud compute instances delete cloudshelf-vm --zone=us-central1-a --quiet
  gcloud compute firewall-rules delete allow-http-cloudshelf --quiet
  gcloud storage rm -r gs://<PROJECT_ID>-cloudshelf
  # App Engine apps can't be deleted, only disabled:
  #   Console -> App Engine -> Settings -> Disable application
  # (or simply shut down the whole project: gcloud projects delete <PROJECT_ID>)

AWS (CloudShell):
  aws ec2 terminate-instances --instance-ids <INSTANCE_ID>
  aws ec2 wait instance-terminated --instance-ids <INSTANCE_ID>
  aws ec2 delete-security-group --group-name cloudshelf-sg
  aws ec2 delete-key-pair --key-name cloudshelf-key

Azure (Cloud Shell):
  az group delete --name cloudshelf-rg --yes --no-wait
EOF
