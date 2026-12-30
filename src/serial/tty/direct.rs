//! Open DMX. Only the dedicated worker may call these operations.
//! No write, purge, drain or BREAK during installation.
use super::{c_int, c_ulong, checked, ioctl, lock, File, Guard, Settings, Word, LOCK_UN};
use crate::serial::direct::Line;
use std::{
    io::{self, Write},
    os::fd::AsRawFd,
};

const BAUD: Word = 250_000;

// Darwin LP64 sys/{termios,ttycom,ioccom}.h, IOKit/serial/ioss.h.
#[cfg(target_os = "macos")]
mod abi {
    pub(super) const NONBLOCK: i32 = 4;
    pub(super) const CSTOPB: u64 = 0x400;
    pub(super) const TCOFLUSH: i32 = 2;
    pub(super) const TIOCOUTQ: u64 = 0x4004_7473;
    pub(super) const TIOCSBRK: u64 = 0x2000_747b;
    pub(super) const TIOCCBRK: u64 = 0x2000_747a;
    // _IOW('T', 2, speed_t), 8 bytes on both supported macOS architectures.
    pub(super) const IOSSIOSPEED: u64 = 0x8008_5402;
}

// Linux x86_64 and arm64, UAPI asm-generic/{termbits,termbits-common,ioctls}.h.
#[cfg(target_os = "linux")]
mod abi {
    pub(super) const NONBLOCK: i32 = 0x800;
    pub(super) const CSTOPB: u32 = 0x40;
    pub(super) const BOTHER: u32 = 0x1000;
    pub(super) const IBSHIFT: u32 = 16;
    pub(super) const TCOFLUSH: i32 = 1;
    pub(super) const TIOCOUTQ: u64 = 0x5411;
    pub(super) const TIOCMGET: u64 = 0x5415;
    pub(super) const TIOCSBRK: u64 = 0x5427;
    pub(super) const TIOCCBRK: u64 = 0x5428;
}

use abi::*;

extern "C" {
    fn fcntl(fd: c_int, op: c_int, ...) -> c_int;
    fn tcflush(fd: c_int, queue_selector: c_int) -> c_int;
}

fn access(file: &File) -> io::Result<()> {
    // SAFETY: F_GETFL takes only the live file descriptor and operation.
    let flags = unsafe { fcntl(file.as_raw_fd(), 3) };
    if flags == -1 {
        return Err(io::Error::last_os_error());
    }
    if flags & (3 | NONBLOCK) != (2 | NONBLOCK) {
        return Err(io::Error::other(
            "port Open DMX requis en lecture-écriture non bloquante",
        ));
    }
    Ok(())
}

fn profile(before: Settings) -> io::Result<Settings> {
    let mut wanted = before.binary()?;
    wanted.control |= CSTOPB;
    #[cfg(target_os = "linux")]
    {
        let mask = super::CBAUD;
        wanted.control &= !(mask | mask << IBSHIFT);
        wanted.control |= BOTHER | BOTHER << IBSHIFT;
        wanted.ispeed = BAUD;
        wanted.ospeed = BAUD;
    }
    Ok(wanted)
}

fn queued(file: &File) -> io::Result<u32> {
    let mut bytes: c_int = -1;
    // SAFETY: both TIOCOUTQ implementations return a single int.
    checked(|| unsafe { ioctl(file.as_raw_fd(), TIOCOUTQ, &raw mut bytes) })?;
    u32::try_from(bytes).map_err(|_| io::Error::other("taille de file série invalide"))
}

fn idle(file: &File) -> io::Result<()> {
    if queued(file)? != 0 {
        return Err(io::ErrorKind::WouldBlock.into());
    }
    Ok(())
}

fn signal(file: &File, active: bool) -> io::Result<()> {
    let request: c_ulong = if active { TIOCSBRK } else { TIOCCBRK };
    // SAFETY: both requests are void. Supply a null third argument.
    checked(|| unsafe { ioctl(file.as_raw_fd(), request, std::ptr::null_mut::<u8>()) })
}

fn check_profile(file: &File, expected: Settings) -> io::Result<()> {
    #[cfg(target_os = "macos")]
    if super::integer(file, super::TIOCGETD)? != 0 {
        return Err(io::Error::other("discipline de terminal incompatible"));
    }
    if Settings::read(file)? != expected {
        return Err(io::Error::other("profil du port Open DMX non confirmé"));
    }
    Ok(())
}

#[cfg(target_os = "macos")]
fn speed(file: &File, expected: Settings) -> io::Result<Settings> {
    let rate = BAUD;
    // SAFETY: the request encodes the size of the input speed_t above.
    checked(|| unsafe { ioctl(file.as_raw_fd(), IOSSIOSPEED, &raw const rate) })?;
    reported_profile(expected, Settings::read(file)?)
}

#[cfg(target_os = "macos")]
fn reported_profile(expected: Settings, visible: Settings) -> io::Result<Settings> {
    // IOSSIOSPEED can bypass the termios speed fields. Only the ioctl's
    // success and the visible profile are observable, not physical baud.
    let requested = Settings {
        ispeed: BAUD,
        ospeed: BAUD,
        ..expected
    };
    if visible != expected && visible != requested {
        return Err(io::Error::other("profil Open DMX modifié par le pilote"));
    }
    Ok(visible)
}

struct Raw {
    guard: Option<Guard>,
    expected: Settings,
    break_pending: bool,
}

pub(super) fn open(file: File) -> io::Result<Box<dyn Line>> {
    let mut guard = Guard::acquire(file)?;
    let file = &guard.file;
    access(file)?;
    let before = Settings::read(file)?;
    let expected = profile(before)?;
    #[cfg(target_os = "linux")]
    {
        // Linux can report success for TIOCSBRK on a tty without break_ctl.
        // Require a serial modem-status read as well, excluding bare PTYs.
        // Neither this nor TIOCOUTQ certifies the hardware or its timing.
        let mut status: c_int = 0;
        // SAFETY: TIOCMGET writes one int and changes no modem lines.
        checked(|| unsafe { ioctl(file.as_raw_fd(), TIOCMGET, &raw mut status) })?;
    }
    idle(file)?;
    // Even if already in 8N2, restore the original termios after IOSSIOSPEED.
    guard.original = Some(before);
    let mut raw = Raw {
        guard: Some(guard),
        expected,
        break_pending: false,
    };
    if let Err(error) = raw.configure() {
        if let Err(rollback) = raw.restore() {
            return Err(io::Error::other(format!(
                "{error} · restauration du port impossible : {rollback}"
            )));
        }
        return Err(error);
    }
    Ok(Box::new(raw))
}

impl Raw {
    fn configure(&mut self) -> io::Result<()> {
        self.expected.apply(self.file()?)?;
        #[cfg(target_os = "macos")]
        {
            self.verify()?;
            self.expected = speed(self.file()?, self.expected)?;
        }
        self.verify()?;
        idle(self.file()?)
    }

    fn file(&self) -> io::Result<&File> {
        self.guard
            .as_ref()
            .map(|guard| &guard.file)
            .ok_or_else(|| io::ErrorKind::NotConnected.into())
    }
}

impl Write for Raw {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        if self.break_pending {
            return Err(io::Error::other("BREAK Open DMX non relâché"));
        }
        let mut file = self.file()?;
        access(file)?;
        file.write(bytes)
    }

    fn flush(&mut self) -> io::Result<()> {
        // Unbuffered File. The worker polls TIOCOUTQ, never tcdrain.
        self.file()?.flush()
    }
}

impl Line for Raw {
    fn verify(&mut self) -> io::Result<()> {
        let file = self.file()?;
        access(file)?;
        check_profile(file, self.expected)
    }

    fn queued(&mut self) -> io::Result<u32> {
        queued(self.file()?)
    }

    fn set_break(&mut self, active: bool) -> io::Result<()> {
        if active {
            // TIOCSBRK may wait for pending output even on O_NONBLOCK.
            idle(self.file()?)?;
            self.break_pending = true;
        }
        signal(self.file()?, active)?;
        self.break_pending = active;
        Ok(())
    }

    fn discard(&mut self) -> io::Result<()> {
        let fd = self.file()?.as_raw_fd();
        // SAFETY: the file remains live. Never purge incoming bytes.
        checked(|| unsafe { tcflush(fd, TCOFLUSH) })
    }

    fn restore(&mut self) -> io::Result<()> {
        let Some(mut guard) = self.guard.take() else {
            return Ok(());
        };
        // Run all cleanup steps, even when an earlier one failed. Retire the
        // snapshot before restoring it so that Drop cannot apply it twice.
        let release = if self.break_pending {
            signal(&guard.file, false)
        } else {
            Ok(())
        };
        let reset = guard.original.take().map_or(Ok(()), |before| {
            before.restore(&guard.file)?;
            check_profile(&guard.file, before)
        });
        let unlock = lock(&guard.file, LOCK_UN);
        guard.locked = false;
        release.and(reset).and(unlock)
    }
}

impl Drop for Raw {
    fn drop(&mut self) {
        let _ = self.restore();
    }
}

#[cfg(test)]
#[path = "direct_tests.rs"]
mod tests;
