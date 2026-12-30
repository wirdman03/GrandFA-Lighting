//! No physical port. PTYs test byte transparency and ownership, never the
//! electrical speed, stop bits, BREAK duration or USB driver timing.
use super::super::{
    direct,
    tests::{direct_pair, receive},
};
use super::*;
use std::io::ErrorKind;

#[test]
fn raw_profile_is_8n2_with_no_flow_and_preserves_close_behavior() {
    let before = Settings {
        input: Word::MAX,
        output: Word::MAX,
        #[cfg(target_os = "macos")]
        control: 0x001f_7200,
        #[cfg(target_os = "linux")]
        control: 0xc00d_073d,
        local: Word::MAX,
        #[cfg(target_os = "linux")]
        line: 0,
        cc: [0xa5; super::super::NCCS],
        ispeed: 9_600,
        ospeed: 9_600,
    };
    let raw = profile(before).unwrap();
    assert_eq!((raw.input, raw.output, raw.local), (0, 0, 0));
    #[cfg(target_os = "macos")]
    {
        assert_eq!(raw.control, 0xcf00);
        assert_eq!((raw.ispeed, raw.ospeed), (9_600, 9_600));
    }
    #[cfg(target_os = "linux")]
    {
        assert_eq!(raw.control, 0x1000_1cf0);
        assert_eq!((raw.ispeed, raw.ospeed), (250_000, 250_000));
        let mut other = before;
        other.line = 1;
        assert!(profile(other).is_err());
        other = before;
        other.control &= !super::super::CBAUD;
        assert!(profile(other).is_err());
    }
    let mut cc = before.cc;
    cc[super::super::VMIN] = 1;
    cc[super::super::VTIME] = 0;
    assert_eq!(raw.cc, cc);
    assert_eq!(profile(raw).unwrap(), raw);
    let stopped = Settings {
        ospeed: 0,
        ..before
    };
    assert!(profile(stopped).is_err());
}

#[test]
fn unsupported_pty_read_only_and_blocking_descriptors_never_arm() {
    for input in [false, true] {
        let (_master, pair, fd) = direct_pair(input);
        let before = Settings::read(&pair).unwrap();
        assert!(access(&pair).is_err());
        assert!(direct(pair.try_clone().unwrap()).is_err());
        assert_eq!(access(&fd).is_err(), input);
        assert!(direct(fd).is_err());
        assert_eq!(Settings::read(&pair).unwrap(), before);
        drop(Guard::install(&pair).unwrap());
        assert_eq!(Settings::read(&pair).unwrap(), before);
    }
}

#[test]
fn duplicate_and_independent_calls_cannot_steal_the_usb_pro_lock() {
    let (_master, pair, fd) = direct_pair(false);
    let pro = Guard::install(&fd).unwrap();
    let binary = Settings::read(&pair).unwrap();
    for other in [fd.try_clone().unwrap(), pair.try_clone().unwrap()] {
        assert_eq!(direct(other).err().unwrap().kind(), ErrorKind::WouldBlock);
        assert_eq!(Settings::read(&pair).unwrap(), binary);
    }
    drop(pro);
    assert_ne!(Settings::read(&pair).unwrap(), binary);
}

// Explicit test fixture. Do not claim modem or arbitrary-baud support for a PTY.
fn fixture(fd: File) -> Raw {
    let mut guard = Guard::acquire(fd).unwrap();
    let before = Settings::read(&guard.file).unwrap();
    guard.original = Some(before);
    let raw = Raw {
        guard: Some(guard),
        expected: profile(before).unwrap(),
        break_pending: false,
    };
    raw.expected.apply(raw.file().unwrap()).unwrap();
    raw
}

#[test]
fn bytes_output_only_discard_and_exactly_one_restore() {
    let (mut master, pair, fd) = direct_pair(false);
    let before = Settings::read(&pair).unwrap();
    let mut raw = fixture(fd);
    raw.verify().unwrap();
    assert_eq!(raw.queued().unwrap(), 0);
    assert_eq!(
        Guard::install(&pair).err().unwrap().kind(),
        ErrorKind::WouldBlock
    );
    let mut packet = [0u8; 513];
    for (n, b) in packet[1..].iter_mut().enumerate() {
        *b = n as u8;
    }
    raw.write_all(&packet).unwrap();
    receive(&master, &packet);
    master.write_all(b"incoming").unwrap();
    raw.discard().unwrap();
    receive(raw.file().unwrap(), b"incoming");
    assert_eq!(raw.queued().unwrap(), 0);
    raw.restore().unwrap();
    assert_eq!(Settings::read(&pair).unwrap(), before);
    let other = Guard::install(&pair).unwrap();
    raw.restore().unwrap();
    assert!(raw.verify().is_err());
    assert!(raw.queued().is_err());
    assert!(raw.write(&[0]).is_err());
    assert!(raw.flush().is_err());
    assert!(raw.discard().is_err());
    assert!(raw.set_break(true).is_err());
    assert!(raw.set_break(false).is_err());
    drop(raw);
    assert_eq!(Settings::read(&pair).unwrap(), before.binary().unwrap());
    drop(other);
    assert_eq!(Settings::read(&pair).unwrap(), before);
}

#[test]
fn mode_drift_is_detected_and_drop_releases_the_claim() {
    let (_master, pair, fd) = direct_pair(false);
    let before = Settings::read(&pair).unwrap();
    let mut raw = fixture(fd);
    raw.verify().unwrap();
    let mut changed = raw.expected;
    changed.control &= !CSTOPB;
    changed.apply(&pair).unwrap();
    assert!(raw.verify().is_err());
    std::thread::spawn(move || drop(raw)).join().unwrap();
    assert_eq!(Settings::read(&pair).unwrap(), before);
    drop(Guard::install(&pair).unwrap());
}

#[test]
fn pending_break_stops_data_but_never_prevents_termios_restore() {
    let (_master, pair, fd) = direct_pair(false);
    let before = Settings::read(&pair).unwrap();
    let mut raw = fixture(fd);
    // PTY kernels can reject or silently ignore this request. Either way
    // keep the line pending until cleared, even after an ioctl error.
    let _ = raw.set_break(true);
    assert!(raw.break_pending);
    assert!(raw.write(&[0]).is_err());
    let _ = raw.restore();
    raw.restore().unwrap();
    assert_eq!(Settings::read(&pair).unwrap(), before);
    drop(Guard::install(&pair).unwrap());
}

#[cfg(target_os = "macos")]
#[test]
fn ios_speed_accepts_only_a_stable_cache_or_an_exact_pair() {
    let cached = Settings {
        control: 0xcf00,
        ispeed: 9_600,
        ospeed: 9_600,
        ..Settings::default()
    };
    let exact = Settings {
        ispeed: 250_000,
        ospeed: 250_000,
        ..cached
    };
    for accepted in [cached, exact] {
        assert_eq!(reported_profile(cached, accepted).unwrap(), accepted);
    }
    for drift in [
        Settings {
            ospeed: 9_600,
            ..exact
        },
        Settings {
            ispeed: 9_600,
            ..exact
        },
        Settings {
            ispeed: 249_999,
            ospeed: 249_999,
            ..exact
        },
        Settings {
            control: 0xcb00,
            ..exact
        },
        Settings {
            output: 1,
            ..cached
        },
    ] {
        assert!(reported_profile(cached, drift).is_err());
    }
}

#[test]
fn blocking_drift_and_lost_mode_cannot_write_or_prevent_release() {
    let (_master, pair, fd) = direct_pair(false);
    let before = Settings::read(&pair).unwrap();
    let clone = fd.try_clone().unwrap();
    let mut raw = fixture(fd);
    raw.verify().unwrap();
    // SAFETY: F_SETFL on this fixture's duplicate clears O_NONBLOCK.
    checked(|| unsafe { fcntl(clone.as_raw_fd(), 4, 0) }).unwrap();
    assert!(raw.verify().is_err());
    assert!(raw.write(&[0]).is_err());
    raw.restore().unwrap();
    assert_eq!(Settings::read(&pair).unwrap(), before);
    drop(Guard::install(&pair).unwrap());
}
