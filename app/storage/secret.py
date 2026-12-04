"""Session files saved encrypted with Windows (DPAPI), tied to the Windows user.

Another Windows user on the same PC, or a copy of the file on another PC, can't read them. A program
running as the same user still could: that is how DPAPI works, and SECURITY.md says so.
A file saved by an older version (plain JSON) is still read, and is encrypted the first time."""
from __future__ import annotations

import ctypes
import logging
import os
from ctypes import wintypes
from pathlib import Path

log = logging.getLogger(__name__)

MAGIC = b"PTDPAPI1\n"                       # marks an encrypted file; a plain one starts with "{"
_ENTROPY = b"PlaylistTransfer session"      # an extra key: another app using DPAPI can't open these by accident
_UI_FORBIDDEN = 0x1                         # never show a Windows dialog


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> tuple[_Blob, ctypes.Array]:
    buf = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _dpapi(data: bytes, protect: bool) -> bytes:
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    src, _keep = _blob(data)
    ent, _keep_ent = _blob(_ENTROPY)
    out = _Blob()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(src), None, ctypes.byref(ent), None, None, _UI_FORBIDDEN, ctypes.byref(out))
    if not ok:
        raise OSError(ctypes.get_last_error() or "DPAPI failed")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))


def write_secret(path: Path, text: str) -> None:
    """Saves `text` encrypted. The file is replaced whole (a temporary file, then a rename): a crash
    in the middle never leaves half a session."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(MAGIC + _dpapi(text.encode("utf-8"), protect=True))
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def read_secret(path: Path) -> str | None:
    """The saved text, or None if there is no file or it can't be decrypted (copied from another PC or
    another Windows user: the service then asks to connect again; the file is left as it is)."""
    path = Path(path)
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if raw.startswith(MAGIC):
        try:
            return _dpapi(raw[len(MAGIC):], protect=False).decode("utf-8")
        except (OSError, UnicodeDecodeError):
            log.info("Could not decrypt %s (saved by another Windows user or on another PC)", path.name)
            return None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    try:
        write_secret(path, text)                # saved by an older version: encrypt it now
        log.info("Encrypted %s, saved in plain text by an older version", path.name)
    except OSError as e:
        log.info("Could not encrypt %s yet: %s", path.name, e)
    return text
