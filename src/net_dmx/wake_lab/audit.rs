//! Offline cross-check. Match by the timestamp taken from Port, not the
//! most recent rendered ID. A missing interior frame must stay visible.
use super::*;
use std::collections::BTreeSet;

type Hit = (Take, Delivery);

#[path = "proof.rs"]
mod proof;

// Three distinct clocks. The product's dispatch guard is measured between
// driver turns, not between arrivals in Datagram::send. Preserve both.
fn spacing(times: impl IntoIterator<Item = Instant>) -> (u128, usize) {
    let mut previous = None;
    let mut minimum = Duration::MAX;
    let mut short = 0;
    for at in times {
        if let Some(prev) = previous.replace(at) {
            let gap = at.saturating_duration_since(prev);
            minimum = minimum.min(gap);
            short += usize::from(gap < PERIOD);
        }
    }
    (
        if minimum == Duration::MAX {
            0
        } else {
            minimum.as_nanos()
        },
        short,
    )
}

fn stamp(epoch: Instant, at: Instant) -> i128 {
    if at >= epoch {
        (at - epoch).as_micros() as i128
    } else {
        -((epoch - at).as_micros() as i128)
    }
}

fn opt(epoch: Instant, value: Option<Instant>) -> String {
    value.map_or_else(|| "-".into(), |v| stamp(epoch, v).to_string())
}

fn fields(source: &Producer, i: usize, hit: Option<Hit>) {
    let r = source.rows[i];
    let epoch = source.epoch;
    let at = |time| stamp(epoch, time);
    let port = match hit {
        None => "taken=0".to_string(),
        Some((t, p)) => format!(
            concat!(
                "taken=1 driver_wake={} turn={} call={} returned={} id={} valid={} ",
                "oversleep_us={} oversleep_at={} gap_us={} idle_work_us={}"
            ),
            opt(epoch, t.wake),
            at(t.turn),
            at(p.at),
            at(t.done),
            p.id,
            p.valid,
            t.oversleep.as_micros(),
            opt(epoch, t.delayed),
            t.gap.as_micros(),
            t.idle_work.as_micros()
        ),
    };
    eprintln!(
        "DMX LAB ROW number={} target={} render_wake={} start={} mixed={} published={} {port}",
        i + 1,
        at(r.target),
        opt(epoch, r.wake),
        at(r.start),
        at(r.mixed),
        at(r.done)
    );
}

fn valid_take(i: usize, r: Render, (t, p): Hit, end: Instant) -> bool {
    p.id as usize == i + 1
        && p.valid
        && !p.end
        && t.frame == r.start
        && t.turn >= r.start
        && t.turn <= p.at
        && p.at >= r.mixed
        && p.at <= t.done
        && t.done <= end
        && t.done.saturating_duration_since(r.start) < MAX_AGE
}

fn median(rows: &[i128]) -> i128 {
    let mut v = rows.to_vec();
    v.sort_unstable();
    v.get(v.len() / 2).copied().unwrap_or_default()
}

fn field(stats: &str, name: &str) -> Option<usize> {
    stats
        .split_whitespace()
        .filter_map(|s| s.split_once('='))
        .find(|&(k, _)| k == name)
        .and_then(|(_, v)| v.parse().ok())
}

pub(super) fn waited(stats: &str, counts: Option<[u64; 5]>) -> bool {
    let read = |name| field(stats, name);
    if let Some(c) = counts {
        return c[2] > 0 && c[4] == 0;
    }
    read("native_timer") == Some(1)
        && read("wake_channel") == Some(0)
        && read("timer_faults") == Some(0)
        && ["timer_absolute", "timer_relative"]
            .iter()
            .any(|&key| read(key).is_some_and(|v| v > 0))
}

pub(super) fn split_waited(stats: &str, counts: Option<[u64; 5]>) -> bool {
    counts.is_some()
        && waited(stats, counts)
        && waited(stats, None)
        && field(stats, "timer_relative") == Some(0)
        && field(stats, "timer_timeouts") == Some(0)
        && field(stats, "timer_fired").is_some_and(|v| v > 0)
}

pub(super) fn timing(stats: &str, target: usize) -> bool {
    let read = |name| field(stats, name);
    read("ticks") == Some(target)
        && read("missed") == Some(0)
        && read("p99_late_upper_us").is_some_and(|v| v <= 5000)
        && read("timer_faults") == Some(0)
}

pub(super) fn verify(
    plan: Plan,
    source: &Producer,
    lane: &Lane,
    takes: &[Take],
    sent: &[Delivery],
) -> bool {
    let target = plan.count();
    let ends = usize::from(plan.protocol == Protocol::Sacn) * 3;
    let stats = source.meter.stats(&source.clock);
    let stop = source.epoch + GRID * (target as u32);
    let mut ok = timing(&stats, target)
        && source.rows.len() == target
        && source.end >= stop
        && source.end - stop < GRID
        && takes.len() == target
        && sent.len() == target + ends;
    eprintln!("DMX LAB METER {stats}");
    let c = &lane.stats;
    let losses = [
        read(&c.dropped),
        read(&c.replaced),
        read(&c.contention),
        read(&c.blocked),
        read(&c.stale),
        read(&c.errors),
        read(&source.link.skipped),
        u64::from(c.fault.load(Ordering::Acquire)),
    ];
    let submitted = read(&c.submitted);
    let taken = read(&c.taken);
    let delivered = read(&c.sent);
    let retired = read(&c.terminated);
    let waiting = lane.output_waiting.load(Ordering::Acquire);
    ok &= [submitted, taken, delivered] == [target as u64; 3]
        && losses == [0; 8]
        && retired == ends as u64
        && !waiting
        && !lane.enabled.load(Ordering::Acquire);
    let mut hits = vec![None; source.rows.len()];
    let mut previous = None;
    for (t, p) in takes.iter().zip(sent) {
        if let Ok(i) = source.rows.binary_search_by_key(&t.frame, |r| r.start) {
            ok &= hits[i].replace((*t, *p)).is_none();
        } else {
            ok = false;
        }
        if let Some(before) = previous {
            ok &= t.turn.saturating_duration_since(before) >= PERIOD;
        }
        previous = Some(t.turn);
    }
    ok &= sent
        .iter()
        .skip(takes.len())
        .all(|p| p.end && p.valid && p.id == 0);
    let mut peaks = [(0, 0); 11];
    let mut focus = BTreeSet::new();
    let mut phases = Vec::with_capacity(source.rows.len());
    let mut ages = Vec::with_capacity(source.rows.len());
    let mut invalid = 0;
    let (mut timeline, mut crossing, mut missing, mut delivery) = (0, 0, 0, 0);
    let mut debt = Duration::ZERO;
    let mut on_target = Duration::ZERO;
    let mut slots = 0;
    let mut residual = Vec::with_capacity(source.rows.len());
    let mut next = source.epoch;
    let mut nominal = source.epoch;
    for (i, (&r, &hit)) in source.rows.iter().zip(&hits).enumerate() {
        let late = r.start.saturating_duration_since(nominal);
        let coherent = r.target == next
            && r.start >= next
            && r.start <= r.mixed
            && r.mixed <= r.done
            && r.done <= source.end;
        let mut valid = coherent && late < GRID;
        timeline += usize::from(!coherent);
        crossing += usize::from(late >= GRID);
        debt = debt.max(r.target.saturating_duration_since(nominal));
        on_target = on_target.max(r.start.saturating_duration_since(r.target));
        phases.push(stamp(source.epoch + GRID * (i as u32), r.start));
        residual.push(stamp(nominal, r.start));
        let skipped = (late.as_nanos() / GRID.as_nanos()) as u32;
        slots += skipped;
        nominal += GRID * (1 + skipped);
        next = nominal.max(r.start + PERIOD);
        let mut delays = [Duration::ZERO; 11];
        delays[0] = late;
        if let Some(w) = r.wake {
            delays[1] = w.saturating_duration_since(r.target);
            delays[2] = r.start.saturating_duration_since(w);
        }
        delays[3] = r.done.saturating_duration_since(r.start);
        if let Some((t, p)) = hit {
            let received = valid_take(i, r, (t, p), source.end);
            valid &= received;
            delivery += usize::from(!received);
            if let Some(w) = t.wake {
                delays[4] = w.saturating_duration_since(r.mixed);
                delays[5] = t.turn.saturating_duration_since(w);
            }
            delays[6] = t.oversleep;
            delays[7] = t.gap;
            delays[8] = t.done.saturating_duration_since(t.turn);
            delays[9] = p.at.saturating_duration_since(r.start);
            delays[10] = t.idle_work;
            ages.push(delays[9].as_nanos() as i128);
        } else {
            missing += 1;
            valid = false;
        }
        if !valid {
            if invalid < 8 {
                focus.insert(i);
            }
            invalid += 1;
        }
        for ((peak, j), delay) in peaks.iter_mut().zip(delays) {
            if delay.as_nanos() > *peak {
                *peak = delay.as_nanos();
                *j = i;
            }
        }
    }
    let drift = |data: &[i128]| {
        let width = data.len().min(40);
        median(&data[data.len() - width..]) - median(&data[..width])
    };
    let drift_us = drift(&phases);
    let driver_drift_ns = drift(&ages);
    ages.sort_unstable();
    let p95 = ages
        .get((ages.len() * 95).div_ceil(100).saturating_sub(1))
        .copied()
        .unwrap_or(-1);
    ok &= (0..50_000_000).contains(&p95);
    let extra = stamp(stop, source.end);
    let names = [
        "late",
        "render_wake",
        "render_resume",
        "render_work",
        "driver_wake",
        "driver_resume",
        "oversleep",
        "turn_gap",
        "driver_work",
        "age_at_call",
        "driver_idle_work",
    ];
    for (name, (delta, i)) in names.into_iter().zip(peaks) {
        if delta != 0 {
            eprintln!("DMX LAB PEAK kind={name} number={} ns={delta}", i + 1);
            focus.insert(i);
        }
    }
    if !hits.is_empty() {
        focus.insert(hits.len() - 1);
    }
    for i in focus
        .into_iter()
        .flat_map(|i| i.saturating_sub(2)..(i + 3).min(hits.len()))
        .collect::<BTreeSet<_>>()
    {
        fields(source, i, hits[i]);
    }
    // Diagnostics only. Cases can overlap. A single late frame can miss
    // several nominal grid slots without a single malformed datagram.
    let (render_ns, render_short) = spacing(source.rows.iter().map(|r| r.start));
    let (turn_ns, turn_short) = spacing(takes.iter().map(|t| t.turn));
    let (call_ns, call_short) = spacing(sent.iter().filter(|p| !p.end).map(|p| p.at));
    eprintln!("DMX LAB GRID slots_missed={slots} crossed={crossing} bad_timeline={timeline} missing={missing} bad_delivery={delivery} max_debt_ns={} max_after_target_ns={} residual_drift_us={} render_min_ns={render_ns} turn_min_ns={turn_ns} call_min_ns={call_ns} render_short={render_short} turn_short={turn_short} call_short={call_short}",
        debt.as_nanos(), on_target.as_nanos(), drift(&residual));
    ok &= invalid == 0;
    eprintln!("DMX LAB COUNTS target={target} rendered={} submitted={submitted} taken={taken} delivered={delivered} retired={retired} invalid={invalid} waiting={waiting} losses={losses:?} max_age_us={} call_p95_ns={p95} drift_us={drift_us} driver_drift_ns={driver_drift_ns} stop_late_us={extra} ok={ok}",
        source.rows.len(), read(&c.max_age_us));
    ok
}
