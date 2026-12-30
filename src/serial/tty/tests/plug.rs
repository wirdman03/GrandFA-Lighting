//! A single test-local offer. No user input, global device list, guessed
//! terminal path, or writable alias in the filesystem. The open slave keeps
//! the device owned until the offer is retired.
use super::*;
use std::{
    cell::{Cell, RefCell},
    fs::Metadata,
    marker::PhantomData,
    path::Path,
    rc::Rc,
};

#[cfg(target_os = "linux")]
pub(crate) const NAME: &str = "/dev/ttyACM65535";
#[cfg(target_os = "macos")]
pub(crate) const NAME: &str = "/dev/cu.usbserial-LANTERNE_TEST";

thread_local! {
    static PRIVATE: Cell<bool> = const { Cell::new(false) };
    static OFFER: RefCell<Option<(PathBuf, File)>> = const { RefCell::new(None) };
}

// An empty private inventory still intercepts SCAN during unplug.
// Keep this guard on the editor's thread for the entire test.
pub(crate) struct Inventory(PhantomData<Rc<()>>);
impl Inventory {
    pub(crate) fn acquire() -> Self {
        assert!(!PRIVATE.replace(true));
        Self(PhantomData)
    }
    pub(crate) fn active() -> bool {
        PRIVATE.get()
    }
}
impl Drop for Inventory {
    fn drop(&mut self) {
        PRIVATE.set(false);
    }
}

pub(crate) fn offer() -> Option<(&'static str, Metadata)> {
    OFFER.with_borrow(|entry| {
        entry
            .as_ref()
            .map(|(_, slave)| (NAME, slave.metadata().unwrap()))
    })
}

pub(crate) fn terminal_for(display: &Path) -> io::Result<Option<PathBuf>> {
    OFFER.with_borrow(|entry| match entry {
        Some((path, _)) if display == Path::new(NAME) => Ok(Some(path.clone())),
        None if !PRIVATE.get() && display != Path::new(NAME) => Ok(None),
        _ => Err(io::Error::from(io::ErrorKind::NotFound)),
    })
}

pub(crate) struct Pty {
    pair: Pair,
    before: Settings,
}

impl Pty {
    pub(crate) fn new() -> Self {
        let pair = Pair::new();
        let before = Settings::read(&pair.slave).unwrap();
        assert_ne!(before, before.binary().unwrap());
        OFFER.set(Some((pair.path.clone(), pair.slave.try_clone().unwrap())));
        Self { pair, before }
    }

    pub(crate) fn output_translation(&self, active: bool) {
        let mut changed = self.before.binary().unwrap();
        changed.output = Word::from(active);
        changed.apply(&self.pair.slave).unwrap();
        assert_eq!(Settings::read(&self.pair.slave).unwrap(), changed);
    }

    pub(crate) fn binary(&self) {
        assert_eq!(
            Settings::read(&self.pair.slave).unwrap(),
            self.before.binary().unwrap()
        );
        assert_eq!(
            lock(&self.pair.slave, LOCK_EX | LOCK_NB)
                .unwrap_err()
                .kind(),
            io::ErrorKind::WouldBlock
        );
    }

    pub(crate) fn restored(&self) {
        assert_eq!(Settings::read(&self.pair.slave).unwrap(), self.before);
        self.exclusive(true);
        self.exclusive(false);
    }

    pub(crate) fn exclusive(&self, enabled: bool) {
        lock(
            &self.pair.slave,
            if enabled { LOCK_EX | LOCK_NB } else { LOCK_UN },
        )
        .unwrap();
    }

    pub(crate) fn widget(&self) -> std::fs::File {
        self.pair.master.try_clone().unwrap()
    }

    pub(crate) fn expect(&self, packet: &[u8]) {
        receive(&self.pair.master, packet);
        self.quiet();
    }

    pub(crate) fn quiet(&self) {
        assert_eq!(
            (&self.pair.master).read(&mut [0]).unwrap_err().kind(),
            io::ErrorKind::WouldBlock
        );
    }

    // Wait only for the private kernel queue, not for a DMX frame or a
    // guessed number of milliseconds. Test time itself does not advance.
    fn waiting(&self) -> usize {
        let file = &self.pair.slave;
        #[cfg(target_os = "macos")]
        let count = integer(file, FIONREAD).unwrap();
        #[cfg(target_os = "linux")]
        let count = {
            const FIONREAD: c_ulong = 0x541b;
            let mut n: c_int = 0;
            // SAFETY: Linux FIONREAD writes one int to the live buffer.
            checked(|| unsafe { ioctl(file.as_raw_fd(), FIONREAD, &raw mut n) }).unwrap();
            n
        };
        usize::try_from(count).unwrap()
    }

    pub(crate) fn write(&mut self, packet: &[u8]) {
        let n = self.waiting() + packet.len();
        self.pair.master.write_all(packet).unwrap();
        let deadline = Instant::now() + Duration::from_secs(2);
        while self.waiting() < n {
            assert!(Instant::now() < deadline, "PTY queue < {n}");
            std::thread::yield_now();
        }
    }
}

impl Drop for Pty {
    fn drop(&mut self) {
        OFFER.with_borrow_mut(|entry| {
            if entry
                .as_ref()
                .is_some_and(|(path, _)| path == &self.pair.path)
            {
                *entry = None;
            }
        })
    }
}
