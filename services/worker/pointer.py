import os
from pathlib import Path


def sync(path):
    if os.name == "nt" and path.is_dir():
        return
    fd = os.open(path, os.O_RDWR if os.name == "nt" else os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def replace_link(src: Path, dest: Path):
    if os.name != "nt" or not dest.is_symlink():
        os.replace(src, dest)
        return
    # MoveFileEx refuses directory reparse points. Use one NTFS rename,
    # with FILE_RENAME_REPLACE_IF_EXISTS | FILE_RENAME_POSIX_SEMANTICS.
    import ctypes as c
    from ctypes import wintypes as w

    k = c.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = w.HANDLE
    k.CreateFileW.argtypes = [
        w.LPCWSTR,
        w.DWORD,
        w.DWORD,
        c.c_void_p,
        w.DWORD,
        w.DWORD,
        w.HANDLE,
    ]
    k.SetFileInformationByHandle.argtypes = [w.HANDLE, w.DWORD, c.c_void_p, w.DWORD]
    k.CloseHandle.argtypes = [w.HANDLE]
    p = str(dest)
    size = len(p.encode("utf-16-le"))

    class Info(c.Structure):
        _fields_ = [
            ("flags", w.DWORD),
            ("root", w.HANDLE),
            ("length", w.DWORD),
            ("path", w.WCHAR * (size // 2 + 1)),
        ]

    info = Info(3, None, size, p)
    h = k.CreateFileW(str(src), 65536, 7, None, 3, 0x2200000, None)
    if h == w.HANDLE(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        if not k.SetFileInformationByHandle(h, 22, c.byref(info), c.sizeof(info)):
            raise c.WinError(c.get_last_error())
    finally:
        k.CloseHandle(h)


def switch(root, target):
    temp = root / "current.next"
    if temp.is_symlink():
        temp.unlink()
    temp.symlink_to(target, target_is_directory=True)
    try:
        replace_link(temp, root / "current")
        sync(root)
    finally:
        if temp.is_symlink():
            temp.unlink()
