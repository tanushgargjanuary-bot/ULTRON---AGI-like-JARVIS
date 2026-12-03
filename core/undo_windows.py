"""Windows handle-relative undo primitives.

Uses NtCreateFile with RootDirectory for component-by-component no-reparse opens,
then SetFileInformationByHandle for delete and relative POSIX-style replacement.
Unsupported path forms and API failures are fail-closed.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
import re
from ctypes import wintypes
from pathlib import Path

if os.name == "nt":
    _KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _NTDLL = ctypes.WinDLL("ntdll")
else:
    _KERNEL32 = None
    _NTDLL = None
_HANDLE = wintypes.HANDLE
_SHARE_ALL = 0x1 | 0x2 | 0x4
_FILE_OPEN = 1
_FILE_CREATE = 2
_FILE_DIRECTORY = 0x1
_FILE_NON_DIRECTORY = 0x40
_FILE_SYNCHRONOUS = 0x20
_FILE_OPEN_REPARSE = 0x00200000
_FILE_ATTRIBUTE_NORMAL = 0x80
_FILE_ATTRIBUTE_DIRECTORY = 0x10
_FILE_ATTRIBUTE_REPARSE = 0x400
_FILE_LIST_DIRECTORY = 0x1
_FILE_ADD_FILE = 0x2
_FILE_TRAVERSE = 0x20
_FILE_READ_DATA = 0x1
_FILE_WRITE_DATA = 0x2
_FILE_READ_ATTRIBUTES = 0x80
_DELETE = 0x10000
_SYNCHRONIZE = 0x100000
_FILE_DISPOSITION_INFO = 4
_FILE_RENAME_INFO = 3
_FILE_RENAME_INFO_EX = 22
_FILE_RENAME_REPLACE = 0x1
_FILE_RENAME_POSIX = 0x2
_OBJ_CASE_INSENSITIVE = 0x40


class _UnicodeString(ctypes.Structure):
    _fields_ = [
        ("Length", wintypes.USHORT),
        ("MaximumLength", wintypes.USHORT),
        ("Buffer", wintypes.LPWSTR),
    ]


class _ObjectAttributes(ctypes.Structure):
    _fields_ = [
        ("Length", wintypes.ULONG),
        ("RootDirectory", _HANDLE),
        ("ObjectName", ctypes.POINTER(_UnicodeString)),
        ("Attributes", wintypes.ULONG),
        ("SecurityDescriptor", wintypes.LPVOID),
        ("SecurityQualityOfService", wintypes.LPVOID),
    ]


class _IoStatusBlock(ctypes.Structure):
    _fields_ = [("Status", ctypes.c_void_p), ("Information", ctypes.c_size_t)]


class _FileTime(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


class _ByHandleFileInformation(ctypes.Structure):
    _fields_ = [
        ("dwFileAttributes", wintypes.DWORD),
        ("ftCreationTime", _FileTime),
        ("ftLastAccessTime", _FileTime),
        ("ftLastWriteTime", _FileTime),
        ("dwVolumeSerialNumber", wintypes.DWORD),
        ("nFileSizeHigh", wintypes.DWORD),
        ("nFileSizeLow", wintypes.DWORD),
        ("nNumberOfLinks", wintypes.DWORD),
        ("nFileIndexHigh", wintypes.DWORD),
        ("nFileIndexLow", wintypes.DWORD),
    ]


class _DispositionInfo(ctypes.Structure):
    _fields_ = [("DeleteFile", wintypes.BOOL)]


class _RenameInfo(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("ReplaceIfExists", ctypes.c_ubyte),
        ("RootDirectory", _HANDLE),
        ("FileNameLength", wintypes.DWORD),
        ("FileName", wintypes.WCHAR * 1),
    ]


if os.name == "nt":
    _NTDLL.NtCreateFile.argtypes = [
        ctypes.POINTER(_HANDLE), wintypes.DWORD,
        ctypes.POINTER(_ObjectAttributes), ctypes.POINTER(_IoStatusBlock),
        ctypes.c_void_p, wintypes.ULONG, wintypes.ULONG, wintypes.ULONG,
        wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG,
    ]
    _NTDLL.NtCreateFile.restype = ctypes.c_long
    _NTDLL.RtlNtStatusToDosError.argtypes = [ctypes.c_long]
    _NTDLL.RtlNtStatusToDosError.restype = wintypes.ULONG
    _KERNEL32.CloseHandle.argtypes = [_HANDLE]
    _KERNEL32.CloseHandle.restype = wintypes.BOOL
    _KERNEL32.GetFileInformationByHandle.argtypes = [
        _HANDLE, ctypes.POINTER(_ByHandleFileInformation)
    ]
    _KERNEL32.GetFileInformationByHandle.restype = wintypes.BOOL
    _KERNEL32.ReadFile.argtypes = [
        _HANDLE, wintypes.LPVOID, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
    ]
    _KERNEL32.ReadFile.restype = wintypes.BOOL
    _KERNEL32.WriteFile.argtypes = [
        _HANDLE, wintypes.LPCVOID, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
    ]
    _KERNEL32.WriteFile.restype = wintypes.BOOL
    _KERNEL32.FlushFileBuffers.argtypes = [_HANDLE]
    _KERNEL32.FlushFileBuffers.restype = wintypes.BOOL
    _KERNEL32.SetFileInformationByHandle.argtypes = [
        _HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
    ]
    _KERNEL32.SetFileInformationByHandle.restype = wintypes.BOOL


def _win_error() -> OSError:
    return ctypes.WinError(ctypes.get_last_error())


def _nt_error(status: int) -> OSError:
    code = int(_NTDLL.RtlNtStatusToDosError(status))
    return OSError(code, f"NtCreateFile failed with NTSTATUS 0x{status & 0xffffffff:08x}")


def _open_relative(root: _HANDLE | None, name: str, access: int,
                   share: int, disposition: int, options: int) -> _HANDLE:
    buffer = ctypes.create_unicode_buffer(name)
    text = _UnicodeString(len(name) * 2, (len(name) + 1) * 2,
                          ctypes.cast(buffer, wintypes.LPWSTR))
    attributes = _ObjectAttributes(
        ctypes.sizeof(_ObjectAttributes), root, ctypes.pointer(text),
        _OBJ_CASE_INSENSITIVE, None, None,
    )
    status_block = _IoStatusBlock()
    handle = _HANDLE()
    status = _NTDLL.NtCreateFile(
        ctypes.byref(handle), access, ctypes.byref(attributes),
        ctypes.byref(status_block), None, _FILE_ATTRIBUTE_NORMAL,
        share, disposition, options, None, 0,
    )
    if status < 0:
        raise _nt_error(status)
    return handle


def _close(handle: _HANDLE | None) -> None:
    if handle and handle != _HANDLE(-1).value:
        _KERNEL32.CloseHandle(handle)


def _info(handle: _HANDLE) -> _ByHandleFileInformation:
    info = _ByHandleFileInformation()
    if not _KERNEL32.GetFileInformationByHandle(handle, ctypes.byref(info)):
        raise _win_error()
    return info


def _file_id(info: _ByHandleFileInformation) -> tuple[int, int]:
    index = (int(info.nFileIndexHigh) << 32) | int(info.nFileIndexLow)
    return int(info.dwVolumeSerialNumber), index


def _open_parent_with_access(path: Path, access: int) -> _HANDLE:
    if os.name != "nt":
        raise OSError("Windows handle-relative undo is unavailable on this platform")
    absolute = Path(os.path.abspath(os.fspath(path)))
    drive, _ = os.path.splitdrive(os.fspath(absolute))
    if not re.fullmatch(r"[A-Za-z]:", drive):
        raise OSError("race-safe undo supports local drive paths only; UNC/device paths are refused")
    root_name = "\\??\\" + absolute.anchor
    options = _FILE_DIRECTORY | _FILE_OPEN_REPARSE | _FILE_SYNCHRONOUS
    current = _open_relative(None, root_name, access, _SHARE_ALL, _FILE_OPEN, options)
    try:
        _require_directory(current)
        for component in absolute.parent.parts[1:]:
            child = _open_relative(current, component, access, _SHARE_ALL, _FILE_OPEN, options)
            try:
                _require_directory(child)
            except Exception:
                _close(child)
                raise
            _close(current)
            current = child
        return current
    except Exception:
        _close(current)
        raise


def _open_parent(path: Path) -> _HANDLE:
    access = _FILE_LIST_DIRECTORY | _FILE_ADD_FILE | _FILE_TRAVERSE | _FILE_READ_ATTRIBUTES | _SYNCHRONIZE
    return _open_parent_with_access(path, access)


def _open_parent_for_rename(path: Path) -> _HANDLE:
    # FILE_RENAME_INFO_EX resolves the relative destination through this
    # directory handle. Windows requires FILE_ADD_FILE on that handle to
    # create the destination directory entry; TRAVERSE alone is insufficient.
    access = _FILE_ADD_FILE | _FILE_TRAVERSE | _FILE_READ_ATTRIBUTES | _SYNCHRONIZE
    return _open_parent_with_access(path, access)


def _require_directory(handle: _HANDLE) -> None:
    info = _info(handle)
    if not info.dwFileAttributes & _FILE_ATTRIBUTE_DIRECTORY:
        raise OSError("path component is not a directory")
    if info.dwFileAttributes & _FILE_ATTRIBUTE_REPARSE:
        raise OSError("refusing reparse-point directory component")


def _open_target(parent: _HANDLE, name: str, *, share: int,
                 access: int | None = None) -> tuple[_HANDLE, tuple[int, int, int], int]:
    if access is None:
        access = _FILE_READ_DATA | _FILE_READ_ATTRIBUTES | _SYNCHRONIZE
    options = _FILE_NON_DIRECTORY | _FILE_OPEN_REPARSE | _FILE_SYNCHRONOUS
    handle = _open_relative(parent, name, access, share, _FILE_OPEN, options)
    info = _info(handle)
    if info.dwFileAttributes & (_FILE_ATTRIBUTE_DIRECTORY | _FILE_ATTRIBUTE_REPARSE):
        _close(handle)
        raise OSError("refusing directory or reparse-point target")
    identity = (*_file_id(info), int(info.dwFileAttributes))
    size = (int(info.nFileSizeHigh) << 32) | int(info.nFileSizeLow)
    return handle, identity, size


def _read_chunks(handle: _HANDLE):
    while True:
        buffer = ctypes.create_string_buffer(65536)
        count = wintypes.DWORD()
        if not _KERNEL32.ReadFile(handle, buffer, len(buffer), ctypes.byref(count), None):
            raise _win_error()
        if not count.value:
            return
        yield buffer.raw[:count.value]


def _fingerprint_handle(handle: _HANDLE, size: int) -> tuple[int, str]:
    digest = hashlib.sha256()
    read = 0
    for chunk in _read_chunks(handle):
        digest.update(chunk)
        read += len(chunk)
    if read != size:
        raise OSError("file size changed while fingerprinting")
    return read, digest.hexdigest()


def _write_all(handle: _HANDLE, content: bytes) -> None:
    buffer = ctypes.create_string_buffer(content)
    count = wintypes.DWORD()
    if not _KERNEL32.WriteFile(handle, buffer, len(content), ctypes.byref(count), None):
        raise _win_error()
    if count.value != len(content):
        raise OSError("short write while restoring file")
    if not _KERNEL32.FlushFileBuffers(handle):
        raise _win_error()


def _delete_handle(handle: _HANDLE) -> None:
    info = _DispositionInfo(True)
    if not _KERNEL32.SetFileInformationByHandle(
        handle, _FILE_DISPOSITION_INFO, ctypes.byref(info), ctypes.sizeof(info)
    ):
        raise _win_error()


def _rename_relative(source: _HANDLE, parent: _HANDLE, name: str) -> None:
    encoded = name.encode("utf-16-le")
    # FILE_RENAME_INFO has a one-WCHAR tail member and alignment padding.
    # Allocate through the actual filename end, but never below the fixed header.
    # Using sizeof(struct) + filename bytes double-counts the tail/padding.
    size = max(ctypes.sizeof(_RenameInfo), _RenameInfo.FileName.offset + len(encoded))
    buffer = ctypes.create_string_buffer(size)
    info = ctypes.cast(buffer, ctypes.POINTER(_RenameInfo)).contents
    info.Flags = _FILE_RENAME_REPLACE | _FILE_RENAME_POSIX
    info.RootDirectory = parent
    info.FileNameLength = len(encoded)
    ctypes.memmove(ctypes.addressof(buffer) + _RenameInfo.FileName.offset,
                   encoded, len(encoded))
    if _KERNEL32.SetFileInformationByHandle(
        source, _FILE_RENAME_INFO_EX, ctypes.cast(buffer, wintypes.LPVOID), size
    ):
        return

    error = _win_error()
    # FileRenameInfoEx (including POSIX semantics) is not accepted by every
    # Windows filesystem/provider. Match the compatibility strategy used by
    # Rust's Windows stdlib: retry the legacy class on ERROR_INVALID_PARAMETER.
    # The fallback still supplies RootDirectory, so destination resolution
    # remains relative to the pinned directory handle; it never uses a path.
    if getattr(error, "winerror", None) == 87:
        info.Flags = _FILE_RENAME_REPLACE
        if _KERNEL32.SetFileInformationByHandle(
            source, _FILE_RENAME_INFO, ctypes.cast(buffer, wintypes.LPVOID), size
        ):
            return
        legacy_error = _win_error()
        raise OSError(
            legacy_error.errno,
            f"SetFileInformationByHandle(FileRenameInfo) fallback failed: {legacy_error}",
        ) from legacy_error
    raise OSError(
        error.errno,
        f"SetFileInformationByHandle(FileRenameInfoEx) failed: {error}",
    ) from error


def parent_identity(path: Path) -> tuple[int, int]:
    parent = _open_parent(path)
    try:
        return _file_id(_info(parent))
    finally:
        _close(parent)


def capture_path_identity(path: Path) -> tuple[tuple[int, int], tuple[int, int, int]]:
    parent = _open_parent(path)
    target = None
    try:
        parent_id = _file_id(_info(parent))
        target, identity, _ = _open_target(parent, path.name, share=_SHARE_ALL)
        return parent_id, identity
    finally:
        _close(target)
        _close(parent)


def fingerprint_path(path: Path) -> tuple[int, str]:
    parent = _open_parent(path)
    target = None
    try:
        target, _identity, size = _open_target(parent, path.name, share=_SHARE_ALL)
        return _fingerprint_handle(target, size)
    finally:
        _close(target)
        _close(parent)


def snapshot_file(path: Path, max_bytes: int) -> tuple[bool, bytes | None]:
    try:
        parent = _open_parent(path)
    except FileNotFoundError:
        return True, None
    target = None
    try:
        target, _identity, size = _open_target(parent, path.name, share=_SHARE_ALL)
        if size > max_bytes:
            return False, None
        content = b"".join(_read_chunks(target))
        if len(content) != size:
            return False, None
        return True, content
    except FileNotFoundError:
        return True, None
    except OSError:
        return False, None
    finally:
        _close(target)
        _close(parent)


def undo_file_write(path: Path, parent_before: tuple[int, int],
                    target_identity: tuple[int, int, int],
                    expected_after: tuple[int, str] | None,
                    before: bytes | None, verify_unchanged: bool) -> str:
    from core.undo import _before_destructive

    parent = _open_parent(path)
    target = None
    temporary = None
    rename_parent = None
    renamed = False
    try:
        if _file_id(_info(parent)) != parent_before:
            return f"Parent directory for '{path.name}' changed; left untouched."
        target, identity, size = _open_target(
            parent, path.name, share=0x1 | 0x4,
            access=_FILE_READ_DATA | _FILE_READ_ATTRIBUTES | _DELETE | _SYNCHRONIZE,
        )
        if identity != target_identity:
            return f"'{path.name}' was replaced; left untouched."
        if verify_unchanged and expected_after is not None:
            if _fingerprint_handle(target, size) != expected_after:
                return f"'{path.name}' changed after it was written; left untouched."
        if before is None:
            _before_destructive(path, "unlink")
            _delete_handle(target)
            return f"Removed '{path.name}'."
        temporary_name = f".{path.name}.undo-{os.urandom(8).hex()}"
        access = _FILE_WRITE_DATA | _FILE_READ_ATTRIBUTES | _DELETE | _SYNCHRONIZE
        options = _FILE_NON_DIRECTORY | _FILE_OPEN_REPARSE | _FILE_SYNCHRONOUS
        temporary = _open_relative(parent, temporary_name, access, 0, _FILE_CREATE, options)
        _write_all(temporary, before)
        rename_parent = _open_parent_for_rename(path)
        if _file_id(_info(rename_parent)) != parent_before:
            return f"Parent directory for '{path.name}' changed; left untouched."
        _before_destructive(path, "replace")
        _rename_relative(temporary, rename_parent, path.name)
        renamed = True
        return f"Restored the previous contents of '{path.name}'."
    finally:
        if temporary is not None and not renamed:
            _delete_handle(temporary)
        _close(temporary)
        _close(rename_parent)
        _close(target)
        _close(parent)
