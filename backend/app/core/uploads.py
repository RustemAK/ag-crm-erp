from fastapi import HTTPException, UploadFile, status

MAX_DOCUMENT_BYTES = 20 * 1024 * 1024  # 20 MB
MAX_EXCEL_BYTES = 10 * 1024 * 1024  # 10 MB
CHUNK_SIZE = 64 * 1024


async def read_upload_limited(upload: UploadFile, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"File exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB",
            )
        chunks.append(chunk)
    if total == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty")
    return b"".join(chunks)


def validate_document_upload(data: bytes) -> str:
    """Validate file magic bytes against an allowlist and return canonical MIME type."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Unsupported file type. Only PDF, PNG, and JPEG files are allowed.",
    )


def validate_excel_upload(data: bytes, filename: str | None) -> None:
    lower_name = (filename or "").lower()
    if lower_name and not (lower_name.endswith(".xlsx") or lower_name.endswith(".xlsm")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .xlsx and .xlsm Excel files are allowed",
        )
    if not data.startswith(b"PK\x03\x04"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Excel file signature",
        )


def validate_docx_upload(data: bytes, filename: str | None) -> None:
    lower_name = (filename or "").lower()
    if lower_name and not lower_name.endswith(".docx"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Поддерживаются только файлы Word в формате .docx",
        )
    if not data.startswith(b"PK\x03\x04"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Некорректная сигнатура файла .docx",
        )

