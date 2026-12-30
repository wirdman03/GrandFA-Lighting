//! Passive library identity. It neither creates an MVR placement nor
//! selects a calibration, device or resource on the operator's machine.
use super::*;

mod replacement;

const PREFIX: &str = "L1~";
const LABEL: usize = 80;
const DETAIL: usize = 192;
const MAX_BODY: usize = PREFIX.len() + 2 * LABEL + 3 * (1 + 2 * DETAIL);

pub(super) struct Library {
    // Keep one canonical, printable record. Tagged reads borrow only the
    // first field and never decode or format a manufacturer, model or mode.
    body: Box<str>,
    label_end: usize,
}

fn validate(field: &str, limit: usize) -> Result<()> {
    if field.is_empty()
        || field.len() > limit * 2
        || field.len() % 2 != 0
        || !field
            .bytes()
            .all(|b| matches!(b, b'0'..=b'9' | b'A'..=b'F'))
    {
        return Err(format!(
            "champ L1 hexadécimal de 1 à {limit} octets attendu"
        ));
    }
    let mut bytes = [0; DETAIL];
    let data = &mut bytes[..field.len() / 2];
    for (n, byte) in data.iter_mut().enumerate() {
        *byte = u8::from_str_radix(&field[2 * n..2 * n + 2], 16).unwrap();
    }
    let name = std::str::from_utf8(data).map_err(|_| "texte L1 UTF-8 invalide")?;
    if name.trim() != name
        || name.chars().any(|c| {
            c.is_control() || matches!(c, '\u{2028}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
        })
    {
        return Err("retirer les marges et caractères de contrôle du champ L1".into());
    }
    Ok(())
}

impl Library {
    pub(super) fn parse(body: &str) -> Result<Arc<Self>> {
        if body.len() > MAX_BODY {
            return Err("description L1 trop longue".into());
        }
        let mut fields = body
            .strip_prefix(PREFIX)
            .ok_or("version L1 attendue")?
            .split('~');
        let label = fields.next().ok_or("nom L1 absent")?;
        validate(label, LABEL)?;
        for key in ["fabricant", "modèle", "mode"] {
            let field = fields.next().ok_or_else(|| format!("{key} L1 absent"))?;
            validate(field, DETAIL)?;
        }
        if fields.next().is_some() {
            return Err("champ L1 inattendu".into());
        }
        Ok(Arc::new(Self {
            body: body.into(),
            label_end: PREFIX.len() + label.len(),
        }))
    }

    fn label(&self) -> &str {
        &self.body[PREFIX.len()..self.label_end]
    }

    // The original mode has been replaced. This incomplete spelling is
    // read-only and cannot be supplied by PATCHSET or restored by moving.
    pub(super) fn label_only(&self) -> Arc<Self> {
        Arc::new(Self {
            body: format!("{PREFIX}{}~-~-~-", self.label()).into(),
            label_end: self.label_end,
        })
    }
}

impl Fixture {
    pub(in crate::engine) fn library_body(&self) -> Option<&str> {
        self.library.as_ref().map(|info| info.body.as_ref())
    }

    pub(in crate::engine) fn append_library_label(&self, out: &mut String) {
        if let Some(info) = &self.library {
            out.push('@');
            out.push_str(info.label());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{session::Session, storage};
    use std::fmt::Write;

    const LABEL_HEX: &str = "C38974C3A92040217E";
    const FULL: &str = "L1~C38974C3A92040217E~4D616B6572~4D6F64656C~313620626974";
    const BARE: &str = "L1~C38974C3A92040217E~-~-~-";
    const MVR: &str = "M1~-~-~-~-~-~-~-~-~-";

    fn run(s: &mut Session, line: &str) -> String {
        s.execute(line, 0).unwrap_or_else(|e| panic!("{line}: {e}"))
    }

    fn reopen(s: &Session) -> Session {
        let record = s.encode();
        let restored = Session::decode(&storage::pack(&record).unwrap()).unwrap();
        assert_eq!(record, restored.encode());
        restored
    }

    fn hex(text: &str) -> String {
        let mut out = String::with_capacity(2 * text.len());
        for b in text.bytes() {
            write!(out, "{b:02X}").unwrap();
        }
        out
    }

    #[test]
    fn tagged_reads_only_add_the_name_and_never_infer_a_pose() {
        let mut s = Session::default();
        let add = format!("PATCHSET 7:1:511:DIM16!{FULL} 9:1:1:DIM 3:1:2:DIM!{MVR}");
        assert_eq!(run(&mut s, &add), add);
        run(&mut s, "SELECT 7");
        run(&mut s, "SET DIM 4660");
        let mut s = reopen(&s);
        let before = s.encode();
        let expected = "3@2@DIM 7@511@DIM16 9@1@DIM";
        for query in ["RIG 1", "PATCHVIEW 1"] {
            assert_eq!(run(&mut s, query), format!("{query} {expected}"));
        }
        let tagged = format!("PATCHVIEW 1 #78 3@2@DIM 7@511@DIM16@{LABEL_HEX} 9@1@DIM");
        assert_eq!(run(&mut s, "PATCHVIEW 1 78"), tagged);
        assert_eq!(
            s.engine.patch_snapshot("1", "78", 19).unwrap(),
            format!("{tagged} revision=19")
        );
        let wire = s.engine.surface_view("SURFACE 9 1 0 1 1 0", 3, 0).unwrap();
        assert!(wire.contains(&format!(" F@9@1@DIM@0@0,-,-,-,-,-,- F@3@2@DIM@0@0,-,-,-,-,-,- F@7@511@DIM16@1@4660,-,-,-,-,-,-@{LABEL_HEX} P@")));
        let mut frame = [0; 512];
        frame[510..].copy_from_slice(&[0x12, 0x34]);
        assert_eq!(s.engine.frames(0)[&1], frame);
        assert_eq!(
            run(&mut s, "SCENEGET 1 0"),
            format!("SCENEGET #1 next=0 3:1:2:DIM!{MVR}!- 7:1:511:DIM16!{FULL}!- 9:1:1:DIM!-!-")
        );
        assert_eq!(run(&mut s, "POSES 1"), "POSES 1 3@OUTSIDE");
        assert!(s.engine.scenery.calibration_mode(7).is_none());
        assert!(s.engine.scenery.calibration_mode(3).is_some());
        assert_eq!(s.encode(), before);
    }

    #[test]
    fn moves_preserve_details_and_a_new_token_only_keeps_the_label() {
        let mut s = Session::default();
        run(
            &mut s,
            &format!("PATCHSET 7:1:511:DIM16!{FULL} 8:2:11:DIM16!{FULL}"),
        );
        run(&mut s, "POSITION 7 1 -2 3 45 10");
        run(&mut s, "MOVESET 7:2:11 8:1:511");
        assert_eq!(run(&mut s, "POSES 2"), "POSES 2 7@USER@1@-2@3@45@10");
        run(&mut s, "REPATCH 7 1 100");
        run(&mut s, "PROFILESET 7:1:50:DIM16");
        let full =
            format!("SCENEGET #3 next=0 7:1:50:DIM16!{FULL}!1,-2,3,45,10 8:1:511:DIM16!{FULL}!-");
        assert_eq!(run(&mut s, "SCENEGET 3 0"), full);
        run(&mut s, "PROFILESET 7:1:50:DIM=1+2 8:1:509:DIM16");
        let partial =
            format!("SCENEGET #3 next=0 7:1:50:DIM=1+2!{BARE}!1,-2,3,45,10 8:1:509:DIM16!{FULL}!-");
        let mut s = reopen(&s);
        assert_eq!(run(&mut s, "SCENEGET 3 0"), partial);
        assert_eq!(
            s.engine.patch_snapshot("1", "9", 5).unwrap(),
            format!("PATCHVIEW 1 #9 7@50@DIM=1+2@{LABEL_HEX} 8@509@DIM16@{LABEL_HEX} revision=5")
        );
        run(&mut s, "UNDO");
        assert_eq!(run(&mut s, "SCENEGET 3 0"), full);
        let counts = s.journal.counts();
        assert!(s.execute("PROFILESET 7:1:511:DIM=1+2", 0).is_err());
        assert_eq!(s.journal.counts(), counts);
        assert_eq!(run(&mut s, "SCENEGET 3 0"), full);
        run(&mut s, "REDO");
        assert_eq!(run(&mut s, "SCENEGET 3 0"), partial);
        run(&mut s, "PROFILESET 7:1:50:DIM16");
        run(&mut s, "POSITION 7 RESET");
        let mut s = reopen(&s);
        assert!(run(&mut s, "SCENEGET 3 0").contains(&format!(" 7:1:50:DIM16!{BARE}!- ")));
        assert_eq!(run(&mut s, "POSES 1"), "POSES 1");
    }

    #[test]
    fn all_four_fields_are_canonical_nonempty_and_byte_bounded() {
        let mut vals = [
            hex(&"é".repeat(40)),
            hex(&"é".repeat(96)),
            hex(&"🚦".repeat(48)),
            hex(&"灯".repeat(64)),
        ];
        let full = format!("L1~{}", vals.join("~"));
        assert_eq!(full.len(), MAX_BODY);
        assert!(Library::parse(&full).is_ok());
        for i in 0..4 {
            vals.fill("41".to_owned());
            let limit = if i == 0 { 80 } else { 192 };
            for bad in [
                "",
                "-",
                "0",
                "G0",
                "aa",
                "é",
                "00",
                "FF",
                "E08080",
                "C2",
                "EDA080",
                "C280",
                "4120",
                "2041",
                "410A42",
                "E3808041",
                "41C2A0",
                &"41".repeat(limit + 1),
            ] {
                vals[i] = bad.to_owned();
                assert!(
                    Library::parse(&format!("L1~{}", vals.join("~"))).is_err(),
                    "{i}: {bad}"
                );
            }
            for n in (0x2028..=0x202e).chain(0x2066..=0x2069) {
                vals[i] = hex(&format!("a{}b", char::from_u32(n).unwrap()));
                assert!(Library::parse(&format!("L1~{}", vals.join("~"))).is_err());
            }
        }
    }

    #[test]
    fn invalid_entries_or_collisions_never_publish_any_record() {
        let mut s = Session::default();
        run(&mut s, "PATCH 1 1 512 DIM");
        let before = s.encode();
        for tail in [
            format!("2:1:3:DIM!{BARE}"),
            format!("2:1:3:DIM!{FULL}~41"),
            format!("2:1:3:DIM!{FULL}!{MVR}"),
            format!("2:1:3:DIM!{MVR}!{FULL}"),
            "2:1:3:DIM!L1~41~42~43".to_owned(),
            format!("2:1:511:DIM16!{FULL}"),
            format!("2:1:1:DIM!{FULL}"),
            format!("5:1:3:DIM!{FULL}"),
        ] {
            let line = format!("PATCHSET 5:1:1:DIM!{FULL} 6:1:2:DIM!{MVR} {tail}");
            assert!(s.execute(&line, 0).is_err(), "{line}");
            assert_eq!(s.encode(), before);
            assert_eq!(
                run(&mut s, "SCENEGET 1 0"),
                "SCENEGET #1 next=0 1:1:512:DIM!-!-"
            );
        }
        for line in [
            format!("PATCH 2 1 3 DIM!{FULL}"),
            format!("PROFILESET 1:1:3:DIM!{FULL}"),
            format!("MOVESET 1:1:3!{FULL}"),
            format!("REPATCH 1 1 3!{FULL}"),
        ] {
            assert!(s.execute(&line, 0).is_err());
        }
        for body in [
            BARE.to_owned(),
            FULL.to_lowercase(),
            FULL.replace("C389", "c389"),
        ] {
            let bad = format!("LANTERNE 1\nPATCHSET 1:1:1:DIM!{body}\nEND 1\n");
            assert!(Session::decode(&bad).is_err());
        }
        assert_eq!(s.encode(), before);
    }

    #[test]
    fn scene_pages_cover_complete_records_including_long_overrides() {
        let detail = "41".repeat(192);
        let name = hex(&"é".repeat(40));
        let card = format!("L1~{name}~{detail}~{detail}~{detail}");
        let mut s = Session::default();
        let mut batch = String::from("PATCHSET");
        for i in 1..=40 {
            write!(batch, " {i}:1:{i}:DIM!{card}").unwrap();
        }
        run(&mut s, &batch);
        for i in 1..=40 {
            run(
                &mut s,
                &format!("POSITION {i} 1E-300 1E-300 1 1E-300 1E-300"),
            );
        }
        let mut s = reopen(&s);
        let mut after = 0;
        let mut pages = 0;
        let mut seen = 0;
        loop {
            let answer = run(&mut s, &format!("SCENEGET {} {after}", u64::MAX));
            let len = format!("OK {answer} revision={}\r\n", u64::MAX).len();
            assert!(len <= 48000, "page too large: {len}");
            let mut fields = answer.split_whitespace().skip(2);
            let next = fields
                .next()
                .unwrap()
                .strip_prefix("next=")
                .unwrap()
                .parse::<usize>()
                .unwrap();
            for row in fields {
                seen += 1;
                let pose = row
                    .strip_prefix(&format!("{seen}:1:{seen}:DIM!{card}!"))
                    .unwrap();
                assert_eq!(pose.split(',').count(), 5);
            }
            pages += 1;
            if next == 0 {
                break;
            }
            assert_eq!(next, seen);
            assert!(next > after);
            after = next;
        }
        assert!(pages > 1);
        assert_eq!(seen, 40);
    }

    #[test]
    fn full_universe_retains_all_names_and_the_64_row_scene_cursor() {
        let name = "41".repeat(80);
        let mut e = Engine::default();
        for group in 0..2 {
            let mut batch = String::from("PATCHSET");
            for index in 1..=256 {
                let start = group * 256 + index;
                write!(
                    batch,
                    " {}:32768:{start}:TILTSPEED=1!L1~{name}~41~42~43",
                    65023 + start
                )
                .unwrap();
            }
            assert!(batch.len() < 60000);
            e.apply(&batch, 0).unwrap();
        }
        let full = e
            .patch_snapshot("32768", &u64::MAX.to_string(), u64::MAX)
            .unwrap();
        let bytes = format!("OK {full}\r\n").len();
        eprintln!("full tagged universe: {bytes} bytes");
        assert!(bytes > 65536 && bytes <= 96 * 1024);
        assert_eq!(full.matches(&format!("@{name} ")).count(), 512);
        assert_eq!(e.apply("RIG 32768", 0).unwrap().matches('@').count(), 1024);
        for page in 0..8 {
            let after = if page == 0 { 0 } else { 65023 + 64 * page };
            let next = if page == 7 {
                0
            } else {
                65023 + 64 * (page + 1)
            };
            let read = e.apply(&format!("SCENEGET 90 {after}"), 0).unwrap();
            assert!(read.starts_with(&format!("SCENEGET #90 next={next} ")));
            assert_eq!(read.matches("!L1~").count(), 64);
        }
        let last = e
            .surface_view("SURFACE 1 32768 496 65535 1 0", 0, 0)
            .unwrap();
        assert_eq!(last.matches(&format!("@{name} ")).count(), 16);
        assert!(last.contains(&format!(" F@65535@512@CUSTOM@0@-,-,-,-,-,-,-@{name} P@")));
    }

    #[test]
    fn wide_surface_with_full_names_and_decimal_cues_fits_the_wire() {
        let name = hex(&"é".repeat(40));
        let mut e = Engine::default();
        for i in 0..16 {
            let profile = "DIM=1,PAN=2,TILT=3,R=4,G=5,B=6,ZOOM=7,W=8";
            e.apply(
                &format!(
                    "PATCHSET {}:32768:{}:{profile}!L1~{name}~41~42~43",
                    65535 - i,
                    385 + 8 * i
                ),
                0,
            )
            .unwrap();
        }
        e.apply("SELECT ALL", 0).unwrap();
        for attr in surface::ATTRS.into_iter().chain(["W"]) {
            e.apply(&format!("SET {attr} 65535"), 0).unwrap();
        }
        for seq in 65488..=65535 {
            for command in [
                format!("STOREGROUP {seq}"),
                format!("PRESET {seq} REL TILTSPEED -65535"),
                format!("STORE {seq}:9999.999 4294967295 4294967295"),
                format!("GO {seq}:9999.999"),
            ] {
                e.apply(&command, 0).unwrap();
            }
        }
        for milli in 992..=999 {
            let target = format!("65535:9999.{milli}");
            if milli != 999 {
                e.apply(&format!("STORE {target} 4294967295 4294967295"), 0)
                    .unwrap();
            }
            for command in [
                format!("LABEL CUE {target} {name}"),
                format!("FOLLOW {target} 4294967295"),
                format!("LINK {target} MM 65536"),
            ] {
                e.apply(&command, 0).unwrap();
            }
        }
        let request = format!("SURFACE {} 32768 0 65488 65535 0 POOLS 48", u64::MAX);
        assert!(e.surface_view(&request, u64::MAX, 0).is_err());
        let page = e
            .surface_view(&format!("{request} CUES3"), u64::MAX, 0)
            .unwrap();
        let bytes = format!("OK {page}\r\n").len();
        eprintln!("dense labelled surface: {bytes} bytes");
        assert!(bytes > 7000 && bytes < 8192);
        assert_eq!(page.matches(&format!("@{name} ")).count(), 16);
        assert_eq!(page.matches(" C@").count(), 8);
        assert_eq!(page.matches(" P@").count(), 48);
        let white = e
            .surface_view(&format!("{request} RGBW CUES3"), u64::MAX, 0)
            .unwrap();
        let size = format!("OK {white}\r\n").len();
        eprintln!("dense RGBW surface: {size} bytes");
        assert!(size > 7000 && size < 8192);
        assert_eq!(white.matches(&format!("@{name} ")).count(), 16);
        assert_eq!(white.matches(" C@").count(), 8);
        assert_eq!(white.matches(" P@").count(), 48);
        assert_eq!(
            white.matches("@FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF@").count(),
            16
        );
    }
}
