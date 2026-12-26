"""Errors and warnings as codes + parameters, so the page can show them in the visitor's language.

The server never builds user-facing sentences in one language: it raises ``CodedError("quota_matches", max=30)``
and the browser renders ``err.quota_matches`` from its own dictionaries. ``MESSAGES`` holds the English text that
accompanies every error as a fallback (API users, logs, unknown codes).
"""
from __future__ import annotations

MESSAGES = {
    "no_saves": "No save files (.GM1 ...) found",
    "none_parsed": "None of the files could be parsed. {detail}",
    "folder_not_found": "Folder not found: {path}",
    "zip_too_big": "The archive is too large after unpacking",
    "too_many_files": "Too many files: at most {max} files",
    "local_paths_disabled": "Reading local paths is disabled on this server",
    "file_too_big": "{name}: the file is larger than {mb} MB",
    "request_too_big": "Too much data in one request",
    "bad_manifest": "Invalid file list",
    "manifest_empty": "The folder has no save files (.GM1 ...)",
    "session_too_big": "The folder is too big for watching in the browser",
    "need_login": "Sign in with Google first",
    "csrf": "The request-protection header is missing",
    "google_failed": "Could not confirm the Google sign-in",
    "account_not_allowed": "This account is not allowed",
    "match_not_found": "Match not found",
    "bad_title": "A title is required",
    "stamp_missing": "No proof of analysis: analyse the match again",
    "stamp_invalid": "The proof of analysis did not verify",
    "stamp_stale": "The analysis is older than two days: analyse the match again",
    "quota_matches": "Limit reached: {max} matches in the cabinet",
    "quota_bytes": "The cabinet is full: delete old matches",
    "match_corrupt": "The saved match is damaged: {detail}",
    "h3a_not_file": "This is not an .h3a file",
    "h3a_version": "Unsupported format version ({version})",
    "h3a_header": "Damaged header",
    "h3a_meta": "Damaged metadata",
    "h3a_too_big": "The file is too large",
    "h3a_checksum": "The file is damaged (checksum)",
    "h3a_compression": "The file is damaged (compression)",
    "h3a_unpacked_big": "The unpacked data is too large",
    "h3a_data": "The file is damaged (data)",
    "h3a_structure": "Invalid match structure",
    "h3a_no_data": "The file contains no match data",
    "h3a_too_many": "Too much data",
    "h3a_pack_big": "The match is too large to save",
}


class CodedError(ValueError):
    """An error the page can translate: ``code`` selects the text, ``args`` fill it in."""

    def __init__(self, code: str, **args):
        self.code, self.params = code, args
        super().__init__(self.message)

    @property
    def message(self) -> str:
        template = MESSAGES.get(self.code, self.code)
        try:
            return template.format(**self.params)
        except (KeyError, IndexError):
            return template

    def detail(self) -> dict:
        return {"code": self.code, "args": self.params, "message": self.message}


def warning(code: str, **args) -> dict:
    """A non-fatal remark about the input (shown in the page's notes)."""
    return {"code": code, "args": args}


def fail(status: int, code: str, **args):
    """An ``HTTPException`` whose ``detail`` is ``{"code", "args", "message"}`` (message in English)."""
    from fastapi import HTTPException

    return HTTPException(status, CodedError(code, **args).detail())
