#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Launch an AWS EC2 VM (IaaS) and install CloudShelf on it.
#   Compute : EC2 t3.micro, Ubuntu 24.04
#   Network : Security Group (SSH 22 + HTTP 80), public IPv4
#   Storage : 8 GB EBS volume (files + SQLite live here)
#
# Run in AWS CloudShell (it already has the aws CLI), from the project folder:
#   bash deploy/aws/launch_ec2.sh            # default region ap-south-1 (Mumbai)
#   AWS_REGION=us-east-1 bash deploy/aws/launch_ec2.sh
# ---------------------------------------------------------------------------
set -euo pipefail

export AWS_REGION="${AWS_REGION:-ap-south-1}"
export AWS_DEFAULT_REGION="$AWS_REGION"
KEY_NAME=cloudshelf-key
SG_NAME=cloudshelf-sg
HERE="$(cd "$(dirname "$0")/../.." && pwd)"
KEY_FILE="$HOME/$KEY_NAME.pem"

echo "==> 1/5 Key pair for SSH"
if [ ! -f "$KEY_FILE" ]; then
  aws ec2 create-key-pair --key-name "$KEY_NAME" \
    --query KeyMaterial --output text > "$KEY_FILE"
  chmod 400 "$KEY_FILE"
fi

echo "==> 2/5 Security group (virtual firewall): allow SSH and HTTP"
SG_ID="$(aws ec2 describe-security-groups --filters Name=group-name,Values=$SG_NAME \
  --query 'SecurityGroups[0].GroupId' --output text 2>/dev/null || true)"
if [ -z "$SG_ID" ] || [ "$SG_ID" = "None" ]; then
  SG_ID="$(aws ec2 create-security-group --group-name "$SG_NAME" \
    --description 'CloudShelf web server' --query GroupId --output text)"
  aws ec2 authorize-security-group-ingress --group-id "$SG_ID" --protocol tcp --port 22 --cidr 0.0.0.0/0
  aws ec2 authorize-security-group-ingress --group-id "$SG_ID" --protocol tcp --port 80 --cidr 0.0.0.0/0
fi

echo "==> 3/5 Launching the EC2 instance (Ubuntu 24.04, t3.micro)"
AMI="$(aws ssm get-parameter \
  --name /aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id \
  --query Parameter.Value --output text)"
INSTANCE_ID="$(aws ec2 run-instances --image-id "$AMI" --instance-type t3.micro \
  --key-name "$KEY_NAME" --security-group-ids "$SG_ID" \
  --metadata-options HttpTokens=required,HttpEndpoint=enabled \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=cloudshelf-vm}]' \
  --query 'Instances[0].InstanceId' --output text)"
aws ec2 wait instance-running --instance-ids "$INSTANCE_ID"
IP="$(aws ec2 describe-instances --instance-ids "$INSTANCE_ID" \
  --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)"
echo "    $INSTANCE_ID is running at $IP"

SSH_OPTS=(-i "$KEY_FILE" -o StrictHostKeyChecking=no -o ConnectTimeout=10)
echo "==> 4/5 Waiting for SSH, then copying the app"
for i in $(seq 1 30); do
  ssh "${SSH_OPTS[@]}" "ubuntu@$IP" true >/dev/null 2>&1 && break
  echo "    VM still booting... ($i)"; sleep 10
done
scp "${SSH_OPTS[@]}" -r "$HERE/app" "$HERE/deploy/vm/setup_vm.sh" "ubuntu@$IP":~/

echo "==> 5/5 Installing Nginx + Gunicorn + app on the VM"
ssh "${SSH_OPTS[@]}" "ubuntu@$IP" "sudo bash ~/setup_vm.sh ~/app"

echo
echo "Done! Open http://$IP/"
echo "SSH in:   ssh -i $KEY_FILE ubuntu@$IP"
echo "Delete:   aws ec2 terminate-instances --instance-ids $INSTANCE_ID"
