//! Operator approvals for MIDI cue outputs, independent of the simulator.
//! Persisted rows carry no authority. Only a reviewed, complete group for
//! one live output can enter its nonblocking queue on a launch.
use super::{Editor, Engine, Reply, Request};
use crate::midi_hub::{Control, Lease};
use lanterne::engine::{maps::location, midi_cues::Group};
use std::{collections::BTreeMap, fmt::Write, time::Instant};

type Address = lanterne::engine::CueAddress;
type Selected = BTreeMap<Address, (u64, String)>;
pub struct Selection(Result<Selected, String>);

// In-process callers can still supply integer address lists. Conversion is
// all-or-nothing, including a duplicate or invalid final address.
impl<const N: usize> From<[((u16, u16), (u64, String)); N]> for Selection {
    fn from(rows: [((u16, u16), (u64, String)); N]) -> Self {
        let mut entries = Selected::new();
        for ((s, n), data) in rows {
            let Ok(cue) = lanterne::engine::CueNumber::try_from(n) else {
                return Self(Err("cue MIDI invalide".into()));
            };
            if s == 0 || entries.insert((s, cue), data).is_some() {
                return Self(Err("adresse MIDI nulle ou répétée".into()));
            }
        }
        Self(Ok(entries))
    }
}

pub enum Instruction {
    Status,
    Off(Option<(u16, u64)>),
    OffPlan {
        port: u16,
        generation: u64,
        serial: u64,
    },
    Arm {
        revision: u64,
        port: u16,
        generation: u64,
        lease: Lease,
        selected: Selection,
    },
}

struct Active {
    generation: u64,
    lease: Lease,
    selected: BTreeMap<Address, (u64, Group)>,
    queued: u64,
    rejected: u64,
}
impl Drop for Active {
    fn drop(&mut self) {
        self.lease.revoke();
    }
}

#[derive(Default)]
pub struct Mixer(BTreeMap<u16, Active>);

impl Mixer {
    pub(super) fn blocks_remap(&self, ports: [u16; 2]) -> bool {
        ports.iter().any(|p| self.0.contains_key(p))
    }

    pub fn clear(&mut self) {
        self.0.clear();
    }

    pub fn launch(&mut self, engine: &Engine, sequence: u16, at: Instant) {
        if self.0.is_empty() {
            return;
        }
        let Some((n, identity)) = engine.active_midi_cue_exact(sequence) else {
            return;
        };
        for active in self.0.values_mut() {
            if let Some((expected, group)) = active.selected.get(&(sequence, n)) {
                let count =
                    if *expected == identity && active.lease.send(at, group.messages()).is_ok() {
                        &mut active.queued
                    } else {
                        &mut active.rejected
                    };
                *count = count.saturating_add(1);
            }
        }
    }

    fn status(&self, revision: u64, identified: bool) -> String {
        let mut out = format!("revision={revision} total={}", self.0.len());
        if identified {
            out.push_str(" plans=1");
        }
        for (port, active) in &self.0 {
            write!(
                out,
                " {port}@{}@{}@{}@{}@",
                active.generation,
                u8::from(active.lease.valid()),
                active.queued,
                active.rejected
            )
            .unwrap();
            if identified {
                write!(out, "{}@", active.lease.serial()).unwrap();
            }
            for (i, (s, c)) in active.selected.keys().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                write!(out, "{s}:{c}").unwrap();
            }
        }
        out
    }

    pub(super) fn apply(
        &mut self,
        command: Instruction,
        engine: &Engine,
        current: u64,
        identified: bool,
    ) -> Reply {
        match command {
            Instruction::Status => (),
            Instruction::Off(None) => self.clear(),
            Instruction::OffPlan {
                port,
                generation,
                serial,
            } => {
                if self
                    .0
                    .get(&port)
                    .is_none_or(|p| (p.generation, p.lease.serial()) != (generation, serial))
                {
                    return Err("plan MIDI remplacé ou absent, sélectionner à nouveau".into());
                }
                self.0.remove(&port);
            }
            Instruction::Off(Some((port, generation))) => {
                if self.0.get(&port).is_none_or(|p| p.generation != generation) {
                    return Err("sortie absente ou génération périmée".into());
                }
                self.0.remove(&port);
            }
            Instruction::Arm {
                revision,
                port,
                generation,
                lease,
                selected,
            } => {
                if revision != current || !lease.valid() {
                    return Err("spectacle ou liaison modifiés".into());
                }
                if self.0.get(&port).is_some_and(|row| row.lease.valid()) {
                    return Err("retirer d’abord le plan actif".into());
                }
                let mut groups = BTreeMap::new();
                let selected = selected.0?;
                if !(1..=64).contains(&selected.len()) {
                    return Err("1 à 64 cues MIDI attendues".into());
                }
                for (key, (identity, token)) in selected {
                    let group = engine.midi_group_exact(key, identity, port)?;
                    if group.token() != token {
                        return Err("le groupe MIDI a changé".into());
                    }
                    groups.insert(key, (identity, group));
                }
                // Never retain an unbounded history of failed port numbers.
                self.0.retain(|_, row| row.lease.valid());
                if self.0.len() >= 8 || !lease.valid() {
                    return Err("sortie indisponible ou limite de huit atteinte".into());
                }
                self.0.insert(
                    port,
                    Active {
                        generation,
                        lease,
                        selected: groups,
                        queued: 0,
                        rejected: 0,
                    },
                );
            }
        }
        Ok(self.status(current, identified))
    }
}

fn decimal(s: &str) -> Result<u64, String> {
    s.parse::<u64>()
        .ok()
        .filter(|n| s == n.to_string())
        .ok_or_else(|| "entier décimal attendu".into())
}
fn positive(s: &str) -> Result<u64, String> {
    let n = decimal(s)?;
    if n == 0 {
        return Err("entier positif attendu".into());
    }
    Ok(n)
}
fn port(s: &str) -> Result<u16, String> {
    positive(s)?
        .try_into()
        .map_err(|_| "numéro de sortie hors limites".into())
}

fn prepare(control: &Control, fields: &[&str], current: u64) -> Result<Instruction, String> {
    match fields {
        ["MCLIVE", "STATUS", _] => Ok(Instruction::Status),
        ["MCLIVE", "OFF", _] => Ok(Instruction::Off(None)),
        ["MCLIVE", "OFF", _, p, g] => Ok(Instruction::Off(Some((port(p)?, positive(g)?)))),
        ["MCLIVE", "ARM", _, show, p, g, key, rows @ ..] if (1..=64).contains(&rows.len()) => {
            let revision = decimal(show)?;
            let port = port(p)?;
            let generation = positive(g)?;
            if current != revision || !control.output_matches(port, generation, key) {
                return Err("spectacle ou sortie modifiés, actualiser".into());
            }
            let mut selected = Selected::new();
            for row in rows {
                let mut parts = row.split('@');
                let address = location(parts.next().unwrap_or_default())?;
                let identity = positive(parts.next().unwrap_or_default())?;
                let token = parts.next().unwrap_or_default();
                if parts.next().is_some()
                    || !(6..=96).contains(&token.len())
                    || token.len() % 6 != 0
                    || !token.bytes().all(|b| b.is_ascii_hexdigit())
                    || selected.insert(address, (identity, token.into())).is_some()
                {
                    return Err("cue répétée ou messages MIDI invalides".into());
                }
            }
            let lease = control.lease(port, generation)?;
            Ok(Instruction::Arm {
                revision,
                port,
                generation,
                lease,
                selected: Selection(Ok(selected)),
            })
        }
        _ => Err("commande de plan MIDI incorrecte ou plus de 64 cues".into()),
    }
}

// The PLANS marker is explicit on each request. Missing or malformed
// fields, especially on OFF, must never become a broader command.
fn identified_plan(
    fields: &mut Vec<&str>,
    control: &Control,
    current: u64,
) -> Result<Instruction, String> {
    match fields.as_slice() {
        ["MCLIVE", "OFF", _, "PLANS", p, g, serial] => Ok(Instruction::OffPlan {
            port: port(p)?,
            generation: positive(g)?,
            serial: positive(serial)?,
        }),
        ["MCLIVE", "STATUS", _, "PLANS"] | ["MCLIVE", "ARM", _, "PLANS", ..] => {
            fields.remove(3);
            prepare(control, fields, current)
        }
        _ => Err("identifiant de plan MIDI incorrect".into()),
    }
}

impl Editor {
    pub(super) fn midi_cues(&mut self, line: &str) -> Reply {
        if line.len() > 9600 {
            return Err("MCLIVE #0 plan trop long".into());
        }
        // The capability belongs to STATUS only. Never strip a suffix
        // from a malformed OFF or accept an extra token on ARM.
        let read = line.split_ascii_whitespace().nth(1) == Some("STATUS");
        let (line, extended) = if read {
            lanterne::cue_number::read_version(line)
        } else {
            (line, false)
        };
        // Up to 64 rows plus eight fields, retain one extra token to
        // reject an overlong list instead of accepting its prefix.
        let mut fields: Vec<_> = line.split_ascii_whitespace().take(73).collect();
        let tag = decimal(fields.get(2).copied().unwrap_or_default())
            .map_err(|_| "MCLIVE #0 numéro de requête incorrect")?;
        let identified = fields.get(3) == Some(&"PLANS");
        let command = if identified {
            identified_plan(&mut fields, &self.midi, self.revision)
        } else {
            prepare(&self.midi, &fields, self.revision)
        };
        let result = command
            .and_then(|command| {
                // Only a fully parsed OFF can revoke. The editor owns port
                // assignments and cannot reassign the target until this reply.
                match &command {
                    Instruction::Off(target) => self.midi.revoke_cues(*target),
                    Instruction::OffPlan {
                        port,
                        generation,
                        serial,
                    } => self.midi.revoke_cue_plan(*port, *generation, *serial),
                    _ => {}
                }
                self.ask(if identified {
                    Request::MidiPlans(command)
                } else {
                    Request::MidiCue(command)
                })
            })
            .map_err(|why| format!("MCLIVE #{tag} {why}"))?;
        let reply = format!("MCLIVE {} #{tag} {result}", fields[1]);
        if read {
            lanterne::cue_number::numeric_view(extended, reply, "MCLIVE", tag)
        } else {
            Ok(reply)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{control::Live, midi_hub};
    use std::sync::mpsc::Receiver;
    use std::time::Duration;

    fn cmd(live: &mut Live, text: &str) -> String {
        live.apply(Request::Line(text.into()), 0).unwrap()
    }
    fn fixture() -> (Live, Control, Receiver<Vec<u8>>) {
        let (mut links, _) = midi_hub::start();
        let (generation, rx) = links.memory_output(7).unwrap();
        assert_eq!(generation, 1);
        let mut live = Live::default();
        for line in [
            "PATCH 1 1 1 DIM",
            "SELECT 1",
            "SET DIM 32768",
            "STORE 1 0",
            "STORE 2 0",
            "STORE 3 0",
            "CLEAR",
            "MCEDIT 7 MCSET 1:1 1 7 PC 1 0",
            "MCSET 1:1 2 7 NOTE 2 22 64",
            "MCSET 1:2 3 7 CC 16 119 127",
        ] {
            cmd(&mut live, line);
        }
        assert_eq!(live.revision, 10);
        (live, links, rx)
    }

    fn run(live: &mut Live, control: &Control, line: &str) -> Reply {
        let instr = prepare(
            control,
            &line.split_whitespace().collect::<Vec<_>>(),
            live.revision,
        )?;
        live.apply(Request::MidiCue(instr), 0)
    }
    fn go(live: &mut Live, n: u16, at: Instant) {
        cmd(live, &format!("GO 1:{n}"));
        let (seq, _) = live.engine.take_launch().unwrap();
        live.midi_cues.launch(&live.engine, seq, at);
    }

    const ARM: &str =
        "MCLIVE ARM 1 10 7 1 6D6F636B2D6F75742D37 1:1@1@C00000911640811600 1:2@2@BF777F";

    #[test]
    fn ports_read_leaves_the_midi_cue_armed_and_silent_until_go() {
        let (mut live, mut control, rx) = fixture();
        let armed = run(&mut live, &control, ARM).unwrap();
        for tag in 7_300_000_000_000_000_000_u64..7_300_000_000_000_000_032 {
            let query = format!("MCLIVE STATUS {tag}");
            assert_eq!(run(&mut live, &control, &query).unwrap(), armed);
            control.command(&format!("MIDI STATUS {tag}")).unwrap();
            assert!(matches!(
                rx.try_recv(),
                Err(std::sync::mpsc::TryRecvError::Empty)
            ));
        }
        go(&mut live, 1, Instant::now());
        assert_eq!(rx.try_recv().unwrap(), [0xc0, 0, 0x91, 22, 64, 0x81, 22, 0]);
        assert!(rx.try_recv().is_err());
    }

    #[test]
    fn reviewed_program_note_off_and_cc_follow_only_selected_cues() {
        let (mut live, control, rx) = fixture();
        go(&mut live, 1, Instant::now());
        assert!(rx.try_recv().is_err());
        let armed = run(&mut live, &control, ARM).unwrap();
        assert_eq!(armed, "revision=10 total=1 7@1@1@0@0@1:1,1:2");
        assert!(rx.try_recv().is_err());
        assert!(run(&mut live, &control, ARM).is_err());
        go(&mut live, 3, Instant::now());
        go(&mut live, 1, Instant::now());
        assert_eq!(rx.try_recv().unwrap(), [0xc0, 0, 0x91, 22, 64, 0x81, 22, 0]);
        go(&mut live, 2, Instant::now());
        assert_eq!(rx.try_recv().unwrap(), [0xbf, 119, 127]);
        go(&mut live, 2, Instant::now() - Duration::from_millis(120));
        assert!(rx.try_recv().is_err());
        assert!(run(&mut live, &control, "MCLIVE STATUS 2")
            .unwrap()
            .contains("7@1@1@2@1@"));
        assert!(run(&mut live, &control, "MCLIVE OFF 1 7 4").is_err());
        assert!(run(&mut live, &control, "MCLIVE OFF 1 7 1")
            .unwrap()
            .ends_with("total=0"));
        go(&mut live, 1, Instant::now());
        assert!(rx.try_recv().is_err());
        run(&mut live, &control, ARM).unwrap();
        cmd(&mut live, "STOP ALL");
        assert!(live.midi_cues.0.is_empty());
    }

    #[test]
    fn timecode_coalesces_crossed_markers_and_does_not_replay_on_pause() {
        let (mut live, control, rx) = fixture();
        for line in ["TC ADD 100 1:1", "TC ADD 200 1:2", "TC ADD 350 1:1"] {
            cmd(&mut live, line);
        }
        run(&mut live, &control, &ARM.replace(" 10 7 ", " 13 7 ")).unwrap();
        cmd(&mut live, "TC PLAY");
        let drive = |l: &mut Live, ms| {
            l.engine.drive_with(ms, |engine, sid, _, _| {
                l.midi_cues.launch(engine, sid, Instant::now());
            })
        };
        drive(&mut live, 270);
        assert_eq!(rx.try_recv().unwrap(), [0xbf, 119, 127]);
        drive(&mut live, 345);
        assert!(rx.try_recv().is_err());
        drive(&mut live, 350);
        assert_eq!(rx.try_recv().unwrap(), [0xc0, 0, 0x91, 22, 64, 0x81, 22, 0]);
        live.apply(Request::Line("TC PAUSE".into()), 351).unwrap();
        drive(&mut live, 500);
        drive(&mut live, 1000);
        assert!(rx.try_recv().is_err());
    }

    #[test]
    fn incomplete_or_reused_destinations_are_rejected_as_one_unit() {
        let (mut live, mut control, rx) = fixture();
        for invalid in [
            ARM.replace(" 10 ", " 11 "),
            ARM.replace(" 7 1 ", " 7 2 "),
            ARM.replace("6D6F", "6D7F"),
            ARM.replace("1:2@2", "1:1@2"),
            ARM.replace("1:2@2", "1:2@3"),
            ARM.replace("BF777F", "BF777E"),
            ARM.replace("BF777F", "BF777F@"),
            ARM.replace("C00000911640811600", "C00000"),
            ARM.replace("1:2@2", "1:3@3"),
            format!("{ARM} 1:2@2@BF777F"),
        ] {
            assert!(run(&mut live, &control, &invalid).is_err(), "{invalid}");
            assert!(live.midi_cues.0.is_empty());
        }
        run(&mut live, &control, ARM).unwrap();
        control.command("MIDI OFF OUT 7 1").unwrap();
        let (generation, replacement) = control.memory_output(7).unwrap();
        assert_eq!(generation, 2);
        go(&mut live, 1, Instant::now());
        assert!(rx.try_recv().is_err());
        assert!(replacement.try_recv().is_err());
        assert!(run(&mut live, &control, ARM).is_err());
        run(&mut live, &control, &ARM.replace(" 7 1 ", " 7 2 ")).unwrap();
        go(&mut live, 2, Instant::now());
        assert_eq!(replacement.try_recv().unwrap(), [0xbf, 119, 127]);
        cmd(&mut live, "MCEDIT 10 MCSET 1:2 3 7 CC 16 119 125");
        assert!(live.midi_cues.0.is_empty());
        go(&mut live, 2, Instant::now());
        assert!(replacement.try_recv().is_err());
        assert!(run(&mut live, &control, &ARM.replace(" 10 7 1 ", " 11 7 2 ")).is_err());
    }

    // The caller controls when the render loop handles the request. This
    // creates a deterministic in-flight launch without using a clock thread.
    fn last_batch(
        live: &mut Live,
        midi: Control,
        action: &'static str,
        cue: u16,
    ) -> (Control, Reply) {
        use super::super::{Channel, Ports};
        use std::{sync::mpsc, thread};
        let (sender, commands): (Channel, _) = mpsc::sync_channel(1);
        let clock = crate::cadence::Pacer::new();
        let (bridge, _outlet) = crate::bridge::start();
        let (network, _ports) = crate::net_dmx::start();
        let (sockets, _channels) = crate::telemetry::start();
        let mut editor = Editor::new(
            sender,
            clock.wake(),
            Default::default(),
            Default::default(),
            Ports {
                bridge,
                midi,
                network,
                sockets,
            },
        );
        editor.revision = live.revision;
        let actor = thread::spawn(move || {
            if action.starts_with("MCLIVE OFF") {
                for bad in [
                    "MCLIVE OFF 4 7 3 EXTRA",
                    "MCLIVE OFF 4 7 0",
                    "MCLIVE OFF 04 7 3",
                    "MCLIVE OFF 4 7",
                    "MCLIVE OFF 4 7 03",
                    "MCLIVE OFF 4 7 18446744073709551616",
                    "MCLIVE OFF 4 0 3",
                    "MCLIVE OFF 4 65536 3",
                    "MCLIVE OFF 4 PLANS",
                    "MCLIVE OFF 4 PLANS 7 1",
                    "MCLIVE OFF 4 PLANS 7 1 1 CUES3",
                    "MCLIVE OFF 4 PLANS 7 1 0",
                    "MCLIVE OFF 4 PLANS 7 1 01",
                    "MCLIVE OFF 4 PLANS 7 1 18446744073709551616",
                    "MCLIVE OFF 4 PLANS 7 1 1 EXTRA",
                    "MCLIVE OFF 4 PLANS 7 1 1 PLANS",
                    "MCLIVE OFF 4 7 1 PLANS 1",
                ] {
                    assert!(editor.process(bad).is_err(), "{bad}");
                }
            }
            let result = if action == "detach" {
                editor.disconnect();
                Ok("detach".to_owned())
            } else {
                editor.process(action)
            };
            (editor.midi, result)
        });
        let (request, reply) = commands.recv_timeout(Duration::from_secs(2)).unwrap();
        drop(commands);
        match &request {
            Request::Line(line) => assert_eq!(
                line,
                if action == "detach" {
                    "RELEASE"
                } else {
                    action
                }
            ),
            Request::MidiCue(Instruction::Off(_))
            | Request::MidiPlans(Instruction::OffPlan { .. }) => {
                assert!(action.starts_with("MCLIVE OFF "))
            }
            Request::MidiPlans(Instruction::Status) => {
                assert!(action.starts_with("MCLIVE STATUS "))
            }
            Request::MidiPlans(Instruction::Arm { .. }) => {
                assert!(action.starts_with("MCLIVE ARM "))
            }
            _ => panic!("unexpected request"),
        }
        go(live, cue, Instant::now());
        reply.send((live.apply(request, 1), None)).unwrap();
        actor.join().unwrap()
    }

    #[test]
    fn operator_release_and_detach_revoke_before_awaiting_a_render_turn() {
        use std::sync::mpsc;
        for action in ["RELEASE", "STOP ALL", "detach"] {
            let (mut live, midi, rx) = fixture();
            run(&mut live, &midi, ARM).unwrap();
            let (mut midi, reply) = last_batch(&mut live, midi, action, 1);
            assert_eq!(reply.unwrap(), action);
            let late = rx.try_recv();
            assert!(late.is_err(), "{action} still handed off {late:?}");
            assert!(live.midi_cues.0.is_empty());
            assert_eq!(live.revision, 10);
            go(&mut live, 2, Instant::now());
            if action == "detach" {
                assert_eq!(rx.try_recv(), Err(mpsc::TryRecvError::Disconnected));
                let (generation, fresh) = midi.memory_output(7).unwrap();
                assert_eq!(generation, 2);
                assert!(run(&mut live, &midi, ARM).is_err());
                go(&mut live, 1, Instant::now());
                assert_eq!(fresh.try_recv(), Err(mpsc::TryRecvError::Empty));
            } else {
                assert_eq!(rx.try_recv(), Err(mpsc::TryRecvError::Empty));
                run(&mut live, &midi, ARM).unwrap();
                go(&mut live, 2, Instant::now());
                assert_eq!(rx.try_recv().unwrap(), [0xbf, 119, 127]);
            }
        }
    }

    #[test]
    fn arm_receipt_names_the_live_grant_and_legacy_status_stays_unchanged() {
        let (mut live, midi, rx) = fixture();
        let (midi, armed) = last_batch(
            &mut live,
            midi,
            "MCLIVE ARM 21 PLANS 10 7 1 6D6F636B2D6F75742D37 1:1@1@C00000911640811600 1:2@2@BF777F",
            2,
        );
        assert_eq!(
            armed.unwrap(),
            "MCLIVE ARM #21 revision=10 total=1 plans=1 7@1@1@0@0@1@1:1,1:2"
        );
        assert!(rx.try_recv().is_err());
        assert_eq!(
            run(&mut live, &midi, "MCLIVE STATUS 22").unwrap(),
            "revision=10 total=1 7@1@1@0@0@1:1,1:2"
        );
        let (midi, stale) = last_batch(&mut live, midi, "MCLIVE OFF 23 PLANS 7 2 1", 2);
        assert!(stale.is_err());
        assert_eq!(rx.try_recv().unwrap(), [0xbf, 119, 127]);
        let (midi, absent) = last_batch(&mut live, midi, "MCLIVE OFF 24 PLANS 8 1 1", 2);
        assert!(absent.is_err());
        assert_eq!(rx.try_recv().unwrap(), [0xbf, 119, 127]);
        let (_midi, stopped) = last_batch(&mut live, midi, "MCLIVE OFF 25 PLANS 7 1 1", 2);
        assert_eq!(
            stopped.unwrap(),
            "MCLIVE OFF #25 revision=10 total=0 plans=1"
        );
        assert!(rx.try_recv().is_err());
        assert_eq!(live.revision, 10);
    }

    #[test]
    fn identified_off_is_bound_to_all_three_fields_before_the_grant_is_revoked() {
        let (mut live, mut midi, rx) = fixture();
        let (_, second) = midi.memory_output(8).unwrap();
        cmd(&mut live, "MCEDIT 10 MCSET 1:2 4 8 PC 4 10");
        run(&mut live, &midi, &ARM.replace(" 10 7 ", " 11 7 ")).unwrap();
        run(
            &mut live,
            &midi,
            "MCLIVE ARM 2 11 8 2 6D6F636B2D6F75742D38 1:2@2@C30A00",
        )
        .unwrap();
        for (request, success, first, other) in [
            ("MCLIVE OFF 31 PLANS 8 1 1", false, true, true),
            ("MCLIVE OFF 32 PLANS 7 1 2", false, true, true),
            ("MCLIVE OFF 33 PLANS 8 2 1", true, true, false),
            ("MCLIVE OFF 34 PLANS 8 2 1", false, true, false),
            ("MCLIVE OFF 35", true, false, false),
        ] {
            let (next, reply) = last_batch(&mut live, midi, request, 2);
            midi = next;
            assert_eq!(reply.is_ok(), success, "{request} {reply:?}");
            assert_eq!(rx.try_recv().ok(), first.then_some(vec![0xbf, 119, 127]));
            assert_eq!(second.try_recv().ok(), other.then_some(vec![0xc3, 10]));
        }
    }

    #[test]
    fn a_second_identical_plan_has_a_different_cutoff_target() {
        let (mut live, midi, rx) = fixture();
        let first = run(&mut live, &midi, ARM).unwrap();
        run(&mut live, &midi, "MCLIVE OFF 10 7 1").unwrap();
        let next = run(&mut live, &midi, ARM).unwrap();
        assert_eq!(first, next, "legacy status stays compatible");
        // A click started on the first plan, but reaches the editor only
        // when a second plan owns the same output opening.
        let (midi, reply) = last_batch(&mut live, midi, "MCLIVE OFF 11 PLANS 7 1 1", 2);
        assert!(
            reply.is_err(),
            "old click removed a different plan: {reply:?}"
        );
        assert_eq!(rx.try_recv().unwrap(), [0xbf, 119, 127]);
        assert!(midi.output_matches(7, 1, "6D6F636B2D6F75742D37"));
        assert_eq!(live.midi_cues.0.len(), 1);
        // A new status still sees the second plan and its first launch.
        let (midi, reply) = last_batch(&mut live, midi, "MCLIVE STATUS 12 PLANS CUES3", 3);
        assert_eq!(
            reply.unwrap(),
            "MCLIVE STATUS #12 revision=10 total=1 plans=1 7@1@1@1@0@2@1:1,1:2"
        );
        let (_midi, reply) = last_batch(&mut live, midi, "MCLIVE OFF 13 PLANS 7 1 2", 2);
        assert_eq!(reply.unwrap(), "MCLIVE OFF #13 revision=10 total=0 plans=1");
        assert!(rx.try_recv().is_err(), "stop must beat the render turn");
        assert!(live.midi_cues.0.is_empty());
    }

    #[test]
    fn pending_live_off_cancels_only_the_selected_generation() {
        let (mut live, mut midi, old) = fixture();
        let (_, other) = midi.memory_output(8).unwrap();
        midi.command("MIDI OFF OUT 7 1").unwrap();
        let (generation, fresh) = midi.memory_output(7).unwrap();
        assert_eq!(generation, 3);
        cmd(&mut live, "MCEDIT 10 MCSET 1:2 4 8 PC 4 10");
        run(&mut live, &midi, &ARM.replace(" 10 7 1 ", " 11 7 3 ")).unwrap();
        run(
            &mut live,
            &midi,
            "MCLIVE ARM 2 11 8 2 6D6F636B2D6F75742D38 1:2@2@C30A00",
        )
        .unwrap();
        for (command, success, want_fresh, want_other) in [
            ("MCLIVE OFF 4 7 1", false, true, true),
            ("MCLIVE OFF 5 9 3", false, true, true),
            ("MCLIVE OFF 6 7 3", true, false, true),
            ("MCLIVE OFF 7", true, false, false),
        ] {
            let (next, response) = last_batch(&mut live, midi, command, 2);
            midi = next;
            assert_eq!(response.is_ok(), success, "{command} {response:?}");
            assert_eq!(
                fresh.try_recv().ok(),
                want_fresh.then_some(vec![0xbf, 119, 127]),
                "{command}"
            );
            assert_eq!(
                other.try_recv().ok(),
                want_other.then_some(vec![0xc3, 10]),
                "{command}"
            );
            assert_eq!(
                live.midi_cues.0.len(),
                usize::from(want_fresh) + usize::from(want_other)
            );
            assert!(old.try_recv().is_err());
        }
        assert_eq!(live.revision, 11);
        assert!(midi.output_matches(7, 3, "6D6F636B2D6F75742D37"));
        assert!(midi.output_matches(8, 2, "6D6F636B2D6F75742D38"));
    }

    #[test]
    fn changed_show_or_port_between_editor_and_render_cannot_rearm_an_old_plan() {
        let (mut live, mut control, original) = fixture();
        let instruction = |line: &str, ctl: &Control, revision| {
            prepare(ctl, &line.split_whitespace().collect::<Vec<_>>(), revision).unwrap()
        };
        let stale = instruction(ARM, &control, 10);
        cmd(&mut live, "REMOTE BIND 1 42 NOTE 1 60 GO 1:1");
        assert!(live.apply(Request::MidiCue(stale), 0).is_err());
        let arm = ARM.replace(" 10 7 ", " 11 7 ");
        let pending = instruction(&arm, &control, 11);
        control.command("MIDI OFF OUT 7 1").unwrap();
        let (generation, replacement) = control.memory_output(7).unwrap();
        assert_eq!(generation, 2);
        let fresh = arm.replace(" 7 1 ", " 7 2 ");
        run(&mut live, &control, &fresh).unwrap();
        assert!(live.apply(Request::MidiCue(pending), 0).is_err());
        assert!(run(&mut live, &control, "MCLIVE OFF 3 7 1").is_err());
        assert!(control.command("MIDI OFF OUT 7 1").is_err());
        assert!(original.try_recv().is_err());
        let remote = |l: &mut Live, bytes: &[u8]| {
            l.engine.midi_input(42, bytes, 0).unwrap();
            if let Some((sid, _)) = l.engine.take_launch() {
                l.midi_cues.launch(&l.engine, sid, Instant::now());
            }
        };
        remote(&mut live, &[0x90, 60, 127]);
        let pair = [0xc0, 0, 0x91, 22, 64, 0x81, 22, 0];
        assert_eq!(replacement.try_recv().unwrap(), pair);
        control.command("MIDI OFF OUT 7 2").unwrap();
        let (_, third) = control.memory_output(7).unwrap();
        run(&mut live, &control, &fresh.replace(" 7 2 ", " 7 3 ")).unwrap();
        remote(&mut live, &[0x90, 60, 64]);
        remote(&mut live, &[0x90, 60, 0]);
        assert!(third.try_recv().is_err());
        remote(&mut live, &[0x90, 60, 1]);
        assert_eq!(third.try_recv().unwrap(), pair);
        assert!(third.try_recv().is_err());
    }

    #[test]
    fn invalid_second_plan_and_broken_wire_leave_the_other_port_intact() {
        let (mut live, mut control, good) = fixture();
        let (_, other) = control.memory_output(8).unwrap();
        cmd(&mut live, "MCEDIT 10 MCSET 1:2 4 8 PC 4 10");
        run(&mut live, &control, &ARM.replace(" 10 7 ", " 11 7 ")).unwrap();
        let second = "MCLIVE ARM 2 11 8 2 6D6F636B2D6F75742D38 1:2@2@C30A00";
        for invalid in [
            second.replace("2D38", "2D37"),
            second.replace(" 11 ", " 10 "),
            second.replace(" 8 2 ", " 8 1 "),
            second.replace("C30A00", "C30B00"),
        ] {
            assert!(run(&mut live, &control, &invalid).is_err());
            assert_eq!(
                run(&mut live, &control, "MCLIVE STATUS 9").unwrap(),
                "revision=11 total=1 7@1@1@0@0@1:1,1:2"
            );
        }
        run(&mut live, &control, second).unwrap();
        assert!(other.try_recv().is_err());
        go(&mut live, 2, Instant::now());
        assert_eq!(good.try_recv().unwrap(), [0xbf, 119, 127]);
        assert_eq!(other.try_recv().unwrap(), [0xc3, 10]);
        drop(other);
        go(&mut live, 2, Instant::now());
        assert_eq!(good.try_recv().unwrap(), [0xbf, 119, 127]);
        assert_eq!(
            run(&mut live, &control, "MCLIVE STATUS 10").unwrap(),
            "revision=11 total=2 7@1@1@2@0@1:1,1:2 8@2@0@1@1@1:2"
        );
        run(&mut live, &control, "MCLIVE OFF 12 8 2").unwrap();
        go(&mut live, 2, Instant::now());
        assert_eq!(good.try_recv().unwrap(), [0xbf, 119, 127]);
        assert!(good.try_recv().is_err());
    }

    #[test]
    fn replacement_and_release_forget_approvals_but_views_do_not() {
        let (mut live, control, rx) = fixture();
        run(&mut live, &control, ARM).unwrap();
        assert!(cmd(&mut live, "MCVIEW 1:1 1").ends_with("revision=10"));
        assert!(live
            .apply(Request::Line("MCEDIT 9 MCDROP 1:1 2".into()), 0)
            .is_err());
        go(&mut live, 1, Instant::now());
        assert!(rx.try_recv().is_ok());
        cmd(&mut live, "RELEASE");
        assert!(live.midi_cues.0.is_empty());
        run(&mut live, &control, ARM).unwrap();
        let (retire, _old) = std::sync::mpsc::sync_channel(1);
        live.apply(
            Request::Replace {
                revision: 10,
                next: Box::default(),
                keep: true,
                retire,
            },
            0,
        )
        .unwrap();
        assert!(live.midi_cues.0.is_empty());
    }

    #[test]
    fn remap_rechecks_both_plans_and_the_revision_without_a_launch() {
        use crate::control::midi_remap::Operation;
        use std::sync::mpsc::sync_channel;
        let (mut live, mut control, first) = fixture();
        let (_, second) = control.memory_output(8).unwrap();
        cmd(&mut live, "MCSET 1:1 4 8 PC 4 10");
        let inspect = |live: &mut Live| {
            live.apply(Request::MidiRemap(Operation::Inspect(11, [7, 8])), 0)
                .unwrap()
        };
        let prepare = |live: &Live| {
            live.engine
                .prepare_midi_remap(&["7", "NOTE", "2", "22", "8", "16", "127", "1:1"])
                .unwrap()
                .batch
                .unwrap()
        };
        let commit = |live: &mut Live, revision, batch| {
            let (tx, rx) = sync_channel(1);
            let result = live.apply(
                Request::MidiRemap(Operation::Install(revision, batch, tx)),
                0,
            );
            assert!(rx.try_recv().is_ok());
            result
        };
        assert_eq!(inspect(&mut live), "IDLE");
        let original = cmd(&mut live, "MCVIEW 1:1 22");
        for arm in [
            &ARM.replace(" 10 7 1 ", " 11 7 1 "),
            "MCLIVE ARM 2 11 8 2 6D6F636B2D6F75742D38 1:1@1@C30A00",
        ] {
            let prepared = prepare(&live);
            let status = run(&mut live, &control, arm).unwrap();
            assert_eq!(inspect(&mut live), "ARMED");
            assert!(commit(&mut live, 11, prepared).is_err());
            assert_eq!(run(&mut live, &control, "MCLIVE STATUS 3").unwrap(), status);
            assert_eq!(cmd(&mut live, "MCVIEW 1:1 22"), original);
            run(&mut live, &control, "MCLIVE OFF 4").unwrap();
        }
        let stale = prepare(&live);
        assert!(commit(&mut live, 10, stale).is_err());
        assert_eq!(cmd(&mut live, "MCVIEW 1:1 22"), original);
        go(&mut live, 1, Instant::now());
        let batch = prepare(&live);
        commit(&mut live, 11, batch).unwrap();
        assert_eq!(live.revision, 12);
        assert_eq!(live.engine.active_midi_cue(1), Some((1, 1)));
        assert!(live.engine.take_launch().is_none());
        assert_eq!(
            run(&mut live, &control, "MCLIVE STATUS 5").unwrap(),
            "revision=12 total=0"
        );
        go(&mut live, 1, Instant::now());
        assert!(first.try_recv().is_err() && second.try_recv().is_err());
        assert!(run(&mut live, &control, &ARM.replace(" 10 7 1 ", " 12 7 1 ")).is_err());
        run(
            &mut live,
            &control,
            "MCLIVE ARM 6 12 8 2 6D6F636B2D6F75742D38 1:1@1@9F7F408F7F00C30A00",
        )
        .unwrap();
        assert!(second.try_recv().is_err());
        go(&mut live, 1, Instant::now());
        assert_eq!(
            second.try_recv().unwrap(),
            [0x9f, 127, 64, 0x8f, 127, 0, 0xc3, 10]
        );
        assert!(first.try_recv().is_err());
    }
}

#[test]
fn fractional_midi_grant_never_matches_the_adjacent_integer() {
    let (mut ports, _) = crate::midi_hub::start();
    let (_, rx) = ports.memory_output(7).unwrap();
    let mut engine = Engine::default();
    for line in [
        "PATCH 1 1 1 DIM",
        "SELECT 1",
        "SET DIM 65535",
        "STORE 1:1 0",
        "STORE 1:1.001 0",
        "STORE 1:1.01 0",
        "CLEAR",
        "MCSET 1:1.001 1 7 CC 16 119 127",
    ] {
        engine.apply(line, 0).unwrap();
    }
    let mut active = Mixer::default();
    let arm = "MCLIVE ARM 1 8 7 1 6D6F636B2D6F75742D37 1:1.001@2@BF777F";
    let request = |line: &str| {
        prepare(
            &ports,
            &line.split_ascii_whitespace().collect::<Vec<_>>(),
            8,
        )
    };
    assert!(request(&arm.replace("1.001", "1.0010")).is_err());
    let reply = active
        .apply(request(arm).unwrap(), &engine, 8, false)
        .unwrap();
    assert!(reply.ends_with("@1:1.001"));
    let numbered = active.status(8, true);
    assert!(numbered.ends_with("@1@1:1.001"));
    assert!(lanterne::cue_number::numeric_view(false, numbered.clone(), "MCLIVE", 5).is_err());
    assert_eq!(
        lanterne::cue_number::numeric_view(true, numbered.clone(), "MCLIVE", 6).unwrap(),
        numbered
    );
    assert!(lanterne::cue_number::numeric_view(false, reply, "MCLIVE", 4).is_err());
    for n in ["1", "1.01", "1.001"] {
        engine.apply(&format!("GO 1:{n}"), 0).unwrap();
        active.launch(&engine, 1, Instant::now());
        if n == "1.001" {
            assert_eq!(rx.try_recv().unwrap(), [0xbf, 119, 127]);
        }
        assert!(rx.try_recv().is_err());
    }
}
