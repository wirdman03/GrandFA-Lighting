//! Linux ALSA raw MIDI. Only character devices verified against sysfs and
//! the ALSA card's current MIDI description can be opened. No user paths.
use super::{invalid, io, Endpoint, Feeder, Instant, MAX_PACKET};
use std::{
    fmt::Write as _,
    io::{Read, Write},
};

fn numbers(node: &str) -> Option<(u8, u8)> {
    let (card, device) = node.strip_prefix("midiC")?.split_once('D')?;
    let card = card.parse::<u8>().ok()?;
    let device = device.parse::<u8>().ok()?;
    (node == format!("midiC{card}D{device}")).then_some((card, device))
}

fn sys_device(text: &str) -> Option<u64> {
    let (major, minor) = text.trim_end().split_once(':')?;
    let major = major.parse::<u64>().ok()?;
    let minor = minor.parse::<u64>().ok()?;
    if major > 0xfff || minor > 0xfffff {
        return None;
    }
    Some((major << 8) | (minor & 255) | ((minor & !255) << 12))
}

fn describe(node: &str, rdev: u64, card: &[u8], text: &[u8]) -> io::Result<Endpoint> {
    let label = text.split(|b| *b == b'\n').next().ok_or_else(invalid)?;
    if numbers(node).is_none() || card.is_empty() || card.len() > 32 || label.len() > 80 {
        return Err(invalid());
    }
    let description = String::from_utf8_lossy(text);
    if description.lines().any(|line| line.trim() == "Type: UMP") {
        return Err(invalid());
    }
    // Opening a raw node without libasound may select any unoccupied
    // substream. A direction is safe only if it has a single substream.
    let single = |prefix: &str| {
        let mut ids = description
            .lines()
            .filter_map(|line| line.strip_prefix(prefix))
            .filter_map(|id| id.parse::<u32>().ok());
        ids.next() == Some(0) && ids.next().is_none()
    };
    let (input, output) = (single("Input "), single("Output "));
    if !input && !output {
        return Err(invalid());
    }
    let mut id = format!("raw-{node}-{rdev:x}");
    for part in [card, label] {
        id.push('-');
        for b in part {
            let _ = write!(id, "{b:02x}");
        }
    }
    super::identifier(&id)?;
    Ok(Endpoint {
        id,
        name: String::from_utf8_lossy(label).into_owned(),
        input,
        output,
    })
}

// ALSA may expose a cumulative overrun count in the open input's proc
// record. It is observed during health checks, never inferred from silence.
fn overrun(info: &[u8]) -> bool {
    String::from_utf8_lossy(info)
        .lines()
        .filter_map(|line| line.trim().split_once(':'))
        .any(|(name, value)| name.trim() == "Overruns" && value.trim().parse::<u64>() != Ok(0))
}

fn receive(reader: &mut impl Read, feeder: &Feeder) -> io::Result<bool> {
    let mut buffer = [0; MAX_PACKET];
    match reader.read(&mut buffer) {
        Ok(0) => Err(io::Error::new(
            io::ErrorKind::UnexpectedEof,
            "entrée MIDI fermée",
        )),
        Ok(count) => feeder.push(Instant::now(), &buffer[..count]).map(|()| true),
        Err(e)
            if matches!(
                e.kind(),
                io::ErrorKind::Interrupted | io::ErrorKind::WouldBlock
            ) =>
        {
            Ok(false)
        }
        Err(e) => Err(e),
    }
}

// CLOCK OUT has already passed its last age check in Playback. Never
// sleep, retry an interrupted write, or send the same pulse a second time.
fn transmit_clock(writer: &mut impl Write) -> io::Result<()> {
    transmit_once(writer, &[0xf8])
}

// Raw MIDI may consume a prefix on a nonblocking write. Treat this as a
// terminal stream error so the next status cannot follow an incomplete MTC.
fn transmit_once(writer: &mut impl Write, bytes: &[u8]) -> io::Result<()> {
    match writer.write(bytes)? {
        n if n == bytes.len() => Ok(()),
        0 => Err(io::ErrorKind::WriteZero.into()),
        _ => Err(io::ErrorKind::InvalidData.into()),
    }
}

fn wait_ready() {
    std::thread::sleep(std::time::Duration::from_millis(1))
}

fn transmit(writer: &mut impl Write, bytes: &[u8]) -> io::Result<()> {
    transmit_while(writer, bytes, || true, wait_ready).map(|_| ())
}

pub(super) fn transmit_while(
    writer: &mut impl Write,
    mut bytes: &[u8],
    mut retry: impl FnMut() -> bool,
    mut wait: impl FnMut(),
) -> io::Result<bool> {
    // A partial write must never replay the prefix. Retry only on this
    // worker, with a finite budget, then invalidate the whole output.
    let mut started = false;
    for attempt in 0..12 {
        if attempt != 0 && !started && !retry() {
            return Ok(false);
        }
        match writer.write(bytes) {
            Ok(0) => {
                return Err(io::Error::new(
                    io::ErrorKind::WriteZero,
                    "sortie MIDI fermée",
                ))
            }
            Ok(n) => {
                started = true;
                bytes = bytes.get(n..).ok_or(io::ErrorKind::InvalidData)?;
                if bytes.is_empty() {
                    return Ok(true);
                }
            }
            Err(e) if e.kind() == io::ErrorKind::Interrupted => (),
            Err(e) if e.kind() == io::ErrorKind::WouldBlock => wait(),
            Err(e) => return Err(e),
        }
    }
    Err(io::Error::new(
        io::ErrorKind::TimedOut,
        "sortie MIDI bloquée",
    ))
}

#[cfg(target_os = "linux")]
pub(super) use native::{list, Capture, OutputPort};

#[cfg(target_os = "linux")]
mod native {
    use super::*;
    use crate::midi_native::{worker, MAX_ENDPOINTS};
    use std::{
        fs::{self, File, Metadata, OpenOptions},
        os::unix::fs::{FileTypeExt, MetadataExt, OpenOptionsExt},
        path::Path,
    };

    const ROOT: &str = "/dev/snd";

    fn small(path: &str, max: usize) -> io::Result<Vec<u8>> {
        let mut bytes = Vec::new();
        File::open(path)?
            .take(max as u64 + 1)
            .read_to_end(&mut bytes)?;
        if bytes.len() > max {
            return Err(invalid());
        }
        Ok(bytes)
    }

    fn inspect(node: &str, monitor_input: bool) -> io::Result<(Metadata, Endpoint)> {
        let (card, device) = numbers(node).ok_or_else(invalid)?;
        let path = Path::new(ROOT).join(node);
        let meta = fs::symlink_metadata(&path)?;
        if !meta.file_type().is_char_device() || fs::canonicalize(&path)? != path {
            return Err(invalid());
        }
        let sys = small(&format!("/sys/class/sound/{node}/dev"), 32)?;
        if sys_device(std::str::from_utf8(&sys).map_err(|_| invalid())?) != Some(meta.rdev()) {
            return Err(invalid());
        }
        let card_id = small(&format!("/proc/asound/card{card}/id"), 32)?;
        let info = small(&format!("/proc/asound/card{card}/midi{device}"), 65_536)?;
        if monitor_input && overrun(&info) {
            return Err(io::Error::other("débordement de l’entrée ALSA"));
        }
        let endpoint = describe(
            node,
            meta.rdev(),
            card_id.strip_suffix(b"\n").unwrap_or(&card_id),
            &info,
        )?;
        Ok((meta, endpoint))
    }

    pub(crate) fn list() -> io::Result<Vec<Endpoint>> {
        let mut ports = Vec::new();
        let entries = match fs::read_dir(ROOT) {
            Ok(entries) => entries,
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(ports),
            Err(e) => return Err(e),
        };
        for (i, entry) in entries.enumerate() {
            if i >= 4096 {
                return Err(io::Error::other("trop de fichiers dans /dev/snd"));
            }
            let name = entry?.file_name();
            let Some(node) = name.to_str() else { continue };
            if numbers(node).is_none() {
                continue;
            }
            let Ok((_, endpoint)) = inspect(node, false) else {
                continue;
            };
            if ports.len() >= MAX_ENDPOINTS {
                return Err(io::Error::other("trop de ports ALSA"));
            }
            ports.push(endpoint);
        }
        Ok(ports)
    }

    struct Port {
        file: File,
        node: String,
        endpoint: Endpoint,
        input: bool,
    }

    fn flags() -> io::Result<i32> {
        // Linux UAPI: O_NONBLOCK | O_NOCTTY | O_NOFOLLOW. ARM and x86
        // assign different values to O_NOFOLLOW and O_LARGEFILE.
        #[cfg(any(target_arch = "x86", target_arch = "x86_64", target_arch = "riscv64"))]
        {
            Ok(0x800 | 0x100 | 0x20000)
        }
        #[cfg(any(target_arch = "aarch64", target_arch = "arm"))]
        {
            Ok(0x800 | 0x100 | 0x8000)
        }
        #[cfg(not(any(
            target_arch = "x86",
            target_arch = "x86_64",
            target_arch = "riscv64",
            target_arch = "aarch64",
            target_arch = "arm"
        )))]
        {
            Err(io::Error::new(
                io::ErrorKind::Unsupported,
                "ABI MIDI Linux indisponible",
            ))
        }
    }

    impl Port {
        fn open(id: &str, input: bool) -> io::Result<Self> {
            let node = id
                .strip_prefix("raw-")
                .and_then(|s| s.split_once('-'))
                .map(|(n, _)| n)
                .ok_or_else(invalid)?;
            let (meta, endpoint) = inspect(node, false)?;
            if endpoint.id != id
                || !(if input {
                    endpoint.input
                } else {
                    endpoint.output
                })
            {
                return Err(invalid());
            }
            let file = OpenOptions::new()
                .read(input)
                .write(!input)
                .custom_flags(flags()?)
                .open(Path::new(ROOT).join(node))?;
            let port = Self {
                file,
                node: node.into(),
                endpoint,
                input,
            };
            port.verify(meta)?;
            port.health()?;
            Ok(port)
        }

        fn verify(&self, expected: Metadata) -> io::Result<()> {
            let opened = self.file.metadata()?;
            if !opened.file_type().is_char_device()
                || opened.dev() != expected.dev()
                || opened.ino() != expected.ino()
                || opened.rdev() != expected.rdev()
            {
                return Err(io::Error::other("port ALSA remplacé"));
            }
            Ok(())
        }

        fn health(&self) -> io::Result<()> {
            let (current, endpoint) = inspect(&self.node, self.input)?;
            if endpoint != self.endpoint {
                return Err(io::Error::other("port ALSA modifié"));
            }
            self.verify(current)
        }
    }

    pub(crate) struct Capture(Port, Feeder);
    impl Capture {
        pub(crate) fn open(id: &str, feeder: Feeder) -> io::Result<Self> {
            Port::open(id, true).map(|port| Self(port, feeder))
        }
    }
    impl worker::Driver for Capture {
        fn step(&mut self) -> io::Result<bool> {
            receive(&mut self.0.file, &self.1)
        }
        fn health(&mut self) -> io::Result<()> {
            self.0.health()
        }
        fn close(self) -> io::Result<()> {
            Ok(())
        }
    }

    pub(crate) struct OutputPort(Port);
    impl OutputPort {
        pub(crate) fn open(id: &str) -> io::Result<Self> {
            Port::open(id, false).map(Self)
        }
    }
    impl worker::Sender for OutputPort {
        fn write(&mut self, bytes: &[u8]) -> io::Result<()> {
            transmit(&mut self.0.file, bytes)
        }
        fn write_cue(&mut self, bytes: &[u8], retry: &mut dyn FnMut() -> bool) -> io::Result<bool> {
            transmit_while(&mut self.0.file, bytes, retry, wait_ready)
        }
        fn write_clock(&mut self) -> io::Result<()> {
            transmit_clock(&mut self.0.file)
        }
        fn write_quarter(&mut self, bytes: &[u8; 2]) -> io::Result<()> {
            transmit_once(&mut self.0.file, bytes)
        }
        fn write_locate(&mut self, bytes: &[u8; 10], cutoff: Instant) -> io::Result<()> {
            if Instant::now() >= cutoff {
                return Err(io::ErrorKind::TimedOut.into());
            }
            transmit_once(&mut self.0.file, bytes)
        }
        fn health(&mut self) -> io::Result<()> {
            self.0.health()
        }
        fn close(self) -> io::Result<()> {
            Ok(())
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::midi_native::Input;

    #[test]
    fn raw_identity_checks_card_name_direction_and_substreams() {
        for bad in [
            "",
            "midiC0D00",
            "midiC+1D1",
            "midiC0D256",
            "midiC0D0/..",
            "umpC0D0",
        ] {
            assert_eq!(numbers(bad), None);
        }
        assert_eq!(numbers("midiC255D0"), Some((255, 0)));
        assert_eq!(sys_device("116:8\n"), Some(0x7408));
        assert_eq!(sys_device("116:264\n"), Some(0x107408));
        assert_eq!(sys_device("116:1048576"), None);
        assert!(!overrun(b"  Overruns     : 0\n"));
        assert!(!overrun(b"  Rx bytes     : 45678\n"));
        assert!(overrun(b"  Rx bytes     : 1\n  Overruns     : 7\n"));
        let label = "Éclair 🎛\n\nType: Legacy\nOutput 0\n  Tx bytes : 45\nInput 0\n";
        let show = |card: &[u8], text: &str| describe("midiC0D1", 0x7408, card, text.as_bytes());
        let endpoint = show(b"A", label).unwrap();
        assert_eq!(endpoint.name, "Éclair 🎛");
        assert!(endpoint.input && endpoint.output);
        assert_ne!(endpoint.id, show(b"B", label).unwrap().id);
        assert_ne!(endpoint.id, show(b"A", "Autre\nInput 0\n").unwrap().id);
        assert!(!show(b"A", &format!("{label}Output 1\n")).unwrap().output);
        assert!(show(b"A", "A\nType: UMP\nInput 0\n").is_err());
        assert!(show(b"A", "A\nOutput 0\nOutput 1\n").is_err());
    }

    #[test]
    fn raw_input_streams_in_fixed_blocks_and_rejects_eof() {
        let (mut port, producer) = Input::memory();
        let mut reader = &[0x7f; MAX_PACKET + 1][..];
        for size in [MAX_PACKET, 1] {
            assert!(receive(&mut reader, &producer).unwrap());
            assert_eq!(port.try_recv().unwrap().unwrap().as_bytes().len(), size);
        }
        assert_eq!(
            receive(&mut reader, &producer).unwrap_err().kind(),
            io::ErrorKind::UnexpectedEof
        );
    }

    #[test]
    fn leased_clock_attempts_exactly_one_byte_once_even_when_interrupted() {
        struct Once(Option<io::Result<usize>>);
        impl Write for Once {
            fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
                assert_eq!(bytes, &[0xf8]);
                self.0.take().expect("unexpected clock retry")
            }
            fn flush(&mut self) -> io::Result<()> {
                panic!("no clock flush")
            }
        }
        for (attempt, expected) in [
            (Ok(1), Ok(())),
            (Ok(0), Err(io::ErrorKind::WriteZero)),
            (Ok(2), Err(io::ErrorKind::InvalidData)),
            (
                Err(io::ErrorKind::WouldBlock),
                Err(io::ErrorKind::WouldBlock),
            ),
            (
                Err(io::ErrorKind::Interrupted),
                Err(io::ErrorKind::Interrupted),
            ),
            (
                Err(io::ErrorKind::BrokenPipe),
                Err(io::ErrorKind::BrokenPipe),
            ),
        ] {
            let mut writer = Once(Some(attempt.map_err(io::Error::from)));
            assert_eq!(transmit_clock(&mut writer).map_err(|e| e.kind()), expected);
            assert!(writer.0.is_none());
        }
    }

    #[test]
    fn partial_mtc_is_terminal_and_never_retried() {
        struct Once(usize, usize);
        impl Write for Once {
            fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
                assert_eq!(self.0, bytes.len());
                self.0 = 0;
                Ok(self.1)
            }
            fn flush(&mut self) -> io::Result<()> {
                panic!("no flush for MTC")
            }
        }
        let locate = [0xf0, 0x7f, 0x7f, 1, 1, 0, 0, 0, 0, 0xf7];
        for bytes in [[0xf1, 3].as_slice(), locate.as_slice()] {
            for n in 0..=bytes.len() + 1 {
                let mut script = Once(bytes.len(), n);
                let result = transmit_once(&mut script, bytes).map_err(|e| e.kind());
                assert_eq!(script.0, 0);
                assert_eq!(
                    result,
                    match n {
                        0 => Err(io::ErrorKind::WriteZero),
                        n if n == bytes.len() => Ok(()),
                        _ => Err(io::ErrorKind::InvalidData),
                    }
                );
            }
        }
    }

    #[test]
    fn raw_output_retries_only_the_unwritten_suffix() {
        struct Script(Vec<u8>, usize);
        impl Write for Script {
            fn write(&mut self, s: &[u8]) -> io::Result<usize> {
                self.1 += 1;
                match self.1 {
                    2 => Err(io::ErrorKind::Interrupted.into()),
                    3 => Err(io::ErrorKind::WouldBlock.into()),
                    6.. => Ok(0),
                    _ => {
                        self.0.push(s[0]);
                        Ok(1)
                    }
                }
            }
            fn flush(&mut self) -> io::Result<()> {
                Ok(())
            }
        }
        let mut writer = Script(Vec::new(), 0);
        transmit(&mut writer, &[0x90, 1, 2]).unwrap();
        assert_eq!(writer.0, [0x90, 1, 2]);
        assert_eq!(
            transmit(&mut writer, &[0xf8]).unwrap_err().kind(),
            io::ErrorKind::WriteZero
        );
    }
}
