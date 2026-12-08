"""Storage (S3 mocked with moto), the scans table and the /upload integration."""
import datetime as dt
import hashlib

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

import main
import storage

PNG = b"\x89PNG fake image bytes"
SHA = hashlib.sha256(PNG).hexdigest()


@pytest.fixture()
def s3(monkeypatch):
    with mock_aws():
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
        monkeypatch.setenv("S3_BUCKET", "medlabel-test")
        monkeypatch.setenv("S3_REGION", "us-east-1")
        storage.reset_client()
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="medlabel-test")
        yield boto3.client("s3", region_name="us-east-1")


@pytest.fixture()
def no_ocr(monkeypatch):
    monkeypatch.setattr(main.ocr_engine, "extract_text", lambda c, t: "")


def upload(client, name="label.png", data=PNG, ctype="image/png"):
    return client.post("/upload", files={"file": (name, data, ctype)}).json()


# ---------- keys ----------
def test_key_format():
    now = dt.datetime(2026, 11, 3, tzinfo=dt.timezone.utc)
    assert storage.make_key("Label 1.JPG", "image/jpeg", "9f2c", now) == "labels/2026/11/9f2c.jpg"
    assert storage.make_key("scan", "image/png", "ab", now) == "labels/2026/11/ab.png"
    assert storage.make_key("../x.p/df", None, "ab", now).startswith("labels/2026/11/ab.")
    assert storage.make_key("noext", None, "ab", now) == "labels/2026/11/ab.bin"


def test_disabled_without_bucket():
    assert storage.is_enabled() is False
    assert storage.save_file("a.png", PNG) is None
    assert storage.get_url("labels/x.png") is None


# ---------- S3 ----------
def test_roundtrip_and_presigned_url(s3):
    info = storage.save_file("label.png", PNG, "image/png")
    assert info["sha256"] == SHA
    assert info["key"].startswith("labels/") and info["key"].endswith(f"/{SHA}.png")
    assert storage.read_file(info["key"]) == PNG
    url = storage.get_url(info["key"])
    assert "X-Amz-Signature" in url and "X-Amz-Expires=900" in url      # 15 minutes
    assert s3.get_object(Bucket="medlabel-test", Key=info["key"])["ContentType"] == "image/png"


def test_oversized_not_stored(s3, monkeypatch):
    monkeypatch.setattr(storage, "MAX_STORE_BYTES", 5)
    assert storage.save_file("a.png", b"123456") is None


def test_setup_bucket_adds_lifecycle_and_blocks_public_access(s3):
    report = storage.setup_bucket()
    assert report["bucket"] == "exists"
    rules = s3.get_bucket_lifecycle_configuration(Bucket="medlabel-test")["Rules"]
    assert rules[0]["Expiration"]["Days"] == 30 and rules[0]["Filter"]["Prefix"] == "labels/"
    block = s3.get_public_access_block(Bucket="medlabel-test")["PublicAccessBlockConfiguration"]
    assert all(block.values())


def test_s3_failure_never_raises(monkeypatch):
    monkeypatch.setenv("S3_BUCKET", "nope")
    monkeypatch.setenv("S3_ENDPOINT_URL", "http://127.0.0.1:9")        # nothing listens here
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "x")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "y")
    storage.reset_client()
    assert storage.save_file("a.png", PNG) is None


# ---------- /upload ----------
def test_upload_without_s3_still_records_scan(no_ocr):
    with TestClient(main.app) as client:
        body = upload(client)
        assert body["scan_id"] >= 1 and body["image_url"] is None
        scan = client.get(f"/scans/{body['scan_id']}").json()
    assert scan["s3_key"] is None and scan["sha256"] == SHA and scan["filename"] == "label.png"
    assert scan["results"]["best_match"] == "USA"


def test_upload_with_s3_stores_file_and_returns_link(s3, no_ocr):
    with TestClient(main.app) as client:
        body = upload(client)
        assert body["image_url"].startswith("https://") and "X-Amz-Signature" in body["image_url"]
        scan = client.get(f"/scans/{body['scan_id']}").json()
    assert scan["s3_key"].endswith(f"{SHA}.png")
    assert s3.get_object(Bucket="medlabel-test", Key=scan["s3_key"])["Body"].read() == PNG
    assert "X-Amz-Signature" in scan["image_url"]


def test_same_file_twice_makes_two_scans_one_object(s3, no_ocr):
    with TestClient(main.app) as client:
        a, b = upload(client), upload(client)
        keys = [o["Key"] for o in s3.list_objects_v2(Bucket="medlabel-test")["Contents"]]
    assert a["scan_id"] != b["scan_id"] and len(keys) == 1


def test_upload_survives_storage_failure(no_ocr, monkeypatch):
    monkeypatch.setattr(main.storage, "save_file", lambda *a, **k: None)
    with TestClient(main.app) as client:
        r = client.post("/upload", files={"file": ("label.png", PNG, "image/png")})
    assert r.status_code == 200 and r.json()["image_url"] is None


def test_unknown_scan_is_404():
    with TestClient(main.app) as client:
        assert client.get("/scans/9999").status_code == 404