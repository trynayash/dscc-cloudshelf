"""
Works out WHERE the app is running by asking each cloud's metadata server.

Every cloud VM can reach a special link-local address (169.254.169.254) that
describes the machine: its ID, size, zone and IP addresses. App Engine sets
environment variables instead. This is what lets the same code say
"I am running on AWS EC2 in ap-south-1a" or "I am on Google App Engine".
"""

import json
import os
import platform
import socket
import urllib.request

TIMEOUT = 0.5  # seconds; metadata servers answer in a few ms when they exist

# Metadata must never go through an HTTP proxy, so build an opener without one.
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_cache = None


def _fetch(url, headers=None, method="GET"):
    req = urllib.request.Request(url, headers=headers or {}, method=method)
    with _opener.open(req, timeout=TIMEOUT) as resp:
        return resp.read().decode("utf-8").strip()


def _last(path):
    return path.rsplit("/", 1)[-1] if path else path


# ---- Google Cloud ---------------------------------------------------------

GCP_MD = "http://metadata.google.internal/computeMetadata/v1/"
GCP_HDR = {"Metadata-Flavor": "Google"}


def _gcp(path):
    try:
        return _fetch(GCP_MD + path, GCP_HDR)
    except Exception:
        return None


def _app_engine():
    if not (os.environ.get("GAE_APPLICATION") or os.environ.get("GAE_ENV")):
        return None
    region = _last(_gcp("instance/region") or "") or "—"
    instance = os.environ.get("GAE_INSTANCE", "—")
    if len(instance) > 18:
        instance = instance[:18] + "…"
    return {
        "provider": "Google Cloud",
        "service": "Google App Engine",
        "model": "PaaS",
        "badge": "gcp",
        "details": [
            ("Project", os.environ.get("GOOGLE_CLOUD_PROJECT", "—")),
            ("Service", os.environ.get("GAE_SERVICE", "default")),
            ("Version", os.environ.get("GAE_VERSION", "—")),
            ("Instance", instance),
            ("Region", region),
            ("Runtime", os.environ.get("GAE_RUNTIME", "python")),
        ],
    }


def _cloud_run():
    if not os.environ.get("K_SERVICE"):
        return None
    region = _last(_gcp("instance/region") or "") or "—"
    return {
        "provider": "Google Cloud",
        "service": "Google Cloud Run",
        "model": "Serverless containers",
        "badge": "gcp",
        "details": [
            ("Service", os.environ.get("K_SERVICE")),
            ("Revision", os.environ.get("K_REVISION", "—")),
            ("Region", region),
        ],
    }


def _compute_engine():
    instance_id = _gcp("instance/id")
    if not instance_id:
        return None
    return {
        "provider": "Google Cloud",
        "service": "Google Compute Engine VM",
        "model": "IaaS",
        "badge": "gcp",
        "details": [
            ("Instance", _gcp("instance/name") or instance_id),
            ("Machine type", _last(_gcp("instance/machine-type"))),
            ("Zone", _last(_gcp("instance/zone"))),
            ("Private IP", _gcp("instance/network-interfaces/0/ip")),
            ("Public IP", _gcp("instance/network-interfaces/0/access-configs/0/external-ip")),
        ],
    }


# ---- Amazon Web Services --------------------------------------------------

AWS_MD = "http://169.254.169.254/latest/"


def _aws():
    try:  # IMDSv2: get a session token first, then read metadata with it
        token = _fetch(AWS_MD + "api/token", method="PUT",
                       headers={"X-aws-ec2-metadata-token-ttl-seconds": "60"})
    except Exception:
        return None

    def md(path):
        try:
            return _fetch(AWS_MD + "meta-data/" + path,
                          {"X-aws-ec2-metadata-token": token})
        except Exception:
            return "—"

    return {
        "provider": "Amazon Web Services",
        "service": "AWS EC2 Virtual Machine",
        "model": "IaaS",
        "badge": "aws",
        "details": [
            ("Instance ID", md("instance-id")),
            ("Instance type", md("instance-type")),
            ("Availability zone", md("placement/availability-zone")),
            ("Private IP", md("local-ipv4")),
            ("Public IP", md("public-ipv4")),
        ],
    }


# ---- Microsoft Azure ------------------------------------------------------

def _azure():
    try:
        raw = _fetch("http://169.254.169.254/metadata/instance?api-version=2021-02-01",
                     {"Metadata": "true"})
        data = json.loads(raw)
    except Exception:
        return None
    compute = data.get("compute", {})
    try:
        ip = data["network"]["interface"][0]["ipv4"]["ipAddress"][0]
    except (KeyError, IndexError):
        ip = {}
    return {
        "provider": "Microsoft Azure",
        "service": "Azure Virtual Machine",
        "model": "IaaS",
        "badge": "azure",
        "details": [
            ("VM name", compute.get("name", "—")),
            ("VM size", compute.get("vmSize", "—")),
            ("Region", compute.get("location", "—")),
            ("Resource group", compute.get("resourceGroupName", "—")),
            ("Private IP", ip.get("privateIpAddress", "—")),
            ("Public IP", ip.get("publicIpAddress") or "see Azure portal"),
        ],
    }


def _local():
    return {
        "provider": "Local machine",
        "service": "Development laptop",
        "model": "Local",
        "badge": "local",
        "details": [
            ("OS", platform.system() + " " + platform.release()),
        ],
    }


def _dmi_vendor():
    """Linux exposes the hardware vendor; it tells us which cloud to ask first."""
    for path in ("/sys/class/dmi/id/sys_vendor", "/sys/class/dmi/id/bios_vendor",
                 "/sys/class/dmi/id/product_version"):
        try:
            with open(path) as fh:
                text = fh.read().lower()
            if "google" in text:
                return "gcp"
            if "amazon" in text:
                return "aws"
            if "microsoft" in text:
                return "azure"
        except OSError:
            continue
    return None


def detect():
    """Return a dict describing the current platform (cached after first call)."""
    global _cache
    if _cache is not None:
        return _cache

    if os.environ.get("CLOUDSHELF_FORCE_LOCAL") == "1":
        probes = []
    else:
        probes = [_app_engine, _cloud_run]
        vendor = _dmi_vendor()
        order = {
            "gcp": [_compute_engine, _aws, _azure],
            "aws": [_aws, _compute_engine, _azure],
            "azure": [_azure, _aws, _compute_engine],
        }.get(vendor, [_compute_engine, _aws, _azure])
        probes += order

    result = None
    for probe in probes:
        result = probe()
        if result:
            break
    result = result or _local()

    result["hostname"] = socket.gethostname()
    result["python"] = platform.python_version()
    _cache = result
    return result
