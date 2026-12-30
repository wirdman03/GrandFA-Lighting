//! Tiny, always-on record of missed starts. No per-frame strings or heap queue.
use super::{archive::Archive, Duration, Meter, Phase};
use std::fmt::Write;

#[cfg(test)]
use super::archive::LIMIT;

#[derive(Clone, Copy, Default)]
struct Event {
    at: u128,
    late: u128,
    spacing: u128,
    overdue: u128,
    phase: Phase,
}

#[derive(Default)]
pub(super) struct History {
    records: Archive<Event>,
}

impl History {
    pub(super) fn record(
        &mut self,
        elapsed: Duration,
        delay: Duration,
        spacing: Duration,
        phase: Phase,
    ) {
        self.records.push(Event {
            at: elapsed.as_micros(),
            late: delay.as_micros(),
            spacing: spacing.as_micros(),
            overdue: delay.saturating_sub(spacing).as_micros(),
            phase,
        });
    }
    fn append(&self, output: &mut String) {
        write!(output, " episodes={} recent=", self.records.count).unwrap();
        Self::recent(output, self.records.latest());
    }
    fn recent<'a>(
        output: &mut String,
        page: impl DoubleEndedIterator<Item = &'a Event> + ExactSizeIterator,
    ) {
        if page.len() == 0 {
            output.push('-');
            return;
        }
        for (n, event) in page.rev().enumerate() {
            if n > 0 {
                output.push(',');
            }
            write!(
                output,
                "{}@{}@{}@{}@{}",
                event.at, event.late, event.spacing, event.overdue, event.phase as u8,
            )
            .unwrap();
        }
    }
}

impl Meter {
    pub(crate) fn read_cadence(&self, line: &str, local: [u64; 4]) -> Result<String, String> {
        if line == "CADENCE" {
            return Ok(self.snapshot(local));
        }
        let (verb, raw) = line
            .strip_prefix("CADENCE ")
            .and_then(|s| s.split_once(' '))
            .ok_or("Cadence · demande incorrecte")?;
        let end = raw
            .parse::<u64>()
            .ok()
            .filter(|n| *n > 0 && n.to_string() == raw)
            .ok_or("Cadence · rang incorrect")?;
        match verb {
            "PAGE" => {
                let items = &self.history.records;
                let page = items
                    .page(end)?
                    .ok_or("Incidents remplacés. Relire le relevé.")?;
                let mut out = format!(
                    "CADENCE PAGE version=1 end={end} total={} recent=",
                    items.count
                );
                History::recent(&mut out, page);
                Ok(out)
            }
            "TRACE" => self.work.trace_page(end),
            _ => Err("Demande de cadence inconnue".into()),
        }
    }

    /// Same counters as STATS. Keep launch receipts and probe configuration untouched.
    pub(crate) fn snapshot(&self, local: [u64; 4]) -> String {
        let [wait, command, frame] = self.missed;
        let missed = wait.saturating_add(command).saturating_add(frame);
        let [packets, queue_lost, udp_lost, ui_drops] = local;
        let mut out = String::with_capacity(768);
        write!(out,
            "CADENCE version=1 at_us={} ticks={} missed={missed} wait={wait} command={command} frame={frame} gate_skipped={} p99_us={} peak_us={}",
            self.previous.unwrap_or_default().as_micros(), self.ticks, self.gate_skipped, self.p99(), self.worst,
        ).unwrap();
        self.history.append(&mut out);
        write!(
            out,
            " packets={packets} queue_lost={queue_lost} udp_lost={udp_lost} ui_drops={ui_drops}"
        )
        .unwrap();
        out
    }
}

#[cfg(test)]
mod tests {
    use super::super::{Pacer, PERIOD};
    use super::*;

    fn at(us: u64) -> Duration {
        Duration::from_micros(us)
    }

    #[test]
    fn new_engine_and_idle_frames_have_no_fictitious_history() {
        let mut m = Meter::default();
        assert_eq!(m.snapshot([0; 4]), "CADENCE version=1 at_us=0 ticks=0 missed=0 wait=0 command=0 frame=0 gate_skipped=0 p99_us=0 peak_us=0 episodes=0 recent=- packets=0 queue_lost=0 udp_lost=0 ui_drops=0");
        let clock = Pacer::new();
        m.next_frame(Duration::ZERO, &clock);
        m.next_frame(at(49_999) + Duration::from_nanos(999), &clock);
        assert_eq!(m.snapshot([10, 1, 2, 3]), "CADENCE version=1 at_us=49999 ticks=2 missed=0 wait=0 command=0 frame=0 gate_skipped=0 p99_us=25000 peak_us=25000 episodes=0 recent=- packets=10 queue_lost=1 udp_lost=2 ui_drops=3");
    }

    #[test]
    fn distinguishes_periods_from_incidents_and_preserves_the_recovery_spacing() {
        let mut m = Meter::default();
        let clock = Pacer::new();
        m.last = Phase::Wait;
        assert_eq!(m.next_frame(at(67_000), &clock), at(90_000));
        m.last = Phase::Command;
        assert_eq!(m.next_frame(at(100_000), &clock), at(125_000));
        assert_eq!(m.next_frame(at(150_000), &clock), at(175_000));
        let message = m.snapshot([53, 8, 5, 2]);
        assert_eq!(message, "CADENCE version=1 at_us=150000 ticks=3 missed=4 wait=2 command=1 frame=1 gate_skipped=3 p99_us=67000 peak_us=67000 episodes=3 recent=150000@25000@0@25000@2,100000@25000@15000@10000@1,67000@67000@0@67000@0 packets=53 queue_lost=8 udp_lost=5 ui_drops=2");
        assert_eq!(m.snapshot([53, 8, 5, 2]), message);
        assert_eq!(m.next_frame(at(175_000), &clock), at(200_000));
        assert!(m.snapshot([0; 4]).contains("ticks=4 missed=4"));
    }

    #[test]
    fn submicrosecond_spacing_never_accounts_for_a_whole_gate_loss() {
        let mut m = Meter::default();
        let clock = Pacer::new();
        m.next_frame(at(2_000) + Duration::from_nanos(600), &clock);
        m.next_frame(at(50_000) + Duration::from_nanos(300), &clock);
        let msg = m.snapshot([0; 4]);
        assert!(msg.contains("missed=1 wait=0 command=0 frame=1 gate_skipped=0"));
        assert!(msg.contains("recent=50000@25000@0@24999@2 "));
    }

    #[test]
    fn wraps_only_the_detail_and_saturates_totals() {
        let mut m = Meter::default();
        let clock = Pacer::new();
        for i in 0..17 {
            m.next_frame(PERIOD * (2 * i + 1), &clock);
        }
        let r = m.snapshot([0; 4]);
        assert!(r.contains("ticks=17 missed=17"));
        let rows: Vec<_> = r
            .split_once("episodes=17 recent=")
            .unwrap()
            .1
            .split(' ')
            .next()
            .unwrap()
            .split(',')
            .collect();
        assert_eq!(rows.len(), LIMIT);
        for (i, row) in rows.iter().enumerate() {
            assert_eq!(*row, format!("{}@25000@0@25000@2", 825_000 - i * 50_000));
        }
        m.history.records.count = u64::MAX;
        m.missed[0] = u64::MAX;
        m.next_frame(at(875_000), &clock);
        let r = m.snapshot([u64::MAX; 4]);
        assert!(r.contains(&format!("episodes={} recent=875000@", u64::MAX)));
        assert!(r.contains(&format!("missed={} ", u64::MAX)));
        assert!(r.len() <= 768);
    }
}
