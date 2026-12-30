//! The local desk can examine one patched fixture at a single engine time.
//! This computes a frame fragment. It never queries a USB or network device.
use super::{ai_sequence::positive, Engine, Result};
use std::fmt::Write;

impl Engine {
    pub fn ai_fixture_output(&self, line: &str, revision: u64, now: u64) -> Result<String> {
        let mut words = line.split_whitespace();
        let verb = words.next();
        let tag = words
            .next()
            .filter(|s| s.len() <= 20)
            .and_then(positive::<u64>)
            .ok_or("AIFIXTURE #0 numéro de requête invalide")?;
        let invalid = || format!("AIFIXTURE #{tag} identifiant de projecteur invalide");
        if line.len() > "AIFIXTURE 18446744073709551615 65535 LIBRARY".len()
            || verb != Some("AIFIXTURE")
        {
            return Err(invalid());
        }
        let fid = words.next().and_then(positive::<u16>).ok_or_else(invalid)?;
        let basic = line.strip_suffix(" LIBRARY").unwrap_or(line);
        if basic != format!("AIFIXTURE {tag} {fid}") {
            return Err(invalid());
        }
        let fixture = self
            .patch
            .get(&fid)
            .ok_or_else(|| format!("AIFIXTURE #{tag} projecteur absent"))?;
        if !self.fixture_read_fits(fid) {
            return Err(format!("AIFIXTURE #{tag} limite de calcul atteinte"));
        }
        let mut slots = [0; 512];
        self.render_fixture(fid, fixture, now, &mut None, &mut slots);
        let mut out = String::with_capacity(256);
        write!(out, "AIFIXTURE #{tag} fid={fid} universe={} address={} profile={} master={} blind={} virtual=",
            fixture.universe, fixture.start + 1, fixture.profile.token(),
            self.master.unwrap_or(u16::MAX), u8::from(self.blind)).unwrap();
        if fixture.profile.virtual_dim() {
            let gain = self.output((fid, "DIM"), now, false).0;
            write!(out, "{gain}").unwrap();
        } else {
            out.push('-');
        }
        write!(out, " engine_ms={now} slots=").unwrap();
        for byte in &slots[fixture.start..fixture.start + fixture.profile.span()] {
            write!(out, "{byte:02X}").unwrap();
        }
        // Explicit local diagnostic only. Keep the normal MCP reply unchanged
        // and pair identity with the same render, revision and patch snapshot.
        if basic.len() != line.len() {
            out.push_str(" library=");
            out.push_str(fixture.library_body().unwrap_or("-"));
        }
        write!(out, " revision={revision}").unwrap();
        Ok(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_fixture_agrees_with_render_including_sparse_fine_reserved_blind_and_virtual() {
        let mut e = Engine::default();
        for line in [
            "PATCH 65535 32768 1 R=1,G=2,B=3,W=5+7,RESERVED=512",
            "SELECT 65535",
            "SET W 65535",
            "SET DIM 32768",
            "PATCH 2 1 508 RGBW",
            "SELECT 2",
            "SET W 65535",
            "SET DIM 32768",
            "BLIND ON",
            "SELECT 65535",
            "SET W 0",
        ] {
            e.apply(line, 0).unwrap();
        }
        let at = 99;
        let frames = e.frames(at);
        for (fid, u, start, gain) in [(65535, 32768, 0, "32768"), (2, 1, 507, "-")] {
            let reply = e
                .ai_fixture_output(&format!("AIFIXTURE {} {fid}", u64::MAX), u64::MAX, at)
                .unwrap();
            let hex = frames[&u][start..].iter().fold(String::new(), |mut s, b| {
                write!(s, "{b:02X}").unwrap();
                s
            });
            assert!(reply.ends_with(&format!(
                " blind=1 virtual={gain} engine_ms=99 slots={hex} revision={}",
                u64::MAX
            )));
            assert!(reply.len() < 3072);
        }
        assert_eq!(frames[&32768][4], 128);
        assert_eq!(frames[&1][511], 255);
    }

    #[test]
    fn library_details_only_appear_on_the_explicit_desk_read() {
        let mut e = Engine::default();
        let id =
            "L1~504152~536865686473~4C454420466C61742050617220313878313857~31302D6368616E6E656C";
        let profile = "DIM=1,R=2,G=3,B=4,W=5,A=6,UV=7,STROBE=8,AUX1=9,SPEED=10";
        e.apply(
            &format!("PATCHSET 65535:1:10:{profile}!{id} 2:3:511:DIM16"),
            0,
        )
        .unwrap();
        e.apply("SELECT 65535", 0).unwrap();
        e.apply("SET DIM 6554", 0).unwrap();
        e.apply("SET R 65535", 0).unwrap();
        for (fid, info) in [(65535, id), (2, "-")] {
            let q = format!("AIFIXTURE {} {fid}", u64::MAX);
            let base = e.ai_fixture_output(&q, 7, 123).unwrap();
            assert!(!base.contains("library="));
            let full = e
                .ai_fixture_output(&format!("{q} LIBRARY"), 7, 123)
                .unwrap();
            assert_eq!(
                full,
                base.replace(" revision=", &format!(" library={info} revision="))
            );
            if fid == 65535 {
                assert!(full.contains(" slots=1AFF0000000000000000 "));
            }
            for rest in [
                "  LIBRARY",
                " library",
                " LIBRARY ",
                " LIBRARY LIBRARY",
                " LIBRARY ; CLEAR",
            ] {
                assert!(e.ai_fixture_output(&format!("{q}{rest}"), 7, 123).is_err());
            }
        }
    }

    #[test]
    fn no_partial_result_when_a_sampler_would_exceed_the_sheet_budget() {
        let mut e = Engine::default();
        for line in ["PATCH 1 1 1 DIM", "SELECT 1", "SET DIM 43210"] {
            e.apply(line, 0).unwrap();
        }
        for id in 1..=257 {
            e.apply(&format!("STORE {id}:1 0"), 0).unwrap();
        }
        assert!(e
            .ai_fixture_output("AIFIXTURE 2 1", 0, 0)
            .unwrap_err()
            .contains("limite"));
    }
}
