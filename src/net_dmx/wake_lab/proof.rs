// Synthetic Instants only. No real wait, activation or transport.
use super::*;

#[test]
fn wake_gate_artnet_window_crosses_the_grid_once() {
    // Closed probe 3-ARTNET-gate, rows 1153..1157, printed microseconds.
    // Shift the origin to 29.325 s. The preceding start is inferred from
    // the binding 23 ms floor (29,397,960 - 23,000). No earlier samples
    // are available, so seed only that previous phase.
    let us = Duration::from_micros;
    let mut meter = Meter::default();
    let clock = Pacer::new();
    assert_eq!(meter.next_frame(Duration::ZERO, &clock), GRID);
    let mut due = meter.next_frame(us(49_960), &clock);
    for (target, start, following) in [
        (72_960, 74_558, 97_558),
        (97_558, 99_562, 122_562),
        (122_562, 127_679, 150_679),
        (150_679, 152_865, 175_865),
        (175_865, 178_177, 201_177),
    ] {
        assert_eq!(due, us(target));
        meter.last = Phase::Wait;
        due = meter.next_frame(us(start), &clock);
        assert_eq!(due, us(following));
        assert!(due - us(start) >= PERIOD);
    }
    let stats = meter.stats(&clock);
    assert_eq!(field(&stats, "missed"), Some(1));
    assert_eq!(field(&stats, "skipped_after_wait"), Some(1));
    assert_eq!(field(&stats, "max_late_us"), Some(27_679));
    assert_eq!(field(&stats, "worst_at_us"), Some(127_679));
    eprintln!("DMX REPLAY 1155 nominal=29425000 debt_us=22562 over_us=5117 late_us=27679 missed=1");
}

#[test]
fn the_call_is_distinct_from_the_turn_and_the_spacing_is_strict() {
    let start = Instant::now();
    let ns = Duration::from_nanos(1);
    assert_eq!(spacing([start]), (0, 0));
    assert_eq!(spacing([start, start + PERIOD]), (23_000_000, 0));
    assert_eq!(spacing([start + ns, start + PERIOD]), (22_999_999, 1));
    assert_eq!(spacing([start + ns, start, start]), (0, 2));
}

#[test]
fn the_recovery_margin_is_two_milliseconds_even_without_a_slow_frame() {
    let clock = Pacer::new();
    // Inject consecutive waits without doing any real sleeping. At the
    // margin the phase error stays constant. One more us per frame consumes
    // another complete grid slot after exactly 23,000 waits.
    for extra in [0, 1] {
        let mut meter = Meter::default();
        let mut due = meter.next_frame(Duration::ZERO, &clock);
        let mut previous = Duration::ZERO;
        for n in 1..=23_000 {
            let at = due + Duration::from_micros(2_000 + extra);
            assert!(at - previous >= PERIOD);
            assert_eq!(
                at - GRID * n,
                Duration::from_micros(2_000 + extra * u64::from(n))
            );
            meter.last = Phase::Wait;
            due = meter.next_frame(at, &clock);
            previous = at;
        }
        assert_eq!(field(&meter.stats(&clock), "missed"), Some(extra as usize));
    }
}
