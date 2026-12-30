//! Verified same-directory replacement for local show journals. All calls
//! that touch the disk belong to the editor or a passive writer, not render.
use crate::session::Session;
use std::{
    fs::{self, File, OpenOptions},
    io::{self, Read, Write},
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};

mod paths;
mod review;
pub use review::LoadReview;
#[cfg(unix)]
#[path = "storage/unix.rs"]
mod platform;
#[cfg(windows)]
#[path = "storage/windows.rs"]
mod platform;
pub mod show_copy;
#[cfg(test)]
mod tests;

type Result<T> = std::result::Result<T, String>;
/// Local files include their complete v1/v2 envelope. Wire limits are smaller.
pub const MAX_BYTES: usize = 128 * 1024 * 1024;
const V1: &str = "LANTERNE 1\n";
const V2: &str = "LANTERNE 2 CRC32 ";
const HEADER_GROWTH: usize = V2.len() + 8 + 1 - V1.len();
pub(crate) const MAX_PLAIN_BYTES: usize = MAX_BYTES - HEADER_GROWTH;
static NEXT: AtomicU64 = AtomicU64::new(0);

fn crc32(data: &[u8]) -> u32 {
    const TABLE: [u32; 256] = {
        let mut table = [0u32; 256];
        let mut i = 0;
        while i < table.len() {
            let mut crc = i as u32;
            let mut bit = 0;
            while bit < 8 {
                crc = (crc >> 1) ^ (0u32.wrapping_sub(crc & 1) & 0xedb88320);
                bit += 1;
            }
            table[i] = crc;
            i += 1;
        }
        table
    };
    let mut crc = u32::MAX;
    for &b in data {
        crc = (crc >> 8) ^ TABLE[usize::from((crc as u8) ^ b)];
    }
    !crc
}

pub fn pack(text: &str) -> Result<String> {
    let body = text.strip_prefix(V1).ok_or("journal v1 attendu")?;
    Ok(format!("{V2}{:08X}\n{body}", crc32(text.as_bytes())))
}

/// Validate the envelope before Session::decode validates the commands.
pub fn unpack(data: &str) -> Result<String> {
    unpack_text(data).map(std::borrow::Cow::into_owned)
}

pub(crate) fn unpack_text(data: &str) -> Result<std::borrow::Cow<'_, str>> {
    if data.starts_with(V1) {
        return Ok(std::borrow::Cow::Borrowed(data));
    }
    let (header, body) = data.split_once('\n').ok_or("en-tête absent")?;
    let expected = header.strip_prefix(V2).ok_or("version inconnue")?;
    let text = format!("{V1}{body}");
    if expected != format!("{:08X}", crc32(text.as_bytes())) {
        return Err("contrôle CRC32 du spectacle incorrect".into());
    }
    Ok(std::borrow::Cow::Owned(text))
}

fn directory(path: &Path) -> &Path {
    path.parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."))
}

fn suffix(path: &Path, tail: &str) -> PathBuf {
    let mut result = path.as_os_str().to_owned();
    result.push(tail);
    PathBuf::from(result)
}

fn unique(path: &Path, kind: &str) -> PathBuf {
    let id = NEXT.fetch_add(1, Ordering::Relaxed);
    suffix(path, &format!(".{}.{id}.{kind}", std::process::id()))
}

fn disk<T>(result: io::Result<T>) -> Result<T> {
    result.map_err(|e| e.to_string())
}

// All fault points, including the mid-write split, are absent in production.
macro_rules! incident {
    ($role:expr, $step:ident, $path:expr) => {
        #[cfg(test)]
        tests::point($role, stringify!($step), $path)?;
    };
}

struct Writer {
    root: PathBuf,
    dir: File,
    _lock: Option<File>,
}

impl Writer {
    fn open(path: &Path) -> Result<Self> {
        let root = directory(path).to_owned();
        let dir = disk(platform::folder(&root))?;
        let lock = platform::lock(&dir, &root)
            .map_err(|e| format!("verrou de sauvegarde indisponible ({e})"))?;
        let guard = Self {
            root,
            dir,
            _lock: lock,
        };
        guard.check()?;
        Ok(guard)
    }

    fn check(&self) -> Result<()> {
        paths::parents(&self.root)?;
        let here = disk(platform::folder(&self.root))?;
        if disk(platform::identity(&self.dir))? != disk(platform::identity(&here))? {
            return Err("dossier de journal remplacé".into());
        }
        Ok(())
    }

    fn sync(&self) -> Result<()> {
        #[cfg(unix)]
        self.dir
            .sync_all()
            .map_err(|e| format!("synchronisation du dossier incertaine ({e})"))?;
        self.check()
    }
}

type Identity = (u64, u64);
const CHANGED: &str = "journal modifié pendant l’opération";
pub(crate) const TOO_LARGE: &str = "journal local supérieur à 128 Mio";

fn bounded_size(len: u64, growth: usize) -> Result<()> {
    if len > (MAX_BYTES - growth) as u64 {
        return Err(TOO_LARGE.into());
    }
    Ok(())
}

fn read_bytes(reader: impl Read, len: u64) -> Result<Vec<u8>> {
    bounded_size(len, 0)?;
    let mut bytes = Vec::new();
    bytes
        .try_reserve_exact(len as usize + 1)
        .map_err(|_| "mémoire insuffisante pour le journal")?;
    disk(reader.take(len + 1).read_to_end(&mut bytes))?;
    if bytes.len() as u64 != len {
        return Err(CHANGED.into());
    }
    Ok(bytes)
}

fn open_regular(path: &Path) -> Result<(File, Identity)> {
    if !paths::present(path)? {
        return Err("journal absent".into());
    }
    let file = disk(platform::options().read(true).open(path))?;
    let meta = disk(file.metadata())?;
    if !meta.is_file() || platform::linked(&meta) {
        return Err("fichier ordinaire non lié attendu".into());
    }
    let identity = disk(platform::identity(&file))?;
    Ok((file, identity))
}

fn verify(path: &Path, id: Option<Identity>, expected: &[u8]) -> Result<()> {
    let (mut file, current) = open_regular(path)?;
    if id.is_some_and(|old| old != current) || disk(file.metadata())?.len() != expected.len() as u64
    {
        return Err(CHANGED.into());
    }
    let mut buf = [0; 32 * 1024];
    for chunk in expected.chunks(buf.len()) {
        disk(file.read_exact(&mut buf[..chunk.len()]))?;
        if &buf[..chunk.len()] != chunk {
            return Err(CHANGED.into());
        }
    }
    if disk(file.read(&mut buf[..1]))? != 0
        || disk(platform::identity(&file))? != current
        || open_regular(path)?.1 != current
    {
        return Err(CHANGED.into());
    }
    Ok(())
}

struct Snapshot {
    path: PathBuf,
    id: Identity,
    bytes: Vec<u8>,
}

impl Snapshot {
    fn load(path: &Path) -> Result<Option<Self>> {
        if !paths::present(path)? {
            return Ok(None);
        }
        let (file, id) = open_regular(path)?;
        let len = disk(file.metadata())?.len();
        let bytes = read_bytes(&file, len)?;
        if disk(platform::identity(&file))? != id {
            return Err(CHANGED.into());
        }
        Ok(Some(Self {
            path: path.to_owned(),
            id,
            bytes,
        }))
    }

    fn check(&self) -> Result<()> {
        verify(&self.path, Some(self.id), &self.bytes)
    }

    fn decode(&self, label: &str) -> Result<Session> {
        let raw = std::str::from_utf8(&self.bytes)
            .map_err(|_| format!("{label} invalide, octets préservés (UTF-8)"))?;
        Session::decode(raw).map_err(|e| format!("{label} invalide, octets préservés ({e})"))
    }
}

/// Read a bounded, regular, unaliased local file. The caller still decodes
/// its envelope and commands. Backup and preserved journals may be read.
pub fn read(path: &Path) -> Result<String> {
    let path = paths::resolve(path, false)?;
    let snapshot = Snapshot::load(&path)?.ok_or("journal absent")?;
    String::from_utf8(snapshot.bytes).map_err(|_| "journal non UTF-8".into())
}

fn absent(path: &Path) -> Result<()> {
    if paths::present(path)? {
        Err("destination déjà occupée".into())
    } else {
        Ok(())
    }
}

// An intervening write can retain the same name, identity and length.
// Compare the modification stamp on every target, plus the Unix status
// change stamp when available. Neither is a substitute for checking bytes.
fn unchanged_stamp(first: &fs::Metadata, last: &fs::Metadata) -> Result<bool> {
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        if (first.ctime(), first.ctime_nsec()) != (last.ctime(), last.ctime_nsec()) {
            return Ok(false);
        }
    }
    Ok(disk(first.modified())? == disk(last.modified())?)
}

struct Stage<'a> {
    lock: &'a Writer,
    path: PathBuf,
    file: File,
    bytes: &'a [u8],
    role: &'static str,
    temporary: bool,
}

impl Drop for Stage<'_> {
    fn drop(&mut self) {
        // Keep an uncertain file. Never clean up by suffix, age or PID.
        if self.temporary && self.lock.check().is_ok() && self.owned().is_ok() {
            let _ = platform::discard(&self.lock.dir, &self.path);
        }
    }
}

impl<'a> Stage<'a> {
    fn create(lock: &'a Writer, path: &Path, bytes: &'a [u8], role: &'static str) -> Result<Self> {
        lock.check()?;
        for _ in 0..128 {
            let temp = unique(path, "tmp");
            let file = match platform::options()
                .read(true)
                .write(true)
                .create_new(true)
                .open(&temp)
            {
                Ok(f) => f,
                Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
                Err(e) => return Err(e.to_string()),
            };
            let mut stage = Self {
                lock,
                path: temp,
                file,
                bytes,
                role,
                temporary: true,
            };
            incident!(role, created, &stage.path);
            #[cfg(test)]
            let bytes = {
                let (first, rest) = bytes.split_at(bytes.len() / 2);
                disk(stage.file.write_all(first))?;
                incident!(role, partial, &stage.path);
                rest
            };
            disk(stage.file.write_all(bytes))?;
            incident!(role, flush, &stage.path);
            disk(stage.file.sync_all())?;
            incident!(role, verify, &stage.path);
            stage.check()?;
            return Ok(stage);
        }
        Err("aucun nom temporaire libre".into())
    }

    // An exFAT file's number may change on its first allocation. Compare
    // the live descriptor *now*, never just a number recorded at creation.
    fn owned(&self) -> Result<()> {
        // Closing even a read handle can commit the initial allocation on
        // exFAT. Keep both handles live throughout the identity comparison.
        let (current, _) = open_regular(&self.path)?;
        if disk(platform::identity(&self.file))? == disk(platform::identity(&current))? {
            Ok(())
        } else {
            Err("temporaire remplacé".into())
        }
    }

    fn check(&self) -> Result<Identity> {
        self.lock.check()?;
        let id = disk(platform::identity(&self.file))?;
        verify(&self.path, Some(id), self.bytes)?;
        Ok(id)
    }

    fn publish(
        mut self,
        path: &Path,
        old: Option<&Snapshot>,
        witness: impl Fn() -> Result<()>,
    ) -> Result<()> {
        incident!(self.role, before, &self.path);
        // A full scan of the private file can stall. Verify the bytes we
        // would overwrite after that scan, even when the file identity
        // and size have not changed. Keep one full pass per file.
        let stamp = disk(self.file.metadata())?;
        let checked = self.check()?;
        incident!(self.role, rechecked, &self.path);
        self.lock.check()?;
        witness()?;
        if let Some(snapshot) = old {
            snapshot.check()?;
        } else {
            absent(path)?;
        }
        // The destination check may itself take time. Reconfirm the
        // locked directory and binding of the private image before rename.
        self.lock.check()?;
        let (file, id) = open_regular(&self.path)?;
        let current = disk(file.metadata())?;
        if id != checked
            || current.len() != self.bytes.len() as u64
            || !unchanged_stamp(&stamp, &current)?
        {
            return Err(CHANGED.into());
        }
        drop(file);
        disk(platform::publish(
            &self.lock.dir,
            &self.path,
            path,
            old.is_some(),
        ))?;
        self.temporary = false;
        self.path = path.to_owned();
        let confirm = || -> Result<()> {
            incident!(self.role, published, path);
            self.lock.sync()?;
            incident!(self.role, synced, path);
            self.lock.check()?;
            // Sync can stall after the rename. A writer ignoring our lock
            // may have changed the companion files during that interval.
            witness()?;
            let live = disk(platform::identity(&self.file))?;
            let id = publication_identity(checked, live);
            verify(&self.path, Some(id), self.bytes)
        };
        confirm().map_err(|e| {
            format!(
                "fichier publié ({}), confirmation incertaine ({e})",
                self.role
            )
        })
    }
}

// Keep the live descriptor through publication. A Windows provider can
// lose its volume number on that handle after MoveFileExW. In that case
// require the destination to match the *complete* identity checked before
// the move. A zero volume number is never a wildcard for the reopened file.
fn publication_identity(checked: Identity, live: Identity) -> Identity {
    if cfg!(windows) && live.0 == 0 && live.1 == checked.1 {
        checked
    } else {
        live
    }
}

fn encoded(data: &str) -> Result<String> {
    bounded_size(data.len() as u64, HEADER_GROWTH)?;
    Session::decode(data)?;
    pack(data)
}

/// Reserve a distinct show folder without accepting a linked parent or
/// normalising an unsafe destination. Nothing is created before validation.
pub(crate) fn new_show_directory(path: &Path) -> Result<PathBuf> {
    let path = paths::resolve(path, false)?;
    let parent = directory(&path);
    let before = disk(platform::folder(parent))?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::DirBuilderExt;
        disk(fs::DirBuilder::new().mode(0o700).create(&path))?;
    }
    #[cfg(not(unix))]
    disk(fs::create_dir(&path))?;
    paths::parents(&path)?;
    let after = disk(platform::folder(parent))?;
    if disk(platform::identity(&before))? != disk(platform::identity(&after))? {
        return Err("dossier parent remplacé".into());
    }
    #[cfg(unix)]
    disk(before.sync_all())?;
    Ok(path)
}

/// Publish once. No placeholder journal ever appears and no existing name
/// is reused, including an identical snapshot or an existing backup.
pub fn save_new(path: &Path, data: &str) -> Result<()> {
    let path = paths::resolve(path, true)?;
    let lock = Writer::open(&path)?;
    let backup = suffix(&path, ".bak");
    absent(&path)?;
    absent(&backup)?;
    let data = encoded(data)?;
    let point = Stage::create(&lock, &path, data.as_bytes(), "point")?;
    point.publish(&path, None, || absent(&backup))
}

pub fn save(path: &Path, data: &str) -> Result<()> {
    let path = paths::resolve(path, true)?;
    let lock = Writer::open(&path)?;
    let backup = suffix(&path, ".bak");
    let encoded = encoded(data)?;
    let old = Snapshot::load(&path)?;
    if let Some(current) = &old {
        current.decode("journal principal")?;
    }
    let previous = Snapshot::load(&backup)?;
    if let Some(previous) = &previous {
        previous.decode("journal précédent")?;
    }
    // Report a damaged backup even on an otherwise idempotent save.
    if let Some(current) = old.as_ref().filter(|s| s.bytes == encoded.as_bytes()) {
        lock.sync()?;
        incident!("identique", synced, &path);
        previous
            .as_ref()
            .map_or_else(|| absent(&backup), Snapshot::check)?;
        return current.check();
    }
    let next = Stage::create(&lock, &path, encoded.as_bytes(), "principal")?;
    if let Some(current) = &old {
        Stage::create(&lock, &backup, &current.bytes, "précédent")?.publish(
            &backup,
            previous.as_ref(),
            || current.check(),
        )?;
    }
    next.publish(&path, old.as_ref(), || match &old {
        Some(current) => verify(&backup, None, &current.bytes),
        None => previous
            .as_ref()
            .map_or_else(|| absent(&backup), Snapshot::check),
    })
}

/// Explicit repair only. Preserve all current bytes, including binary data.
pub fn restore(path: &Path) -> Result<()> {
    restore_session(path).map(drop)
}

/// Restore on disk and hand the caller the verified show that was published.
/// A second writer may acquire the directory as soon as this call returns.
/// Reopening the path then could load a different show from the one restored.
pub fn restore_session(path: &Path) -> Result<Session> {
    let path = paths::resolve(path, true)?;
    let lock = Writer::open(&path)?;
    let backup = Snapshot::load(&suffix(&path, ".bak"))?.ok_or("copie précédente absente")?;
    let restored = backup.decode("journal précédent")?;
    let current = Snapshot::load(&path)?;
    restore_locked(&lock, &path, &backup, current.as_ref(), restored)
}

fn restore_locked(
    lock: &Writer,
    path: &Path,
    backup: &Snapshot,
    current: Option<&Snapshot>,
    restored: Session,
) -> Result<Session> {
    let data = {
        let plain = restored.encode();
        bounded_size(plain.len() as u64, HEADER_GROWTH)?;
        pack(&plain)?
    };
    if let Some(old) = current {
        if old.bytes == data.as_bytes() {
            lock.sync()?;
            incident!("restauration identique", synced, path);
            backup.check()?;
            old.check()?;
            return Ok(restored);
        }
    }
    let next = Stage::create(lock, path, data.as_bytes(), "restauré")?;
    let mut preserved = None;
    if let Some(old) = current {
        for _ in 0..128 {
            let name = unique(path, "preserved");
            if paths::present(&name)? {
                continue;
            }
            Stage::create(lock, path, &old.bytes, "original")?.publish(&name, None, || {
                old.check()?;
                backup.check()
            })?;
            preserved = Some(name);
            break;
        }
        if preserved.is_none() {
            return Err("aucun nom de préservation libre".into());
        }
    }
    next.publish(path, current, || {
        if let (Some(name), Some(old)) = (&preserved, current) {
            verify(name, None, &old.bytes)?;
        }
        backup.check()
    })?;
    Ok(restored)
}
