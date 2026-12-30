//! Direct USB/DMX. Reuse the exclusive COM handle and its rollback guard,
//! never the Pro packet writer, arm purge, or the Pro serial profile.
use super::super::direct::Line;
use super::{valid_com, Api, Dcb, Device, Timeouts};
use std::io::{self, Write};

// winbase.h: COMSTAT packs all flags (including reserved bits) in a DWORD.
#[repr(C)]
#[derive(Default)]
pub(super) struct ComStat {
    flags: u32,
    input: u32,
    output: u32,
}

const _: () = {
    assert!(std::mem::size_of::<ComStat>() == 12);
    assert!(std::mem::align_of::<ComStat>() == 4);
    assert!(std::mem::offset_of!(ComStat, output) == 8);
};

pub(super) trait Control: Api {
    fn status(&mut self) -> io::Result<(u32, ComStat)>;
    fn signal(&mut self, active: bool) -> io::Result<()>;
}

struct Direct<A: Control> {
    port: Device<A>,
    profile: Dcb,
    times: Timeouts,
    release_break: bool,
}

pub(super) fn open<A: Control>(
    name: &str,
    identity: &str,
    acquire: impl FnOnce(&str, bool, Option<&str>) -> io::Result<A>,
) -> io::Result<Box<dyn Line>> {
    if !valid_com(name) {
        return Err(io::Error::other("nom de port COM invalide"));
    }
    // The native opener compares the current local mapping with this exact
    // identity before opening the handle. Never fall back to an unbound open.
    let api = acquire(name, false, Some(identity))?;
    api.verify()?;
    let saved = api.state()?;
    let profile = Dcb {
        baud: 250_000,
        stop: 2, // TWOSTOPBITS
        ..saved.binary()?
    };
    let timeouts = api.timeouts()?;
    let times = Timeouts {
        // 513 slots at 11 bits/slot take 22.572 ms. Bound each synchronous
        // write independently of its size. Leave read timeouts alone.
        write_multiplier: 0,
        write_constant: 40,
        ..timeouts
    };
    let mut port = Device {
        api,
        input: false,
        saved,
        timeouts,
        restore_state: true,
        restore_timeouts: false,
        transferred: 0,
    };
    // Each setter may have changed the port even on failure. Device::drop
    // rolls back only the groups attempted, and still runs after readback errors.
    port.api.set_state(&profile)?;
    port.restore_timeouts = true;
    port.api.set_timeouts(&times)?;
    let mut line = Direct {
        port,
        profile,
        times,
        release_break: false,
    };
    line.verify()?;
    Ok(Box::new(line))
}

impl<A: Control> Direct<A> {
    fn active(&self) -> io::Result<()> {
        if !self.port.restore_state {
            return Err(io::ErrorKind::NotConnected.into());
        }
        Ok(())
    }
}

impl<A: Control> Line for Direct<A> {
    fn verify(&mut self) -> io::Result<()> {
        self.active()?;
        self.port.api.verify()?;
        if self.port.api.state()? != self.profile || self.port.api.timeouts()? != self.times {
            return Err(io::Error::other(
                "profil DMX 250000 8N2 ou délais COM non confirmés",
            ));
        }
        self.port.api.check()
    }

    fn queued(&mut self) -> io::Result<u32> {
        self.active()?;
        let (errors, status) = self.port.api.status()?;
        if errors != 0 {
            return Err(io::Error::other("erreur de transmission série"));
        }
        // COMSTAT.cbOutQue is zero for non-overlapped writes. It is not proof
        // of physical transmission. The worker still budgets a full frame.
        Ok(status.output)
    }

    fn set_break(&mut self, active: bool) -> io::Result<()> {
        self.active()?;
        // A failed call may leave BREAK asserted. Keep the release obligation
        // until ClearCommBreak has succeeded, even if SetCommBreak failed.
        self.release_break = true;
        self.port.api.signal(active)?;
        self.release_break = active;
        Ok(())
    }

    fn discard(&mut self) -> io::Result<()> {
        self.active()?;
        self.port.api.purge(false)
    }

    fn restore(&mut self) -> io::Result<()> {
        let release = if std::mem::take(&mut self.release_break) {
            self.port.api.signal(false)
        } else {
            Ok(())
        };
        // Both setting groups must still be attempted if BREAK release fails.
        release.and(self.port.restore())
    }
}

impl<A: Control> Write for Direct<A> {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        self.active()?;
        if buf.is_empty() {
            return Ok(0);
        }
        if self.release_break || buf.len() > 513 {
            return Err(io::ErrorKind::InvalidInput.into());
        }
        let written = self.port.api.write(buf)?;
        self.port.api.check()?;
        if written == 0 {
            return Err(io::ErrorKind::WouldBlock.into());
        }
        if written > buf.len() {
            return Err(io::ErrorKind::InvalidData.into());
        }
        Ok(written)
    }

    fn flush(&mut self) -> io::Result<()> {
        self.active()?;
        // No userspace buffering. FlushFileBuffers ignores write timeouts.
        self.port.api.check()
    }
}

impl<A: Control> Drop for Direct<A> {
    fn drop(&mut self) {
        if let Err(error) = self.restore() {
            let _ = writeln!(
                io::stderr().lock(),
                "DMX COM restauration incomplète ({})",
                error.kind()
            );
        }
    }
}

#[cfg(test)]
#[path = "direct_tests.rs"]
mod tests;
