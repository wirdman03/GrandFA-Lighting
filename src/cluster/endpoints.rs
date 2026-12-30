//! Immutable startup options. A show, a macro, and a reattached desk cannot
//! change the executable, add an endpoint, or inject a command-line flag.
use std::{
    ffi::{OsStr, OsString},
    io,
    path::PathBuf,
    process::Command,
};

struct Entry {
    path: PathBuf,
    pin: String,
}
pub(crate) struct Remote {
    pub(super) group: String,
    pub(super) epoch: super::epoch::Epoch,
    program: PathBuf,
    module: Option<PathBuf>,
    peers: [Entry; 3],
}
fn invalid() -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidInput,
        "configuration des liaisons du journal invalide",
    )
}
fn path(name: &OsStr) -> io::Result<PathBuf> {
    let p = PathBuf::from(name);
    if !p.is_absolute() || !p.is_file() {
        return Err(invalid());
    }
    Ok(p)
}
fn pin(value: &OsStr) -> io::Result<String> {
    value
        .to_str()
        .filter(|v| v.len() == 64 && v.bytes().all(|b| b.is_ascii_hexdigit()))
        .map(str::to_ascii_uppercase)
        .ok_or_else(invalid)
}
impl Remote {
    pub(crate) fn load(args: &[OsString]) -> io::Result<Option<Self>> {
        let Some(i) = args.iter().position(|word| word == "--journal-links") else {
            return Ok(None);
        };
        match &args[..i] {
            [mode] if mode == "--exit-on-eof" => (),
            [mode, address] if mode == "--local-session" && !address.is_empty() => (),
            _ => return Err(invalid()),
        }
        let [program, module, group, a, x, b, y, c, z] = &args[i + 1..] else {
            return Err(invalid());
        };
        let program = path(program)?;
        #[cfg(windows)]
        if !program
            .extension()
            .is_some_and(|v| v.eq_ignore_ascii_case("exe"))
        {
            return Err(invalid());
        }
        let module = if module == "BUNDLE" && cfg!(target_os = "macos") {
            None
        } else {
            let script = path(module)?;
            if script.file_name() != Some(OsStr::new("nodes.py")) {
                return Err(invalid());
            }
            Some(script)
        };
        let peers = [
            Entry {
                path: path(a)?,
                pin: pin(x)?,
            },
            Entry {
                path: path(b)?,
                pin: pin(y)?,
            },
            Entry {
                path: path(c)?,
                pin: pin(z)?,
            },
        ];
        for (i, entry) in peers.iter().enumerate() {
            if peers[..i]
                .iter()
                .any(|prev| prev.path == entry.path || prev.pin == entry.pin)
            {
                return Err(invalid());
            }
        }
        Ok(Some(Self {
            group: pin(group)?,
            epoch: super::epoch::Epoch::fresh()?,
            program,
            module,
            peers,
        }))
    }

    pub(super) fn client(&self, index: usize) -> Command {
        let mut cmd = Command::new(&self.program);
        if let Some(module) = &self.module {
            cmd.args(["-I", "-S", "-B", "-X", "utf8"]).arg(module);
        } else {
            cmd.arg("--nodes");
        }
        let peer = &self.peers[index];
        cmd.arg("private-client")
            .arg((index + 1).to_string())
            .arg(&peer.path)
            .arg(&peer.pin);
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x08000000);
        }
        cmd
    }
}
