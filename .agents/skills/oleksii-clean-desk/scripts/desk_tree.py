"""Seal and remove only the live contents of one explicitly owned scratch tree."""

import hashlib
import os
import stat
import sys
from contextlib import ExitStack, contextmanager
from pathlib import Path


_WINDOWS = os.name == "nt"
_LINUX = sys.platform.startswith("linux")


def _identity(info):
    if not info.st_ino:
        raise ValueError("This filesystem does not provide a stable file identifier")
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Windows reparse points cannot be cleaned")
    # Windows st_dev differs between Python versions (32-bit serial before 3.12,
    # 64-bit after), so a recorded value would hide one agent's runs from another
    # interpreter. The file index is unique inside the single volume a scratch
    # tree may occupy; mounted volumes are reparse points, refused above.
    return [0 if _WINDOWS else info.st_dev, info.st_ino]


def _directory(info):
    ident = _identity(info)
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError("Expected a real directory, found a link or other entry")
    return ident


def folder_id(path: Path) -> list:
    """Get the identity of the directory entry itself, without resolving a link."""
    return _directory(os.lstat(path))


def _file(info):
    ident = _identity(info)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Only ordinary, singly-linked files can be cleaned")
    mode, changed = stat.S_IMODE(info.st_mode), info.st_ctime_ns
    if _WINDOWS:
        # A path-based stat and a handle-based stat of one unchanged file disagree
        # here: execute bits are guessed from the .exe/.bat/.cmd/.com suffix only
        # when a path is known, and st_ctime is the creation time from one call
        # but the change time from the other (Python 3.12+). Comparing them would
        # refuse every cleanup. Keep the read-only bit; content is hashed anyway.
        mode, changed = mode & 0o666, 0
    return ["file", *ident, mode, info.st_size, info.st_mtime_ns, changed]


def _protected_component(name):
    return name.rstrip(" .").casefold() == ".git" or name == ".."


def _absolute(path):
    path = Path(path).absolute()
    if path == path.parent or any(_protected_component(part) for part in path.parts):
        raise ValueError("A filesystem root, Git metadata or parent traversal is protected")
    return path


@contextmanager
def _pin_windows(path):
    """Pin a live Windows entry against replacement while traversing it by path."""
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    open_handle = kernel.CreateFileW
    open_handle.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                            wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    open_handle.restype = wintypes.HANDLE
    close_handle = kernel.CloseHandle
    close_handle.argtypes = [wintypes.HANDLE]
    close_handle.restype = wintypes.BOOL
    # READ|WRITE sharing without DELETE sharing forbids rename/unlink while pinned.
    # OPEN_REPARSE_POINT avoids opening the target of a junction or symbolic link.
    handle = open_handle(str(path), 0, 3, None, 3, 0x02000000 | 0x00200000, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield
    finally:
        close_handle(handle)


def _mount(fd, info):
    if _LINUX:
        # st_dev alone misses Linux bind mounts within the same filesystem.
        with open('/proc/self/fdinfo/{}'.format(fd), encoding='ascii') as stream:
            for line in stream:
                if line.startswith('mnt_id:'):
                    return int(line.split()[1])
        raise ValueError("Cannot verify the Linux mount identity")
    # A Windows volume mounted in a folder is a reparse point, already refused.
    return 0 if _WINDOWS else info.st_dev


class _Dir:
    def __init__(self, path, fd, info, mount):
        self.path = path
        self.fd = fd
        self.info = info
        self.mount = mount

    def stat(self, name):
        if self.fd is None:
            return os.lstat(self.path / name)
        return os.stat(name, dir_fd=self.fd, follow_symlinks=False)

    def names(self):
        return os.listdir(self.path if self.fd is None else self.fd)

    def remove(self, name, directory):
        operation = os.rmdir if directory else os.unlink
        if self.fd is not None:
            operation(name, dir_fd=self.fd)
            return
        target = self.path / name
        try:
            operation(target)
        except PermissionError:
            # Windows refuses to delete an entry that carries the read-only
            # attribute. The entry was sealed as disposable, so clear it and retry.
            info = os.lstat(target)
            _identity(info)
            if not info.st_file_attributes & stat.FILE_ATTRIBUTE_READONLY:
                raise
            os.chmod(target, stat.S_IWRITE)
            operation(target)

    def unlock(self):
        """Let the owner remove entries from a sealed directory it made read-only."""
        mode = stat.S_IMODE(self.info.st_mode)
        if self.fd is not None and mode & 0o300 != 0o300:
            os.fchmod(self.fd, mode | 0o700)


@contextmanager
def _open_dir(path, parent=None, same_mount=False):
    expected = _directory(parent.stat(path.name)) if parent else folder_id(path)
    with ExitStack() as stack:
        if _WINDOWS:
            # A volume or UNC share root itself cannot be renamed. Pin descendants.
            if parent:
                stack.enter_context(_pin_windows(path))
            fd = None
            info = os.lstat(path)
        else:
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            fd = (os.open(path.name, flags, dir_fd=parent.fd) if parent
                  else os.open(path, flags))
            stack.callback(os.close, fd)
            info = os.fstat(fd)
        if _directory(info) != expected:
            raise ValueError("Directory changed during inspection: {}".format(path))
        mount = _mount(fd, info)
        if same_mount and (mount != parent.mount or info.st_dev != parent.info.st_dev):
            raise ValueError("Refusing to cross a mounted directory: {}".format(path))
        yield _Dir(path, fd, info, mount)


@contextmanager
def _parent(path):
    # Hold the parent chain so a directory symlink substituted for any ancestor
    # can never redirect an unlink into another tree.
    with ExitStack() as stack:
        current = stack.enter_context(_open_dir(Path(path.anchor)))
        for part in path.parts[1:-1]:
            current = stack.enter_context(_open_dir(current.path / part, current))
        yield current


def _hash_file(directory, name, before):
    path = directory.path / name
    with ExitStack() as stack:
        if _WINDOWS:
            stack.enter_context(_pin_windows(path))
            if _file(os.lstat(path)) != before:
                raise ValueError("File changed before opening: {}".format(path))
            flags = os.O_RDONLY | os.O_BINARY
            fd = os.open(path, flags)
        else:
            # O_NONBLOCK also prevents a concurrent substitution with a FIFO
            # from hanging the inspection before fstat can reject it.
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            fd = os.open(name, flags, dir_fd=directory.fd)
        stream = stack.enter_context(os.fdopen(fd, 'rb'))
        actual = os.fstat(fd)
        if _file(actual) != before or _mount(fd, actual) != directory.mount:
            raise ValueError("File changed or is mounted separately: {}".format(path))
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
        if _file(os.fstat(fd)) != before or _file(directory.stat(name)) != before:
            raise ValueError("File changed while hashing: {}".format(path))
        return digest.hexdigest()


def _visit(directory, prefix, result, sealed=None):
    """Enumerate the live directory. Sealed keys are never interpreted as paths."""
    count = 0
    for name in directory.names():
        key = prefix + name
        if _protected_component(name):
            raise ValueError("Git metadata or parent traversal is protected: {}".format(key))
        info = directory.stat(name)
        if info.st_dev != directory.info.st_dev:
            raise ValueError("Refusing to cross a filesystem boundary: {}".format(key))
        is_dir = stat.S_ISDIR(info.st_mode)
        if is_dir:
            fingerprint = ["dir", *_directory(info), stat.S_IMODE(info.st_mode)]
        else:
            fingerprint = _file(info)
        if sealed is not None:
            expected = sealed.get(key)
            if not isinstance(expected, list) or (expected if is_dir else expected[:-1]) != fingerprint:
                raise ValueError("Unsealed or changed entry: {}".format(key))
        if is_dir:
            with _open_dir(directory.path / name, directory, same_mount=True) as child:
                if _directory(child.info) != fingerprint[1:3]:
                    raise ValueError("Directory identity changed: {}".format(key))
                if sealed is not None:
                    child.unlock()
                count += _visit(child, key + '/', result, sealed)
            if _directory(directory.stat(name)) != fingerprint[1:3]:
                raise ValueError("Directory was replaced: {}".format(key))
        elif sealed is None:
            fingerprint = fingerprint + [_hash_file(directory, name, fingerprint)]
        if sealed is None:
            result[key] = fingerprint
        else:
            # Direct file hashes already matched during the complete preflight.
            # Metadata/identity are rechecked here immediately before unlink.
            if not is_dir and _file(directory.stat(name)) != fingerprint:
                raise ValueError("File was replaced: {}".format(key))
            directory.remove(name, is_dir)
            count += 1
    return count


def _require_owner(actual, expected):
    if actual != expected:
        raise ValueError("Scratch directory identity differs from its recorded owner")


def inspect_tree(path: Path, identity: list) -> dict:
    path = _absolute(path)
    with _parent(path) as parent, _open_dir(path, parent, same_mount=True) as root:
        _require_owner(_directory(root.info), identity)
        result = {}
        _visit(root, '', result)
        _require_owner(_directory(parent.stat(path.name)), identity)
        return result


def clear_tree(path: Path, identity: list, sealed: dict) -> int:
    path = _absolute(path)
    if not isinstance(sealed, dict):
        raise ValueError("A sealed inventory is required")
    try:
        os.lstat(path)
    except FileNotFoundError:
        return 0
    with _parent(path) as parent:
        with _open_dir(path, parent, same_mount=True) as root:
            _require_owner(_directory(root.info), identity)
            # Validate the whole live tree before removing anything. Previously
            # removed entries may be absent when retrying an interrupted cleanup.
            current = {}
            _visit(root, '', current)
            for key, fingerprint in current.items():
                if sealed.get(key) != fingerprint:
                    raise ValueError("Unsealed or changed entry: {}".format(key))
            root.unlock()
            count = _visit(root, '', None, current)
        _require_owner(_directory(parent.stat(path.name)), identity)
        parent.remove(path.name, True)
        return count + 1
