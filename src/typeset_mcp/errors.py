from __future__ import annotations


class TypesetError(Exception):
    """Domain error carrying a stable machine-readable code.

    Codes surfacing to agents: FILE_NOT_FOUND, ENCODING_NOT_UTF8,
    PATH_OUTSIDE_ROOT, VALIDATION_FAILED, CONVERT_FAILED, COMPILE_FAILED,
    PUBLISH_TARGET_EXISTS, FINGERPRINT_MISMATCH, GUIDE_NOT_FOUND.
    """

    def __init__(self, code: str, message: str, details: dict | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details
