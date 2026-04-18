"""Inline magic-byte based MIME sniffer for audio uploads.

Pure-Python: NO libmagic, NO extra OS packages. Covers the common audio
containers we actually accept. Everything else is rejected.

Returned MIME types align with IANA / common browser values so they can be
stored directly in ``audio_files.content_type``.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

# Header-based detection table.
# (offset, signature_bytes, mime, extension)
_SIG_TABLE: list[tuple[int, bytes, str, str]] = [
    # RIFF....WAVE
    (0,  b"RIFF",        "audio/wav",  "wav"),
    # ID3 tagged MP3
    (0,  b"ID3",         "audio/mpeg", "mp3"),
    # FLAC
    (0,  b"fLaC",        "audio/flac", "flac"),
    # Ogg / Opus / Vorbis
    (0,  b"OggS",        "audio/ogg",  "ogg"),
    # WebM / Matroska
    (0,  b"\x1A\x45\xDF\xA3", "audio/webm", "webm"),
]

# MPEG frame sync (no ID3) — first 11 bits set.
def _looks_like_mp3_frame(hdr: bytes) -> bool:
    return len(hdr) >= 2 and hdr[0] == 0xFF and (hdr[1] & 0xE0) == 0xE0


# MP4 / M4A uses "ftyp" box at offset 4, followed by brand.
_MP4_AUDIO_BRANDS = {b"M4A ", b"M4B ", b"mp42", b"isom", b"iso2", b"dash"}


def detect_audio_mime(head: bytes) -> str | None:
    """Return an audio MIME if ``head`` begins with a recognised signature,
    else ``None``. ``head`` should be at least 16 bytes.
    """
    for off, sig, mime, _ext in _SIG_TABLE:
        if head[off:off + len(sig)] == sig:
            # RIFF must also have WAVE at offset 8 to be WAV audio (not AVI).
            if sig == b"RIFF" and head[8:12] != b"WAVE":
                continue
            return mime

    # ftyp box — "....ftyp<brand>"
    if len(head) >= 12 and head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in _MP4_AUDIO_BRANDS:
            return "audio/mp4"

    # Raw MPEG audio frame without ID3 header.
    if _looks_like_mp3_frame(head[:2]):
        return "audio/mpeg"

    return None


ALLOWED_AUDIO_EXTS = {"wav", "mp3", "m4a", "mp4", "ogg", "oga", "opus", "flac", "webm"}


@dataclass(frozen=True)
class ValidatedUpload:
    head: bytes
    content_type: str
    extension: str


class UploadValidationError(ValueError):
    """Raised when an upload fails size/type/magic validation."""


async def validate_audio_upload(file, max_bytes: int) -> ValidatedUpload:  # noqa: ANN001
    """Read the first 16 bytes of ``file``, detect MIME, reject unknown
    formats; then rewind so the caller can still stream the payload.
    ``file`` must implement an async ``read(n)``/``seek(n)`` interface
    compatible with :class:`fastapi.UploadFile`.

    Raises ``UploadValidationError`` on any failure.
    """
    head = await file.read(16)
    if not head:
        raise UploadValidationError("Empty upload.")

    mime = detect_audio_mime(head)
    if mime is None:
        raise UploadValidationError("Unsupported audio format.")

    # Sanity on file size (drain to check, then rewind). For very large files
    # this is still cheap because UploadFile is spool-backed.
    # NB: we don't materialise the whole file here — the caller is expected
    # to stream into storage with its own size guard.
    await file.seek(0)

    # Derive extension from MIME.
    ext = {
        "audio/wav":   "wav",
        "audio/mpeg":  "mp3",
        "audio/mp4":   "m4a",
        "audio/ogg":   "ogg",
        "audio/flac":  "flac",
        "audio/webm":  "webm",
    }.get(mime, "bin")

    # Optional: verify declared client extension is allowed.
    filename = getattr(file, "filename", "") or ""
    declared_ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if declared_ext and declared_ext not in ALLOWED_AUDIO_EXTS:
        raise UploadValidationError(f"File extension .{declared_ext} is not permitted.")

    # Size limit at the boundary.
    size = getattr(file, "size", None)
    if isinstance(size, int) and size > max_bytes:
        raise UploadValidationError(
            f"File too large ({size} bytes > {max_bytes} bytes)."
        )

    return ValidatedUpload(head=head, content_type=mime, extension=ext)


__all__: Iterable[str] = (
    "ALLOWED_AUDIO_EXTS",
    "UploadValidationError",
    "ValidatedUpload",
    "detect_audio_mime",
    "validate_audio_upload",
)
