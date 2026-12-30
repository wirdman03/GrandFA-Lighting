//! The operator selects an entry in a short-lived system inventory. Paths,
//! activation and device state are never part of the show or the journal.
use super::{sheet_tag, Editor, Reply, Request};
use crate::serial::link::{devices, Action, Slot};
use std::{
    fmt::Write,
    sync::mpsc,
    time::{Duration, Instant},
};

mod discovery;

const VALIDITY: Duration = Duration::from_secs(60);
#[derive(Default)]
pub(super) struct Link {
    survey: Option<discovery::Survey>,
    preflight: crate::serial::link::Preflight,
    generation: u64,
    scan: Option<(Instant, Vec<devices::Candidate>)>,
    selected: Option<String>,
}
fn hex(s: &str) -> String {
    let mut result = String::with_capacity(2 * s.len());
    for b in s.as_bytes() {
        let _ = write!(result, "{b:02X}");
    }
    result
}
impl Link {
    pub(super) fn invalidate(&mut self) {
        if let Some(survey) = &self.survey {
            survey.cancel();
        }
        self.scan = None;
        self.generation = self.generation.saturating_add(1);
    }
    fn check(&self, g: &str) -> Result<(), String> {
        if self.generation == u64::MAX || g != self.generation.to_string() {
            return Err("état USB modifié, relire".into());
        }
        Ok(())
    }
    fn ports(&self) -> &[devices::Candidate] {
        self.scan
            .as_ref()
            .filter(|(t, _)| t.elapsed() < VALIDITY)
            .map_or(&[], |(_, list)| list.as_slice())
    }
    fn consume(&mut self, index: &str) -> Result<devices::Candidate, String> {
        let candidate = index
            .parse::<usize>()
            .ok()
            .filter(|n| n.to_string() == index)
            .and_then(|n| n.checked_sub(1))
            .and_then(|i| self.ports().get(i))
            .cloned();
        self.invalidate();
        candidate.ok_or("choix USB absent ou expiré, rechercher à nouveau".into())
    }
    fn description(&self, rev: u64) -> String {
        let selected = self.selected.as_deref().unwrap_or("-");
        let ports = self.ports();
        let names = if ports.is_empty() {
            "-".into()
        } else {
            ports
                .iter()
                .map(|c| hex(&c.name))
                .collect::<Vec<_>>()
                .join(",")
        };
        format!(
            "generation={} revision={rev} device={selected} ports={names}",
            self.generation
        )
    }
}

fn driver_error(err: std::io::Error) -> String {
    use std::io::ErrorKind;
    match err.kind() {
        ErrorKind::WouldBlock | ErrorKind::ResourceBusy => {
            "port occupé, fermer les autres logiciels DMX puis rechercher les ports"
        }
        ErrorKind::PermissionDenied => "port occupé ou accès refusé",
        ErrorKind::NotFound => "port absent, renouveler la recherche",
        _ => "port indisponible ou remplacé, vérifier le branchement puis rechercher les ports",
    }
    .into()
}
impl Editor {
    pub(crate) fn configure_usb(&mut self, port: &Slot) {
        self.usb.preflight = port.preflight();
    }
    pub(super) fn check_usb(&self) -> Result<(), String> {
        self.usb.ensure_idle()?;
        if let Err(error) = self.usb.preflight.check() {
            // A second arm request may arrive with a mapping still live.
            // Ask the render worker to release it before reporting the fault.
            self.usb_query("USB OFF".into())
                .map_err(|_| format!("{error}, désarmement non confirmé"))?;
            return Err(error);
        }
        Ok(())
    }
    fn usb_query(&self, line: String) -> Reply {
        self.ask(Request::UsbLink(Action::Control(line)))
    }
    // This short, bounded wait runs in the editor. The render thread continues
    // normally, with a private overlay on the selected USB Pro only. Neither
    // a dropped receipt nor a write error can resume the preceding look.
    fn usb_dark(&mut self, generation: &str) -> Reply {
        self.managed()?;
        self.usb.check(generation)?;
        let status = self.usb_query("USB STATUS".into())?;
        if !["OUT", "LAB"]
            .iter()
            .any(|mode| status.starts_with(&format!("USB STATUS mode={mode} armed=true ")))
        {
            return Err("choisir une sortie USB Pro armée ou sa simulation".into());
        }
        self.usb.invalidate();
        let (notify, received) = mpsc::sync_channel(1);
        let result = self
            .usb
            .preflight
            .check()
            .and_then(|()| self.ask(Request::UsbLink(Action::Dark(notify))))
            .and_then(|_| {
                received
                    .recv_timeout(Duration::from_millis(200))
                    .map_err(|_| "remise des niveaux non confirmée".to_string())
            });
        let cut = self
            .usb_query("USB OFF".into())
            .map_err(|_| "noir et désarmement USB non confirmés, vérifier la liaison")?;
        if !cut.split_ascii_whitespace().any(|v| v == "armed=false") {
            return Err("désarmement USB non confirmé, vérifier la liaison".into());
        }
        result.map_err(|why| format!("USB désarmé, noir non confirmé · {why}"))?;
        if !cut.split_ascii_whitespace().any(|v| v == "fault=-") {
            return Err("USB désarmé en défaut, noir non confirmé".into());
        }
        Ok(cut)
    }

    fn usb_last(&self, generation: &str, timed: bool) -> Reply {
        self.usb.check(generation)?;
        self.managed()?;
        let (send, receive) = mpsc::sync_channel(1);
        self.ask(Request::UsbLink(Action::Last(send)))?;
        let frame = receive
            .try_recv()
            .map_err(|_| "lecture USB non confirmée")?;
        Ok(crate::serial::sample_line(
            "LAST",
            frame.universe,
            frame.sent,
            &frame.packet,
            frame.completed_at,
            timed,
        ))
    }
    fn usb_replace(&mut self, next: Box<Slot>, name: Option<String>) -> Reply {
        let (send, receive) = mpsc::sync_channel(1);
        let preflight = next.preflight();
        self.ask(Request::UsbLink(Action::Change(next, send)))?;
        self.usb.preflight = preflight;
        self.usb.selected = name;
        // A worker may have a serial operation in progress when retired.
        // Its shutdown and restoration always happen on the editor thread.
        let mut old = receive.recv().map_err(|_| "fermeture USB non confirmée")?;
        old.shutdown()
            .map_err(|_| "port fermé, restauration série non confirmée")?;
        drop(old);
        self.usb_query("USB STATUS".into())
    }
    pub(super) fn retire_usb(&mut self) {
        self.usb.invalidate();
        // Retire the survey before restoring the terminal and dropping its last handle.
        self.usb.survey.take();
        if self.usb.selected.is_some() {
            let _ = self.usb_replace(Box::default(), None);
        }
    }
    fn usb_empty(&self) -> Result<(), String> {
        if self.usb.selected.is_some()
            || !self
                .usb_query("USB STATUS".into())?
                .starts_with("USB STATUS mode=NONE armed=false ")
        {
            return Err("fermer d’abord la liaison USB".into());
        }
        Ok(())
    }
    fn managed(&self) -> Result<(), String> {
        self.usb
            .selected
            .as_ref()
            .ok_or("choisir une interface USB")?;
        Ok(())
    }
    pub(super) fn idle_usb(&self) -> Result<(), String> {
        self.usb.ensure_idle()?;
        let report = self.usb_query("USB STATUS".into())?;
        if !report
            .split_whitespace()
            .any(|field| field == "armed=false")
        {
            return Err("Désarmer l’USB avant de modifier le patch.".into());
        }
        Ok(())
    }
    pub(super) fn usb_dimmer(&self, args: &str) -> Reply {
        self.usb.ensure_idle()?;
        let (generation, target) = args.split_once(' ').ok_or("univers USB attendu")?;
        self.usb.check(generation)?;
        if self.revision != 0 {
            return Err("test réservé à un spectacle neuf".into());
        }
        let u = target
            .parse::<u16>()
            .ok()
            .filter(|u| (1..=32768).contains(u) && u.to_string() == target)
            .ok_or("univers USB invalide")?;
        self.managed()?;
        let report = self.usb_query("USB STATUS".into())?;
        if !["OUT", "RAW", "LAB", "LABRAW"]
            .iter()
            .any(|mode| report.starts_with(&format!("USB STATUS mode={mode} armed=false ")))
            || !report.split_whitespace().any(|part| part == "fault=-")
        {
            return Err("choisir une sortie USB désarmée et sans défaut".into());
        }
        Ok(format!("PATCHSET 1:{u}:1:DIM"))
    }

    fn usb_action(&mut self, args: &[&str]) -> Reply {
        if !matches!(args, ["STATUS"] | ["OFF"]) {
            self.usb.ensure_idle()?;
        }
        match args {
            ["STATUS"] => self.usb_query("USB STATUS".into()),
            ["SCAN"] => {
                self.usb_empty()?;
                self.usb.invalidate();
                let ports = devices::list().map_err(|err| match err.kind() {
                    std::io::ErrorKind::InvalidData => {
                        "liste de ports ambiguë ou trop longue, vérifier les branchements"
                    }
                    _ => "inventaire série incomplet, vérifier les accès et relancer la recherche",
                })?;
                self.usb.scan = Some((Instant::now(), ports));
                self.usb_query("USB STATUS".into())
            }
            ["LAB", g, "RAW"] => {
                self.usb.check(g)?;
                self.usb_empty()?;
                self.usb.invalidate();
                self.usb_replace(
                    Slot::simulated_direct().map_err(driver_error)?,
                    Some("LABRAW".into()),
                )
            }
            ["LAB", g] => {
                self.usb.check(g)?;
                self.usb_empty()?;
                self.usb.invalidate();
                self.usb_replace(Slot::simulated(), Some("LAB".into()))
            }
            ["OPEN", g, i, direction @ ("IN" | "OUT" | "RAW")] => {
                self.usb.check(g)?;
                self.usb_empty()?;
                let candidate = self.usb.consume(i)?;
                let name = hex(&candidate.name);
                let port = if *direction == "RAW" {
                    devices::direct(candidate).map_err(|e| match e.kind() {
                        std::io::ErrorKind::PermissionDenied
                        | std::io::ErrorKind::WouldBlock
                        | std::io::ErrorKind::ResourceBusy
                        | std::io::ErrorKind::NotFound => driver_error(e),
                        _ => "port direct indisponible, vérifier le pilote, le débit 250 000 et le mode 8N2".into(),
                    })?
                } else {
                    devices::connect(candidate, *direction == "IN").map_err(driver_error)?
                };
                self.usb_replace(port, Some(name))
            }
            ["CLOSE", g] => {
                self.managed()?;
                self.usb.check(g)?;
                self.usb.invalidate();
                self.usb_replace(Box::default(), None)
            }
            ["DARK", g] => self.usb_dark(g),
            ["OFF"] => {
                self.usb.invalidate();
                self.usb_query("USB OFF".into())
            }
            ["ARM", g, r, rest @ ..] => {
                self.managed()?;
                self.usb.check(g)?;
                if *r != self.revision.to_string() {
                    return Err("spectacle modifié, relire".into());
                }
                if !matches!(rest,["OUT" | "RAW",u] if sheet_tag(u))
                    && !matches!(rest,["IN",s,u] if sheet_tag(s) && sheet_tag(u))
                {
                    return Err("sens, source ou univers USB invalide".into());
                }
                self.usb.invalidate();
                self.check_usb()?;
                self.usb_query(format!("USB ARM {}", rest.join(" ")))
            }
            ["SAMPLE", g] if matches!(self.usb.selected.as_deref(), Some("LAB" | "LABRAW")) => {
                self.usb.check(g)?;
                self.usb_query("USB SAMPLE".into())
            }
            ["SAMPLE", g, "AGE"]
                if matches!(self.usb.selected.as_deref(), Some("LAB" | "LABRAW")) =>
            {
                self.usb.check(g)?;
                self.usb_query("USB SAMPLE AGE".into())
            }
            ["LAST", g] => self.usb_last(g, false),
            ["LAST", g, "AGE"] => self.usb_last(g, true),
            _ => Err("commande de liaison USB invalide".into()),
        }
    }
    pub(super) fn usb_link(&mut self, line: &str) -> Reply {
        let mut words = line.split_whitespace().skip(1);
        let tag = words
            .next()
            .filter(|v| sheet_tag(v))
            .ok_or("USBLINK #0 numéro de requête attendu")?;
        let prefix = format!("USBLINK #{tag}");
        if line.len() > 150 {
            return Err(format!("{prefix} longueur excessive"));
        }
        let response = self
            .usb_action(&words.collect::<Vec<_>>())
            .map_err(|e| format!("{prefix} {e}"))?;
        Ok(format!(
            "{prefix} {} {response}",
            self.usb.description(self.revision)
        ))
    }
}

#[cfg(all(
    test,
    any(
        target_os = "macos",
        all(
            target_os = "linux",
            any(target_arch = "x86_64", target_arch = "aarch64")
        )
    )
))]
mod pty;
