//! List names only on request. Never feed a user-supplied path to open().
use super::Slot;
#[cfg(all(
    test,
    any(
        target_os = "macos",
        all(
            target_os = "linux",
            any(target_arch = "x86_64", target_arch = "aarch64")
        )
    )
))]
pub(crate) use crate::serial::tty::tests::plug;
use std::io;
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Candidate {
    pub(crate) name: String,
    identity: String,
}

#[cfg(any(
    test,
    any(
        target_os = "macos",
        all(
            target_os = "linux",
            any(target_arch = "x86_64", target_arch = "aarch64")
        )
    )
))]
fn plausible(name: &str, mac: bool) -> bool {
    let digits = |s: &str| !s.is_empty() && s.len() <= 5 && s.bytes().all(|x| x.is_ascii_digit());
    if mac {
        name.len() <= 96
            && (name.starts_with("cu.usbserial") || name.starts_with("cu.usbmodem"))
            && name
                .bytes()
                .all(|x| x.is_ascii_alphanumeric() || matches!(x, b'.' | b'_' | b'-'))
            && !name.contains("..")
    } else {
        name.strip_prefix("ttyUSB")
            .or_else(|| name.strip_prefix("ttyACM"))
            .is_some_and(digits)
    }
}
#[cfg(any(
    target_os = "macos",
    all(
        target_os = "linux",
        any(target_arch = "x86_64", target_arch = "aarch64")
    )
))]
mod system {
    use super::*;
    use crate::serial::{terminal, tty, Port};
    use std::{
        fs,
        os::unix::fs::{FileTypeExt, MetadataExt},
        path::Path,
    };
    fn identity(m: &fs::Metadata) -> String {
        format!(
            "{}-{}-{}-{}-{}",
            m.dev(),
            m.ino(),
            m.rdev(),
            m.ctime(),
            m.ctime_nsec()
        )
    }
    pub(super) fn list() -> io::Result<Vec<Candidate>> {
        #[cfg(test)]
        if plug::Inventory::active() {
            return Ok(plug::offer()
                .into_iter()
                .map(|(name, handle)| Candidate {
                    name: name.to_owned(),
                    identity: identity(&handle),
                })
                .collect());
        }
        let mut found = Vec::new();
        for entry in fs::read_dir("/dev")? {
            let entry = entry?;
            let Some(name) = entry.file_name().to_str().map(str::to_owned) else {
                continue;
            };
            if !plausible(&name, cfg!(target_os = "macos")) {
                continue;
            }
            let path = entry.path();
            // Never present an unreadable inventory as a successful empty one.
            // A concurrent disconnect needs a new scan with a new generation.
            let meta = path.symlink_metadata()?;
            if meta.file_type().is_char_device() {
                found.push(Candidate {
                    name: format!("/dev/{name}"),
                    identity: identity(&meta),
                });
            }
        }
        Ok(found)
    }
    fn checked(candidate: &Candidate, input: bool) -> io::Result<fs::File> {
        let path = Path::new(&candidate.name);
        #[cfg(test)]
        let owned = plug::terminal_for(path)?;
        #[cfg(test)]
        let path = owned.as_deref().unwrap_or(path);
        if !candidate
            .name
            .strip_prefix("/dev/")
            .is_some_and(|s| plausible(s, cfg!(target_os = "macos")))
            || identity(&path.symlink_metadata()?) != candidate.identity
        {
            return Err(io::Error::other("interface remplacée"));
        }
        let file = terminal(path, input)?;
        if identity(&file.metadata()?) != candidate.identity {
            return Err(io::Error::other("interface remplacée pendant l’ouverture"));
        }
        Ok(file)
    }
    pub(super) fn direct(candidate: &Candidate) -> io::Result<Box<Slot>> {
        Slot::timed(tty::direct(checked(candidate, false)?)?, false)
    }
    pub(super) fn connect(candidate: &Candidate, input: bool) -> io::Result<Box<Slot>> {
        let file = checked(candidate, input)?;
        let guard = tty::Guard::install(&file)?;
        Ok(Box::new(Slot {
            port: Port {
                file: Some(file.into()),
                direction: Some(input),
                ..Default::default()
            },
            managed: true,
            _settings: Some(guard),
            dark: None,
            direct: None,
            simulation: None,
        }))
    }
}
#[cfg(windows)]
mod system {
    use super::*;
    use crate::serial::windows;
    pub(super) fn list() -> io::Result<Vec<Candidate>> {
        Ok(windows::enumerate()?
            .into_iter()
            .map(|(name, identity)| Candidate { name, identity })
            .collect())
    }
    pub(super) fn direct(c: &Candidate) -> io::Result<Box<Slot>> {
        Slot::timed(windows::direct(&c.name, &c.identity)?, false)
    }
    pub(super) fn connect(c: &Candidate, input: bool) -> io::Result<Box<Slot>> {
        Ok(Box::new(Slot {
            direct: None,
            dark: None,
            port: windows::Port::selected(&c.name, &c.identity, input)?,
            managed: true,
            simulation: None,
        }))
    }
}
#[cfg(not(any(
    windows,
    any(
        target_os = "macos",
        all(
            target_os = "linux",
            any(target_arch = "x86_64", target_arch = "aarch64")
        )
    )
)))]
mod system {
    use super::*;
    pub(super) fn list() -> io::Result<Vec<Candidate>> {
        Ok(Vec::new())
    }
    pub(super) fn direct(_: &Candidate) -> io::Result<Box<Slot>> {
        Err(io::Error::other("DMX direct indisponible"))
    }
    pub(super) fn connect(_: &Candidate, _: bool) -> io::Result<Box<Slot>> {
        Err(io::Error::other("port série indisponible"))
    }
}

pub(crate) fn list() -> io::Result<Vec<Candidate>> {
    let mut result = system::list()?;
    result.sort_by(|a, b| a.name.cmp(&b.name));
    if result.len() > 64 || result.windows(2).any(|p| p[0].name == p[1].name) {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "trop de ports ou nom ambigu",
        ));
    }
    Ok(result)
}
pub(crate) fn direct(candidate: Candidate) -> io::Result<Box<Slot>> {
    system::direct(&candidate)
}

pub(crate) fn connect(candidate: Candidate, input: bool) -> io::Result<Box<Slot>> {
    system::connect(&candidate, input)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ordinary_files_console_and_other_ports_are_not_selectable() {
        for invalid in [
            "cu.Bluetooth-Incoming-Port",
            "tty",
            "ttyUSB",
            "ttyACM0/..",
            "ttyUSB/1",
            "ttys003",
            "tty.usbserial-X",
            "cu.usbmodem\nnew",
            "cu.usbserial../A",
            "cu.usbserial a",
            "COM9",
            "/dev/ttyACM1",
            "ttyUSB000000",
        ] {
            assert!(
                !plausible(invalid, true) && !plausible(invalid, false),
                "{invalid:?}"
            );
        }
        for valid in ["cu.usbserial-XYZ23", "cu.usbmodem_912", "cu.usbserial"] {
            assert!(plausible(valid, true) && !plausible(valid, false));
        }
        for valid in ["ttyACM0", "ttyUSB10"] {
            assert!(plausible(valid, false) && !plausible(valid, true));
        }
    }
}
