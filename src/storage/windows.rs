//! Win32 identity, directory reservation and replacement without deleting
//! the previous journal first. All paths are checked local absolute names.
use super::{fs, io, paths, File, OpenOptions, Path};
use std::{
    ffi::c_void,
    os::windows::{
        ffi::OsStrExt,
        fs::{MetadataExt, OpenOptionsExt},
        io::AsRawHandle,
    },
};

const REPARSE: u32 = 0x400;
const OPEN_REPARSE_POINT: u32 = 0x0020_0000;
const BACKUP_SEMANTICS: u32 = 0x0200_0000;
const SHARE_READ_WRITE: u32 = 3;
const MOVEFILE_REPLACE_EXISTING: u32 = 1;
const MOVEFILE_WRITE_THROUGH: u32 = 8;

// Rust 1.85 does not yet expose file_index and number_of_links on stable.
// BY_HANDLE_FILE_INFORMATION consists of 13 consecutive DWORDs. FILETIME
// is two DWORDs, not an aligned u64.
#[derive(Default)]
#[repr(C)]
struct Information {
    attributes: u32,
    creation: [u32; 2],
    access: [u32; 2],
    written: [u32; 2],
    volume: u32,
    size: [u32; 2],
    links: u32,
    high: u32,
    low: u32,
}
const _: () = {
    assert!(std::mem::size_of::<Information>() == 52);
    assert!(std::mem::align_of::<Information>() == 4);
    assert!(std::mem::offset_of!(Information, links) == 40);
};

#[link(name = "kernel32")]
extern "system" {
    fn GetFileInformationByHandle(file: *mut c_void, info: *mut Information) -> i32;
    fn MoveFileExW(source: *const u16, destination: *const u16, flags: u32) -> i32;
}

pub(super) fn options() -> OpenOptions {
    let mut options = OpenOptions::new();
    options.custom_flags(OPEN_REPARSE_POINT);
    options
}

pub(super) fn folder(path: &Path) -> io::Result<File> {
    let file = OpenOptions::new()
        .read(true)
        .access_mode(0)
        .share_mode(SHARE_READ_WRITE)
        .custom_flags(BACKUP_SEMANTICS | OPEN_REPARSE_POINT)
        .open(path)?;
    let meta = file.metadata()?;
    if !meta.is_dir() || linked(&meta) {
        return Err(io::Error::other("dossier de journal attendu"));
    }
    Ok(file)
}

pub(super) fn linked(meta: &fs::Metadata) -> bool {
    meta.is_symlink() || meta.file_attributes() & REPARSE != 0
}

pub(super) fn identity(file: &File) -> io::Result<(u64, u64)> {
    let mut info = Information::default();
    // SAFETY: owned disk handle, aligned writable buffer of the exact ABI size.
    if unsafe { GetFileInformationByHandle(file.as_raw_handle(), &mut info) } == 0 {
        return Err(io::Error::last_os_error());
    }
    if info.attributes & REPARSE != 0 || (info.attributes & 0x10 == 0 && info.links != 1) {
        return Err(io::Error::other("fichier ou dossier lié ou remplacé"));
    }
    Ok((
        u64::from(info.volume),
        (u64::from(info.high) << 32) | u64::from(info.low),
    ))
}

pub(super) fn lock(_: &File, path: &Path) -> io::Result<Option<File>> {
    let path = path.join(paths::LOCK);
    paths::present(&path).map_err(io::Error::other)?;
    let file = options()
        .write(true)
        .create(true)
        .truncate(false)
        .share_mode(0)
        .open(path)?;
    identity(&file)?;
    if file.metadata()?.len() != 0 {
        return Err(io::Error::other("fichier de verrou occupé"));
    }
    Ok(Some(file))
}

pub(super) fn discard(_: &File, path: &Path) -> io::Result<()> {
    fs::remove_file(path)
}

fn wide(path: &Path) -> io::Result<Vec<u16>> {
    use std::path::{Component, Prefix};
    if !path.is_absolute() {
        return Err(io::Error::other("chemin absolu attendu"));
    }
    let mut units: Vec<u16> = match path.components().next() {
        Some(Component::Prefix(prefix)) => match prefix.kind() {
            Prefix::Disk(_) => r"\\?\".encode_utf16().collect(),
            Prefix::VerbatimDisk(_) => Vec::new(),
            _ => return Err(io::Error::other("disque local attendu")),
        },
        _ => return Err(io::Error::other("lecteur absent")),
    };
    units.extend(path.as_os_str().encode_wide());
    if units.len() >= 32_767 || units.contains(&0) {
        return Err(io::Error::other("nom Windows invalide"));
    }
    units.push(0);
    Ok(units)
}

pub(super) fn publish(_: &File, from: &Path, to: &Path, replace: bool) -> io::Result<()> {
    let src = wide(from)?;
    let dst = wide(to)?;
    let flags = MOVEFILE_WRITE_THROUGH
        | if replace {
            MOVEFILE_REPLACE_EXISTING
        } else {
            0
        };
    // SAFETY: both UTF-16 paths are terminated and kept alive for this
    // synchronous call. No cross-volume copy or delayed operation allowed.
    if unsafe { MoveFileExW(src.as_ptr(), dst.as_ptr(), flags) } == 0 {
        return Err(io::Error::last_os_error());
    }
    Ok(())
}
