"""Reversible secret protection for ULTRON configuration stores.

Uses Windows DPAPI (``CryptProtectData`` / ``CryptUnprotectData`` via ``ctypes``
``crypt32.dll``) with a ``dpapi:v1:<base64>`` envelope so API keys stored in
local config are bound to the current Windows user account rather than kept as
bare plaintext. On non-Windows hosts or when DPAPI is explicitly unavailable,
plaintext values pass through transparently unless ``require_dpapi=True``.
"""
from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wintypes
import platform
from typing import Any, Iterable

_PREFIX = "dpapi:v1:"
_CRYPTPROTECT_UI_FORBIDDEN = 0x1


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def is_dpapi_supported() -> bool:
    """Return True when running on Windows with crypt32 DPAPI entry points."""
    if platform.system() != "Windows":
        return False
    try:
        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        return hasattr(crypt32, "CryptProtectData") and hasattr(crypt32, "CryptUnprotectData")
    except OSError:
        return False


def is_protected(value: str) -> bool:
    """Return True if *value* already carries the DPAPI envelope prefix."""
    return isinstance(value, str) and value.startswith(_PREFIX)


def _blob_from_bytes(raw: bytes) -> tuple[_DATA_BLOB, Any]:
    buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
    blob = _DATA_BLOB(len(raw), buf)
    return blob, buf


def _bytes_from_blob(blob: _DATA_BLOB) -> bytes:
    try:
        return ctypes.string_at(blob.pbData, blob.cbData)
    finally:
        if blob.pbData:
            ctypes.WinDLL("kernel32", use_last_error=False).LocalFree(blob.pbData)


def protect_secret(plaintext: str, *, require_dpapi: bool = False) -> str:
    """Encrypt *plaintext* with Windows DPAPI, returning a ``dpapi:v1:`` string."""
    if not plaintext or is_protected(plaintext):
        return plaintext
    if not is_dpapi_supported():
        if require_dpapi:
            raise RuntimeError("Windows DPAPI is not available on this host")
        return plaintext

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    raw = plaintext.encode("utf-8")
    in_blob, _buf = _blob_from_bytes(raw)
    out_blob = _DATA_BLOB()
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        err = ctypes.get_last_error()
        if require_dpapi:
            raise OSError(err, "CryptProtectData failed")
        return plaintext
    encrypted = _bytes_from_blob(out_blob)
    return _PREFIX + base64.b64encode(encrypted).decode("ascii")


def unprotect_secret(value: str) -> str:
    """Decrypt a ``dpapi:v1:`` secret, or return plaintext values unchanged."""
    if not isinstance(value, str) or not is_protected(value):
        return value
    if not is_dpapi_supported():
        raise RuntimeError("Cannot decrypt dpapi:v1 secret on non-Windows host")

    payload = base64.b64decode(value[len(_PREFIX):].encode("ascii"))
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    in_blob, _buf = _blob_from_bytes(payload)
    out_blob = _DATA_BLOB()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise OSError(ctypes.get_last_error(), "CryptUnprotectData failed")
    return _bytes_from_blob(out_blob).decode("utf-8")


def protect_mapping(
    data: dict[str, Any],
    secret_keys: Iterable[str],
    *,
    require_dpapi: bool = False,
) -> dict[str, Any]:
    """Return a shallow copy of *data* with specified non-empty keys DPAPI-protected."""
    out = dict(data)
    for key in secret_keys:
        val = out.get(key)
        if isinstance(val, str) and val and not is_protected(val):
            out[key] = protect_secret(val, require_dpapi=require_dpapi)
    return out


def unprotect_mapping(data: dict[str, Any], secret_keys: Iterable[str]) -> dict[str, Any]:
    """Return a shallow copy of *data* with specified DPAPI-protected keys decrypted."""
    out = dict(data)
    for key in secret_keys:
        val = out.get(key)
        if isinstance(val, str) and is_protected(val):
            out[key] = unprotect_secret(val)
    return out
