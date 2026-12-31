//! A single page of the editor's detached, revision-bound copy. Nothing
//! from a playback, an inactive desk or a rendered frame enters this read.
mod change;
mod effect;
mod phaser;
use super::*;
pub(super) use effect::Effect;
pub use effect::Moment;
pub(super) use phaser::DimPhaser;
use std::fmt::Write;

const PAGE: usize = 48;

fn positive<T: std::str::FromStr>(raw: &str) -> Option<T> {
    if raw.len() > 20 || raw.starts_with('0') || !raw.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    raw.parse().ok()
}

#[derive(PartialEq, Eq, PartialOrd, Ord, Copy, Clone)]
pub(super) enum Bank {
    Group,
    Preset,
    Color,
    Palette,
    Effect,
}

impl Engine {
    pub(super) fn name_pool_entry(&mut self, kind: &str, raw: &str, name: String) -> Result<()> {
        let key = if kind == "PRESET" {
            (Bank::Preset, self.named_preset(raw)?)
        } else {
            let n = positive::<u16>(raw).ok_or("numéro de case invalide")?;
            match kind {
                "GROUP" if self.groups.contains_key(&n) => (Bank::Group, n),
                "COLORPRESET" if self.colors.contains_key(&n) => (Bank::Color, n),
                "PALETTE" if self.palettes.contains_key(&n) => (Bank::Palette, n),
                "EFFECT" if self.pool_effects.contains_key(&n) => (Bank::Effect, n),
                _ => return Err("objet absent de la banque".into()),
            }
        };
        if name.is_empty() {
            if self.pool_names.remove(&key).is_none() {
                return Err("case sans nom".into());
            }
        } else {
            if self.pool_names.get(&key) == Some(&name) {
                return Err("nom inchangé".into());
            }
            self.pool_names.insert(key, name);
        }
        Ok(())
    }

    fn append_pool_name(&self, enabled: bool, bank: Bank, id: u16, out: &mut String) {
        if enabled {
            if let Some(name) = self.pool_names.get(&(bank, id)) {
                out.push('~');
                out.push_str(name);
            }
        }
    }
}

// Keys are ordered by fixture, then attribute. One pass per relevant layer
// counts distinct FIDs without retaining an unbounded set for every preset.
fn references<T>(
    layer: &Map<Key, T>,
    first: u16,
    last: u16,
    preset: impl Fn(&T) -> Option<u16>,
) -> [usize; PAGE] {
    let mut counts = [0; PAGE];
    let mut previous = [0; PAGE];
    for (&(fid, _), value) in layer {
        if let Some(id) = preset(value).filter(|n| (first..=last).contains(n)) {
            let slot = usize::from(id - first);
            if previous[slot] != fid {
                counts[slot] += 1;
                previous[slot] = fid;
            }
        }
    }
    counts
}

impl Engine {
    pub(super) fn pool_palette_attributes(&self, id: u16) -> Option<&'static [&'static str]> {
        self.pool_palette(id).map(|(attributes, _)| attributes)
    }

    /// Read existing objects in a fixed ID window, never filling holes from
    /// later pages. The caller supplies the revision of this exact engine.
    pub fn preset_pools(&self, line: &str, revision: u64) -> Result<String> {
        let mut fields = line.split(' ');
        if fields.next() != Some("POOLVIEW") {
            return Err("POOLVIEW #0 commande invalide".into());
        }
        let tag = fields
            .next()
            .and_then(positive::<u64>)
            .ok_or("POOLVIEW #0 ticket invalide")?;
        let fail = |reason: &str| format!("POOLVIEW #{tag} {reason}");
        let first = fields
            .next()
            .and_then(positive::<u16>)
            .ok_or_else(|| fail("début de 1 à 65535 attendu"))?;
        let count = fields
            .next()
            .and_then(positive::<u16>)
            .filter(|&n| usize::from(n) <= PAGE)
            .ok_or_else(|| fail("taille de 1 à 48 attendue"))?;
        let (names, modes, effects) = match (fields.next(), fields.next()) {
            (None, None) => (false, false, false),
            (Some("NAMES"), None) => (true, false, false),
            (Some("MODES"), None) => (true, true, false),
            (Some("EFFECTS"), None) => (false, false, true),
            _ => return Err(fail("fin de requête attendue")),
        };
        let last = first
            .checked_add(count - 1)
            .ok_or_else(|| fail("fin supérieure à 65535"))?;

        // E has its own page. Older clients must never mistake an animated
        // multi-axis recipe for a static value or a DIM phaser.
        if effects {
            return Ok(self.pool_effect_page(tag, first, last, revision));
        }

        // BLIND swaps both layers and the selection. CLEAR ACTIVE affects
        // capture only, so it must not erase links from these counters.
        let mut absolute = [0; PAGE];
        let mut relative = [0; PAGE];
        if self.presets.range(first..=last).next().is_some() {
            absolute = references(&self.programmer, first, last, |value| match value {
                Value::Preset(id, _) => Some(*id),
                _ => None,
            });
        }
        if self.layers.presets.range(first..=last).next().is_some() {
            relative = references(&self.layers.programmer, first, last, |value| match value {
                relative::Adjustment::Preset(id, _) => Some(*id),
                _ => None,
            });
        }

        // Reuse each compatibility count across the entire page. Profile::width
        // also knows when DIM is virtual. Store the count for universal
        // colours separately: additive palettes still need the exact emitters.
        let mut mix_count = None;
        let mut profiles = None;
        let mut counts = Map::new();
        let mut compatible = |attrs: &[&'static str]| {
            if let Some(&count) = counts.get(attrs) {
                return count;
            }
            let profiles = profiles.get_or_insert_with(|| {
                self.selection
                    .iter()
                    .map(|id| &self.patch[id].profile)
                    .collect::<Vec<_>>()
            });
            let count = profiles
                .iter()
                .filter(|p| Self::pool_fits(p, attrs))
                .count();
            counts.insert(attrs.to_vec(), count);
            count
        };
        let mut selected = None;
        let mut out = format!(
            "POOLVIEW #{tag} first={first} count={count} selected={}",
            self.selection.len()
        );
        for id in first..=last {
            if let Some(members) = self.groups.get(&id) {
                let flags = selected.get_or_insert_with(|| {
                    let mut flags = vec![false; usize::from(u16::MAX) + 1];
                    for &fid in &self.selection {
                        flags[usize::from(fid)] = true;
                    }
                    flags
                });
                let included = members
                    .iter()
                    .filter(|&&fid| flags[usize::from(fid)])
                    .count();
                write!(out, " H@{id}@{}@{included}", members.len()).unwrap();
                self.append_pool_name(names, Bank::Group, id, &mut out);
            }
            if let Some(card) = self.dim_phasers.get(&id) {
                write!(
                    out,
                    " P@{id}@DIM@F@{}@{}@0",
                    card.summary(),
                    compatible(&["DIM"])
                )
                .unwrap();
                self.append_pool_name(names, Bank::Preset, id, &mut out);
            } else if let Ok(p) = self.preset_info(id) {
                let (layer, links) = if p.relative {
                    ('R', &relative)
                } else {
                    ('A', &absolute)
                };
                write!(
                    out,
                    " P@{id}@{}@{layer}@{}@{}@{}",
                    p.attr,
                    p.value,
                    compatible(&[p.attr]),
                    links[usize::from(id - first)]
                )
                .unwrap();
                self.append_pool_name(names, Bank::Preset, id, &mut out);
            }
            if let Some([r, g, b]) = self.colors.get(&id) {
                write!(
                    out,
                    " C@{id}@{r:04X}{g:04X}{b:04X}@{}",
                    *mix_count.get_or_insert_with(|| {
                        self.selection
                            .iter()
                            .filter(|&id| Self::can_mix(&self.patch[id].profile))
                            .count()
                    })
                )
                .unwrap();
                self.append_pool_name(names, Bank::Color, id, &mut out);
            }
            if let Some((attrs, swatch)) = self.pool_swatch(id, modes) {
                write!(out, " G@{id}@{swatch}@{}", compatible(attrs)).unwrap();
                self.append_pool_name(names, Bank::Palette, id, &mut out);
            }
        }
        write!(out, " revision={revision}").unwrap();
        Ok(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn run(engine: &mut Engine, commands: &[&str]) {
        for cmd in commands {
            engine
                .apply(cmd, 0)
                .unwrap_or_else(|err| panic!("{cmd}: {err}"));
        }
    }

    #[test]
    fn labels_are_scoped_validated_and_removed_only_when_the_object_is_gone() {
        let mut e = Engine::default();
        run(
            &mut e,
            &[
                "PATCH 1 1 1 RGBW",
                "SELECT 1",
                "STOREGROUP 1",
                "PRESET 1 DIM 6554",
                "PRESET 2 R 65535",
                "PRESET 3 G 0",
                "PRESET 4 B 0",
                "PRESET 5 REL PAN 100",
                "COLORPRESET 1 STORE 0 0 65535",
                "PALETTE 1 P2 P3 P4",
                "LABEL GROUP 1 46616365",
                "LABEL PRESET 1.1 4574C3A9",
                "LABEL PRESET 2.5 41",
                "LABEL COLORPRESET 1 426C6575",
                "LABEL PALETTE 1 526F756765",
            ],
        );
        let compact = "POOLVIEW 42 1 5";
        let query = "POOLVIEW 42 1 5 NAMES";
        assert!(!e.preset_pools(compact, 15).unwrap().contains('~'));
        let visible = e.preset_pools(query, 15).unwrap();
        for name in [
            "~46616365 ",
            "~4574C3A9 ",
            "~426C6575 ",
            "~526F756765 ",
            "~41 ",
        ] {
            assert!(visible.contains(name), "{visible}");
        }
        for bad in [
            "LABEL GROUP 0 41",
            "LABEL GROUP 2 41",
            "LABEL GROUP 1 FF",
            "LABEL GROUP 1 09",
            "LABEL GROUP 1 46616365",
            "LABEL GROUP 01 41",
            "LABEL GROUP 1 2041",
            "LABEL PRESET 1.5 41",
            "LABEL PRESET 4.1 41",
            "LABEL PRESET 9.1 41",
            "LABEL PRESET 1.2 -",
            "LABEL PALETTE 02 42",
            "LABEL COLORPRESET 2 42",
            "LABEL PALETTE 2 42",
            "LABEL COLORPRESET 1 00",
            "LABEL PRESET 1.1 41 42",
            &format!("LABEL GROUP 1 {}", "41".repeat(81)),
        ] {
            assert!(e.apply(bad, 0).is_err(), "{bad}");
            assert_eq!(e.preset_pools(query, 15).unwrap(), visible);
        }
        run(
            &mut e,
            &[
                "LABEL GROUP 1 -",
                "PRESET 1 DIM 65535",
                "PRESET 7 DIM 10",
                "LABEL PRESET 7 42",
                "PALETTE 2 P2 P3 P4",
                "LABEL PALETTE 2 43",
            ],
        );
        assert!(e.preset_pools(query, 21).unwrap().contains("~4574C3A9 "));
        run(
            &mut e,
            &[
                "UNPRESET 1 RELINK 7",
                "PRESET 1 DIM 6554",
                "UNPRESET 5",
                "UNPALETTE 1 RELINK 2",
                "PALETTE 1 P2 P3 P4",
                "COLORPRESET 1 REMOVE",
                "COLORPRESET 1 STORE 0 0 65535",
            ],
        );
        let after = e.preset_pools("POOLVIEW 42 1 7 NAMES", 28).unwrap();
        assert_eq!(after.matches('~').count(), 2);
        assert!(after.contains("~42 ") && after.contains("~43 "));
        run(&mut e, &["UNPALETTE 2", "UNPRESET 7"]);
        assert!(e.pool_names.is_empty());
    }

    #[test]
    fn separate_pools_same_id_and_membership_beyond_selection() {
        let mut engine = Engine::default();
        run(
            &mut engine,
            &[
                "PATCHSET 1:1:1:PIXEL 2:1:4:DIM 3:1:5:PIXELW",
                "SELECT 3 1",
                "STOREGROUP 1",
                "PRESET 1 DIM 32768",
                "PRESET 2 REL PAN -12",
                "PRESET 3 R 65535",
                "PRESET 4 G 0",
                "PRESET 5 B 32768",
                "PALETTE 1 P5 P3 P4",
                "COLORPRESET 1 STORE 65535 0 32768",
                "SELECT 3",
                "USE 1 OFFSET 4",
                "SELECT 1 2",
            ],
        );
        assert_eq!(
            engine.preset_pools("POOLVIEW 9 1 2", 31).unwrap(),
            "POOLVIEW #9 first=1 count=2 selected=2 H@1@2@1 P@1@DIM@A@32768@2@1 C@1@FFFF00008000@1 G@1@FFFF000080000000@1 P@2@PAN@R@-12@0@0 revision=31"
        );
        assert_eq!(engine.selection, [1, 2]);
        assert_eq!(engine.groups[&1], [3, 1]);
        assert_eq!(engine.programmer.len(), 1);
        assert_eq!(engine.programmer[&(3, "DIM")], Value::Preset(1, 4));
    }

    #[test]
    fn active_side_links_are_not_copies_cues_or_capture_flags() {
        let mut engine = Engine::default();
        run(
            &mut engine,
            &[
                "PATCHSET 1:1:1:DIM 2:1:2:DIM16 65535:2:1:PIXEL",
                "PRESET 1 DIM 65535",
                "PRESET 2 REL DIM -65535",
                "SELECT ALL",
                "STOREGROUP 2",
                "USE 1",
                "USE 2 OFFSET 1",
                "STORE 3:1 0",
                "CLEAR",
                "LINK 3:1 MM 9",
                "GO 3:1",
            ],
        );
        let query = "POOLVIEW 5 1 2";
        assert_eq!(engine.preset_pools(query, 10).unwrap(),
            "POOLVIEW #5 first=1 count=2 selected=0 P@1@DIM@A@65535@0@0 H@2@3@0 P@2@DIM@R@-65535@0@0 revision=10");
        assert!(engine.preset_pools("POOLVIEW 5 65535 2", 10).is_err());
        assert_eq!(engine.take_launch().map(|t| t.0), Some(3));
        assert_eq!(engine.take_mapper_cue(), Some(9));
        run(
            &mut engine,
            &[
                "SELECT ALL",
                "USE 1",
                "USE 2",
                "SELECT 65535",
                "USE 1 COPY",
                "SELECT 1",
                "USE 2 COPY OFFSET 8",
                "ADJUST DIM OFF",
                "CLEAR ACTIVE",
            ],
        );
        let direct = "POOLVIEW #5 first=1 count=2 selected=1 P@1@DIM@A@65535@1@2 H@2@3@1 P@2@DIM@R@-65535@1@2 revision=20";
        assert_eq!(engine.preset_pools(query, 20).unwrap(), direct);
        run(
            &mut engine,
            &[
                "BLIND ON",
                "SELECT 65535 2",
                "USE 2 COPY",
                "SELECT 2",
                "USE 1 OFFSET -4",
            ],
        );
        assert_eq!(engine.preset_pools(query, 21).unwrap(),
            "POOLVIEW #5 first=1 count=2 selected=1 P@1@DIM@A@65535@1@1 H@2@3@1 P@2@DIM@R@-65535@1@0 revision=21");
        run(&mut engine, &["BLIND OFF"]);
        assert_eq!(engine.preset_pools(query, 20).unwrap(), direct);
    }

    #[test]
    fn palette_expansion_offsets_and_white_are_exact() {
        let mut e = Engine::default();
        run(
            &mut e,
            &[
                "PATCHSET 1:1:1:PIXEL 2:1:4:PIXELW 3:1:8:R=1 4:1:9:G=1 5:1:10:B=1,W=2",
                "SELECT ALL",
                "PRESET 10 R 65530",
                "PRESET 11 G 2",
                "PRESET 12 B 255",
                "PRESET 13 W 0",
                "PRESET 14 DIM 0",
                "PRESET 15 REL B -1",
                "PALETTE 1 P11:-10 P10:8",
                "PALETTE 2 P12:1 G1",
                "PALETTE 3 P13 G2",
                "PALETTE 4 G1 P13",
                "PALETTE 5 G2 P14",
                "PALETTE 6 G1 P15",
                "PALETTE 7 G2 P15",
                "PALETTE 8 G3 P14",
                "COLORPRESET 4 STORE 10 20 65535",
            ],
        );
        for id in [1, 4, 5, 6, 7, 8, 9] {
            assert_eq!(e.pool_palette_attributes(id), None);
        }
        assert_eq!(
            e.pool_palette_attributes(2),
            Some(["R", "G", "B"].as_slice())
        );
        assert_eq!(
            e.pool_palette_attributes(3),
            Some(["R", "G", "B", "W"].as_slice())
        );
        assert_eq!(e.preset_pools("POOLVIEW 1 1 9", 100).unwrap(),
            "POOLVIEW #1 first=1 count=9 selected=5 G@2@FFFF000001000000@2 G@3@FFFF000001000000@1 C@4@000A0014FFFF@2 revision=100");
        assert_eq!(e.pool_gesture("C", 4).unwrap(), "SELECT 1 2");
        assert_eq!(e.preset_pools("POOLVIEW 1 1 9 MODES", 100).unwrap(),
            "POOLVIEW #1 first=1 count=9 selected=5 G@2@RGB@FFFF00000100@2 G@3@RGBW@FFFF000001000000@1 C@4@000A0014FFFF@2 revision=100");
        assert_eq!(e.pool_gesture("G", 2).unwrap(), "SELECT 1 2");
        assert!(e.pool_gesture("G", 4).is_err());
        let select = e.pool_gesture("G", 3).unwrap();
        assert_eq!(select, "SELECT 2");
        e.apply(&select, 0).unwrap();
        assert!(e.programmer.is_empty());
        let recall = e.pool_gesture("G", 3).unwrap();
        assert_eq!(recall, "APPLYPALETTE 3");
        run(&mut e, &["PRESET 13 W 4660", "PRESET 12 B 1024", &recall]);
        assert_eq!(
            e.preset_pools("POOLVIEW 2 3 1", 104).unwrap(),
            "POOLVIEW #2 first=3 count=1 selected=1 G@3@FFFF000004011234@1 revision=104"
        );
        assert_eq!(e.preset_pools("POOLVIEW 3 10 4", 104).unwrap(),
            "POOLVIEW #3 first=10 count=4 selected=1 P@10@R@A@65530@1@1 P@11@G@A@2@1@1 P@12@B@A@1024@1@1 P@13@W@A@4660@1@1 revision=104");
    }

    #[test]
    fn relink_and_id_reuse_follow_identity_not_level() {
        let mut e = Engine::default();
        run(
            &mut e,
            &[
                "PATCHSET 1:1:1:DIM 2:1:2:DIM",
                "PRESET 7 DIM 42",
                "PRESET 8 DIM 42",
                "PRESET 9 REL DIM 42",
                "PRESET 10 REL DIM 42",
                "SELECT 1",
                "USE 7",
                "USE 9 OFFSET -3",
                "SELECT 2",
                "USE 8",
                "USE 10",
                "UNPRESET 7 RELINK 8",
                "UNPRESET 9 RELINK 10",
                "PRESET 7 DIM 42",
                "PRESET 9 REL DIM 42",
                "CLEAR STEP",
            ],
        );
        assert_eq!(e.preset_pools("POOLVIEW 4 7 4", 17).unwrap(),
            "POOLVIEW #4 first=7 count=4 selected=0 P@7@DIM@A@42@0@0 P@8@DIM@A@42@0@2 P@9@DIM@R@42@0@0 P@10@DIM@R@42@0@2 revision=17");
    }

    #[test]
    fn full_page_contains_all_192_objects_with_room_for_framing() {
        let mut e = Engine::default();
        run(
            &mut e,
            &[
                "PATCH 65535 32768 1 R=1,G=2,B=3,W=4,TILTSPEED=5",
                "SELECT 65535",
                "PRESET 1 R 10",
                "PRESET 2 G 11",
                "PRESET 3 B 12",
                "PRESET 4 W 13",
            ],
        );
        for id in 65488..=u16::MAX {
            run(
                &mut e,
                &[
                    &format!("STOREGROUP {id}"),
                    &format!("PRESET {id} REL TILTSPEED -65535"),
                    &format!("COLORPRESET {id} STORE 65535 254 0"),
                    &format!("PALETTE {id} P4 P3 P2 P1"),
                ],
            );
        }
        run(&mut e, &["USE 65535"]);
        let page = e
            .preset_pools("POOLVIEW 18446744073709551615 65488 48", u64::MAX)
            .unwrap();
        let mut items = page.split(' ').skip(5);
        for id in 65488..=u16::MAX {
            assert_eq!(items.next().unwrap(), format!("H@{id}@1@1"));
            let n = u8::from(id == u16::MAX);
            assert_eq!(
                items.next().unwrap(),
                format!("P@{id}@TILTSPEED@R@-65535@1@{n}")
            );
            assert_eq!(items.next().unwrap(), format!("C@{id}@FFFF00FE0000@1"));
            assert_eq!(items.next().unwrap(), format!("G@{id}@000A000B000C000D@1"));
        }
        assert_eq!(items.next(), Some("revision=18446744073709551615"));
        assert_eq!(items.next(), None);
        // Four more digits for each of selected, group size, group intersection,
        // P compatibility, P links, C and G compatibility, plus OK and CRLF.
        assert!(page.len() + 4 * (1 + PAGE * 6) + 5 <= 8192);
        for id in 65488..=u16::MAX {
            for kind in ["GROUP", "PRESET", "COLORPRESET", "PALETTE"] {
                run(&mut e, &[&format!("LABEL {kind} {id} {}", "41".repeat(80))]);
            }
        }
        let named = e
            .preset_pools("POOLVIEW 18446744073709551615 65488 48 NAMES", u64::MAX)
            .unwrap();
        assert_eq!(named.len(), page.len() + PAGE * 4 * 161);
        assert!(named.len() + 4 * (1 + PAGE * 6) + 5 <= 40 * 1024);
        let exact = e
            .preset_pools("POOLVIEW 18446744073709551615 65488 48 MODES", u64::MAX)
            .unwrap();
        assert_eq!(exact.len(), named.len() + PAGE * 5);
        assert!(exact.len() + 4 * (1 + PAGE * 6) + 5 < 40 * 1024);
    }

    #[test]
    fn sparse_pages_and_strict_boundaries() {
        let mut e = Engine::default();
        run(
            &mut e,
            &["PRESET 1 DIM 0", "PRESET 65535 REL TILTSPEED 65535"],
        );
        assert_eq!(
            e.preset_pools("POOLVIEW 1 2 48", 0).unwrap(),
            "POOLVIEW #1 first=2 count=48 selected=0 revision=0"
        );
        assert_eq!(e.preset_pools("POOLVIEW 18446744073709551615 65488 48", u64::MAX).unwrap(),
            "POOLVIEW #18446744073709551615 first=65488 count=48 selected=0 P@65535@TILTSPEED@R@65535@0@0 revision=18446744073709551615");
        for bad in [
            "",
            "1",
            "1 0",
            "0 1",
            "1 01",
            "+1 1",
            "1 49",
            "65535 2",
            "65536 1",
            "1 65537",
            "1 -1",
            "1 1 ",
            "1 1\n",
            " 1 1",
            "1\t1",
            "1 1;CLEAR",
        ] {
            let error = e
                .preset_pools(&format!("POOLVIEW 77 {bad}"), 0)
                .unwrap_err();
            assert!(error.starts_with("POOLVIEW #77 "), "{bad:?}: {error}");
        }
        for bad in ["", "0", "01", "+1", "-1", "１", "18446744073709551616"] {
            let error = e
                .preset_pools(&format!("POOLVIEW {bad} 1 1"), 0)
                .unwrap_err();
            assert!(error.starts_with("POOLVIEW #0 "), "{bad:?}: {error}");
        }
        assert!(e.preset_pools("OTHER 1 1 1", 0).is_err());
        assert!(e.apply("POOLVIEW 1 1 1", 0).is_err());
    }
}
