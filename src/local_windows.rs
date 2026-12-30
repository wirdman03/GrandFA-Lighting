//! One private local Windows console per show. Only this worker uses the pipe.
//! The render thread holds the file lock until exit and never waits on a client.
use std::io;

const MAX_LINE: usize = 65_536;

#[derive(Default)]
struct Lines(Vec<u8>);

impl Lines {
    // Each connection owns its unfinished line. EOF is never a command terminator.
    fn feed(
        &mut self,
        bytes: &[u8],
        mut command: impl FnMut(&str) -> io::Result<bool>,
    ) -> io::Result<bool> {
        for part in bytes.split_inclusive(|&b| b == b'\n') {
            let complete = part.ends_with(b"\n");
            if self.0.len() + part.len() > MAX_LINE - usize::from(!complete) {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidData,
                    "commande trop longue",
                ));
            }
            self.0.extend_from_slice(part);
            if complete {
                let line = std::str::from_utf8(&self.0)
                    .map_err(|e| io::Error::new(io::ErrorKind::InvalidData, e))?;
                // Match stdin.lines() and the Unix operator. Preserve spaces
                // and any other bytes checked by canonical command parsers.
                let line = line.strip_suffix('\n').unwrap();
                let line = line.strip_suffix('\r').unwrap_or(line);
                if !command(line)? {
                    return Ok(false);
                }
                self.0.clear();
            }
        }
        Ok(true)
    }
}

// Bind to the mounted volume and the directory itself. Never use a path or
// an unchecked command-line string in a pipe name. Keep in sync with Python.
fn show_key(path: &str, serial: u64, file_id: [u8; 16]) -> io::Result<String> {
    let invalid = || io::Error::other("ce dossier ne possède pas d’identité locale sûre");
    let volume = path.get(11..47).ok_or_else(invalid)?;
    if !path
        .get(..11)
        .is_some_and(|s| s.eq_ignore_ascii_case(r"\\?\Volume{"))
        || path.get(47..49) != Some("}\\")
        || !volume.bytes().enumerate().all(|(i, b)| {
            if matches!(i, 8 | 13 | 18 | 23) {
                b == b'-'
            } else {
                b.is_ascii_hexdigit()
            }
        })
        || file_id == [0; 16]
    {
        return Err(invalid());
    }
    let id = u128::from_be_bytes(file_id);
    Ok(format!(
        "{}-{serial:016x}-{id:032x}",
        volume.to_ascii_lowercase()
    ))
}

const PIPE_REJECT_REMOTE_CLIENTS: u32 = 0x8;
const PIPE_MODE: u32 = PIPE_REJECT_REMOTE_CLIENTS; // byte stream, blocking mode + OVERLAPPED
const PIPE_OPEN: u32 = 0x4000_0000 | 0x0008_0000 | 3; // OVERLAPPED, FIRST_PIPE_INSTANCE, DUPLEX

#[cfg(windows)]
pub use windows::start;

#[cfg(windows)]
mod windows {
    use super::{show_key, Lines, PIPE_MODE, PIPE_OPEN};
    use crate::control::Editor;
    use std::{
        ffi::{c_char, c_void, CStr},
        fs::{File, OpenOptions},
        io,
        mem::size_of,
        os::windows::{
            fs::{MetadataExt, OpenOptionsExt},
            io::{AsRawHandle, FromRawHandle, OwnedHandle, RawHandle},
        },
        ptr::{null, null_mut},
        sync::mpsc::Receiver,
        thread,
        time::Duration,
    };

    type Handle = RawHandle;
    type Ptr = *mut c_void;

    // Layouts from minwinbase.h, winbase.h and winnt.h. Offset fields encode
    // the 8-byte union in OVERLAPPED. These definitions also match 32-bit Win32.
    #[repr(C)]
    #[derive(Default)]
    struct FileId {
        serial: u64,
        id: [u8; 16],
    }

    #[repr(C)]
    struct Security {
        length: u32,
        descriptor: Ptr,
        inherit: i32,
    }

    #[repr(C)]
    struct Overlapped {
        internal: usize,
        internal_high: usize,
        offsets: [u32; 2],
        event: Handle,
    }

    #[link(name = "kernel32")]
    extern "system" {
        fn GetCurrentProcess() -> Handle;
        fn GetFileInformationByHandleEx(file: Handle, class: u32, info: Ptr, size: u32) -> i32;
        fn GetFinalPathNameByHandleW(file: Handle, buf: *mut u16, size: u32, flags: u32) -> u32;
        fn LocalFree(memory: Ptr) -> Ptr;
        fn CreateNamedPipeW(
            name: *const u16,
            open: u32,
            mode: u32,
            instances: u32,
            out_size: u32,
            in_size: u32,
            wait: u32,
            attrs: *const Security,
        ) -> Handle;
        fn ConnectNamedPipe(pipe: Handle, op: *mut Overlapped) -> i32;
        fn DisconnectNamedPipe(pipe: Handle) -> i32;
        fn CreateEventW(
            attrs: *const c_void,
            manual: i32,
            initial: i32,
            name: *const u16,
        ) -> Handle;
        fn ReadFile(pipe: Handle, buf: Ptr, len: u32, got: *mut u32, op: *mut Overlapped) -> i32;
        fn WriteFile(
            pipe: Handle,
            buf: *const c_void,
            len: u32,
            sent: *mut u32,
            op: *mut Overlapped,
        ) -> i32;
        fn CancelIoEx(pipe: Handle, op: *mut Overlapped) -> i32;
        fn GetOverlappedResult(pipe: Handle, op: *mut Overlapped, done: *mut u32, wait: i32)
            -> i32;
        fn WaitForSingleObject(handle: Handle, timeout: u32) -> u32;
    }

    #[link(name = "advapi32")]
    extern "system" {
        fn OpenProcessToken(process: Handle, access: u32, token: *mut Handle) -> i32;
        fn GetTokenInformation(
            token: Handle,
            class: u32,
            data: Ptr,
            size: u32,
            used: *mut u32,
        ) -> i32;
        fn ConvertSidToStringSidA(sid: Ptr, text: *mut *mut c_char) -> i32;
        fn ConvertStringSecurityDescriptorToSecurityDescriptorA(
            text: *const c_char,
            revision: u32,
            descriptor: *mut Ptr,
            size: *mut u32,
        ) -> i32;
    }

    fn checked(success: i32) -> io::Result<()> {
        if success == 0 {
            Err(io::Error::last_os_error())
        } else {
            Ok(())
        }
    }

    fn owned(handle: Handle) -> io::Result<OwnedHandle> {
        if handle.is_null() || handle == (-1isize) as Handle {
            Err(io::Error::last_os_error())
        } else {
            // All callers pass a fresh CloseHandle-compatible return value.
            Ok(unsafe { OwnedHandle::from_raw_handle(handle) })
        }
    }

    fn identity() -> io::Result<String> {
        let directory = OpenOptions::new()
            .access_mode(0x80) // FILE_READ_ATTRIBUTES
            .custom_flags(0x0200_0000) // FILE_FLAG_BACKUP_SEMANTICS for a directory
            .open(".")?;
        let handle = directory.as_raw_handle();
        let mut info = FileId::default();
        let mut path = vec![0u16; 32_768];
        // Both output buffers live through these synchronous calls. Requiring
        // VOLUME_NAME_GUID excludes UNC shares and mapped network drives.
        let len = unsafe {
            checked(GetFileInformationByHandleEx(
                handle,
                18,
                (&mut info as *mut FileId).cast(),
                size_of::<FileId>() as u32,
            ))?;
            GetFinalPathNameByHandleW(handle, path.as_mut_ptr(), path.len() as u32, 1)
        };
        if len == 0 {
            return Err(io::Error::last_os_error());
        }
        if len as usize >= path.len() {
            return Err(io::Error::other("nom de volume trop long"));
        }
        show_key(
            &String::from_utf16_lossy(&path[..len as usize]),
            info.serial,
            info.id,
        )
    }

    struct Allocation(Ptr);
    impl Drop for Allocation {
        fn drop(&mut self) {
            // ConvertSid... / ConvertStringSecurity... allocate with LocalAlloc.
            unsafe {
                LocalFree(self.0);
            }
        }
    }

    fn private_descriptor() -> io::Result<Allocation> {
        let mut token = null_mut();
        let mut user = [0usize; 64]; // aligned TOKEN_USER and SID (maximum SID size 68)
        let mut size = 0;
        let mut text = null_mut();
        let mut sd = null_mut();
        // TOKEN_QUERY, TokenUser. The first field of TOKEN_USER is the SID pointer,
        // valid until user is dropped. Win32 supplies a NUL-terminated ASCII SID.
        unsafe {
            checked(OpenProcessToken(GetCurrentProcess(), 8, &mut token))?;
            let token = owned(token)?;
            checked(GetTokenInformation(
                token.as_raw_handle(),
                1,
                user.as_mut_ptr().cast(),
                size_of::<[usize; 64]>() as u32,
                &mut size,
            ))?;
            checked(ConvertSidToStringSidA(user[0] as Ptr, &mut text))?;
            let _sid = Allocation(text.cast());
            let sid = CStr::from_ptr(text).to_str().map_err(io::Error::other)?;
            // Protected DACL, only this user. FILE_GENERIC_READ/WRITE without
            // FILE_CREATE_PIPE_INSTANCE (also known as FILE_APPEND_DATA).
            let acl = format!("D:P(A;;0x0012019b;;;{sid})\0");
            checked(ConvertStringSecurityDescriptorToSecurityDescriptorA(
                acl.as_ptr().cast(),
                1,
                &mut sd,
                null_mut(),
            ))?;
        }
        Ok(Allocation(sd))
    }

    struct Pipe(OwnedHandle);

    impl Pipe {
        fn create(key: &str) -> io::Result<Self> {
            let descriptor = private_descriptor()?;
            let attrs = Security {
                length: size_of::<Security>() as u32,
                descriptor: descriptor.0,
                inherit: 0,
            };
            let name: Vec<u16> = format!("\\\\.\\pipe\\Lanterne-v1-{key}\0")
                .encode_utf16()
                .collect();
            // Security descriptor and UTF-16 name remain valid through creation.
            let handle = unsafe {
                CreateNamedPipeW(
                    name.as_ptr(),
                    PIPE_OPEN,
                    PIPE_MODE,
                    1,
                    131_072,
                    65_536,
                    250,
                    &attrs,
                )
            };
            Ok(Self(owned(handle)?))
        }

        fn raw(&self) -> Handle {
            self.0.as_raw_handle()
        }
    }

    // One manual-reset event per operation. A pending read may overlap a write
    // of monitor frames. On every failure path, including unwinding, wait for
    // cancellation before allowing the kernel's buffers or event to be freed.
    struct Pending {
        pipe: Handle,
        op: *mut Overlapped,
    }
    impl Drop for Pending {
        fn drop(&mut self) {
            if !self.op.is_null() {
                let mut done = 0;
                // The request may complete between timeout and cancellation.
                // GetOverlappedResult(TRUE) is required in either case.
                unsafe {
                    CancelIoEx(self.pipe, self.op);
                    GetOverlappedResult(self.pipe, self.op, &mut done, 1);
                }
            }
        }
    }

    impl Pipe {
        fn operation(
            &self,
            start: impl FnOnce(*mut Overlapped) -> i32,
            interval: u32,
            mut idle: impl FnMut() -> io::Result<()>,
        ) -> io::Result<usize> {
            // Anonymous manual-reset event, not inherited by child processes.
            let event = owned(unsafe { CreateEventW(null(), 1, 0, null()) })?;
            let mut op = Overlapped {
                internal: 0,
                internal_high: 0,
                offsets: [0; 2],
                event: event.as_raw_handle(),
            };
            let ptr = &raw mut op;
            let waiting = start(ptr) == 0;
            if waiting {
                let error = io::Error::last_os_error();
                if error.raw_os_error() != Some(997) {
                    // ERROR_IO_PENDING
                    return Err(error);
                }
            }
            let mut pending = Pending {
                pipe: self.raw(),
                op: ptr,
            };
            if waiting {
                loop {
                    // The event and op outlive pending, including its Drop handler.
                    match unsafe { WaitForSingleObject(event.as_raw_handle(), interval) } {
                        0 => break,
                        258 => idle()?, // WAIT_TIMEOUT
                        _ => return Err(io::Error::last_os_error()),
                    }
                }
            }
            let mut done = 0;
            let result = unsafe { GetOverlappedResult(self.raw(), ptr, &mut done, 1) };
            pending.op = null_mut();
            checked(result)?;
            Ok(done as usize)
        }

        fn connect(&self, frames: &Receiver<String>) -> io::Result<()> {
            let result = self.operation(
                |op| unsafe { ConnectNamedPipe(self.raw(), op) },
                100,
                || {
                    discard(frames);
                    Ok(())
                },
            );
            match result {
                // A client won the race between CreateNamedPipe and ConnectNamedPipe.
                Err(e) if e.raw_os_error() == Some(535) => Ok(()),
                other => other.map(|_| ()),
            }
        }

        fn write(&self, bytes: &[u8]) -> io::Result<()> {
            let len = u32::try_from(bytes.len()).map_err(io::Error::other)?;
            // bytes remains alive and immutable until operation returns.
            let sent = self.operation(
                |op| unsafe { WriteFile(self.raw(), bytes.as_ptr().cast(), len, null_mut(), op) },
                250,
                || Err(io::ErrorKind::TimedOut.into()),
            )?;
            if sent != bytes.len() {
                return Err(io::ErrorKind::WriteZero.into());
            }
            Ok(())
        }

        fn frames(&self, frames: &Receiver<String>) -> io::Result<()> {
            let mut batch = String::new();
            for frame in frames.try_iter().take(64) {
                batch.push_str(&frame);
                batch.push('\n');
            }
            if !batch.is_empty() {
                self.write(batch.as_bytes())?;
            }
            Ok(())
        }

        fn serve(&self, editor: &mut Editor, frames: &Receiver<String>) -> io::Result<()> {
            discard(frames);
            self.write(format!("LANTERNE/1 {}\n", std::process::id()).as_bytes())?;
            let mut buffer = [0u8; 8192];
            let mut lines = Lines::default();
            loop {
                // This worker is the only reader. The idle task only writes,
                // so the kernel is the exclusive user of buffer until completion.
                let n = self.operation(
                    |op| unsafe {
                        ReadFile(
                            self.raw(),
                            buffer.as_mut_ptr().cast(),
                            buffer.len() as u32,
                            null_mut(),
                            op,
                        )
                    },
                    12,
                    || self.frames(frames),
                )?;
                if n == 0 {
                    return Err(io::ErrorKind::UnexpectedEof.into());
                }
                let keep = lines.feed(&buffer[..n], |line| {
                    let Some(mut answer) = editor.line(line) else {
                        return Ok(false);
                    };
                    answer.push('\n');
                    self.write(answer.as_bytes())?;
                    Ok(true)
                })?;
                if !keep {
                    return Ok(()); // QUIT
                }
                self.frames(frames)?;
            }
        }

        fn run(self, mut editor: Editor, frames: Receiver<String>) {
            loop {
                let connected = self.connect(&frames).is_ok();
                if connected {
                    if self.serve(&mut editor, &frames).is_ok() {
                        return;
                    }
                    // The next client cannot connect until RELEASE and transport
                    // disarming have finished and the old byte stream is discarded.
                    editor.disconnect();
                }
                // No FlushFileBuffers here: a stuck reader must never stall release.
                unsafe {
                    DisconnectNamedPipe(self.raw());
                }
                if !connected {
                    thread::sleep(Duration::from_millis(25));
                }
            }
        }
    }

    fn discard(frames: &Receiver<String>) {
        for _ in frames.try_iter().take(128) {}
    }

    pub struct Endpoint {
        _lock: File,
    }

    pub fn start(key: &str, editor: Editor, frames: Receiver<String>) -> io::Result<Endpoint> {
        if identity()? != key {
            return Err(io::Error::other("le dossier du spectacle a changé"));
        }
        // Sharing mode zero blocks other engines, renames and deletion. Never
        // truncate or unlink: the zero-byte marker is deliberately reusable.
        let lock = OpenOptions::new()
            .read(true)
            .write(true)
            .create(true)
            .truncate(false)
            .share_mode(0)
            .custom_flags(0x0020_0000) // FILE_FLAG_OPEN_REPARSE_POINT
            .open(".lanterne-session.lock")?;
        let metadata = lock.metadata()?;
        if !metadata.is_file() || metadata.len() != 0 || metadata.file_attributes() & 0x400 != 0 {
            return Err(io::Error::other("verrou de spectacle invalide"));
        }
        let pipe = Pipe::create(key)?;
        thread::Builder::new()
            .name("lanterne-console".into())
            .spawn(move || pipe.run(editor, frames))?;
        Ok(Endpoint { _lock: lock })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn same_show_via_different_paths() {
        let volume = r"\\?\Volume{34ab9012-f123-8542-acc1-047378ffeefc}\";
        let id = *b"0123456789ABCDEF";
        let key = show_key(&format!("{volume}création"), 17, id).unwrap();
        assert_eq!(key, "34ab9012-f123-8542-acc1-047378ffeefc-0000000000000011-30313233343536373839414243444546");
        assert_eq!(show_key(&volume.to_uppercase(), 17, id).unwrap(), key);
        assert_ne!(show_key(volume, 18, id).unwrap(), key);
        assert!(show_key(volume, 17, [0; 16]).is_err());
        for invalid in [
            r"\\host\share\show",
            r"\\?\UNC\host\share",
            r"D:\show",
            "💡💡💡💡",
            &volume.replace('a', "/"),
        ] {
            assert!(show_key(invalid, 17, id).is_err());
        }
        assert_eq!(PIPE_MODE & 8, 8);
        assert_eq!(PIPE_OPEN & 0x4008_0003, 0x4008_0003);
    }

    #[test]
    fn no_replay_across_disconnect_or_quit() {
        let mut commands = Vec::new();
        let mut submit = |line: &str| {
            commands.push(line.to_owned());
            Ok(line != "QUIT")
        };
        let mut first = Lines::default();
        first.feed(b"HELLO \xc3", &mut submit).unwrap();
        first.feed(b"\xa9\nGO 1\nMASTER 0", &mut submit).unwrap();
        drop(first);
        let mut second = Lines::default();
        assert!(!second.feed(b"STATUS\r\nQUIT\nGO 2\n", &mut submit).unwrap());
        assert_eq!(commands, ["HELLO é", "GO 1", "STATUS", "QUIT"]);
    }

    #[test]
    fn patch_line_framing_preserves_the_command_and_its_spaces() {
        let mut commands = Vec::new();
        let mut lines = Lines::default();
        let mut keep = |s: &str| {
            commands.push(s.to_owned());
            Ok(true)
        };
        lines
            .feed(b"PATCHEDIT 2 3 FIXDELETE 1\r", &mut keep)
            .unwrap();
        lines
            .feed(b"\nPOOLCHANGE 8 1 P 1 DELETE \n", &mut keep)
            .unwrap();
        assert_eq!(
            commands,
            ["PATCHEDIT 2 3 FIXDELETE 1", "POOLCHANGE 8 1 P 1 DELETE "]
        );
    }

    #[test]
    fn framing_limit_includes_newline() {
        let mut lines = Lines::default();
        let mut long = vec![b'x'; MAX_LINE - 1];
        assert!(lines.feed(&long, |_| panic!("incomplete")).unwrap());
        assert!(lines.feed(b"\n", |s| Ok(s.len() == MAX_LINE - 1)).unwrap());
        long.push(b'x');
        assert!(lines.feed(&long, |_| panic!("overflow")).is_err());
        assert!(Lines::default()
            .feed(b"\xff\n", |_| panic!("invalid UTF-8"))
            .is_err());
    }
}
