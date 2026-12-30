//! A visible process identifier, not a credential. TLS still authenticates the
//! three private links. Never accept an identifier from the command line.
use std::io;

const COUNTER: u64 = u16::MAX as u64;

pub(super) struct Epoch(u64);

impl Epoch {
    pub(super) fn fresh() -> io::Result<Self> {
        let mut bytes = [0; 8];
        nonce(&mut bytes)?;
        Self::from_nonce(bytes)
    }

    fn from_nonce(bytes: [u8; 8]) -> io::Result<Self> {
        let prefix = u64::from_be_bytes(bytes) & !COUNTER;
        if prefix == 0 {
            return Err(io::Error::other("identité de passerelle indisponible"));
        }
        Ok(Self(prefix))
    }

    pub(super) fn initial(&self) -> u64 {
        self.0
    }

    pub(super) fn allow_election(&self, generation: u64) -> Result<(), String> {
        // Quorum::elect increments exactly once, after checking eligibility.
        // Do not carry into a different session, even on STOP/START.
        if generation & !COUNTER != self.0 || generation & COUNTER == COUNTER {
            return Err("générations de liaison épuisées, redémarrer la passerelle".into());
        }
        Ok(())
    }
}

#[cfg(any(target_os = "macos", target_os = "linux"))]
fn nonce(bytes: &mut [u8; 8]) -> io::Result<()> {
    unsafe extern "C" {
        fn getentropy(buf: *mut std::ffi::c_void, len: usize) -> std::ffi::c_int;
    }
    // SAFETY: getentropy fills the entire mutable buffer on success, accepts
    // up to 256 bytes, and retains no pointer. Startup only, never in render.
    if unsafe { getentropy(bytes.as_mut_ptr().cast(), bytes.len()) } == 0 {
        Ok(())
    } else {
        Err(io::Error::last_os_error())
    }
}

#[cfg(windows)]
fn nonce(bytes: &mut [u8; 8]) -> io::Result<()> {
    #[link(name = "bcrypt")]
    unsafe extern "system" {
        fn BCryptGenRandom(
            algorithm: *mut std::ffi::c_void,
            buf: *mut u8,
            len: u32,
            flags: u32,
        ) -> i32;
    }
    const BCRYPT_USE_SYSTEM_PREFERRED_RNG: u32 = 2;
    // SAFETY: the OS provider requires a null handle. The 8 bytes are
    // writable and exclusively borrowed for the duration of this call.
    let status = unsafe {
        BCryptGenRandom(
            std::ptr::null_mut(),
            bytes.as_mut_ptr(),
            bytes.len() as u32,
            BCRYPT_USE_SYSTEM_PREFERRED_RNG,
        )
    };
    if status == 0 {
        Ok(())
    } else {
        Err(io::Error::other("identité de passerelle indisponible"))
    }
}

#[cfg(not(any(target_os = "macos", target_os = "linux", windows)))]
fn nonce(_: &mut [u8; 8]) -> io::Result<()> {
    Err(io::ErrorKind::Unsupported.into())
}

#[cfg(test)]
mod tests {
    use super::*;
    use lanterne::quorum::{Quorum, Snapshot};

    #[test]
    fn distinct_from_legacy_and_exhaustion_never_enters_next_session() {
        assert!(Epoch::from_nonce(COUNTER.to_be_bytes()).is_err());
        for prefix in [1 << 16, 2 << 16, !COUNTER] {
            let session = Epoch::from_nonce((prefix + 42).to_be_bytes()).unwrap();
            assert_eq!(session.initial(), prefix);
            assert!(session.allow_election(0).is_err());
            assert!(session.allow_election(prefix - 1).is_err());
            assert!(session.allow_election(prefix).is_ok());
            assert!(session.allow_election(prefix + COUNTER - 1).is_ok());
            assert!(session.allow_election(prefix + COUNTER).is_err());
            if let Some(next) = (prefix + COUNTER).checked_add(1) {
                assert!(session.allow_election(next).is_err());
            }
        }
    }

    #[test]
    fn failed_elections_and_restart_preserve_high_water_mark() {
        let session = Epoch::from_nonce([0xff; 8]).unwrap();
        let before_last = session.initial() + COUNTER - 1;
        let journal = Snapshot { revision: 1, id: 1 };
        let mut vote = Quorum::recover(before_last, Some(journal), Some(23));
        session.allow_election(before_last).unwrap();
        assert!(vote.elect(1, 1).is_err());
        assert_eq!(vote.status(2).unwrap().generation, before_last);
        let mut fresh = Quorum::restart(vote.status(3).unwrap());
        assert_eq!(fresh.status(4).unwrap().generation, before_last);
        assert_eq!(fresh.status(5).unwrap().last_serial, Some(23));
        for id in 1..=3 {
            let channel = fresh.connect(id, 6).unwrap();
            fresh.ack(id, channel, journal, 6).unwrap();
        }
        session
            .allow_election(fresh.status(7).unwrap().generation)
            .unwrap();
        let final_lease = fresh.elect(1, 7).unwrap();
        assert_eq!(final_lease.generation, u64::MAX);
        fresh.resign(1, final_lease.generation, 8).unwrap();
        let mut reboot = Quorum::restart(fresh.status(9).unwrap());
        assert!(session
            .allow_election(reboot.status(10).unwrap().generation)
            .is_err());
    }
}
