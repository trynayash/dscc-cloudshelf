"""Platform detection, tested against fake metadata servers (no network needed)."""

import json

import pytest

import cloud_info


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for var in ("CLOUDSHELF_FORCE_LOCAL", "GAE_APPLICATION", "GAE_ENV", "K_SERVICE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(cloud_info, "_dmi_vendor", lambda: None)
    cloud_info._cache = None
    yield
    cloud_info._cache = None


def details(result):
    return dict(result["details"])


def no_metadata(*_args, **_kwargs):
    raise OSError("no metadata server here")


def fake_aws(url, headers=None, method="GET"):
    if "169.254.169.254/latest/" not in url:
        raise OSError
    if url.endswith("api/token"):
        assert method == "PUT"
        return "TOKEN"
    assert headers["X-aws-ec2-metadata-token"] == "TOKEN"  # IMDSv2
    return {
        "instance-id": "i-0abc123",
        "instance-type": "t3.micro",
        "placement/availability-zone": "ap-south-1a",
        "local-ipv4": "172.31.5.9",
        "public-ipv4": "13.233.1.2",
    }[url.split("meta-data/")[1]]


def fake_azure(url, headers=None, method="GET"):
    if "metadata/instance" not in url:
        raise OSError
    assert headers == {"Metadata": "true"}
    return json.dumps({
        "compute": {"name": "cloudshelf-vm", "vmSize": "Standard_B1s",
                    "location": "centralindia", "resourceGroupName": "cloudshelf-rg"},
        "network": {"interface": [{"ipv4": {"ipAddress": [
            {"privateIpAddress": "10.0.0.4", "publicIpAddress": ""}]}}]},
    })


GCE = {
    "instance/id": "123",
    "instance/name": "cloudshelf-vm",
    "instance/machine-type": "projects/1/machineTypes/e2-micro",
    "instance/zone": "projects/1/zones/us-central1-a",
    "instance/network-interfaces/0/ip": "10.128.0.2",
    "instance/network-interfaces/0/access-configs/0/external-ip": "34.1.2.3",
    "instance/region": "projects/1/regions/asia-south1",
}


def fake_gcp(url, headers=None, method="GET"):
    if "metadata.google.internal" not in url:
        raise OSError
    assert headers == {"Metadata-Flavor": "Google"}
    return GCE[url.split("/v1/")[1]]


def test_local_fallback(monkeypatch):
    monkeypatch.setattr(cloud_info, "_fetch", no_metadata)
    result = cloud_info.detect()
    assert result["provider"] == "Local machine"
    assert result["model"] == "Local"
    assert result["hostname"]


def test_force_local_skips_probes(monkeypatch):
    monkeypatch.setenv("CLOUDSHELF_FORCE_LOCAL", "1")
    monkeypatch.setattr(cloud_info, "_fetch", fake_aws)
    assert cloud_info.detect()["model"] == "Local"


def test_aws_ec2(monkeypatch):
    monkeypatch.setattr(cloud_info, "_fetch", fake_aws)
    result = cloud_info.detect()
    assert result["service"] == "AWS EC2 Virtual Machine"
    assert result["model"] == "IaaS"
    assert details(result)["Instance ID"] == "i-0abc123"
    assert details(result)["Availability zone"] == "ap-south-1a"


def test_azure_vm(monkeypatch):
    monkeypatch.setattr(cloud_info, "_fetch", fake_azure)
    result = cloud_info.detect()
    assert result["service"] == "Azure Virtual Machine"
    assert details(result)["VM size"] == "Standard_B1s"
    assert details(result)["Public IP"] == "see Azure portal"


def test_google_compute_engine(monkeypatch):
    monkeypatch.setattr(cloud_info, "_fetch", fake_gcp)
    result = cloud_info.detect()
    assert result["service"] == "Google Compute Engine VM"
    assert details(result)["Machine type"] == "e2-micro"
    assert details(result)["Zone"] == "us-central1-a"


def test_google_app_engine(monkeypatch):
    monkeypatch.setenv("GAE_APPLICATION", "s~demo")
    monkeypatch.setenv("GAE_VERSION", "v1")
    monkeypatch.setenv("GAE_INSTANCE", "00c61b117c5f3e2a8a9b1c2d3e4f")
    monkeypatch.setattr(cloud_info, "_fetch", fake_gcp)
    result = cloud_info.detect()
    assert result["service"] == "Google App Engine"
    assert result["model"] == "PaaS"
    assert details(result)["Version"] == "v1"
    assert details(result)["Region"] == "asia-south1"
    assert details(result)["Instance"].endswith("…")


def test_result_is_cached(monkeypatch):
    calls = []

    def counting(*args, **kwargs):
        calls.append(args)
        raise OSError

    monkeypatch.setattr(cloud_info, "_fetch", counting)
    cloud_info.detect()
    first = len(calls)
    cloud_info.detect()
    assert len(calls) == first
