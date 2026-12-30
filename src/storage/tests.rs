//! Fault injection exists only in the library test executable. Thread-local
//! one-shot handlers cannot affect concurrent tests or production programs.
use super::*;

#[test]
fn confirmation_never_ignores_volume_or_index() {
    let checked = (17, 45);
    assert_eq!(publication_identity(checked, (17, 45)), checked);
    assert_ne!(publication_identity(checked, (17, 46)), checked);
    assert_ne!(publication_identity(checked, (18, 45)), checked);
    assert_ne!(publication_identity(checked, (0, 46)), checked);
    if cfg!(windows) {
        assert_eq!(publication_identity(checked, (0, 45)), checked);
        assert_ne!(publication_identity(checked, (0, 45)), (18, 45));
    } else {
        assert_eq!(publication_identity(checked, (0, 45)), (0, 45));
    }
}
use std::{cell::RefCell, sync::mpsc, time::Duration};

type Action = Box<dyn FnOnce(&Path) -> Result<()>>;

struct Trigger {
    role: String,
    step: String,
    action: Action,
}

thread_local! {
    static TRIGGER: RefCell<Option<Trigger>> = const { RefCell::new(None) };
}

pub(super) fn point(role: &str, step: &str, path: &Path) -> Result<()> {
    let trigger = TRIGGER.with_borrow_mut(|slot| {
        if slot
            .as_ref()
            .is_some_and(|t| t.role == role && t.step == step)
        {
            slot.take()
        } else {
            None
        }
    });
    trigger.map_or(Ok(()), |t| (t.action)(path))
}

fn inject(
    role: &str,
    step: &str,
    action: impl FnOnce(&Path) -> Result<()> + 'static,
    transaction: impl FnOnce() -> Result<()>,
) -> Result<()> {
    struct Reset;
    impl Drop for Reset {
        fn drop(&mut self) {
            TRIGGER.with_borrow_mut(|slot| *slot = None);
        }
    }
    let _reset = Reset;
    TRIGGER.with_borrow_mut(|slot| {
        assert!(slot.is_none());
        *slot = Some(Trigger {
            role: role.into(),
            step: step.into(),
            action: Box::new(action),
        });
    });
    let result = transaction();
    assert!(
        TRIGGER.with_borrow(Option::is_none),
        "{role}/{step} was never reached: {result:?}"
    );
    result
}

const FIRST: &str = "LANTERNE 1\nEND 0\n";
const CURRENT: &str = "LANTERNE 1\nPATCH 1 1 1 DIM\nEND 1\n";
const EDIT: &str = "LANTERNE 1\nPATCH 2 1 1 DIM\nEND 1\n";
const DAMAGED: &[u8] = b"\xff\x00\x07";
const STEPS: &[&str] = &[
    "created",
    "partial",
    "flush",
    "verify",
    "before",
    "rechecked",
    "published",
    "synced",
];

struct Sandbox(PathBuf);
impl Sandbox {
    fn new() -> Self {
        static IDS: AtomicU64 = AtomicU64::new(1);
        let dir = std::env::temp_dir().join(format!(
            "lanterne-fault-{}-{}",
            std::process::id(),
            IDS.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&dir).unwrap();
        let root = Self(dir);
        fs::write(root.orphan(), b"unrelated").unwrap();
        root
    }
    fn show(&self) -> PathBuf {
        self.0.join("show.journal")
    }
    fn previous(&self) -> PathBuf {
        self.0.join("show.journal.bak")
    }
    fn orphan(&self) -> PathBuf {
        self.0.join("show.journal.111.9.tmp")
    }
    fn prepare(&self) {
        fs::write(self.show(), CURRENT).unwrap();
        fs::write(self.previous(), FIRST).unwrap();
    }
    fn files(&self, suffix: &str) -> Vec<PathBuf> {
        fs::read_dir(&self.0)
            .unwrap()
            .map(|entry| entry.unwrap().path())
            .filter(|p| {
                p.extension().is_some_and(|e| e == suffix)
                    && !p.file_name().unwrap().to_string_lossy().starts_with("._")
            })
            .collect()
    }
    fn clean(&self) {
        assert_eq!(fs::read(self.orphan()).unwrap(), b"unrelated");
        assert_eq!(self.files("tmp"), [self.orphan()]);
    }
}
impl Drop for Sandbox {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap();
    }
}

#[test]
fn crc32_iso_hdlc() {
    assert_eq!(crc32(b"123456789"), 0xcbf43926);
    assert_eq!(crc32(&[]), 0);
    assert_eq!(crc32(&(0..=255).collect::<Vec<_>>()), 0x29058c73);
}

#[test]
fn competing_writer_is_refused_and_release_is_automatic() {
    let dir = Sandbox::new();
    let path = paths::resolve(&dir.show(), true).unwrap();
    let guard = Writer::open(&path).unwrap();
    assert!(save(&path, FIRST).unwrap_err().contains("verrou"));
    assert!(restore(&path).unwrap_err().contains("verrou"));
    assert!(save_new(&path, FIRST).unwrap_err().contains("verrou"));
    assert!(!path.exists());
    drop(guard);
    save(&path, FIRST).unwrap();
    dir.clean();
}

fn simulate_full(_: &Path) -> Result<()> {
    disk(Err(io::ErrorKind::StorageFull.into()))
}

fn committed(step: &str) -> bool {
    matches!(step, "published" | "synced")
}

#[test]
fn every_failed_save_leaves_an_exact_recoverable_pair_and_can_be_retried() {
    let edited = pack(EDIT).unwrap();
    for role in ["principal", "précédent"] {
        for step in STEPS {
            let dir = Sandbox::new();
            dir.prepare();
            let error = inject(role, step, simulate_full, || save(&dir.show(), EDIT)).unwrap_err();
            let new = role == "principal" && committed(step);
            let rotated = if role == "principal" {
                new || matches!(*step, "before" | "rechecked")
            } else {
                committed(step)
            };
            assert_eq!(
                error.contains("confirmation incertaine"),
                committed(step),
                "{error}"
            );
            assert_eq!(
                read(&dir.show()).unwrap(),
                if new { &edited } else { CURRENT }
            );
            assert_eq!(
                read(&dir.previous()).unwrap(),
                if rotated { CURRENT } else { FIRST }
            );
            dir.clean();
            save(&dir.show(), EDIT).unwrap();
            assert_eq!(read(&dir.show()).unwrap(), edited);
            assert_eq!(read(&dir.previous()).unwrap(), CURRENT);
            dir.clean();
        }
    }
}

#[test]
fn point_creation_never_publishes_empty_or_incomplete_bytes() {
    for step in STEPS {
        let dir = Sandbox::new();
        let path = dir.show();
        let error = inject("point", step, simulate_full, || save_new(&path, EDIT)).unwrap_err();
        assert_eq!(error.contains("confirmation incertaine"), committed(step));
        assert_eq!(path.exists(), committed(step));
        assert_eq!(save_new(&path, EDIT).is_err(), committed(step));
        assert_eq!(read(&path).unwrap(), pack(EDIT).unwrap());
        assert!(!dir.previous().exists());
        dir.clean();
    }
}

#[test]
fn restoration_faults_never_lose_the_binary_original_or_change_the_backup() {
    for role in ["restauré", "original"] {
        for step in STEPS {
            let dir = Sandbox::new();
            fs::write(dir.show(), DAMAGED).unwrap();
            fs::write(dir.previous(), CURRENT).unwrap();
            let error = inject(role, step, simulate_full, || restore(&dir.show())).unwrap_err();
            assert_eq!(error.contains("confirmation incertaine"), committed(step));
            let repaired = role == "restauré" && committed(step);
            let kept = if role == "restauré" {
                repaired || matches!(*step, "before" | "rechecked")
            } else {
                committed(step)
            };
            let copies = dir.files("preserved");
            assert_eq!(copies.len(), usize::from(kept));
            if kept {
                assert_eq!(fs::read(&copies[0]).unwrap(), DAMAGED);
            }
            if repaired {
                assert_eq!(read(&dir.show()).unwrap(), pack(CURRENT).unwrap());
            } else {
                assert_eq!(fs::read(dir.show()).unwrap(), DAMAGED);
            }
            assert_eq!(read(&dir.previous()).unwrap(), CURRENT);
            dir.clean();
            restore(&dir.show()).unwrap();
            assert_eq!(read(&dir.show()).unwrap(), pack(CURRENT).unwrap());
            assert!(dir
                .files("preserved")
                .iter()
                .any(|p| fs::read(p).unwrap() == DAMAGED));
            dir.clean();
        }
    }
}

#[test]
fn restore_returns_the_published_session_even_if_a_later_save_replaces_both_paths() {
    for initial in [None, Some(DAMAGED), Some(pack(CURRENT).unwrap().as_bytes())] {
        for previous in [CURRENT.to_owned(), pack(CURRENT).unwrap()] {
            let dir = Sandbox::new();
            if let Some(bytes) = initial {
                fs::write(dir.show(), bytes).unwrap();
            }
            fs::write(dir.previous(), &previous).unwrap();
            let restored = restore_session(&dir.show()).unwrap();
            assert_eq!(read(&dir.show()).unwrap(), pack(CURRENT).unwrap());
            assert_eq!(read(&dir.previous()).unwrap(), previous);
            assert_eq!(
                dir.files("preserved").len(),
                usize::from(initial == Some(DAMAGED))
            );
            // The directory is free. A second editor now publishes a new
            // principal and rotates the backup before the engine swap.
            save(&dir.show(), EDIT).unwrap();
            assert_eq!(Session::read(&dir.show()).unwrap().encode(), EDIT);
            assert_eq!(restored.encode(), CURRENT);
            dir.clean();
        }
    }
}

#[test]
fn changed_private_bytes_are_detected_even_at_equal_length() {
    for stage in ["verify", "before"] {
        let dir = Sandbox::new();
        dir.prepare();
        let corrupt = |temp: &Path| {
            let mut bytes = disk(fs::read(temp))?;
            bytes[0] ^= 1;
            disk(fs::write(temp, bytes))
        };
        assert!(inject("principal", stage, corrupt, || save(&dir.show(), EDIT)).is_err());
        assert_eq!(read(&dir.show()).unwrap(), CURRENT);
        dir.clean();
    }
}

#[test]
fn a_new_timestamp_on_equal_length_private_bytes_cancels_the_move() {
    let dir = Sandbox::new();
    dir.prepare();
    let corrupt = |path: &Path| {
        let mut bytes = disk(fs::read(path))?;
        bytes[0] ^= 1;
        let mut file = disk(OpenOptions::new().write(true).open(path))?;
        disk(file.write_all(&bytes))?;
        // Avoid depending on the granularity of the host file system.
        disk(file.set_modified(std::time::UNIX_EPOCH + Duration::from_secs(946684800)))?;
        disk(file.sync_all())
    };
    let result = inject("principal", "rechecked", corrupt, || {
        save(&dir.show(), EDIT)
    });
    assert_eq!(read(&dir.show()).unwrap(), CURRENT);
    assert_eq!(read(&dir.previous()).unwrap(), CURRENT);
    assert_eq!(result.unwrap_err(), CHANGED);
    dir.clean();
}

#[test]
fn swapped_temporary_name_is_neither_published_nor_deleted() {
    for step in ["created", "partial", "verify", "before", "rechecked"] {
        let dir = Sandbox::new();
        let swapped = dir.0.join("original.other");
        let replace = move |temp: &Path| {
            fs::rename(temp, &swapped).unwrap();
            fs::write(temp, b"unrelated replacement").unwrap();
            Ok(())
        };
        assert!(inject("point", step, replace, || save_new(&dir.show(), EDIT)).is_err());
        assert!(!dir.show().exists());
        let files = dir.files("tmp");
        assert_eq!(files.len(), 2);
        assert!(files
            .iter()
            .any(|p| fs::read(p).unwrap() == b"unrelated replacement"));
    }
}

#[test]
fn unexpected_writes_on_the_main_and_previous_journal_cancel_publication() {
    for role in ["précédent", "principal"] {
        for change_main in [true, false] {
            let dir = Sandbox::new();
            dir.prepare();
            let changed = if change_main {
                dir.show()
            } else {
                dir.previous()
            };
            let change = move |_: &Path| disk(fs::write(changed, EDIT));
            assert!(inject(role, "before", change, || save(&dir.show(), EDIT)).is_err());
            assert_eq!(
                read(&dir.show()).unwrap(),
                if change_main { EDIT } else { CURRENT }
            );
            let expected = if !change_main {
                EDIT
            } else if role == "principal" {
                CURRENT
            } else {
                FIRST
            };
            assert_eq!(read(&dir.previous()).unwrap(), expected);
            dir.clean();
        }
    }
}

#[test]
fn unexpected_creation_or_rejected_backup_never_overwrites_a_foreign_name() {
    for name in ["show.journal", "show.journal.bak"] {
        let dir = Sandbox::new();
        let alien = dir.0.join(name);
        let create = move |_: &Path| disk(fs::write(alien, b"other data"));
        assert!(inject("point", "before", create, || save_new(&dir.show(), CURRENT)).is_err());
        assert_eq!(fs::read(dir.0.join(name)).unwrap(), b"other data");
        dir.clean();
    }
}

#[test]
fn partial_write_is_private_and_a_second_writer_does_not_wait() {
    let dir = Sandbox::new();
    dir.prepare();
    let path = dir.show();
    let (ready, arrived) = mpsc::channel();
    let (resume, waiting) = mpsc::channel();
    let worker = std::thread::spawn(move || {
        let hold = move |name: &Path| {
            assert_eq!(
                fs::metadata(name).unwrap().len(),
                (pack(EDIT).unwrap().len() / 2) as u64
            );
            ready.send(()).unwrap();
            waiting.recv_timeout(Duration::from_secs(5)).unwrap();
            Ok(())
        };
        inject("principal", "partial", hold, || save(&path, EDIT))
    });
    arrived.recv_timeout(Duration::from_secs(5)).unwrap();
    assert_eq!(read(&dir.show()).unwrap(), CURRENT);
    assert_eq!(read(&dir.previous()).unwrap(), FIRST);
    for action in [
        save(&dir.show(), CURRENT),
        restore(&dir.show()),
        save_new(&dir.0.join("named.journal"), FIRST),
    ] {
        assert!(action.unwrap_err().contains("verrou"));
    }
    resume.send(()).unwrap();
    worker.join().unwrap().unwrap();
    assert_eq!(read(&dir.show()).unwrap(), pack(EDIT).unwrap());
    assert_eq!(read(&dir.previous()).unwrap(), CURRENT);
    dir.clean();
}

// tests/storage_incidents.py invokes this one test in a private, tagged
// working directory. The command line program contains no incident mode.
#[test]
fn incident_worker() {
    let Ok(action) = std::env::var("LANTERNE_TEST_STORAGE_ACTION") else {
        let dir = Sandbox::new();
        save_new(&dir.show(), CURRENT).unwrap();
        assert_eq!(read(&dir.show()).unwrap(), pack(CURRENT).unwrap());
        dir.clean();
        return;
    };
    let root = std::env::current_dir().unwrap();
    assert!(root
        .file_name()
        .unwrap()
        .to_string_lossy()
        .starts_with("lanterne-incident-"));
    let ticket = std::env::var("LANTERNE_TEST_STORAGE_TICKET").unwrap();
    assert!(ticket.len() == 32 && ticket.bytes().all(|c| c.is_ascii_hexdigit()));
    assert_eq!(read(Path::new("owner.txt")).unwrap(), ticket);
    let role = match std::env::var("LANTERNE_TEST_STORAGE_ROLE")
        .unwrap()
        .as_str()
    {
        "main" => "principal",
        "backup" => "précédent",
        "point" => "point",
        "preserve" => "original",
        "repair" => "restauré",
        _ => panic!("invalid role"),
    };
    let step = std::env::var("LANTERNE_TEST_STORAGE_STEP").unwrap();
    assert!(STEPS.contains(&step.as_str()));
    let show = Path::new("show.journal");
    let point = Path::new("point.journal");
    let transaction = || match role {
        "point" => save_new(point, EDIT),
        "original" | "restauré" => restore(show),
        _ => save(show, EDIT),
    };
    match action.as_str() {
        "interrupt" => {
            let expected: &[u8] = if matches!(role, "original" | "restauré") {
                DAMAGED
            } else {
                CURRENT.as_bytes()
            };
            assert_eq!(fs::read(show).unwrap(), expected);
            assert_eq!(read(Path::new("show.journal.bak")).unwrap(), FIRST);
            let stop = move |_: &Path| {
                let mut signal = OpenOptions::new()
                    .write(true)
                    .create_new(true)
                    .open("ready.txt")
                    .unwrap();
                signal.write_all(ticket.as_bytes()).unwrap();
                drop(signal);
                // Parent waits for the marker, tests the lock, then kills
                // only this fixture. EOF and accidental input are failures.
                let mut byte = [0u8; 1];
                let _ = io::stdin().read_exact(&mut byte);
                Err("sous-processus non interrompu".into())
            };
            inject(role, &step, stop, transaction).unwrap();
            panic!("unexpectedly survived a simulated crash");
        }
        "contend" => {
            assert!(transaction().unwrap_err().contains("verrou"));
            assert!(save_new(Path::new("other.journal"), EDIT)
                .unwrap_err()
                .contains("verrou"));
        }
        "retry" => {
            save_new(Path::new("other.journal"), EDIT).unwrap();
            if role == "point" && point.exists() {
                assert_eq!(read(point).unwrap(), pack(EDIT).unwrap());
                assert!(transaction().unwrap_err().contains("occupée"));
            } else {
                transaction().unwrap();
            }
        }
        _ => panic!("invalid action"),
    }
    println!("STORAGE {action} {ticket}");
}

#[test]
fn lengths_are_bounded_before_allocation_and_a_growing_stream_stops_at_one_extra_byte() {
    assert_eq!(MAX_BYTES, 128 * 1024 * 1024);
    assert_eq!(HEADER_GROWTH, pack(FIRST).unwrap().len() - FIRST.len());
    for growth in [0, HEADER_GROWTH] {
        let maximum = (MAX_BYTES - growth) as u64;
        bounded_size(maximum, growth).unwrap();
        assert_eq!(bounded_size(maximum + 1, growth).unwrap_err(), TOO_LARGE);
        assert_eq!(bounded_size(u64::MAX, growth).unwrap_err(), TOO_LARGE);
    }
    struct Forbidden;
    impl Read for Forbidden {
        fn read(&mut self, _: &mut [u8]) -> io::Result<usize> {
            panic!("oversized snapshot should fail before reading")
        }
    }
    assert_eq!(
        read_bytes(Forbidden, MAX_BYTES as u64 + 1).unwrap_err(),
        TOO_LARGE
    );
    assert_eq!(read_bytes(Forbidden, u64::MAX).unwrap_err(), TOO_LARGE);
    let mut growing = io::Cursor::new([1, 2, 3, 4, 5, 6]);
    assert_eq!(read_bytes(&mut growing, 2).unwrap_err(), CHANGED);
    assert_eq!(growing.position(), 3);
    assert_eq!(read_bytes(io::empty(), 10).unwrap_err(), CHANGED);
    assert_eq!(read_bytes(io::empty(), 0).unwrap(), Vec::<u8>::new());
}

#[cfg(unix)]
#[test]
fn a_parent_replaced_after_locking_does_not_redirect_publication_or_cleanup() {
    let dir = Sandbox::new();
    let initial = dir.0.join("selected");
    let moved = dir.0.join("relocated");
    fs::create_dir(&initial).unwrap();
    let path = initial.join("point.journal");
    let alternate = initial.clone();
    let swap = move |temp: &Path| {
        fs::rename(&alternate, &moved).unwrap();
        fs::create_dir(&alternate).unwrap();
        fs::write(temp, b"foreign stage").unwrap();
        fs::write(alternate.join("point.journal"), b"foreign journal").unwrap();
        Ok(())
    };
    assert!(inject("point", "before", swap, || save_new(&path, CURRENT)).is_err());
    assert_eq!(fs::read(&path).unwrap(), b"foreign journal");
    let other = fs::read_dir(&initial)
        .unwrap()
        .map(|entry| entry.unwrap().path())
        .find(|path| {
            path.extension().is_some_and(|ext| ext == "tmp")
                && !path
                    .file_name()
                    .unwrap()
                    .to_string_lossy()
                    .starts_with("._")
        })
        .unwrap();
    assert_eq!(fs::read(other).unwrap(), b"foreign stage");
}

#[test]
fn a_late_backup_change_cannot_confirm_the_main_publication() {
    let dir = Sandbox::new();
    dir.prepare();
    let path = dir.show();
    let (ready, arrived) = mpsc::channel();
    let (resume, waiting) = mpsc::channel();
    let worker = std::thread::spawn(move || {
        inject(
            "principal",
            "synced",
            move |_| {
                ready.send(()).unwrap();
                waiting.recv_timeout(Duration::from_secs(10)).unwrap();
                Ok(())
            },
            || save(&path, EDIT),
        )
    });
    arrived.recv_timeout(Duration::from_secs(10)).unwrap();
    assert_eq!(read(&dir.show()).unwrap(), pack(EDIT).unwrap());
    assert!(save(&dir.show(), FIRST).unwrap_err().contains("verrou"));
    // Model an out-of-band write bypassing cooperative locking while the
    // journal worker is suspended after the directory sync.
    fs::write(dir.previous(), EDIT).unwrap();
    resume.send(()).unwrap();
    let result = worker.join().unwrap();
    assert!(result.unwrap_err().contains("confirmation incertaine"));
    assert_eq!(read(&dir.previous()).unwrap(), EDIT);
    assert_eq!(read(&dir.show()).unwrap(), pack(EDIT).unwrap());
    dir.clean();
}

#[test]
fn idempotent_sync_checks_the_pair_on_return() {
    for repair in [false, true] {
        let dir = Sandbox::new();
        let data = pack(EDIT).unwrap();
        fs::write(dir.show(), &data).unwrap();
        if repair {
            fs::write(dir.previous(), &data).unwrap();
        }
        let role = if repair {
            "restauration identique"
        } else {
            "identique"
        };
        let changed = dir.previous();
        let result = inject(
            role,
            "synced",
            move |_| disk(fs::write(changed, CURRENT)),
            || {
                if repair {
                    restore(&dir.show())
                } else {
                    save(&dir.show(), EDIT)
                }
            },
        );
        assert!(result.is_err());
        assert_eq!(read(&dir.show()).unwrap(), data);
        assert_eq!(read(&dir.previous()).unwrap(), CURRENT);
        dir.clean();
    }
}

#[test]
fn a_stall_at_private_reread_cannot_erase_an_intervening_edit() {
    const OTHER: &str = "LANTERNE 1\nPATCH 3 1 1 DIM\nEND 1\n";
    assert_eq!(CURRENT.len(), OTHER.len());
    for role in ["principal", "précédent", "restauré"] {
        let dir = Sandbox::new();
        dir.prepare();
        if role == "précédent" {
            fs::write(dir.previous(), CURRENT).unwrap();
        }
        let path = dir.show();
        let (arrived, ready) = mpsc::sync_channel(0);
        let (resume, gate) = mpsc::sync_channel(0);
        let worker = std::thread::spawn(move || {
            inject(
                role,
                "rechecked",
                move |_| {
                    arrived.send(()).unwrap();
                    gate.recv_timeout(Duration::from_secs(10)).unwrap();
                    Ok(())
                },
                || {
                    if role == "restauré" {
                        restore(&path)
                    } else {
                        save(&path, EDIT)
                    }
                },
            )
        });
        ready.recv_timeout(Duration::from_secs(10)).unwrap();
        assert!(save(&dir.show(), FIRST).unwrap_err().contains("verrou"));
        // Simulate a non-cooperating writer overwriting only the contents,
        // keeping the file ID, the length and even a valid show.
        let changed = if role == "précédent" {
            dir.previous()
        } else {
            dir.show()
        };
        fs::write(&changed, OTHER).unwrap();
        resume.send(()).unwrap();
        let result = worker.join().unwrap();
        assert_eq!(read(&changed).unwrap(), OTHER, "{role}, {result:?}");
        assert!(result.unwrap_err().contains(CHANGED));
        let retained = if role == "restauré" { FIRST } else { CURRENT };
        assert_eq!(
            read(&if role == "précédent" {
                dir.show()
            } else {
                dir.previous()
            })
            .unwrap(),
            retained
        );
        dir.clean();
    }
}

#[test]
fn a_lost_backup_during_private_reread_cannot_consume_the_last_original() {
    let dir = Sandbox::new();
    dir.prepare();
    let backup = dir.previous();
    let result = inject(
        "principal",
        "rechecked",
        move |_| disk(fs::write(backup, EDIT)),
        || save(&dir.show(), EDIT),
    );
    assert!(result.unwrap_err().contains(CHANGED));
    assert_eq!(read(&dir.show()).unwrap(), CURRENT);
    assert_eq!(read(&dir.previous()).unwrap(), EDIT);
    dir.clean();
}

fn review_deadline() -> std::time::Instant {
    std::time::Instant::now() + Duration::from_secs(120)
}

#[test]
fn direct_review_reads_fixed_bytes_and_rejects_same_size_rewrites() {
    let dir = Sandbox::new();
    dir.prepare();
    let first = LoadReview::read(&dir.show()).unwrap();
    assert_eq!(first.source_bytes(), CURRENT.len());
    assert_eq!(CURRENT.len(), EDIT.len());
    fs::write(dir.show(), EDIT).unwrap();
    assert!(first.apply(review_deadline()).is_err());
    let fresh = LoadReview::read(&dir.show()).unwrap();
    assert_eq!(fresh.apply(review_deadline()).unwrap().encode(), EDIT);
    assert_eq!(fs::read(dir.previous()).unwrap(), FIRST.as_bytes());
    assert!(dir.files("preserved").is_empty());
    dir.clean();
}

#[test]
fn direct_review_rejects_same_bytes_in_another_file_or_folder() {
    let dir = Sandbox::new();
    dir.prepare();
    let first = LoadReview::read(&dir.show()).unwrap();
    fs::rename(dir.show(), dir.0.join("first")).unwrap();
    fs::write(dir.show(), CURRENT).unwrap();
    assert!(first.apply(review_deadline()).is_err());
    let nested = dir.0.join("folder");
    fs::create_dir(&nested).unwrap();
    let show = nested.join("show.journal");
    fs::write(&show, FIRST).unwrap();
    let second = LoadReview::read(&show).unwrap();
    let moved = dir.0.join("moved");
    fs::rename(&nested, &moved).unwrap();
    fs::create_dir(&nested).unwrap();
    // The source itself keeps its identity and identical bytes.
    fs::rename(moved.join("show.journal"), &show).unwrap();
    assert!(second.apply(review_deadline()).is_err());
    dir.clean();
}

#[test]
fn reviewed_repair_never_publishes_after_source_or_target_changes() {
    let dir = Sandbox::new();
    for change_backup in [true, false] {
        fs::write(dir.previous(), CURRENT).unwrap();
        fs::write(dir.show(), DAMAGED).unwrap();
        let ready = LoadReview::repair(&dir.show()).unwrap();
        assert_eq!(ready.source_bytes(), CURRENT.len());
        if change_backup {
            fs::write(dir.previous(), EDIT).unwrap();
        } else {
            fs::write(dir.show(), [0xff, 0, 8]).unwrap();
        }
        let expected = fs::read(dir.show()).unwrap();
        let previous = fs::read(dir.previous()).unwrap();
        assert!(ready.apply(review_deadline()).is_err());
        assert_eq!(fs::read(dir.show()).unwrap(), expected);
        assert_eq!(fs::read(dir.previous()).unwrap(), previous);
        assert!(dir.files("preserved").is_empty());
        dir.clean();
    }
}

#[test]
fn reviewed_repair_protects_absence_and_obeys_expiry_before_writing() {
    let dir = Sandbox::new();
    fs::write(dir.previous(), CURRENT).unwrap();
    let ready = LoadReview::repair(&dir.show()).unwrap();
    fs::write(dir.show(), FIRST).unwrap();
    assert!(ready.apply(review_deadline()).is_err());
    let expired = LoadReview::repair(&dir.show()).unwrap();
    assert!(expired.apply(std::time::Instant::now()).is_err());
    assert_eq!(fs::read(dir.show()).unwrap(), FIRST.as_bytes());
    let present = LoadReview::repair(&dir.show()).unwrap();
    fs::remove_file(dir.show()).unwrap();
    assert!(present.apply(review_deadline()).is_err());
    assert!(!dir.show().exists());
    let empty = LoadReview::repair(&dir.show()).unwrap();
    assert_eq!(empty.apply(review_deadline()).unwrap().encode(), CURRENT);
    assert_eq!(Session::read(&dir.show()).unwrap().encode(), CURRENT);
    assert!(dir.files("preserved").is_empty());
    dir.clean();
}

#[test]
fn reviewed_repair_holds_no_writer_during_confirmation_and_preserves_binary() {
    let dir = Sandbox::new();
    fs::write(dir.previous(), DAMAGED).unwrap();
    assert!(LoadReview::repair(&dir.show()).is_err());
    assert!(LoadReview::read(&dir.previous()).is_err());
    fs::write(dir.previous(), pack(CURRENT).unwrap()).unwrap();
    fs::write(dir.show(), DAMAGED).unwrap();
    let ready = LoadReview::repair(&dir.show()).unwrap();
    assert!(!dir.0.join(paths::LOCK).exists());
    {
        let _writer = Writer::open(&dir.show()).unwrap();
        assert!(ready.apply(review_deadline()).is_err());
    }
    assert_eq!(fs::read(dir.show()).unwrap(), DAMAGED);
    let next = LoadReview::repair(&dir.show()).unwrap();
    let restored = next.apply(review_deadline()).unwrap();
    assert_eq!(restored.encode(), CURRENT);
    assert_eq!(
        fs::read(dir.show()).unwrap(),
        pack(CURRENT).unwrap().as_bytes()
    );
    let copies = dir.files("preserved");
    assert_eq!(copies.len(), 1);
    assert_eq!(fs::read(&copies[0]).unwrap(), DAMAGED);
    let same = LoadReview::repair(&dir.show()).unwrap();
    assert_eq!(same.apply(review_deadline()).unwrap().encode(), CURRENT);
    assert_eq!(dir.files("preserved"), copies);
    dir.clean();
}
