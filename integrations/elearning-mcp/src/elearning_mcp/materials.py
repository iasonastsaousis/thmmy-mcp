"""Bounded in-memory access to exam pages, including scans and ZIP members."""

import io
import re
import subprocess
import zipfile

from .policy import MAX_INSPECT, ElearningError, identifier


def poppler(command: list[str], data: bytes) -> bytes:
    try:
        result = subprocess.run(
            command, input=data, capture_output=True, timeout=15, check=True,
        )
    except FileNotFoundError:
        raise ElearningError("Install Poppler (pdfinfo, pdftotext and pdftoppm) to read PDFs.") from None
    except (subprocess.SubprocessError, OSError):
        raise ElearningError("PDF processing failed. The file may be encrypted or damaged.") from None
    return result.stdout


def unpack(data: bytes, member: int | None) -> tuple[dict, bytes | None]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            items = [item for item in archive.infolist() if not item.is_dir()]
            if len(items) > 250:
                raise ElearningError("Too many files in this ZIP (maximum 250).")
            if member is None:
                return {"members": [{"member": i, "name": item.filename[:180], "bytes": item.file_size}
                                    for i, item in enumerate(items)]}, None
            if not 0 <= member < len(items):
                raise ElearningError("Unknown ZIP member. Omit member to list files.")
            item = items[member]
            if item.file_size > MAX_INSPECT or item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise ElearningError("ZIP member too large or unsupported compression.")
            with archive.open(item) as source:
                data = source.read(MAX_INSPECT + 1)
                if len(data) > MAX_INSPECT:
                    raise ElearningError("ZIP member exceeds the inspection limit.")
                return {"member": member, "name": item.filename[:180]}, data
    except ElearningError:
        raise
    except (zipfile.BadZipFile, RuntimeError, OSError, ValueError):
        raise ElearningError("Could not read the archive. Check for corruption or encryption.") from None


def inspect_material(data: bytes, page: int, render: bool, member: int | None):
    """Return descriptive metadata plus an optional (format, image bytes) tuple."""
    identifier(page)
    if member is not None:
        identifier(member, zero=True)
    if len(data) > MAX_INSPECT:
        raise ElearningError("Material exceeds the in-memory inspection limit.")
    meta = {}
    if data.startswith(b"PK\x03\x04"):
        meta, data = unpack(data, member)
        if data is None:
            return meta, None
    elif member is not None:
        raise ElearningError("Only ZIP files have members.")

    if data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
        if page != 1:
            raise ElearningError("This image has only one page.")
        if len(data) > 6 * 1024**2:
            raise ElearningError("Image exceeds the 6 MiB inline limit.")
        return {**meta, "page": 1, "pages": 1}, ("png" if data.startswith(b"\x89") else "jpeg", data)
    if not data.lstrip().startswith(b"%PDF-"):
        raise ElearningError("Unsupported material. Use the source link for formats other than PDF, PNG, JPEG or ZIP.")

    info = poppler(["pdfinfo", "-"], data)
    count = re.search(rb"^Pages:\s+(\d+)", info, re.M)
    if not count:
        raise ElearningError("Cannot determine PDF page count.")
    pages = int(count[1])
    if not 1 <= page <= pages:
        raise ElearningError(f"Choose a page from 1 to {pages}.")
    meta.update(page=page, pages=pages)
    selection = ["-f", str(page), "-l", str(page)]
    if not render:
        raw = poppler(["pdftotext", *selection, "-layout", "-", "-"], data)
        text = raw.decode("utf-8", "replace").strip()
        if text:
            return {**meta, "text": text[:20000], "truncated": len(text) > 20000}, None
    png = poppler(["pdftoppm", *selection, "-singlefile", "-scale-to", "1800", "-png", "-"], data)
    if len(png) > 6 * 1024**2:
        raise ElearningError("Rendered page exceeds the inline image limit.")
    return meta, ("png", png)
