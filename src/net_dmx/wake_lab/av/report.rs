//! Source timestamps and actual receiver bytes. Serialize only once both
//! scheduling scopes, the bridge and the capture threads have terminated.
use super::*;

pub(super) struct Run<'a> {
    pub show: Show,
    pub joined: Instant,
    pub source: &'a Producer,
    pub lane: &'a Lane,
    pub record: &'a Record,
    pub writes: &'a [ports::Write],
    pub received: &'a [Vec<ports::PacketRead>; 2],
    pub calls: &'a [bridge::loop_lab::Write],
    pub ports: [u16; 2],
    pub status: &'a str,
    pub stats: &'a str,
    pub waited: bool,
    pub result: (Verdict, Verdict),
}

fn packets(
    out: &mut impl io::Write,
    origin: Instant,
    tag: &str,
    rows: &[ports::PacketRead],
) -> io::Result<()> {
    let digits = b"0123456789abcdef";
    let mut hex = [0u8; 1276];
    for r in rows {
        write!(
            out,
            "AV97 {tag} {} ",
            r.at.saturating_duration_since(origin).as_nanos()
        )?;
        for (dst, &b) in hex.chunks_exact_mut(2).zip(&r.data[..r.len]) {
            dst[0] = digits[(b >> 4) as usize];
            dst[1] = digits[(b & 15) as usize];
        }
        out.write_all(&hex[..r.len * 2])?;
        writeln!(out)?;
    }
    Ok(())
}

pub(super) fn cost_ok(c: &Cost, paired: bool) -> bool {
    let (checks, peak, error, restored) = c.proof;
    c.samples > 1
        && c.total > 0
        && (1..=2_000_000).contains(&c.peak)
        && if paired {
            checks >= 2 && (1..=2_000_000).contains(&peak) && error == 0 && restored
        } else {
            c.proof == (0, 0, 0, false)
        }
}

pub(super) fn dump(run: Run<'_>) -> io::Result<bool> {
    let Run {
        show,
        joined,
        source,
        lane,
        record,
        writes,
        received,
        calls,
        ports,
        status,
        stats,
        waited,
        result,
    } = run;
    let at = |stamp: Instant| stamp.saturating_duration_since(record.epoch).as_nanos();
    let opt = |stamp: Option<Instant>| stamp.map_or(0, at);
    let mut out = io::BufWriter::new(io::stdout().lock());
    let c = &lane.stats;
    let target = show.count;
    let ends = if show.plan.protocol == Protocol::Sacn {
        3usize
    } else {
        0
    };
    let duration = source.end.saturating_duration_since(source.epoch);
    let n = show.cues as usize;
    let mut ok = result.0.is_ok()
        && result.1.is_ok()
        && waited
        && audit::timing(stats, target)
        && duration >= show.duration()
        && duration < show.duration() + GRID
        && source.rows.len() == target
        && record.takes.len() == target
        && record.values.len() == target
        && !lane.enabled.load(Ordering::Acquire)
        && !lane.output_waiting.load(Ordering::Acquire)
        && read(&c.submitted) == target as u64
        && read(&c.taken) == target as u64
        && read(&c.terminated) == ends as u64
        && read(&c.sent) > u64::from(show.cues)
        && writes.len() == read(&c.sent) as usize + ends
        && received[0].len() == writes.len()
        && calls
            .iter()
            .enumerate()
            .all(|(i, w)| w.cue as usize == i + 1 && w.issued <= w.call && w.call <= w.done)
        && calls.len() == n
        && received[1].len() == n
        && c.fault.load(Ordering::Acquire) == 0
        && [
            &c.errors,
            &c.contention,
            &c.dropped,
            &c.replaced,
            &c.blocked,
            &c.stale,
            &source.link.skipped,
        ]
        .into_iter()
        .all(|v| read(v) == 0);
    writeln!(
        out,
        "\nAV97 H {:?} {} {} {} {} {} {} {} {} {}",
        show.plan.protocol,
        show.cues,
        show.period,
        target,
        at(source.epoch),
        at(source.end),
        ports[0],
        ports[1],
        u8::from(show.plan.render),
        u8::from(show.plan.split)
    )?;
    if source.end == record.epoch {
        writeln!(out, "AV97 CLOCK {stats} audit_join_ns={}", at(joined))?;
    } else {
        writeln!(out, "AV97 CLOCK {stats}")?;
    }
    writeln!(out, "AV97 OSC {status}")?;
    writeln!(
        out,
        "AV97 NET {} {} {} {} {} {} {} {} {} {} {}",
        read(&c.submitted),
        read(&c.taken),
        read(&c.contention),
        read(&c.replaced),
        read(&c.blocked),
        read(&c.stale),
        read(&c.max_age_us),
        read(&source.link.skipped),
        read(&c.sent),
        read(&c.terminated),
        u8::from(lane.output_waiting.load(Ordering::Acquire))
    )?;
    for (name, cost) in [("render", &record.render), ("driver", &record.driver)] {
        let (checks, peak, error, restored) = cost.proof;
        ok &= cost_ok(cost, show.plan.render);
        writeln!(
            out,
            "AV97 COST {name} {} {} {} {checks} {peak} {error} {}",
            cost.total,
            cost.peak,
            cost.samples,
            u8::from(restored)
        )?;
    }
    ok &= show.relay == record.relay.is_some();
    if let Some(relay) = &record.relay {
        ok &= relay.dump(&mut out)?;
    }
    for (r, v) in source.rows.iter().zip(&record.values) {
        writeln!(
            out,
            "AV97 R {} {} {} {} {} {} {} {}",
            at(r.target),
            opt(r.wake),
            at(r.start),
            at(r.mixed),
            at(r.done),
            v.cue,
            v.level,
            v.video
        )?;
    }
    for t in &record.takes {
        writeln!(
            out,
            "AV97 T {} {} {} {} {} {} {} {}",
            at(t.frame),
            opt(t.wake),
            at(t.turn),
            at(t.done),
            t.oversleep.as_nanos(),
            opt(t.delayed),
            t.idle_work.as_nanos(),
            t.gap.as_nanos()
        )?;
    }
    for w in writes {
        writeln!(
            out,
            "AV97 D {} {} {} {} {}",
            at(w.call),
            at(w.done),
            w.seq,
            w.level,
            u8::from(w.end)
        )?;
    }
    for w in calls {
        writeln!(
            out,
            "AV97 O {} {} {} {}",
            w.cue,
            at(w.issued),
            at(w.call),
            at(w.done)
        )?;
    }
    packets(&mut out, record.epoch, "DMX", &received[0])?;
    packets(&mut out, record.epoch, "VIDEO", &received[1])?;
    writeln!(
        out,
        "AV97 END {} {} {} {}",
        u8::from(result.0.is_ok()),
        u8::from(result.1.is_ok()),
        u8::from(waited),
        u8::from(ok)
    )?;
    out.flush()?;
    if result.0.is_err() || result.1.is_err() {
        eprintln!("AV97 render={:?} driver={:?}", result.0, result.1);
    }
    Ok(ok)
}
