// Entirely deterministic. No kernel wait, real post or policy here.
use super::*;

fn fixture() -> (Link, Log) {
    (
        Link {
            epoch: Instant::now(),
            due: AtomicU64::new(0),
        },
        Log {
            posts: Vec::with_capacity(5),
            ..Log::default()
        },
    )
}

#[test]
fn early_idle_repeated_and_disarmed_turns_only_account_for_cost() {
    let (link, mut log) = fixture();
    let mut posts = 0;
    let mut poll = |now| {
        log.attempt(
            &link,
            now,
            || {
                posts += 1;
                true
            },
            || now + 120,
        )
        .unwrap();
    };
    const DUE: u64 = 25_000_000;
    poll(DUE);
    link.arm(DUE);
    poll(DUE - 1);
    poll(DUE + GRACE - 1);
    poll(DUE + GRACE);
    poll(DUE + 3_000_000);
    link.arm(DUE);
    poll(DUE + 7_000_000);
    link.arm(0);
    poll(DUE + 8_000_000);
    link.arm(2 * DUE);
    poll(2 * DUE + GRACE);
    assert_eq!(posts, 2);
    assert_eq!(
        (log.polls, log.armed, log.quiet_ns, log.peak_ns),
        (8, 5, 720, 120)
    );
    assert_eq!(log.posts.len(), 2);
    assert_eq!(log.posts[0].begin, DUE + GRACE);
    assert_eq!(log.posts[1].due, 2 * DUE);
    assert_eq!(link.due.load(Ordering::Relaxed), 0);
}

#[test]
fn no_post_after_withdrawal_or_an_obsolete_read_of_the_deadline() {
    let (link, mut log) = fixture();
    link.arm(25_000_000);
    let old = link.due.load(Ordering::Acquire);
    link.arm(0);
    assert!(!link.claim(old, 29_000_000));
    link.arm(50_000_000);
    assert!(!link.claim(old, 55_000_000));
    assert_eq!(link.due.load(Ordering::Acquire), 50_000_000);
    log.attempt(&link, 49_000_000, || panic!("early"), || 49_000_001)
        .unwrap();
    assert_eq!(log.quiet_ns, 1);
    assert!(log.posts.is_empty());
}

#[test]
fn a_refused_post_is_recorded_spent_and_never_retried() {
    let (link, mut log) = fixture();
    link.arm(25_000_000);
    let result = log.attempt(&link, 26_000_000, || false, || 26_000_042);
    assert_eq!(result, Err("notification EVFILT_USER refusée"));
    assert_eq!(link.due.load(Ordering::Relaxed), 0);
    assert!(!log.posts[0].sent);
    assert_eq!(log.posts[0].end, 26_000_042);
    link.arm(25_000_000);
    log.attempt(&link, 27_000_000, || panic!("retry"), || 27_000_100)
        .unwrap();
    assert_eq!(log.posts.len(), 1);
}

#[test]
fn a_full_trace_stops_instead_of_dropping_the_attempt_or_growing() {
    let (link, _) = fixture();
    let mut log = Log::default();
    link.arm(25_000_000);
    let result = log.attempt(&link, 26_000_000, || panic!("no room"), || 0);
    assert_eq!(result, Err("trop de notifications de secours"));
    assert_eq!(link.due.load(Ordering::Relaxed), 0);
}

// Keep the measured wait overrun and observed largest driver-turn interval
// separate. This is a sensitivity calculation, not a prediction of XNU:
// it assumes the next turn stays within that interval and the renderer
// responds to the notification within 'tail'. No kernel timer is armed.
#[test]
fn measured_streaks_keep_the_real_23_ms_floor_and_count_an_unrescued_miss() {
    use crate::cadence::{Meter, PERIOD};
    let clock = Pacer::new();
    let project = |run: [(u64, u64); 3], tail: u64| {
        let mut meter = Meter::default();
        let mut due = meter.next_frame(Duration::ZERO, &clock);
        let mut previous = Duration::ZERO;
        let mut peak = 0;
        let mut nominal = PERIOD;
        for (over, gap) in run {
            let delay = over.min(GRACE + gap + tail);
            let start = due + Duration::from_nanos(delay);
            assert!(start - previous >= Duration::from_millis(23));
            peak = peak.max((start - nominal).as_nanos());
            due = meter.next_frame(start, &clock);
            previous = start;
            nominal += PERIOD;
        }
        let stats = meter.stats(&clock);
        let missed = stats
            .split_whitespace()
            .find_map(|p| p.strip_prefix("missed="))
            .unwrap()
            .parse::<u64>()
            .unwrap();
        (peak, missed)
    };
    // compare99 paired sACN 7135..7137, in ns, start-target and gap.
    let sacn = [
        (12_006_542, 8_032_375),
        (12_025_833, 8_027_042),
        (9_611_208, 8_077_041),
    ];
    assert_eq!(project(sacn, 30_000_000), (29_643_583, 1));
    assert_eq!(project(sacn, 500_000), (23_436_458, 0));
    assert_eq!(project(sacn, 1_200_000), (25_270_625, 1));
    // At the much larger plain Art-Net gaps, even zero tail can just
    // postpone the skip. The lab still counts it.
    let art = [
        (30_129_417, 22_662_417),
        (643_958, 18_446_041),
        (6_664_167, 16_965_459),
    ];
    assert_eq!(project(art, 0), (26_570_542, 1));
}
