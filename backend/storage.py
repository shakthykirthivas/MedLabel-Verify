"""Private S3 storage for uploaded label images (Week 2, Day 2).

Works with any S3-compatible service: MinIO (local), Cloudflare R2 or AWS S3.
Same code everywhere - only the environment variables change:

    S3_BUCKET              bucket name                    (storage is OFF when this is unset)
    S3_ENDPOINT_URL        MinIO / R2 only, e.g. http://localhost:9000  (leave unset for AWS S3)
    AWS_ACCESS_KEY_ID      access key
    AWS_SECRET_ACCESS_KEY  secret key
    S3_REGION              optional, default us-east-1  (R2 also accepts "auto")

Files are saved as   labels/YYYY/MM/<sha256>.<ext>   in a PRIVATE bucket and are only ever
shown through presigned links that expire after 15 minutes.

If the variables are unset the app skips storage and still works. Storage errors are
logged and never raised, so they can never break an upload.

One-time bucket setup (creates it if needed, blocks public access, adds a 30-day delete rule):
    python storage.py setup
"""
import asyncio
import hashlib
import logging
import mimetypes
import os
from datetime import datetime, timezone

logger = logging.getLogger("medlabel.storage")

PRESIGN_SECONDS = 15 * 60
RETENTION_DAYS = 30
KEY_PREFIX = "labels/"
MAX_STORE_BYTES = 15 * 1024 * 1024

_client = None


def _bucket() -> str:
    return os.getenv("S3_BUCKET", "").strip()


def is_enabled() -> bool:
    return bool(_bucket())


def _get_client():
    global _client
    if _client is None:
        import boto3
        from botocore.config import Config
        endpoint = os.getenv("S3_ENDPOINT_URL") or None
        _client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            region_name=os.getenv("S3_REGION", "us-east-1"),
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"} if endpoint else {},   # MinIO needs path-style
                retries={"max_attempts": 2}, connect_timeout=5, read_timeout=10,
            ),
        )   # credentials come from AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY
    return _client


def reset_client():
    """Forget the cached client (tests change env vars)."""
    global _client
    _client = None


def sha256_hex(contents: bytes) -> str:
    return hashlib.sha256(contents).hexdigest()


def _extension(filename, content_type) -> str:
    ext = os.path.splitext(filename or "")[1].lower().lstrip(".")
    if not ext and content_type:
        guessed = mimetypes.guess_extension(content_type.split(";")[0].strip()) or ""
        ext = guessed.lstrip(".")
    ext = "".join(c for c in ext if c.isalnum())[:5]
    return "jpg" if ext == "jpeg" else (ext or "bin")


def make_key(filename, content_type, sha256: str, now=None) -> str:
    """labels/YYYY/MM/<sha256>.<ext>   e.g. labels/2026/12/9f2c...e1.jpg"""
    now = now or datetime.now(timezone.utc)
    return f"{KEY_PREFIX}{now:%Y/%m}/{sha256}.{_extension(filename, content_type)}"


def save_file(filename, contents: bytes, content_type=None, sha256=None):
    """Upload the original file. Returns {"key", "sha256"} or None (disabled / failed)."""
    if not is_enabled() or not contents or len(contents) > MAX_STORE_BYTES:
        return None
    sha256 = sha256 or sha256_hex(contents)
    key = make_key(filename, content_type, sha256)
    try:
        _get_client().put_object(
            Bucket=_bucket(), Key=key, Body=contents,
            ContentType=content_type or mimetypes.guess_type(filename or "")[0] or "application/octet-stream",
        )
        return {"key": key, "sha256": sha256}
    except Exception as exc:                                   # noqa: BLE001 - must never break an upload
        logger.warning("Could not store %s: %s", key, exc)
        return None


def get_url(key, expires=PRESIGN_SECONDS):
    """Temporary (15 min) link to view a stored file, or None."""
    if not key or not is_enabled():
        return None
    try:
        return _get_client().generate_presigned_url(
            "get_object", Params={"Bucket": _bucket(), "Key": key}, ExpiresIn=expires)
    except Exception as exc:                                   # noqa: BLE001
        logger.warning("Could not sign URL for %s: %s", key, exc)
        return None


def read_file(key):
    if not key or not is_enabled():
        return None
    try:
        return _get_client().get_object(Bucket=_bucket(), Key=key)["Body"].read()
    except Exception as exc:                                   # noqa: BLE001
        logger.warning("Could not read %s: %s", key, exc)
        return None


def setup_bucket() -> dict:
    """Create the bucket if missing, block public access and add the 30-day delete rule.
    Each step is reported separately because not every provider supports every step."""
    report = {}
    client, bucket = _get_client(), _bucket()
    try:
        client.head_bucket(Bucket=bucket)
        report["bucket"] = "exists"
    except Exception:                                          # noqa: BLE001
        try:
            client.create_bucket(Bucket=bucket)
            report["bucket"] = "created"
        except Exception as exc:                               # noqa: BLE001
            report["bucket"] = f"FAILED: {exc}"
            return report
    try:
        client.put_public_access_block(Bucket=bucket, PublicAccessBlockConfiguration={
            "BlockPublicAcls": True, "IgnorePublicAcls": True,
            "BlockPublicPolicy": True, "RestrictPublicBuckets": True})
        report["public_access_block"] = "on"
    except Exception as exc:                                   # noqa: BLE001
        report["public_access_block"] = f"not supported here ({type(exc).__name__}); bucket is private by default"
    try:
        client.put_bucket_lifecycle_configuration(Bucket=bucket, LifecycleConfiguration={"Rules": [{
            "ID": f"delete-labels-after-{RETENTION_DAYS}-days",
            "Status": "Enabled",
            "Filter": {"Prefix": KEY_PREFIX},
            "Expiration": {"Days": RETENTION_DAYS},
        }]})
        report["lifecycle"] = f"files deleted after {RETENTION_DAYS} days"
    except Exception as exc:                                   # noqa: BLE001
        report["lifecycle"] = f"FAILED: {exc}"
    return report


async def save_file_async(filename, contents, content_type=None, sha256=None):
    return await asyncio.to_thread(save_file, filename, contents, content_type, sha256)


async def get_url_async(key):
    return await asyncio.to_thread(get_url, key)


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["setup"]:
        if not is_enabled():
            sys.exit("S3_BUCKET is not set - nothing to set up.")
        for step, result in setup_bucket().items():
            print(f"{step:20s} {result}")
    else:
        print("usage: python storage.py setup")