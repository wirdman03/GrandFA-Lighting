//! Local-only options. The wire parser never accepts a filesystem path.
use super::{run, serve, Session, SNAPSHOT_LIMIT};
use crate::storage;
use std::{
    io::{self, Read, Write},
    path::Path,
};

fn inspect(path: &Path) -> io::Result<String> {
    let data = storage::read(path).map_err(io::Error::other)?;
    let plain = Session::decode(&data).map_err(io::Error::other)?.encode();
    if plain.len() > SNAPSHOT_LIMIT || storage::pack(&plain).map_err(io::Error::other)? != data {
        return Err(io::Error::other("copie v2 canonique attendue"));
    }
    Ok(plain)
}

fn destination(path: &Path) -> bool {
    let Some(name) = path.file_name().and_then(|s| s.to_str()) else {
        return false;
    };
    let Some((slot, pin)) = name
        .strip_prefix("noeud-")
        .and_then(|s| s.strip_suffix(".journal"))
        .and_then(|s| s.split_once('-'))
    else {
        return false;
    };
    path.is_absolute()
        && matches!(slot, "1" | "2" | "3")
        && pin.len() == 64
        && pin
            .bytes()
            .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
}

pub fn cli() -> io::Result<()> {
    let args: Vec<_> = std::env::args_os().skip(2).collect();
    let input = io::stdin().lock();
    let mut output = io::stdout().lock();
    match args.as_slice() {
        [] => serve(input, output),
        [mode, path] if mode == "--keep" && destination(Path::new(path)) => {
            run(input, output, Some(Path::new(path)))
        }
        [mode, path] if mode == "--inspect" => {
            output.write_all(inspect(Path::new(path))?.as_bytes())
        }
        [mode, path, dest] if mode == "--restore-copy" => {
            let text = inspect(Path::new(path))?;
            // The operator-selected payload must still match at restoration time.
            let mut expected = Vec::new();
            input
                .take(SNAPSHOT_LIMIT as u64 + 1)
                .read_to_end(&mut expected)?;
            if expected != text.as_bytes() {
                return Err(io::Error::other("copie différente de la sélection"));
            }
            let directory =
                storage::new_show_directory(Path::new(dest)).map_err(io::Error::other)?;
            let show = directory.join("show.journal");
            storage::save_new(&show, &text).map_err(io::Error::other)?;
            if inspect(&show)? != text {
                return Err(io::Error::other("échec de relecture"));
            }
            Ok(())
        }
        _ => Err(io::Error::other("options de réplique invalides")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    const A: &str = "LANTERNE 1\nEND 0\n";
    const B: &str = "LANTERNE 1\nMASTER 100\nEND 1\n";
    fn request(verb: &str, id: u8, body: &str) -> String {
        format!("{verb} {id} {id} {}\n{body}", body.len())
    }
    fn execute(path: &Path, commands: &str) -> String {
        let mut out = Vec::new();
        run(commands.as_bytes(), &mut out, Some(path)).unwrap();
        String::from_utf8(out).unwrap()
    }
    #[test]
    fn copy_on_accepted_commit_only_and_close_when_disk_refuses() {
        let root = std::env::temp_dir().join(format!("copy-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let path = root.join(format!("noeud-1-{}.journal", "a".repeat(64)));
        assert!(destination(&path));
        assert!(!destination(&root.join("show.journal")));
        let prep = request("PREPARE", 1, A);
        for case in [
            &prep[..],
            &format!("{prep}ABORT 1 1\n"),
            &format!("{prep}COMMIT 1 2\n"),
            &format!("{}COMMIT 1 1\n", request("SYNC", 1, A)),
        ] {
            execute(&path, case);
            assert!(!path.exists());
        }
        let one = format!("{prep}COMMIT 1 1\n");
        assert!(execute(&path, &one).ends_with("OK COMMIT 1 1\n"));
        assert_eq!(inspect(&path).unwrap(), A);
        let previous = path.with_extension("journal.bak");
        fs::create_dir(&previous).unwrap();
        let two = format!("{}COMMIT 2 2\nSTATUS\n", request("PREPARE", 2, B));
        assert!(execute(&path, &two).ends_with("ERR copie locale incertaine\n"));
        assert_eq!(inspect(&path).unwrap(), A);
        fs::remove_dir(&previous).unwrap();
        assert!(execute(&path, &two).contains("OK STATUS committed=2:2 pending=- clock_ms=0"));
        assert_eq!(inspect(&path).unwrap(), B);
        assert_eq!(inspect(&previous).unwrap(), A);
        fs::write(&path, storage::pack(B).unwrap().replace("100", "101")).unwrap();
        assert!(inspect(&path).is_err());
        assert!(execute(&path, &one).ends_with("ERR copie locale incertaine\n"));
        assert_eq!(inspect(&previous).unwrap(), A);
        fs::remove_dir_all(root).unwrap();
    }
}
