//! Private video patch review. A page-zero inspection grants one edit
//! of the exact proposed command on the same journal revision.
use super::{Editor, Reply, Session};

#[derive(Default)]
pub(super) struct Signals {
    serial: u64,
    pending: Option<(u64, lanterne::engine::PixelSignal)>,
}

impl Signals {
    pub(super) fn invalidate(&mut self) {
        self.pending = None;
    }

    pub(super) fn command(
        &mut self,
        engine: &mut lanterne::engine::Engine,
        revision: u64,
        verb: &str,
        line: &str,
        now: u64,
    ) -> Reply {
        // A second inspection or an attempted use always invalidates the
        // first ticket. Ordinary frame reception never grants a ticket.
        let review = self.pending.take();
        let read = verb == "PIXELSIGNAL";
        if line.len() > 160 || !line.is_ascii() || line.bytes().any(|b| b.is_ascii_control()) {
            return Err(format!("{verb} #0 message illisible ou trop long"));
        }
        let mut words = line.split_ascii_whitespace().skip(1);
        let (rev, ticket) = if read {
            ("", "")
        } else {
            (words.next().unwrap_or(""), words.next().unwrap_or(""))
        };
        let tag = decimal(words.next().unwrap_or("")).map_err(|e| format!("{verb} #0 {e}"))?;
        let args = words.collect::<Vec<_>>();
        (|| -> Reply {
            if read {
                let signal = engine.pixel_signal(&args, now)?;
                if !signal.eligible() {
                    return Ok(signal.report(tag, 0, revision));
                }
                self.serial = self.serial.checked_add(1).ok_or("confirmations épuisées")?;
                let response = signal.report(tag, self.serial, revision);
                self.pending = Some((revision, signal));
                return Ok(response);
            }
            let (checked, proof) = review.ok_or("relire les pertes sur la sélection")?;
            if decimal(rev)? != revision || checked != revision || decimal(ticket)? != self.serial {
                return Err("confirmation de signal périmée".into());
            }
            let count = engine.reset_pixels(&proof, &args, now)?;
            Ok(format!(
                "PIXELRESET #{tag} count={count} revision={revision}"
            ))
        })()
        .map_err(|e| format!("{verb} #{tag} {e}"))
    }
}

pub(super) struct Review {
    revision: u64,
    statement: String,
}

fn decimal(text: &str) -> Result<u64, String> {
    text.parse::<u64>()
        .ok()
        .filter(|v| text == v.to_string())
        .ok_or("entier décimal attendu".into())
}

impl Editor {
    pub(super) fn pixel_command(&mut self, line: &str) -> Reply {
        let mut words = line.split_ascii_whitespace();
        let verb = words.next().unwrap_or("PIXELPLAN");
        let number = words.next().unwrap_or("");
        let tag = decimal(words.next().unwrap_or("")).map_err(|e| format!("{verb} #0 {e}"))?;
        let result = (|| -> Reply {
            if line.len() > 256
                || !line.is_ascii()
                || line.contains(';')
                || line.bytes().any(|b| b.is_ascii_control())
            {
                return Err("proposition de pixels illisible ou trop longue".into());
            }
            let args = words.collect::<Vec<_>>();
            let number = decimal(number)?;
            let statement = format!("PIXELS {}", args.join(" "));
            if verb == "PIXELPLAN" {
                let start = usize::try_from(number).map_err(|_| "page invalide")?;
                if start == 0 {
                    self.pixel_review = None;
                }
                let report = self
                    .review_copy(verb, &tag.to_string())?
                    .pixel_plan(start, tag, &args)?;
                if start == 0 {
                    self.pixel_review = Some(Review {
                        revision: self.revision,
                        statement,
                    });
                }
                return Ok(format!("{report} revision={}", self.revision));
            }
            if number != self.revision || number == u64::MAX {
                return Err("révision périmée, relire la matrice".into());
            }
            let review = self
                .pixel_review
                .take()
                .ok_or("relire la première page du lot")?;
            if review.revision != number || review.statement != statement {
                return Err("proposition différente de la première page vérifiée".into());
            }
            let mut next = Session::decode(&self.journal.encode())?;
            next.execute(&statement, 0)?;
            self.replace(next, true)?;
            let answer = format!("PIXELEDIT #{tag} revision={}", self.revision);
            self.after_edit("PIXELS", number, answer)
                .map_err(|e| super::edit_alarm(e, "PIXELEDIT", tag))
        })();
        result.map_err(|e| {
            if e.starts_with("commande appliquée ") || e.starts_with(&format!("{verb} #")) {
                e
            } else {
                format!("{verb} #{tag} {e}")
            }
        })
    }
}
#[cfg(test)]
mod tests {
    use super::super::{Live, Request};

    fn request(live: &mut Live, now: u64, line: &str) -> Result<String, String> {
        live.apply(Request::Line(line.to_owned()), now)
    }
    fn run(live: &mut Live, now: u64, line: &str) -> String {
        request(live, now, line).unwrap_or_else(|e| panic!("{line}: {e}"))
    }
    fn setup() -> Live {
        let mut live = Live::default();
        for line in [
            "PATCHSET 1:1:1:PIXEL 2:1:4:PIXEL",
            "SELECT ALL",
            "PIXELS WRITE ARTNET 7 11 1 40 100 100 0 ORDER R+G+B",
            "ROUTE 2 B ARTNET 7 11 6 40 HOLD 800 FADE 100",
            "PIXELS WRITE ARTNET 8 12 1 39 5000 0 0 ORDER R+G+B",
        ] {
            run(&mut live, 0, line);
        }
        assert_eq!(live.revision, 5);
        assert_eq!(
            live.engine
                .receive_artnet(7, 11, 10, &[91, 92, 93, 94, 95, 96], 0),
            6
        );
        assert_eq!(
            live.engine.receive_artnet(8, 12, 3, &[1, 2, 3, 4, 5, 6], 0),
            6
        );
        live
    }

    const READ: &str = "PIXELSIGNAL 5 ARTNET 7 R+G+B";
    const RESET: &str = "PIXELRESET 5 1 6 ARTNET 7 R+G+B";

    #[test]
    fn a_batch_only_resets_confirmed_losses_and_does_not_reset_live_sequence_counters() {
        let mut live = setup();
        let all = "PIXELSIGNAL 22 ARTNET 7 R+G+B+W";
        assert_eq!(run(&mut live, 0, all), "PIXELSIGNAL #22 spec=ARTNET,7,R+G+B+W fixtures=2 total=8 absent=2 armed=0 live=6 hold=0 returning=0 timeout=0 end=0 clock=0 ticket=0 revision=5");
        assert!(run(&mut live, 99, READ).contains("hold=6 returning=0"));
        assert!(run(&mut live, 100, READ).contains("hold=1 returning=5"));
        assert!(run(&mut live, 199, READ).contains("ticket=0"));
        assert!(request(&mut live, 200, RESET).is_err());
        assert!(run(&mut live, 200, READ).contains("timeout=5 end=0 clock=0 ticket=1 revision=5"));
        let before = live.engine.frames(200);
        assert_eq!(before[&1][..6], [1, 2, 3, 4, 5, 96]);
        assert_eq!(
            run(&mut live, 200, RESET),
            "PIXELRESET #6 count=5 revision=5"
        );
        assert_eq!(live.revision, 5);
        assert_eq!(before, live.engine.frames(200));
        assert!(request(&mut live, 200, RESET).is_err());
        assert!(run(&mut live, 200, READ).contains("armed=5 live=0 hold=1"));
        // Sequence 2 is too old for the surviving blue and valid for rearmed routes.
        assert_eq!(live.engine.receive_artnet(7, 11, 2, &[8; 6], 201), 5);
        assert_eq!(live.engine.frames(201)[&1][..6], [8, 8, 8, 8, 8, 96]);
        assert_eq!(live.engine.receive_artnet(7, 11, 11, &[7; 6], 202), 6);
        assert_eq!(live.engine.frames(202)[&1][..6], [7; 6]);
    }

    #[test]
    fn changed_set_expired_missing_or_used_proof_revokes_the_entire_request() {
        for (at, invalid) in [
            (900, RESET), // last remaining component has now also expired
            (199, RESET), // clock stepped backwards
            (200, "PIXELRESET 4 1 6 ARTNET 7 R+G+B"),
            (200, "PIXELRESET 5 2 6 ARTNET 7 R+G+B"),
            (200, "PIXELRESET 5 1 6 ARTNET 8 R+G+B"),
            (200, "PIXELRESET 5 1 6 ARTNET 7 G+R+B"),
            (200, "PIXELRESET 5 1 6 ARTNET 7 R+G"),
            (200, "PIXELRESET 5 1 6 ARTNET 7 R+G+B ; RELEASE"),
            (200, "PIXELRESET 05 01 6 ARTNET 7 R+G+B"),
        ] {
            let mut live = setup();
            run(&mut live, 200, READ);
            assert!(request(&mut live, at, invalid).is_err(), "{invalid}");
            assert!(request(&mut live, 200, RESET).is_err());
            assert_eq!(live.engine.receive_artnet(7, 11, 11, &[0; 6], 950), 0);
        }
        for other in [
            READ,
            "PIXELSIGNAL 4 ARTNET 8 R",
            "REARM 2 B ARTNET 7",
            "RELEASE",
            "STOP ALL",
            "SELECT 2",
        ] {
            let mut live = setup();
            run(&mut live, 200, READ);
            run(&mut live, 200, other);
            assert!(request(&mut live, 200, RESET).is_err(), "{other}");
        }
        for (age, allowed) in [(14_999, true), (15_000, false), (15_001, false)] {
            let mut live = setup();
            run(&mut live, 901, READ);
            assert_eq!(request(&mut live, 901 + age, RESET).is_ok(), allowed);
            assert_eq!(
                live.engine.receive_artnet(7, 11, 1, &[7; 6], 17_000),
                if allowed { 6 } else { 0 }
            );
        }
    }

    #[test]
    fn an_explicit_sacn_end_is_distinct_from_timeout_and_clock_regression_is_never_actionable() {
        let mut live = setup();
        let id = "11665588116655881166558811665588";
        let cid = [
            0x11, 0x66, 0x55, 0x88, 0x11, 0x66, 0x55, 0x88, 0x11, 0x66, 0x55, 0x88, 0x11, 0x66,
            0x55, 0x88,
        ];
        run(
            &mut live,
            0,
            &format!("PIXELS WRITE SACN {id} 13 1 50 200 30 0 ORDER R+G+B"),
        );
        let read = format!("PIXELSIGNAL 7 SACN {id} R+G+B");
        assert_eq!(
            live.engine
                .receive_sacn(cid, 13, 7, 100, Some(&[42; 6]), 20),
            6
        );
        assert!(run(&mut live, 19, &read).contains("clock=6 ticket=0"));
        assert_eq!(live.engine.receive_sacn(cid, 13, 8, 100, None, 25), 6);
        assert!(run(&mut live, 54, &read).contains("returning=6 timeout=0 end=0"));
        assert!(run(&mut live, 55, &read).contains("returning=0 timeout=0 end=6 clock=0 ticket=1"));
        assert_eq!(live.engine.receive_sacn(cid, 13, 9, 100, None, 56), 6);
        let reset = format!("PIXELRESET 6 1 8 SACN {id} R+G+B");
        assert!(request(&mut live, 56, &reset).is_err());
        assert!(run(&mut live, 57, &read).contains("end=6 clock=0 ticket=2"));
        assert_eq!(
            run(&mut live, 58, &reset.replace("6 1 8", "6 2 8")),
            "PIXELRESET #8 count=6 revision=6"
        );
        assert!(run(&mut live, 59, &read).contains("armed=6 live=0"));
    }
}
