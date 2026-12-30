//! Unix publication is anchored to the locked directory, never to a file
//! inode that gets replaced. Only single-component names reach renameat.
use super::{fs, io, File, OpenOptions, Path};
use std::{
    ffi::CString,
    os::{
        fd::AsRawFd,
        raw::{c_char, c_int},
        unix::{
            ffi::OsStrExt,
            fs::{MetadataExt, OpenOptionsExt},
        },
    },
};

extern "C" {
    fn flock(fd: c_int, operation: c_int) -> c_int;
    fn renameat(from_fd: c_int, from: *const c_char, to_fd: c_int, to: *const c_char) -> c_int;
    fn unlinkat(dir_fd: c_int, name: *const c_char, flags: c_int) -> c_int;
}

pub(super) fn options() -> OpenOptions {
    let mut options = OpenOptions::new();
    options.mode(0o600);
    // Do not follow a substituted leaf, wait on a FIFO or acquire a tty.
    #[cfg(target_os = "macos")]
    options.custom_flags(0x100 | 0x4 | 0x20000);
    #[cfg(all(
        target_os = "linux",
        any(target_arch = "x86", target_arch = "x86_64", target_arch = "riscv64")
    ))]
    options.custom_flags(0x20000 | 0x800 | 0x100);
    #[cfg(all(target_os = "linux", any(target_arch = "arm", target_arch = "aarch64")))]
    options.custom_flags(0x8000 | 0x800 | 0x100);
    options
}

pub(super) fn folder(path: &Path) -> io::Result<File> {
    let file = options().read(true).open(path)?;
    if !file.metadata()?.is_dir() {
        return Err(io::Error::other("dossier de journal attendu"));
    }
    Ok(file)
}

pub(super) fn lock(dir: &File, _: &Path) -> io::Result<Option<File>> {
    const LOCK_EX: c_int = 2;
    const LOCK_NB: c_int = 4;
    // SAFETY: the descriptor is owned by dir throughout the call.
    if unsafe { flock(dir.as_raw_fd(), LOCK_EX | LOCK_NB) } != 0 {
        return Err(io::Error::last_os_error());
    }
    Ok(None)
}

pub(super) fn linked(meta: &fs::Metadata) -> bool {
    meta.is_symlink() || (meta.is_file() && meta.nlink() != 1)
}

pub(super) fn identity(file: &File) -> io::Result<(u64, u64)> {
    let meta = file.metadata()?;
    if linked(&meta) || !(meta.is_file() || meta.is_dir()) {
        return Err(io::Error::other("fichier ou dossier lié ou remplacé"));
    }
    Ok((meta.dev(), meta.ino()))
}

fn name(path: &Path) -> io::Result<CString> {
    let leaf = path
        .file_name()
        .ok_or_else(|| io::Error::other("nom de fichier absent"))?;
    Ok(CString::new(leaf.as_bytes())?)
}

pub(super) fn discard(dir: &File, path: &Path) -> io::Result<()> {
    let name = name(path)?;
    // SAFETY: owned directory, valid NUL-terminated basename, files only.
    if unsafe { unlinkat(dir.as_raw_fd(), name.as_ptr(), 0) } == 0 {
        Ok(())
    } else {
        Err(io::Error::last_os_error())
    }
}

#[cfg(target_os = "macos")]
fn exclusive(fd: c_int, src: &CString, dst: &CString) -> io::Result<()> {
    extern "C" {
        fn renameatx_np(
            from_fd: c_int,
            from: *const c_char,
            to_fd: c_int,
            to: *const c_char,
            flags: u32,
        ) -> c_int;
    }
    const RENAME_EXCL: u32 = 4;
    // SAFETY: same live directory, both C strings are valid through the call.
    if unsafe { renameatx_np(fd, src.as_ptr(), fd, dst.as_ptr(), RENAME_EXCL) } == 0 {
        return Ok(());
    }
    let error = io::Error::last_os_error();
    match error.raw_os_error() {
        Some(45 | 102) => Err(io::ErrorKind::Unsupported.into()), // exFAT
        _ => Err(error),
    }
}

#[cfg(all(
    target_os = "linux",
    any(
        target_arch = "x86_64",
        target_arch = "x86",
        target_arch = "aarch64",
        target_arch = "arm",
        target_arch = "riscv64"
    )
))]
fn exclusive(fd: c_int, src: &CString, dst: &CString) -> io::Result<()> {
    use std::os::raw::c_long;
    // musl does not expose the glibc renameat2 wrapper. These syscall
    // numbers come from the Linux UAPI tables for each supported ABI.
    #[cfg(target_arch = "x86_64")]
    const NUMBER: c_long = 316;
    #[cfg(target_arch = "x86")]
    const NUMBER: c_long = 353;
    #[cfg(target_arch = "arm")]
    const NUMBER: c_long = 382;
    #[cfg(any(target_arch = "aarch64", target_arch = "riscv64"))]
    const NUMBER: c_long = 276;
    const RENAME_NOREPLACE: c_long = 1;
    extern "C" {
        fn syscall(number: c_long, ...) -> c_long;
    }
    let fd = fd as c_long;
    // SAFETY: syscall receives the documented syscall number, two live
    // fds, two NUL-terminated single components and a word-sized flag.
    if unsafe { syscall(NUMBER, fd, src.as_ptr(), fd, dst.as_ptr(), RENAME_NOREPLACE) } == 0 {
        return Ok(());
    }
    let error = io::Error::last_os_error();
    match error.raw_os_error() {
        Some(22 | 38 | 95) => Err(io::ErrorKind::Unsupported.into()),
        _ => Err(error),
    }
}

#[cfg(not(any(
    target_os = "macos",
    all(
        target_os = "linux",
        any(
            target_arch = "x86_64",
            target_arch = "x86",
            target_arch = "aarch64",
            target_arch = "arm",
            target_arch = "riscv64"
        )
    )
)))]
fn exclusive(_: c_int, _: &CString, _: &CString) -> io::Result<()> {
    Err(io::ErrorKind::Unsupported.into())
}

pub(super) fn publish(dir: &File, from: &Path, to: &Path, replace: bool) -> io::Result<()> {
    let fd = dir.as_raw_fd();
    let src = name(from)?;
    let dst = name(to)?;
    if !replace {
        match exclusive(fd, &src, &dst) {
            Err(e) if e.kind() == io::ErrorKind::Unsupported => (),
            result => return result,
        }
        // Some removable filesystems provide neither exclusive rename nor
        // hard links. Keep the directory lock and recheck at the last moment.
        match fs::symlink_metadata(to) {
            Err(e) if e.kind() == io::ErrorKind::NotFound => (),
            Err(e) => return Err(e),
            Ok(_) => return Err(io::ErrorKind::AlreadyExists.into()),
        }
    }
    // SAFETY: same locked directory and two live, NUL-terminated basenames.
    if unsafe { renameat(fd, src.as_ptr(), fd, dst.as_ptr()) } == 0 {
        Ok(())
    } else {
        Err(io::Error::last_os_error())
    }
}
