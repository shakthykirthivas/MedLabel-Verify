"""Upload limits: how big a file may be and which kinds are accepted, with plain error messages.

The kind is judged three ways: the file name ending, the type the browser declared, and the first
bytes of the file itself (so a renamed .exe cannot pass as a .png).
"""
import os

from fastapi import HTTPException

DEFAULT_MAX_MB = 10

# file ending -> the type we use from here on
ALLOWED_EXTENSIONS = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".webp": "image/webp", ".tif": "image/tiff", ".tiff": "image/tiff",
    ".pdf": "application/pdf",
}
ALLOWED_TYPES = {"image/jpeg", "image/jpg", "image/pjpeg", "image/png", "image/webp",
                 "image/tiff", "application/pdf"}
FRIENDLY_KINDS = "JPG, PNG, WebP, TIFF or PDF"


def max_bytes() -> int:
    """The size limit in bytes: MAX_UPLOAD_MB from the environment, 10 MB when not set (or not a number)."""
    try:
        mb = float(os.getenv("MAX_UPLOAD_MB", DEFAULT_MAX_MB))
        if mb <= 0:
            mb = DEFAULT_MAX_MB
    except ValueError:
        mb = DEFAULT_MAX_MB
    return int(mb * 1024 * 1024)


def max_mb_text() -> str:
    mb = max_bytes() / (1024 * 1024)
    return f"{mb:g} MB"


def sniff_type(head: bytes):
    """The real kind of a file from its first bytes, or None when it is not one we accept."""
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "image/tiff"
    if b"%PDF-" in head[:1024]:
        return "application/pdf"
    return None


def content_checking_on() -> bool:
    """Checking the first bytes is on unless UPLOAD_CHECK_CONTENT=0 (the old tests send fake bytes)."""
    return os.getenv("UPLOAD_CHECK_CONTENT", "1") != "0"


async def read_limited(file) -> bytes:
    """Read an uploaded file, stopping as soon as it is over the size limit (so a huge file is never held in memory)."""
    limit = max_bytes()
    chunks, total = [], 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise HTTPException(
                status_code=413,
                detail=f"This file is too large. The limit is {max_mb_text()}; please upload a smaller file or a lower-resolution photo.")
        chunks.append(chunk)
    return b"".join(chunks)


def check_upload(filename, declared_type, contents: bytes) -> str:
    """Return the type to use for this file, or raise HTTPException (400 empty, 415 wrong kind)."""
    if not contents:
        raise HTTPException(status_code=400, detail="The file is empty. Please choose a label photo or PDF.")

    name = (filename or "").lower()
    ext = os.path.splitext(name)[1]
    declared = (declared_type or "").split(";")[0].strip().lower()
    wrong_kind = HTTPException(
        status_code=415,
        detail=f"This file type is not supported. Please upload a {FRIENDLY_KINDS} file.")

    if ext and ext not in ALLOWED_EXTENSIONS:
        raise wrong_kind
    if not ext and declared not in ALLOWED_TYPES:
        raise wrong_kind
    if ext and declared and declared not in ALLOWED_TYPES and declared != "application/octet-stream":
        raise wrong_kind

    if not content_checking_on():
        return declared if declared in ALLOWED_TYPES else ALLOWED_EXTENSIONS.get(ext, declared)

    real = sniff_type(contents[:2048])
    if real is None:
        raise HTTPException(
            status_code=415,
            detail=f"This file does not look like a real {FRIENDLY_KINDS} file. It may be damaged or renamed.")
    return real