//! Remove one complete fixture on the detached journal owner. A failed
//! precondition leaves even the selection and programmer activity untouched.
//! The editor separately fences live transport and output authorizations.
use super::*;

/// SELECT and GRID ... ONLY accept ordered runs in either direction. Inspect
/// their endpoints without expanding the ranges. Historical IDs may include
/// a plus or leading zeroes. A dotted operand names its physical anchor.
fn mentions_id<'a>(words: impl Iterator<Item = &'a str>, fid: u16) -> bool {
    let mut previous = None;
    let mut thru = false;
    for word in words {
        if word == "THRU" {
            thru = true;
            continue;
        }
        let root = word.split_once('.').map_or(word, |(head, _)| head);
        let id = root.parse::<u16>().ok();
        if let Some(n) = id {
            if n == fid
                || thru && previous.is_some_and(|a: u16| (a.min(n)..=a.max(n)).contains(&fid))
            {
                return true;
            }
        }
        previous = id;
        thru = false;
    }
    false
}

/// Inspect only the literal FID operands accepted by actions::normalize.
/// SELECT ALL, the current selection and individual navigation are dynamic.
/// A group has its own membership check below. Coordinates, cue numbers,
/// group IDs, preset IDs and macro numbers live in unrelated namespaces.
fn macro_targets(step: &str, fid: u16) -> bool {
    let mut words = step.split_ascii_whitespace();
    let same = |raw: &str| raw.parse::<u16>() == Ok(fid);
    match words.next() {
        Some("SELECT") => mentions_id(words, fid),
        Some("GRID") => match words.next() {
            Some("MAP") => words.any(|w| w.split_once(':').is_some_and(|(id, _)| same(id))),
            Some("ROTATE" | "TRANSLATE") => {
                let mut targets = words.skip_while(|w| *w != "ONLY").skip(1).peekable();
                targets.peek() != Some(&"GROUP") && mentions_id(targets, fid)
            }
            _ => false,
        },
        Some("CELL") => words.take(2).any(same),
        Some("EXEMPT" | "HOME" | "CALIBRATE" | "CURVE") => words.next().is_some_and(same),
        _ => false,
    }
}

fn first_attribute<T>(table: &Map<Key, T>, fid: u16) -> Option<&'static str> {
    table
        .range((fid, "")..)
        .next()
        .and_then(|(&(i, a), _)| (i == fid).then_some(a))
}

impl Engine {
    fn check_fixture_links(&self, fid: u16, macros: &Map<u16, String>) -> Result<()> {
        if self.scenery.items.contains_key(&fid)
            && !matches!(
                self.scenery.calibration_mode(fid),
                Some((scenery::Block::Fixture, ..))
            )
        {
            return Err(format!(
                "projecteur {fid} lié à une matrice ou à plusieurs départs, retrait isolé interdit"
            ));
        }
        if self.fixtures.cell_member(fid) {
            return Err(format!(
                "projecteur {fid}, dissocier les liens CELL avant le retrait"
            ));
        }
        if self.fixtures.exempt(fid) {
            return Err(format!(
                "projecteur {fid}, retirer l’exemption du master (EXEMPT {fid} OFF)"
            ));
        }
        if let Some((group, _)) = self.groups.iter().find(|(_, ids)| ids.contains(&fid)) {
            return Err(format!("projecteur {fid} encore membre du groupe {group}"));
        }
        for (index, cursor) in self.individual.iter().enumerate() {
            if cursor.as_ref().is_some_and(|c| c.contains(fid)) {
                let side = if index == 0 { "direct" } else { "aveugle" };
                return Err(format!("projecteur {fid}, refaire la sélection en {side} pour quitter le parcours individuel"));
            }
        }
        // A cooked row may still point at an old member after a group edit.
        // Scan it independently of the current group and the visible result.
        for (sid, sequence) in &self.mixer.sequences {
            for (number, cue) in &sequence.cues {
                if let Some(attr) = first_attribute(&cue.values, fid)
                    .or_else(|| first_attribute(&cue.adjustments, fid))
                    .or_else(|| first_attribute(&cue.times, fid))
                    .or_else(|| first_attribute(&cue.parts_by_key, fid))
                {
                    return Err(format!(
                        "projecteur {fid}, {attr} utilisé par la cue {sid}:{number}"
                    ));
                }
                if let Some(stored) = &cue.cooked {
                    if let Some((&((i, attr), _), _)) = stored.0.range(((fid, ""), false)..).next()
                    {
                        if i == fid {
                            return Err(format!("projecteur {fid}, {attr} lié à la recette calculée de la cue {sid}:{number}"));
                        }
                    }
                }
            }
        }
        for (&number, body) in macros {
            if let Some(step) = body.split(" ; ").position(|s| macro_targets(s, fid)) {
                return Err(format!(
                    "projecteur {fid} visé par la macro {number}, action {}",
                    step + 1
                ));
            }
        }
        Ok(())
    }

    fn check_fixture_channel(&self, key: Key) -> Result<()> {
        let (fid, attr) = key;
        let used = |what: &str| format!("projecteur {fid}, {attr} lié à {what}");
        if self.video.contains_key(&key) {
            return Err(used(
                "une entrée VIDEO historique, revenir avant sa création pour la retirer",
            ));
        }
        if self.bus.contains(&key) {
            return Err(used("une entrée, retirer ses routes avec UNROUTE"));
        }
        if self.fixtures.calibrated(&key) {
            return Err(used("une calibration ou une valeur de repos"));
        }
        for (i, (absolute, relative)) in [
            (&self.programmer, &self.layers.programmer),
            (&self.other_programmer, &self.layers.other),
        ]
        .into_iter()
        .enumerate()
        {
            let side = if i == 0 { "direct" } else { "aveugle" };
            let reason = match (absolute.get(&key), relative.get(&key)) {
                (Some(Value::Preset(..)), _) | (_, Some(relative::Adjustment::Preset(..))) => {
                    "un preset"
                }
                (Some(Value::Effect(_) | Value::Pattern(..)), _)
                | (_, Some(relative::Adjustment::Pattern(..))) => "un effet",
                _ if self.program_times[i].contains_key(&key) => "un temps individuel",
                _ => continue,
            };
            return Err(used(&format!("{reason} du programmeur {side}")));
        }
        Ok(())
    }

    pub(crate) fn delete_fixture(&mut self, fid: u16, macros: &Map<u16, String>) -> Result<()> {
        let address = self
            .patch
            .get(&fid)
            .ok_or_else(|| format!("projecteur {fid} absent"))?
            .address();
        self.check_fixture_links(fid, macros)?;
        // Include the virtual dimmer, which has no output channel.
        for &attr in crate::profiles::ATTRIBUTES {
            self.check_fixture_channel((fid, attr))?;
        }
        let remaining = |ids: &[u16], grid: &grid::Grid| -> Result<_> {
            if !ids.contains(&fid) {
                return Ok(None);
            }
            let ids: Vec<_> = ids.iter().copied().filter(|&i| i != fid).collect();
            let grid = grid.selection_subset(&ids)?;
            Ok(Some((ids, grid)))
        };
        let direct = remaining(&self.selection, &self.grid)
            .map_err(|e| format!("projecteur {fid}, grille directe incompatible ({e})"))?;
        let blind = remaining(&self.other_selection, &self.other_grid)
            .map_err(|e| format!("projecteur {fid}, grille aveugle incompatible ({e})"))?;

        // The positioning override belongs to this patch entry, even when
        // there is no imported scene. Reset while the fixture still exists.
        self.scenery_command(&["POSITION", &fid.to_string(), "RESET"])?;
        self.scenery.items.remove(&fid);
        if let Some((ids, grid)) = direct {
            self.selection = ids;
            self.grid = grid;
        }
        if let Some((ids, grid)) = blind {
            self.other_selection = ids;
            self.other_grid = grid;
        }
        for &attr in crate::profiles::ATTRIBUTES {
            let k = (fid, attr);
            self.programmer.remove(&k);
            self.other_programmer.remove(&k);
            self.layers.programmer.remove(&k);
            self.layers.other.remove(&k);
            self.offsets.remove(&k);
            self.effect_start.remove(&k);
            self.layers.effect_start.remove(&k);
            self.program_moves.clear_key(k, false);
            self.program_moves.clear_key(k, true);
        }
        self.paired_free.remove(&(fid, false));
        self.paired_free.remove(&(fid, true));
        self.virtual_dims.remove(&fid);
        self.addresses.remove(&address);
        self.patch.remove(&fid);
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{session::Session, storage};

    fn run(s: &mut Session, commands: &str) {
        for line in commands.split(';') {
            s.execute(line, 0).unwrap_or_else(|e| panic!("{line}: {e}"));
        }
    }

    fn remove(s: &mut Session, fid: u16) {
        let count = s.journal.counts().0;
        let mut next = s
            .journal
            .stage_fixture_change(&format!("FIXDELETE {fid}"))
            .unwrap();
        next.engine.check_fixture_transition(&s.engine, 0).unwrap();
        next.engine.inherit_live(&mut s.engine, 0);
        assert_eq!(next.journal.counts(), (count + 1, 0));
        *s = next;
    }

    fn reopen(s: &Session) -> Session {
        let saved = storage::pack(&s.journal.encode_for_disk().unwrap()).unwrap();
        let next = Session::decode(&saved).unwrap();
        assert_eq!(next.encode(), s.encode());
        assert_eq!(next.engine.frames(0), s.engine.frames(0));
        next
    }

    fn reject(s: &mut Session, fid: u16, reason: &str) {
        // Exercise the actual method, not just the disposable journal copy.
        let before = s.encode();
        let frames = s.engine.frames(0);
        let direct = s.engine.grid_view("GRIDVIEW SIGNED").unwrap();
        let activity = s.engine.program_activity();
        let scene = s.engine.apply("SCENEGET 44 0", 0).unwrap();
        let edits = s.engine.fixture_edits();
        let record = format!("FIXDELETE {fid}");
        let e = s
            .engine
            .apply_fixture_record(&record, s.journal.macros())
            .unwrap_err();
        assert!(e.contains(reason), "{record}: {e}, attendu {reason}");
        assert_eq!(s.engine.frames(0), frames);
        assert_eq!(s.engine.grid_view("GRIDVIEW SIGNED").unwrap(), direct);
        assert_eq!(s.engine.program_activity(), activity);
        assert_eq!(s.engine.apply("SCENEGET 44 0", 0).unwrap(), scene);
        assert_eq!(s.engine.fixture_edits(), edits);
        assert_eq!(s.encode(), before);
        assert_eq!(
            s.journal.stage_fixture_change(&record).err().as_deref(),
            Some(e.as_str())
        );
    }

    #[test]
    fn remove_ten_channels_at_ten_then_add_a_six_channel_import_and_replay() {
        let mut s = Session::default();
        let ten = "DIM=1,R=2,G=3,B=4,W=5,A=6,UV=7,STROBE=8,AUX1=9,SPEED=10";
        let label = "L1~5041522031~534845484453~504152~3130204348";
        run(&mut s, &format!("PATCHSET 1:1:10:{ten}!{label} 2:1:511:DIM16;SELECT 2;SET DIM 4660;CLEAR ACTIVE;SELECT 1;SET DIM 0;SET R 65535;SET SPEED 25700;POSITION 1 1 2 4 0 0"));
        let old = s.encode();
        let mut expected = [0u8; 512];
        expected[510..].copy_from_slice(&[0x12, 0x34]);
        expected[10] = 255;
        expected[18] = 100;
        assert_eq!(s.engine.frames(0)[&1], expected);
        assert!(s.execute("PATCH 3 1 19 DIM", 0).is_err());
        remove(&mut s, 1);
        expected[10] = 0;
        expected[18] = 0;
        let blank = s.encode();
        assert_eq!(s.engine.frames(0)[&1], expected);
        assert!(s.engine.selection.is_empty());
        assert!(s.engine.programmer.capturable().is_empty());
        assert_eq!(s.engine.programmer.len(), 1);
        assert!(!s.engine.addresses.contains_key(&(1, 9)));
        reject(&mut s, 1, "absent");
        run(&mut s, "UNDO");
        assert_eq!(s.encode(), old);
        assert_eq!(s.engine.selection, [1]);
        assert_eq!(s.engine.patch[&1].library_body(), Some(label));
        assert_eq!(s.engine.frames(0)[&1][18], 100);
        run(&mut s, "REDO");
        assert_eq!(s.encode(), blank);
        let mut s = reopen(&s);
        let six = "R=1,G=2,B=3,W=4,A=5,UV=6";
        let gdtf = "M1~-~504152~364348~5041522E67647466~-~-~-~-~-";
        run(&mut s, &format!("PATCHSET 1:1:10:{six}!{gdtf}"));
        assert!(s.engine.virtual_dims.contains(&1));
        assert_eq!(s.engine.frames(0)[&1], expected);
        assert_eq!(
            s.execute("SCENEGET 4 0", 0).unwrap(),
            format!("SCENEGET #4 next=0 1:1:10:{six}!{gdtf}!- 2:1:511:DIM16!-!-")
        );
        assert!(s.execute("PATCH 4 1 15 DIM", 0).is_err());
        run(&mut s, "PATCH 4 1 16 DIM;SELECT 1;SET R 257;SET G 514;SET B 771;SET W 1028;SET A 1285;SET UV 1542");
        expected[9..15].copy_from_slice(&[1, 2, 3, 4, 5, 6]);
        assert_eq!(s.engine.frames(0)[&1], expected);
        let mut s = reopen(&s);
        remove(&mut s, 1);
        assert!(!s.engine.virtual_dims.contains(&1));
        assert!(!s.engine.scenery.items.contains_key(&1));
        run(&mut s, "PATCH 1 1 10 DIM16");
        assert_eq!(s.execute("POSES 1", 0).unwrap(), "POSES 1");
        expected[9..15].fill(0);
        assert_eq!(reopen(&s).engine.frames(0)[&1], expected);
    }

    #[test]
    fn active_inactive_and_signed_selection_are_local_to_the_removed_id() {
        let mut s = Session::default();
        run(
            &mut s,
            "PATCHSET 3:1:1:DIM16 5:1:3:DIM16 65535:32768:511:DIM16;
            SELECT 3;SET DIM 4660;CLEAR ACTIVE;SELECT 5;SET DIM 65535;
            SELECT 65535;SET DIM 20000;ADJUST DIM -3000;REL DIM 200;
            GRID MAP SIGNED 5:8:-1 65535:-13:-4 3:-3:0;DISTRIBUTE X REVERSE;
            BLIND ON;SELECT 65535;SET DIM 8;ADJUST DIM 10;CLEAR ACTIVE;SELECT 3;SET DIM 99;
            GRID MAP SIGNED 3:-1:7 65535:1:7;BLIND OFF",
        );
        let direct = s.engine.frames(0);
        let before = s.encode();
        remove(&mut s, 65535);
        assert!(!s.engine.has_universe(32768));
        assert_eq!(s.engine.frames(0), Map::from([(1, direct[&1])]));
        assert_eq!(s.engine.selection, [5, 3]);
        assert_eq!(s.engine.other_selection, [3]);
        assert_eq!(
            s.engine.grid.layer_position(&s.engine.selection, 3),
            Some([-3, 0, 0])
        );
        assert_eq!(
            s.engine
                .other_grid
                .layer_position(&s.engine.other_selection, 3),
            Some([-1, 7, 0])
        );
        assert!(s
            .engine
            .grid_view("GRIDVIEW SIGNED")
            .unwrap()
            .contains("axis=X block=1 wings=1 reverse=1"));
        assert_eq!(
            s.engine
                .programmer
                .capturable()
                .keys()
                .copied()
                .collect::<Vec<_>>(),
            [(5, "DIM")]
        );
        assert_eq!(
            s.engine.other_programmer.get(&(3, "DIM")),
            Some(&Value::Level(99))
        );
        assert!(s.engine.layers.programmer.is_empty() && s.engine.layers.other.is_empty());
        assert!(s.engine.offsets.is_empty());
        run(&mut s, "UNDO");
        assert_eq!(s.encode(), before);
        assert_eq!(s.engine.frames(0), direct);
        run(&mut s, "REDO;PATCH 65535 32768 511 DIM16");
        assert_eq!(reopen(&s).engine.frames(0)[&32768], [0; 512]);
    }

    fn setup() -> Session {
        let mut s = Session::default();
        run(&mut s, "PATCHSET 1:1:1:PAN16 2:1:10:PAN16 3:1:20:PAN16;SELECT 2;SET DIM 0;POSITION 2 0 0 3 40 12");
        s
    }

    #[test]
    fn refuse_dangling_targets_even_when_the_level_is_zero_or_inactive() {
        for (commands, msg) in [
            ("STOREGROUP 9;INHIBIT 9 100", "groupe 9"),
            ("STORE 4:0.001 0;CLEAR", "cue 4:0.001"),
            ("RESET DIM;ADJUST DIM 0;STORE 3:5 0;CLEAR", "cue 3:5"),
            ("PRESET 7 DIM 0;USE 7;CLEAR ACTIVE", "preset"),
            (
                "PRESET 2 REL DIM -2;BLIND ON;SELECT 2;USE 2;BLIND OFF",
                "preset du programmeur aveugle",
            ),
            (
                "PHASER DIM 0 65535 1000 50 0 0 SMOOTH;CLEAR ACTIVE",
                "effet",
            ),
            (
                "PATTERN 8 REL -100:0:100 100:0:100;CYCLE DIM 8 0 0 FREE REL",
                "effet",
            ),
            ("PTIME FADE DIM 0", "temps individuel"),
            (
                "BLIND ON;SELECT 2;SET DIM 5;PTIME DELAY DIM 0;BLIND OFF",
                "temps individuel du programmeur aveugle",
            ),
            ("VIDEO 2 DIM 2 1", "VIDEO historique"),
            ("ROUTE 2 PAN USB 8 2 511 90", "UNROUTE"),
            ("CALIBRATE 2 DIM 0 65534", "calibration"),
            ("CURVE 2 PAN 0:0 65535:65535", "calibration"),
            ("HOME 2 PAN 0", "repos"),
            ("EXEMPT 2 ON", "EXEMPT 2 OFF"),
            ("CELL 2 1", "CELL"),
            ("CELL 3 2", "CELL"),
            ("SELECT 1 2;SELECT INDIVIDUAL NEXT", "parcours individuel"),
            (
                "BLIND ON;SELECT 1 2;SELECT INDIVIDUAL NEXT;SELECT INDIVIDUAL TOGGLE;BLIND OFF",
                "parcours individuel",
            ),
            ("SELECT 1 2 3;DISTRIBUTE ORDER GROUPS 3", "grille directe"),
            (
                "BLIND ON;SELECT 1 2 3;DISTRIBUTE ORDER WINGS 2;BLIND OFF",
                "grille aveugle",
            ),
            ("BLIND ON", "direct"),
        ] {
            let mut s = setup();
            run(&mut s, commands);
            reject(&mut s, 2, msg);
        }
    }

    #[test]
    fn stale_cooked_rows_still_protect_a_former_group_member() {
        for preset in ["PRESET 3 DIM 80", "PRESET 3 REL DIM -80"] {
            let mut s = setup();
            run(&mut s, &format!("CLEAR;SELECT 2;STOREGROUP 6;{preset};RECIPE 1:1 6 3;COOK 1:1 MERGE;SELECT 1;STOREGROUP 6"));
            reject(&mut s, 2, "recette calculée de la cue 1:1");
            run(&mut s, "COOK 1:1 AUTO");
            remove(&mut s, 2);
            assert_eq!(reopen(&s).engine.groups[&6], [1]);
        }
    }

    #[test]
    fn only_literal_macro_targets_block_and_the_number_and_step_are_reported() {
        for target in [
            "SELECT 2",
            "SELECT ADD +002",
            "SELECT REMOVE 3 THRU 1",
            "SELECT 1 THRU 3",
            "SELECT 2.1",
            "GRID MAP 3:1:1 2:4:5",
            "GRID MAP SIGNED 2:-2:0",
            "GRID ROTATE Z 90 ONLY 2",
            "GRID TRANSLATE 2 1 0 ONLY 3 THRU 1",
            "CELL 2 3",
            "CELL OFF 02",
            "EXEMPT +2 ON",
            "HOME 2 PAN RESET",
            "CURVE 2 DIM RESET",
            "CALIBRATE 2 PAN 0 900",
        ] {
            let mut s = setup();
            s.execute(&format!("MACRO 6 SET DIM 5 ; {target}"), 0)
                .unwrap();
            reject(&mut s, 2, "macro 6, action 2");
        }
        let mut s = setup();
        run(
            &mut s,
            "SELECT 1;STOREGROUP 2;SELECT 1 3;SELECT INDIVIDUAL NEXT",
        );
        s.execute("MACRO 2 SELECT ALL ; GROUP 2 ; GRID MAP 1:2:2 ; GRID TRANSLATE 2 0 0 ONLY GROUP 2 ; SET DIM 2 ; STORE 2:2 2", 0).unwrap();
        remove(&mut s, 2);
        run(&mut s, "SELECT INDIVIDUAL NEXT");
        assert_eq!(s.engine.selection, [3]);
        run(&mut s, "RUN 2");
        assert_eq!(reopen(&s).engine.selection, [1]);
    }

    #[test]
    fn standalone_patch_and_import_forms_free_the_entire_address() {
        for fixture in [
            "DIM16",
            // Only a mode exchange can yield a name without mode metadata.
            "DIM!L1~504152~41~42~43;PROFILESET 1:1:10:DIM16",
            "DIM16!L1~504152~41~42~43",
            "DIM16!M1~-~504152~364348~5041522E67647466~-~-~-~-~-",
        ] {
            let mut s = Session::default();
            run(
                &mut s,
                &format!("PATCHSET 1:1:10:{fixture};POSITION 1 0 0 3 0 0;SELECT 1;SET DIM 0"),
            );
            let before = s.encode();
            remove(&mut s, 1);
            assert!(!s.engine.has_universe(1));
            assert!(s.engine.addresses.is_empty());
            run(&mut s, "UNDO");
            assert_eq!(s.encode(), before);
            run(&mut s, "REDO;PATCH 1 1 10 DIM;PATCH 2 1 11 DIM");
            assert_eq!(
                s.execute("SCENEGET 5 0", 0).unwrap(),
                "SCENEGET #5 next=0 1:1:10:DIM!-!- 2:1:11:DIM!-!-"
            );
            assert_eq!(reopen(&s).engine.frames(0)[&1], [0; 512]);
        }
    }

    #[test]
    fn no_partial_multiblock_deletion_and_no_reused_virtual_dimmer() {
        let mut s = Session::default();
        run(&mut s,"PATCHSET 10:1:30:DIM!M2,10,0,2,8,-,-~-~-~-~-~-~-~-~-~- 11:1:23:DIM!M2,10,1,2,1,41,-~-~-~-~-~-~-~-~-~- 12:1:25:DIM!M2,10,2,2,3,42,-~-~-~-~-~-~-~-~-~-");
        for id in [10, 11, 12] {
            reject(&mut s, id, "matrice");
        }
        run(
            &mut s,
            "PATCH 1 3 1 PIXEL;SELECT 1;SET DIM 12;SET R 65535;ADJUST R -22;CLEAR ACTIVE",
        );
        remove(&mut s, 1);
        assert!(!s.engine.has_universe(3));
        assert!(!s.engine.virtual_dims.contains(&1));
        run(&mut s, "PATCH 1 3 1 RGB");
        assert_eq!(reopen(&s).engine.frames(0)[&3], [0; 512]);
    }
}
