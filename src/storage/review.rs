//! Byte-for-byte confirmation for the direct load and repair buttons.
//! An operator can leave a dialog open. Never hold a file, directory or
//! writer lock across that interval, especially on removable Windows media.
use super::{
    absent, directory, disk, paths, platform, restore_locked, suffix, Identity, Result, Session,
    Snapshot, Writer, CHANGED,
};
use std::{
    path::{Path, PathBuf},
    time::Instant,
};

struct Repair {
    path: PathBuf,
    // None is a reviewed absence. Never overwrite a newly present file.
    current: Option<Snapshot>,
}

/// A single-use inspection of a source and, for repair, its destination.
/// It is deliberately not Clone. Drop it on cancellation or context change.
pub struct LoadReview {
    directory: Identity,
    source: Snapshot,
    repair: Option<Repair>,
}

fn identify(path: &Path) -> Result<Identity> {
    let root = directory(path);
    paths::parents(root)?;
    disk(platform::identity(&disk(platform::folder(root))?))
}

impl LoadReview {
    /// Validate without writing anything, including a lock file.
    pub fn read(path: &Path) -> Result<Self> {
        Self::inspect(paths::resolve(path, false)?, None)
    }

    /// Inspect the backup of the principal journal. Its current contents
    /// may be binary or invalid and must be preserved exactly on repair.
    pub fn repair(path: &Path) -> Result<Self> {
        let path = paths::resolve(path, true)?;
        Self::inspect(suffix(&path, ".bak"), Some(path))
    }

    fn inspect(path: PathBuf, target: Option<PathBuf>) -> Result<Self> {
        let directory = identify(&path)?;
        let source = Snapshot::load(&path)?.ok_or("journal absent")?;
        // Never put a live engine or device into a pending confirmation.
        source.decode("journal à charger")?;
        let repair = match target {
            None => None,
            Some(path) => Some(Repair {
                current: Snapshot::load(&path)?,
                path,
            }),
        };
        let review = Self {
            directory,
            source,
            repair,
        };
        review.check()?;
        Ok(review)
    }

    fn check(&self) -> Result<()> {
        if identify(&self.source.path)? != self.directory {
            return Err(CHANGED.into());
        }
        self.source.check()?;
        if let Some(target) = &self.repair {
            match &target.current {
                Some(current) => current.check()?,
                None => absent(&target.path)?,
            }
        }
        if identify(&self.source.path)? != self.directory {
            return Err(CHANGED.into());
        }
        Ok(())
    }

    /// Size of the complete envelope seen by the operator.
    pub fn source_bytes(&self) -> usize {
        self.source.bytes.len()
    }

    /// Revalidate before accepting the operation. Once publication starts,
    /// finish it under the normal durability rules, even if time elapses.
    pub fn apply(self, deadline: Instant) -> Result<Session> {
        let on_time = || {
            if Instant::now() >= deadline {
                Err("confirmation de chargement périmée".to_owned())
            } else {
                Ok(())
            }
        };
        on_time()?;
        let show = self.source.decode("journal à charger")?;
        if let Some(target) = &self.repair {
            // Open the same directory before taking a potentially creating
            // lock on Windows. Recheck both files while the lock is held.
            if identify(&target.path)? != self.directory {
                return Err(CHANGED.into());
            }
            let lock = Writer::open(&target.path)?;
            self.check()?;
            on_time()?;
            restore_locked(
                &lock,
                &target.path,
                &self.source,
                target.current.as_ref(),
                show,
            )
        } else {
            self.check()?;
            on_time()?;
            Ok(show)
        }
    }
}
