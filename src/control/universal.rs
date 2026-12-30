//! A small edit is checked and installed directly in one render turn.
//! Large recalls prepare the absolute programmer on the journal owner.
//! Only the owner can send these typed requests, never an external line.
use super::{mpsc, sheet_tag, Editor, Live, Reply, Request, Session};
use lanterne::engine::{ColorLayer, UniversalEdit};

pub(super) type Staged = (Box<ColorLayer>, mpsc::SyncSender<Box<ColorLayer>>);
const PREPARE: &str = "STAGE RGB";
const TIMED: &str = "STAGE RGB TIME";
const STALE: &str = "révision périmée, relire les presets";

impl Live {
    #[cfg(test)]
    fn publish_universal(
        &mut self,
        revision: u64,
        edit: UniversalEdit,
        stage: Option<Staged>,
    ) -> Reply {
        self.publish_universal_at(revision, edit, stage, 0)
    }
    pub(super) fn publish_universal_at(
        &mut self,
        revision: u64,
        edit: UniversalEdit,
        mut stage: Option<Staged>,
        now: u64,
    ) -> Reply {
        let result = if revision != self.revision || revision == u64::MAX {
            Err(STALE.into())
        } else if stage.is_none() && self.engine.large_color_recall(edit) {
            return Ok(if self.engine.needs_color_fades() {
                TIMED
            } else {
                PREPARE
            }
            .into());
        } else {
            self.engine.install_universal_at(
                edit,
                stage.as_mut().map(|(layer, _)| layer.as_mut()),
                now,
            )
        };
        // Free either the old layer or a stale proposal off the render thread.
        if let Some((layer, retire)) = stage {
            let _ = retire.try_send(layer);
        }
        result?;
        self.changed();
        Ok(String::new())
    }
}

impl Editor {
    pub(super) fn universal_edit(&mut self, cmd: &str) -> Reply {
        let mut fields = cmd.splitn(4, ' ');
        let verb = fields.next();
        let expected = fields.next();
        let tag = cmd
            .split_whitespace()
            .nth(2)
            .filter(|s| sheet_tag(s))
            .ok_or("PRESETEDIT #0 numéro de requête invalide")?;
        let fail = |e: String| format!("PRESETEDIT #{tag} {e}");
        if verb != Some("PRESETEDIT") || fields.next() != Some(tag) || cmd.len() > 128 {
            return Err(fail("édition invalide ou trop longue".into()));
        }
        let revision = self.revision;
        if revision == u64::MAX || expected != Some(revision.to_string().as_str()) {
            return Err(fail(STALE.into()));
        }
        let record = fields
            .next()
            .ok_or_else(|| fail("édition attendue".into()))?;
        let edit = UniversalEdit::parse(record).map_err(fail)?;
        self.live_save.guard(cmd).map_err(fail)?;
        let publish = |stage| {
            self.ask(Request::Universal {
                revision,
                edit,
                stage,
            })
        };
        let plan = publish(None).map_err(fail)?;
        if matches!(plan.as_str(), PREPARE | TIMED) {
            let next = Session::decode(&self.journal.encode()).map_err(fail)?;
            let layer = Box::new(
                next.engine
                    .prepare_color_for(edit, plan == TIMED)
                    .map_err(fail)?,
            );
            let (retire, old) = mpsc::sync_channel(1);
            publish(Some((layer, retire))).map_err(fail)?;
            drop(old);
        }
        self.journal.record(record.to_owned());
        self.revision += 1;
        self.after_edit(cmd, revision, edit.receipt(tag, self.revision))
            .map_err(|e| format!("{e} #{tag}"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fmt::Write;

    fn line(live: &mut Live, cmd: &str) -> Reply {
        live.apply(Request::Line(cmd.into()), 0)
    }

    #[test]
    fn never_accept_raw_commands_or_an_expired_revision() {
        let mut live = Live::default();
        for cmd in [
            "CREATEPRESETS DIM 1 5",
            "createpresets dim 1 5",
            "COLORPRESET 1 STORE 1 2 3",
            "colorpreset 1 store 1 2 3",
            "PROGEDIT 0 CREATEPRESETS DIM 1 5",
            "GRIDEDIT 0 COLORPRESET 1 STORE 1 2 3",
            "GROUPEDIT 0 1 CREATEPRESETS DIM 1 5",
        ] {
            assert!(line(&mut live, cmd).is_err(), "{cmd}");
            assert_eq!(live.revision, 0);
        }
        let edit = UniversalEdit::parse("CREATEPRESETS DIM 65533 50").unwrap();
        assert!(live.publish_universal(1, edit, None).is_err());
        assert_eq!(
            line(&mut live, "PRESETPAGE 3 DIM 65533").unwrap(),
            "PRESETPAGE #3 DIM 65533 count=3 data=------------ revision=0"
        );
        live.revision = u64::MAX;
        assert!(live.publish_universal(u64::MAX, edit, None).is_err());
        assert_eq!(
            line(&mut live, "PRESETPAGE 4 DIM 65533").unwrap(),
            format!(
                "PRESETPAGE #4 DIM 65533 count=3 data=------------ revision={}",
                u64::MAX
            )
        );
    }

    #[test]
    fn large_recall_is_detached_guarded_and_retires_every_candidate() {
        let mut s = Session::default();
        let mut patch = "PATCHSET".to_owned();
        for i in 0..513 {
            write!(
                patch,
                " {}:{}:{}:PIXEL",
                i + 1,
                1 + i / 170,
                1 + 3 * (i % 170)
            )
            .unwrap();
        }
        for cmd in [
            &patch[..],
            "SELECT 1 THRU 513",
            "SET DIM 65535",
            "ADJUST R -257",
            "COLORPRESET 10 STORE 65535 0 0",
            "COLORPRESET 11 STORE 65535 0 0",
        ] {
            s.execute(cmd, 0).unwrap();
        }
        let saved = s.encode();
        let mut live = Live {
            engine: Box::new(s.engine),
            revision: 6,
            ..Live::default()
        };
        let before = live.engine.frames(0);
        let edit = UniversalEdit::parse("COLORPRESET 10 APPLY").unwrap();
        assert_eq!(live.publish_universal(6, edit, None).unwrap(), PREPARE);
        assert_eq!(live.engine.frames(0), before);
        for (revision, command) in [
            (5, ""),
            (6, "COLORPRESET 10 REPLACE 0 1 2"),
            (6, "SELECT 513 THRU 1"),
            (6, "BLIND ON;SELECT 1 THRU 513"),
            (6, "COLORPRESET 11 APPLY"),
            (6, ""),
        ] {
            let mut copy = Session::decode(&saved).unwrap();
            for cmd in command.split(';').filter(|cmd| !cmd.is_empty()) {
                copy.execute(cmd, 0).unwrap();
            }
            let requested = if command.ends_with("APPLY") {
                UniversalEdit::parse(command).unwrap()
            } else {
                edit
            };
            let stage = Box::new(copy.engine.prepare_color(requested).unwrap());
            let (retire, old) = mpsc::sync_channel(1);
            let result = live.publish_universal(revision, edit, Some((stage, retire)));
            assert!(old.try_recv().is_ok());
            if revision == 6 && command.is_empty() {
                assert_eq!(result.unwrap(), "");
                assert_eq!(live.revision, 7);
            } else {
                assert!(result.is_err());
                assert_eq!(live.revision, 6);
                assert_eq!(live.engine.frames(0), before);
            }
        }
        let mut expected = Session::decode(&saved).unwrap();
        expected.execute("COLORPRESET 10 APPLY", 0).unwrap();
        let frames = live.engine.frames(0);
        assert_eq!(frames, expected.engine.frames(0));
        assert_eq!(frames[&1][..3], [254, 0, 0]);
        assert_eq!(frames[&4][6..9], [254, 0, 0]);
    }
}
