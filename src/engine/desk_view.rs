//! Only the two addressed playbacks. Never serialize the cue list, selection,
//! programmer contents or names in a periodic response.
use super::*;
use std::fmt::Write;

impl Engine {
    pub fn desk_view(&self, ids: [u16; 2], now: u64) -> String {
        let mut out = String::with_capacity(320);
        write!(
            out,
            "patch={} sequences={} selection={} blind={} page={} master={}",
            self.patch.len(),
            self.mixer.sequences.len(),
            self.selection.len(),
            u8::from(self.blind),
            self.desk.page(),
            self.master.unwrap_or(u16::MAX)
        )
        .unwrap();
        for sid in ids {
            let Some(seq) = self.mixer.sequences.get(&sid) else {
                write!(out, " {sid}@EMPTY@0@0@0@0@-@0@0@-@0").unwrap();
                continue;
            };
            let next = self.adjacent(sid, true).ok();
            let (state, cue, total, left, due) = if let Some(play) = &seq.live {
                let elapsed = play.clock.elapsed(now);
                let due = seq
                    .follow_deadline(play)
                    .filter(|_| next.is_some())
                    .map_or_else(|| "-".into(), |at| at.saturating_sub(elapsed).to_string());
                (
                    play.clock.state(),
                    Some(play.cue),
                    play.transition,
                    play.transition.saturating_sub(elapsed),
                    due,
                )
            } else {
                ("IDLE", None, 0, 0, "-".into())
            };
            let (cue, next) = (CueField(cue), CueField(next));
            write!(
                out,
                " {sid}@{state}@{cue}@{next}@{total}@{left}@{due}@{}@{}@{}@{}",
                seq.level(),
                seq.priority.unwrap_or(100),
                seq.mode.label(),
                u8::from(seq.soft)
            )
            .unwrap();
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_timestamp_and_no_consumption_of_pending_triggers() {
        let mut e = Engine::default();
        for cmd in [
            "PATCH 1 1 1 DIM",
            "SELECT 1",
            "SET DIM 17",
            "STORE 2:4 600",
            "STORE 2:6 400",
            "STORE 5:3 300",
            "CLEAR",
            "FOLLOW 2:4 100",
            "PRIORITY 2 187",
            "MODE 5 LTP",
            "FADER 5 513",
            "LINK 2:4 MM 9",
            "GO 5:3",
            "GO 2:4",
        ] {
            e.apply(cmd, 10).unwrap();
        }
        let prefix = "patch=1 sequences=2 selection=0 blind=0 page=1 master=65535";
        let pair = e.desk_view([5, 2], 110);
        assert_eq!(pair, format!("{prefix} 5@RUNNING@3@0@300@200@-@513@100@LTP@0 2@RUNNING@4@6@600@500@600@65535@187@HTP@0"));
        assert_eq!(e.take_launch().map(|(sid, _)| sid), Some(2));
        assert_eq!(e.take_mapper_cue(), Some(9));
        e.apply("HOLDSEQ 2 ON", 210).unwrap();
        let view = e.desk_view([2, 2], 4000);
        assert_eq!(
            view.matches("2@HELD@4@6@600@400@500@65535@187@HTP@0")
                .count(),
            2
        );
        e.apply("STOP 2 300", 4001).unwrap();
        assert!(e
            .desk_view([2, 0], 4002)
            .ends_with(" 2@IDLE@0@4@0@0@-@65535@187@HTP@0 0@EMPTY@0@0@0@0@-@0@0@-@0"));
    }

    #[test]
    fn no_playback_or_selection_lists_in_the_snapshot() {
        let mut e = Engine::default();
        for cmd in [
            "PATCH 1 1 1 DIM",
            "BLIND ON",
            "SELECT 1",
            "SET DIM 23",
            "MASTER 1",
        ] {
            e.apply(cmd, 0).unwrap();
        }
        for cue in 1..=2000 {
            e.apply(&format!("STORE 65535:{cue} 1"), 0).unwrap();
        }
        let view = e.desk_view([65535, 9], u64::MAX);
        assert!(view.starts_with(
            "patch=1 sequences=1 selection=1 blind=1 page=1 master=1 65535@IDLE@0@1@"
        ));
        assert!(view.len() < 256);
    }
}
