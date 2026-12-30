//! No port, enumeration or kernel32 calls. Setters can mutate and then fail.
use super::*;
use std::{
    io::Read,
    sync::{Arc, Mutex, MutexGuard},
};

const ID: &str = r"\Device\VCP17";
const SAVED: Dcb = Dcb {
    length: 28,
    baud: 115_200,
    flags: 0xABCD_DFDF,
    reserved: 0xCDEF,
    xon_limit: 43,
    xoff_limit: 26,
    width: 7,
    parity: 2,
    stop: 0,
    xon: 17,
    xoff: 19,
    error: 63,
    eof: 26,
    event: 25,
    reserved1: 0x1234,
};
const TIMES: Timeouts = Timeouts {
    read_interval: 1,
    read_multiplier: 2,
    read_constant: 3,
    write_multiplier: 4,
    write_constant: 5,
};

#[derive(Default)]
struct Driver {
    calls: Vec<&'static str>,
    fail: Vec<usize>,
    current: Dcb,
    times: Timeouts,
    clamp_baud: bool,
    clamp_timeout: bool,
    replaced: bool,
    errors: u32,
    pending: u32,
    limit: Option<usize>,
    tx: Vec<u8>,
}

#[derive(Clone)]
struct Mock(Arc<Mutex<Driver>>);

impl Mock {
    fn new() -> Self {
        Self(Arc::new(Mutex::new(Driver {
            current: SAVED,
            times: TIMES,
            ..Driver::default()
        })))
    }

    fn lock(&self) -> MutexGuard<'_, Driver> {
        self.0.lock().unwrap()
    }

    fn call<T>(&self, name: &'static str, f: impl FnOnce(&mut Driver) -> T) -> io::Result<T> {
        let mut d = self.lock();
        d.calls.push(name);
        let result = f(&mut d);
        if d.fail.contains(&d.calls.len()) {
            return Err(io::Error::other(name));
        }
        Ok(result)
    }

    fn line(&self) -> io::Result<Box<dyn Line>> {
        open("COM4096", ID, |name, input, expected| {
            assert_eq!((name, input, expected), ("COM4096", false, Some(ID)));
            Ok(self.clone())
        })
    }

    fn restored(&self) {
        let d = self.lock();
        assert_eq!((d.current, d.times), (SAVED, TIMES));
        assert_eq!(Arc::strong_count(&self.0), 1, "handle retained");
    }
}

impl Read for Mock {
    fn read(&mut self, _: &mut [u8]) -> io::Result<usize> {
        panic!("unexpected read")
    }
}

impl Write for Mock {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        self.call("write", |d| {
            let n = d.limit.unwrap_or(buf.len());
            d.tx.extend_from_slice(&buf[..n.min(buf.len())]);
            n
        })
    }

    fn flush(&mut self) -> io::Result<()> {
        panic!("unbounded system flush")
    }
}

impl Api for Mock {
    fn state(&self) -> io::Result<Dcb> {
        self.call("state", |d| d.current)
    }

    fn timeouts(&self) -> io::Result<Timeouts> {
        self.call("times", |d| d.times)
    }

    fn set_state(&mut self, state: &Dcb) -> io::Result<()> {
        self.call("set_state", |d| {
            d.current = *state;
            if d.clamp_baud && state.baud == 250_000 {
                d.current.baud = 230_400;
            }
        })
    }

    fn set_timeouts(&mut self, times: &Timeouts) -> io::Result<()> {
        self.call("set_times", |d| {
            if !d.clamp_timeout {
                d.times = *times;
            }
        })
    }

    fn verify(&self) -> io::Result<()> {
        if self.call("identity", |d| d.replaced)? {
            return Err(io::Error::other("port replaced"));
        }
        Ok(())
    }

    fn purge(&mut self, input: bool) -> io::Result<()> {
        assert!(!input, "unexpected RX purge");
        self.call("discard_tx", |d| d.pending = 0)
    }

    fn check(&mut self) -> io::Result<()> {
        self.call("check", |_| ())
    }
}

impl Control for Mock {
    fn status(&mut self) -> io::Result<(u32, ComStat)> {
        self.call("status", |d| {
            (
                d.errors,
                ComStat {
                    input: 513,
                    output: d.pending,
                    ..ComStat::default()
                },
            )
        })
    }

    fn signal(&mut self, active: bool) -> io::Result<()> {
        self.call(if active { "break" } else { "clear" }, |_| ())
    }
}

#[test]
fn requires_selected_local_com_and_exact_identity() {
    for bad in [
        "",
        "COM0",
        "com1",
        "COM01",
        "COM4097",
        "COM1\0",
        r"\\.\COM1",
    ] {
        assert!(open::<Mock>(bad, ID, |_, _, _| panic!("invalid open")).is_err());
    }
    for stale in ["", r"\Device\VCP18", r"\Device\vcp17"] {
        let result = open::<Mock>("COM1", stale, |name, input, expected| {
            assert_eq!((name, input, expected), ("COM1", false, Some(stale)));
            assert_ne!(expected, Some(ID));
            Err(io::ErrorKind::NotFound.into())
        });
        assert!(result.is_err());
    }
}

#[test]
fn exact_profile_keeps_static_pins_reserved_fields_and_no_implicit_io() {
    for dtr in 0..=2 {
        for rts in 0..=3 {
            let mock = Mock::new();
            let initial = Dcb {
                flags: 0xABCD_CFCF | (dtr << 4) | (rts << 12),
                ..SAVED
            };
            mock.lock().current = initial;
            let mut line = mock.line().unwrap();
            {
                let d = mock.lock();
                let pins = (u32::from(dtr == 1) << 4) | (u32::from(rts == 1) << 12);
                assert_eq!(
                    d.current,
                    Dcb {
                        baud: 250_000,
                        flags: 0xABCD_8001 | pins,
                        width: 8,
                        parity: 0,
                        stop: 2,
                        ..initial
                    }
                );
                assert_eq!(
                    d.times,
                    Timeouts {
                        write_multiplier: 0,
                        write_constant: 40,
                        ..TIMES
                    }
                );
            }
            line.verify().unwrap();
            drop(line);
            let d = mock.lock();
            assert_eq!((d.current, d.times), (initial, TIMES));
            assert!(d.tx.is_empty());
            assert!(!d
                .calls
                .iter()
                .any(|op| matches!(*op, "break" | "clear" | "discard_tx")));
        }
    }
}

#[test]
fn opening_rolls_back_only_attempted_groups_even_if_a_setter_fails() {
    let opening = [
        "identity",
        "state",
        "times",
        "set_state",
        "set_times",
        "identity",
        "state",
        "times",
        "check",
    ];
    for n in 1..=opening.len() {
        let mock = Mock::new();
        mock.lock().fail = vec![n];
        assert!(mock.line().is_err(), "{n}");
        mock.restored();
        let mut expected = opening[..n].to_vec();
        if n >= 5 {
            expected.push("set_times");
        }
        if n >= 4 {
            expected.push("set_state");
        }
        assert_eq!(mock.lock().calls, expected, "{n}");
    }
    for baud in [false, true] {
        let mock = Mock::new();
        mock.lock().clamp_baud = baud;
        mock.lock().clamp_timeout = !baud;
        assert!(mock.line().is_err());
        mock.restored();
    }
    let mock = Mock::new();
    mock.lock().current.xon = SAVED.xoff;
    assert!(mock.line().is_err());
    assert_eq!(mock.lock().calls, ["identity", "state"]);
}

#[test]
fn rechecks_identity_and_complete_readback_before_arm() {
    let mock = Mock::new();
    let mut line = mock.line().unwrap();
    mock.lock().replaced = true;
    assert!(line.verify().is_err());
    mock.lock().replaced = false;
    let expected = mock.lock().current;
    for changed in [
        Dcb {
            baud: 250_001,
            ..expected
        },
        Dcb {
            stop: 1,
            ..expected
        },
        Dcb {
            flags: expected.flags ^ 0x8000,
            ..expected
        },
        Dcb {
            reserved1: 0,
            ..expected
        },
    ] {
        mock.lock().current = changed;
        assert!(line.verify().is_err());
    }
    mock.lock().current = expected;
    mock.lock().times.write_multiplier = 1;
    assert!(line.verify().is_err());
    mock.lock().times.write_multiplier = 0;
    line.verify().unwrap();
    drop(line);
    mock.restored();
}

#[test]
fn queue_reports_tx_only_refuses_any_error_and_discards_only_on_request() {
    let mock = Mock::new();
    mock.lock().pending = 317;
    let mut line = mock.line().unwrap();
    assert_eq!(line.queued().unwrap(), 317);
    line.discard().unwrap();
    assert_eq!(line.queued().unwrap(), 0);
    for bit in 0..32 {
        mock.lock().errors = 1 << bit;
        assert!(line.queued().is_err());
    }
    mock.lock().errors = 0;
    mock.lock().calls.clear();
    mock.lock().fail = vec![1, 2];
    assert!(line.queued().is_err());
    assert!(line.discard().is_err());
    assert_eq!(mock.lock().calls, ["status", "discard_tx"]);
}

#[test]
fn writes_partial_raw_bytes_without_packet_framing_retry_or_system_flush() {
    let mock = Mock::new();
    let mut line = mock.line().unwrap();
    let mut slots = [0xA5; 513];
    slots[..5].copy_from_slice(&[0, 17, 19, 0x7E, 0xE7]);
    mock.lock().calls.clear();
    line.set_break(true).unwrap();
    assert!(line.write(&slots).is_err());
    line.set_break(false).unwrap();
    assert!(line.write(&[0; 514]).is_err());
    mock.lock().limit = Some(5);
    assert_eq!(line.write(&slots).unwrap(), 5);
    mock.lock().limit = None;
    assert_eq!(line.write(&slots[5..]).unwrap(), 508);
    line.flush().unwrap();
    assert_eq!(mock.lock().tx, slots);
    assert_eq!(
        mock.lock().calls,
        ["break", "clear", "write", "check", "write", "check", "check"]
    );
    mock.lock().limit = Some(0);
    assert_eq!(
        line.write(&slots).unwrap_err().kind(),
        io::ErrorKind::WouldBlock
    );
    mock.lock().limit = Some(514);
    assert_eq!(
        line.write(&slots).unwrap_err().kind(),
        io::ErrorKind::InvalidData
    );
    mock.lock().calls.clear();
    mock.lock().limit = None;
    mock.lock().fail = vec![1, 3, 4];
    assert!(line.write(&slots).is_err());
    assert!(line.write(&slots).is_err());
    assert!(line.flush().is_err());
    assert_eq!(mock.lock().calls, ["write", "write", "check", "check"]);
}

#[test]
fn release_on_failed_break_or_clear_and_on_drop_then_restore_each_group_once() {
    for failed in [0, 1, 2] {
        let mock = Mock::new();
        let mut line = mock.line().unwrap();
        mock.lock().calls.clear();
        mock.lock().fail = vec![failed];
        assert_eq!(line.set_break(true).is_err(), failed == 1);
        if failed == 2 {
            assert!(line.set_break(false).is_err());
        }
        assert!(line.write(&[1]).is_err());
        drop(line);
        mock.restored();
        let mut expected = vec!["break"];
        if failed == 2 {
            expected.push("clear");
        }
        expected.extend(["clear", "set_times", "set_state"]);
        assert_eq!(mock.lock().calls, expected);
    }
}

#[test]
fn restore_continues_after_errors_and_forbids_io_even_if_retried() {
    for failed in [vec![2], vec![3], vec![4], vec![2, 3, 4]] {
        let mock = Mock::new();
        let mut line = mock.line().unwrap();
        mock.lock().calls.clear();
        mock.lock().fail = failed;
        line.set_break(true).unwrap();
        assert!(line.restore().is_err());
        line.restore().unwrap();
        assert!(line.write(&[1]).is_err());
        assert!(line.flush().is_err());
        assert!(line.set_break(true).is_err());
        assert!(line.verify().is_err());
        assert!(line.discard().is_err());
        assert!(line.queued().is_err());
        drop(line);
        mock.restored();
        assert_eq!(
            mock.lock().calls,
            ["break", "clear", "set_times", "set_state"]
        );
    }
}
