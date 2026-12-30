//! Shared path policy for journals and their companions.
use super::{directory, platform, Result};
use std::{
    fs,
    path::{Component, Path, PathBuf},
};

pub(super) const LOCK: &str = "lanterne.journal.lock";

fn portable(name: &str) -> bool {
    if name.is_empty()
        || name.ends_with(['.', ' '])
        || name.chars().any(|c| {
            c.is_control() || matches!(c, '<' | '>' | ':' | '"' | '/' | '\\' | '|' | '?' | '*')
        })
    {
        return false;
    }
    // Win32 recognizes these names even with an extension. Do not let
    // another OS produce an ambiguous journal on a removable volume.
    let stem = name
        .split('.')
        .next()
        .unwrap_or_default()
        .trim_end()
        .to_ascii_uppercase();
    if matches!(
        stem.as_str(),
        "CON" | "AUX" | "NUL" | "PRN" | "CONIN$" | "CONOUT$"
    ) {
        return false;
    }
    !stem
        .strip_prefix("COM")
        .or_else(|| stem.strip_prefix("LPT"))
        .is_some_and(|n| {
            matches!(
                n,
                "0" | "1" | "2" | "3" | "4" | "5" | "6" | "7" | "8" | "9" | "¹" | "²" | "³"
            )
        })
}

#[cfg(target_os = "macos")]
fn system_alias(path: PathBuf) -> Result<PathBuf> {
    // Darwin exposes these two fixed system aliases, including in TMPDIR.
    // Never canonicalize the remainder through user-controlled symlinks.
    for (alias, target) in [("/tmp", "private/tmp"), ("/var", "private/var")] {
        if let Ok(rest) = path.strip_prefix(alias) {
            let real = Path::new("/").join(target);
            match fs::read_link(alias) {
                Ok(link) if link == Path::new(target) || link == real => return Ok(real.join(rest)),
                Ok(_) => return Err("alias système inattendu".into()),
                Err(_) => (), // A real directory is checked below.
            }
        }
    }
    Ok(path)
}

pub(super) fn resolve(path: &Path, principal: bool) -> Result<PathBuf> {
    let text = path.to_str().ok_or("chemin de journal non UTF-8")?;
    let name = path
        .file_name()
        .and_then(|n| n.to_str())
        .ok_or("nom de journal absent")?;
    let separator = |b: u8| b == b'/' || (cfg!(windows) && b == b'\\');
    if !text.ends_with(name)
        || text
            .as_bytes()
            .windows(2)
            .any(|w| separator(w[0]) && separator(w[1]))
        || name.starts_with("._")
        || name.eq_ignore_ascii_case(LOCK)
    {
        return Err("nom de journal ambigu".into());
    }
    if principal
        && [".bak", ".tmp", ".preserved"]
            .iter()
            .any(|end| name.to_ascii_lowercase().ends_with(end))
    {
        return Err("nom réservé à la récupération".into());
    }
    #[cfg(windows)]
    {
        use std::path::Prefix;
        match path.components().next() {
            Some(Component::Prefix(prefix))
                if matches!(prefix.kind(), Prefix::Disk(_)) && path.is_absolute() => {}
            Some(Component::Prefix(_) | Component::RootDir) => {
                return Err("chemin Windows local attendu".into())
            }
            _ => (),
        }
    }
    let mut full = if path.is_absolute() {
        PathBuf::new()
    } else {
        std::env::current_dir().map_err(|e| e.to_string())?
    };
    for component in path.components() {
        match component {
            Component::CurDir => continue,
            Component::ParentDir => return Err("remontée de dossier interdite".into()),
            Component::Normal(word) if !word.to_str().is_some_and(portable) => {
                return Err("composant de chemin ambigu".into())
            }
            _ => full.push(component),
        }
    }
    #[cfg(target_os = "macos")]
    let full = system_alias(full)?;
    parents(directory(&full))?;
    Ok(full)
}

pub(super) fn parents(dir: &Path) -> Result<()> {
    let mut path = PathBuf::new();
    for part in dir.components() {
        path.push(part);
        if matches!(part, Component::Prefix(_)) {
            continue;
        }
        let metadata = fs::symlink_metadata(&path).map_err(|e| e.to_string())?;
        if !metadata.is_dir() || platform::linked(&metadata) {
            return Err("dossier de journal lié ou absent".into());
        }
    }
    Ok(())
}

pub(super) fn present(path: &Path) -> Result<bool> {
    match fs::symlink_metadata(path) {
        Ok(m) if m.is_file() && !platform::linked(&m) => Ok(true),
        Ok(_) => Err("fichier ordinaire non lié attendu".into()),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(false),
        Err(e) => Err(e.to_string()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn device_and_alternate_stream_names_are_rejected_lexically() {
        for invalid in [
            "CON",
            "con.journal",
            "ConIn$.journal",
            "CONOUT$",
            "PRN.txt",
            "aux",
            "LPT1",
            "COM1.txt",
            "Nul .txt",
            "COM².journal",
            "lpt³",
            "show:stream",
            "name.",
            "name ",
            "line\nbreak",
            "a\0b",
            "bad|x",
            "a\\b",
            "a/b",
            "what?",
            "star*",
            "less<",
            "more>",
            "\"name\"",
        ] {
            assert!(!portable(invalid), "{invalid:?}");
        }
        for name in [
            "Lumière 07.journal",
            "scène 🟣",
            "nulle",
            "company",
            "com10",
            "COMET",
            ".tmp",
        ] {
            assert!(portable(name), "{name}");
        }
    }

    #[cfg(target_os = "macos")]
    #[test]
    fn fixed_darwin_temp_aliases_preserve_the_unresolved_suffix() {
        for (alias, target) in [("/var", "/private/var"), ("/tmp", "/private/tmp")] {
            if !Path::new(alias).is_symlink() {
                continue;
            }
            let file = Path::new(alias).join("lanterne-fixture/child/show.journal");
            assert_eq!(
                system_alias(file).unwrap(),
                Path::new(target).join("lanterne-fixture/child/show.journal")
            );
        }
    }
}
