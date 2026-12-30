//! Offline duplicate of a saved show. This private child never starts the
//! normal engine, opens a socket, loads operator settings or executes GO.
use super::{
    disk, new_show_directory, pack, paths, platform, read, save_new, Result, Snapshot, V1,
};
use std::{
    io::{self, IsTerminal, Read, Write},
    path::Path,
};

fn input_file(path: &Path) -> Result<Snapshot> {
    let leaf = path.file_name().and_then(|s| s.to_str()).unwrap_or("");
    if !path.is_absolute()
        || !matches!(
            leaf.strip_suffix(".bak").unwrap_or(leaf),
            "show.journal" | "standby.journal" | "autosave.journal"
        )
    {
        return Err("nom du journal source invalide".into());
    }
    let resolved = paths::resolve(path, false)?;
    Snapshot::load(&resolved)?.ok_or_else(|| "sauvegarde absente".into())
}

fn inspect(source: &Path, output: &mut impl Write) -> Result<()> {
    let original = input_file(source)?;
    let session = original.decode("sauvegarde")?;
    let version = if original.bytes.starts_with(V1.as_bytes()) {
        1
    } else {
        2
    };
    let steps = session.journal.counts().0;
    drop(session.journal.encode_for_disk()?);
    original.check()?;
    disk(writeln!(
        output,
        "OK SHOW {version} {steps} {}",
        original.bytes.len()
    ))?;
    // The UI keeps a local fingerprint and requires complete byte equality
    // when requesting the actual copy. No file contents are written to logs.
    disk(output.write_all(&original.bytes))
}

fn check_review(input: &mut impl Read, expected: &[u8]) -> Result<()> {
    let mut raw = [0_u8; 8];
    disk(input.read_exact(&mut raw))?;
    if u64::from_be_bytes(raw) != expected.len() as u64 {
        return Err(super::CHANGED.into());
    }
    let mut block = [0u8; 32 * 1024];
    for chunk in expected.chunks(block.len()) {
        disk(input.read_exact(&mut block[..chunk.len()]))?;
        if &block[..chunk.len()] != chunk {
            return Err(super::CHANGED.into());
        }
    }
    Ok(())
}

fn create(
    source: &Path,
    target: &Path,
    input: &mut impl Read,
    output: &mut impl Write,
) -> Result<()> {
    let original = input_file(source)?;
    if !target.is_absolute() {
        return Err("chemin absolu requis".into());
    }
    let destination = paths::resolve(target, false)?;
    let source_dir = disk(platform::folder(super::directory(&original.path)))?;
    let source_id = disk(platform::identity(&source_dir))?;
    for ancestor in destination.ancestors().skip(1) {
        // On Windows do not open a bare drive prefix.
        if !ancestor.is_absolute() {
            break;
        }
        if disk(platform::identity(&disk(platform::folder(ancestor))?))? == source_id {
            return Err("choisir un dossier en dehors du spectacle initial".into());
        }
    }
    check_review(input, &original.bytes)?;
    let canonical = original.decode("sauvegarde")?.journal.encode_for_disk()?;
    original.check()?;
    // A directory created with exclusive mkdir remains reserved even on
    // removable filesystems that have no exclusive rename for directories.
    let folder = new_show_directory(&destination)?;
    let held = disk(platform::folder(&folder))?;
    let id = disk(platform::identity(&held))?;
    disk(output.write_all(b"OK DIRECTORY\n"))?;
    disk(output.flush())?;

    // The parent stops here on any error copying the optional settings.
    // Require exactly one private acknowledgement, followed by EOF.
    let mut message = Vec::new();
    disk(input.take(9).read_to_end(&mut message))?;
    if message != b"PUBLISH\n" {
        return Err("copie non confirmée".into());
    }
    let check_folder = || -> Result<()> {
        paths::parents(&folder)?;
        let active = disk(platform::folder(&folder))?;
        if disk(platform::identity(&active))? != id {
            return Err("dossier de copie remplacé".into());
        }
        Ok(())
    };
    paths::parents(super::directory(&original.path))?;
    original.check()?;
    check_folder()?;
    let show = folder.join("show.journal");
    save_new(&show, &canonical)?;
    check_folder()?;
    if read(&show)? != pack(&canonical)? {
        return Err("échec de vérification du journal".into());
    }
    disk(output.write_all(b"OK COPIED\n"))
}

pub fn cli() -> io::Result<()> {
    let args: Vec<_> = std::env::args_os().skip(2).collect();
    if io::stdout().is_terminal() {
        return Err(io::Error::other("un canal privé est requis"));
    }
    let mut output = io::stdout().lock();
    let outcome = match args.as_slice() {
        [verb, source] if verb == "inspect" => inspect(Path::new(source), &mut output),
        [verb, source, target] if verb == "create" && !io::stdin().is_terminal() => create(
            Path::new(source),
            Path::new(target),
            &mut io::stdin().lock(),
            &mut output,
        ),
        _ => Err("demande de copie invalide".into()),
    };
    outcome.map_err(io::Error::other)?;
    output.flush()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    const V1_SHOW: &str = "LANTERNE 1\nPATCH 1 1 1 DIM\nEND 1\n";

    fn request(raw: &[u8], finish: &[u8]) -> Vec<u8> {
        [&(raw.len() as u64).to_be_bytes()[..], raw, finish].concat()
    }

    #[test]
    fn duplicate_requires_exact_contents_an_exclusive_directory_and_final_confirmation() {
        let root = std::env::temp_dir().join(format!("duplicate-test-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let dir = root.join("original");
        fs::create_dir(&dir).unwrap();
        let src = dir.join("show.journal.bak");
        fs::write(&src, V1_SHOW).unwrap();
        let mut output = Vec::new();
        inspect(&src, &mut output).unwrap();
        assert_eq!(
            output,
            format!("OK SHOW 1 1 {}\n{V1_SHOW}", V1_SHOW.len()).as_bytes()
        );
        for name in [
            "unknown.journal",
            "show.journal.bak.bak",
            "show.journal.lock",
        ] {
            fs::write(dir.join(name), V1_SHOW).unwrap();
            assert!(input_file(&dir.join(name)).is_err());
        }
        let body = V1_SHOW.as_bytes();
        let publish = request(body, b"PUBLISH\n");
        let dest = root.join("répétition");
        for refused in [
            &dir,
            &dir.join("nested"),
            &root.join("NUL"),
            &root.join("bad."),
        ] {
            assert!(create(&src, refused, &mut publish.as_slice(), &mut Vec::new()).is_err());
        }
        assert!(!dir.join("nested").exists());
        for other in [
            V1_SHOW.replace("DIM", "RGB"),
            V1_SHOW.replace("DIM", "DIM16"),
        ] {
            let wrong = request(other.as_bytes(), b"PUBLISH\n");
            assert!(create(&src, &dest, &mut wrong.as_slice(), &mut Vec::new()).is_err());
            assert!(!dest.exists());
        }
        for (n, answer) in [b"".as_slice(), b"publish\n", b"PUBLISH\nx"]
            .iter()
            .enumerate()
        {
            let interrupted = root.join(format!("incomplete-{n}"));
            let sent = request(body, answer);
            let mut out = vec![];
            assert!(create(&src, &interrupted, &mut sent.as_slice(), &mut out).is_err());
            assert_eq!(out, b"OK DIRECTORY\n");
            assert!(!interrupted.join("show.journal").exists());
        }
        let mut answer = Vec::new();
        create(&src, &dest, &mut publish.as_slice(), &mut answer).unwrap();
        assert_eq!(answer, b"OK DIRECTORY\nOK COPIED\n");
        let final_data = pack(V1_SHOW).unwrap();
        assert_eq!(read(&dest.join("show.journal")).unwrap(), final_data);
        assert!(create(&src, &dest, &mut publish.as_slice(), &mut answer).is_err());
        assert_eq!(fs::read(&src).unwrap(), body);
        assert_eq!(read(&dest.join("show.journal")).unwrap(), final_data);
        // Use the original spelling on filesystems where readdir decomposes it.
        fs::remove_dir_all(&dest).unwrap();
        fs::remove_dir_all(root).unwrap();
    }
}
