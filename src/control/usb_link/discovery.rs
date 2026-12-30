//! Both a widget check and an inventory are transient editor jobs.
//! Never open a port from a path here.
//! Only a selected USB Pro output with no live mapping may enter this state.
use super::{hex, sheet_tag, Editor, Link, Reply};
use crate::serial::rdm::Report;
use crate::serial::widget::{Query, Reading};
use std::{
    fmt::Write,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc,
    },
    thread::{self, JoinHandle},
    time::{Duration, Instant},
};

pub(super) struct Survey {
    query: Query,
    id: u64,
    generation: u64,
    revision: u64,
    started: Instant,
    stop: Arc<AtomicBool>,
    worker: Option<JoinHandle<Result<Reading, String>>>,
    result: Option<Reply>,
    found: std::collections::BTreeMap<String, (u16, usize)>,
}

impl Survey {
    pub(super) fn cancel(&self) {
        self.stop.store(true, Ordering::Release);
    }

    fn active(&self) -> bool {
        self.worker.as_ref().is_some_and(|w| !w.is_finished())
    }

    fn poll(&mut self) -> Reply {
        let key = format!(
            "job={} generation={} revision={}",
            self.id, self.generation, self.revision
        );
        if self.active() {
            return Ok(format!("RUNNING {key}"));
        }
        if let Some(worker) = self.worker.take() {
            let kind = match self.query {
                Query::Rdm => "RDM",
                Query::Widget => "USB Pro",
            };
            self.result = Some(
                worker
                    .join()
                    .map_err(|_| format!("Interruption du pilote {kind}."))
                    .and_then(|res| res)
                    .and_then(|reading| self.encode(&key, reading)),
            );
        }
        self.result.clone().ok_or("Résultat RDM indisponible.")?
    }

    fn encode(&mut self, key: &str, reading: Reading) -> Reply {
        match (self.query, reading) {
            (
                Query::Widget,
                Reading::Widget {
                    major,
                    minor,
                    break_time,
                    mab,
                    rate,
                },
            ) => Ok(format!(
                "WIDGET {key} firmware={major}.{minor} break={break_time} mab={mab} rate={rate}"
            )),
            (Query::Rdm, Reading::Rdm(report)) => {
                for device in &report.devices {
                    let mut uid = String::new();
                    for byte in device.uid {
                        let _ = write!(uid, "{byte:02X}");
                    }
                    self.found
                        .insert(uid, (device.address, usize::from(device.footprint)));
                }
                encode_rdm(key, report)
            }
            _ => Err("Résultat USB Pro incohérent.".into()),
        }
    }
}

impl Drop for Survey {
    fn drop(&mut self) {
        self.cancel();
        if let Some(worker) = self.worker.take() {
            // Normal replacement is allowed only after completion. On exit the
            // transport has bounded I/O and a separate final unmute allowance.
            let _ = worker.join();
        }
    }
}

fn encode_rdm(key: &str, report: Report) -> Reply {
    let Some((major @ 2, minor)) = report.firmware else {
        return Err("Version RDM absente.".into());
    };
    let mut out = format!(
        "DONE {key} fw={major}.{minor} partial={}",
        u8::from(report.incomplete)
    );
    let text = |s: &str| if s.is_empty() { "-".into() } else { hex(s) };
    for d in report.devices {
        out.push(' ');
        for n in d.uid {
            let _ = write!(out, "{n:02X}");
        }
        let _ = write!(
            out,
            "@{}@{}@{}@{}@{}@{}@{}@{}@{}@{}",
            d.address,
            d.footprint,
            d.personality,
            d.personalities,
            d.model_id,
            d.category,
            text(&d.manufacturer),
            text(&d.model),
            text(&d.label),
            text(&d.mode)
        );
    }
    // 128 devices, four fields of at most 32 printable bytes each.
    if out.len() > 48_000 {
        return Err("Relevé RDM trop long.".into());
    }
    Ok(out)
}

impl Link {
    pub(super) fn ensure_idle(&self) -> Result<(), String> {
        if let Some(job) = self.survey.as_ref().filter(|job| job.active()) {
            if job.query == Query::Widget {
                return Err("Lecture du boîtier en cours. Attendre ou annuler.".into());
            }
            return Err("Recherche RDM en cours. Attendre ou annuler.".into());
        }
        Ok(())
    }
}

impl Editor {
    /// A stale device list must never target a newly connected controller,
    /// even when the show itself has not changed.
    pub(in crate::control) fn rdm_insertion<'a>(&self, body: &'a str) -> Result<&'a str, String> {
        let invalid = "Sélection RDM périmée ou incohérente. Relancer la découverte.";
        let mut args = body.splitn(4, ' ');
        let id = args.next().ok_or(invalid)?;
        let generation = args.next().ok_or(invalid)?;
        let uids = args.next().ok_or(invalid)?;
        let items = args.next().ok_or(invalid)?;
        self.usb.check(generation)?;
        let job = self.usb.survey.as_ref().ok_or(invalid)?;
        if job.query != Query::Rdm
            || job.generation != self.usb.generation
            || job.revision != self.revision
            || id != job.id.to_string()
            || job.stop.load(Ordering::Acquire)
            || job.started.elapsed() > Duration::from_secs(180)
            || !matches!(job.result, Some(Ok(_)))
        {
            return Err(invalid.into());
        }
        let mut seen = std::collections::BTreeSet::new();
        let mut devices = uids.split(',');
        let mut target = None;
        for row in items.split(' ') {
            let uid = devices.next().ok_or(invalid)?;
            let (address, span) = *job.found.get(uid).ok_or(invalid)?;
            let location = row.split_once('!').ok_or(invalid)?.0;
            let mut fields = location.split(':');
            let _ = fields.next();
            let universe = fields.next().ok_or(invalid)?;
            let start = fields.next().ok_or(invalid)?;
            let token = fields.next().ok_or(invalid)?;
            if !seen.insert(uid)
                || span == 0
                || address.to_string() != start
                || target.is_some_and(|u| u != universe)
                || fields.next().is_some()
                || lanterne::profiles::Profile::parse(token)?.span() != span
            {
                return Err(invalid.into());
            }
            target = Some(universe);
        }
        if devices.next().is_some() {
            return Err(invalid.into());
        }
        Ok(items)
    }

    fn survey_action(&mut self, tag: &str, args: &[&str]) -> Reply {
        match args {
            [op @ ("START" | "WIDGET"), g, r] => {
                let (query, name, error) = if *op == "WIDGET" {
                    (
                        Query::Widget,
                        "USB Pro WIDGET",
                        "Impossible de démarrer la lecture USB Pro.",
                    )
                } else {
                    (
                        Query::Rdm,
                        "USB Pro RDM",
                        "Impossible de démarrer la recherche RDM.",
                    )
                };
                self.usb.ensure_idle()?;
                self.usb.check(g)?;
                self.managed()?;
                if self.revision.to_string() != *r {
                    return Err("Spectacle modifié. Relire le patch.".into());
                }
                let status = self.usb_query("USB STATUS".into())?;
                if !status.starts_with("USB STATUS mode=OUT armed=false ")
                    || !status.split_ascii_whitespace().any(|s| s == "fault=-")
                {
                    return Err("Ouvrir une sortie USB Pro puis la laisser désarmée.".into());
                }
                self.usb.preflight.check()?;
                let port = self.usb.preflight.clone();
                let stop = Arc::new(AtomicBool::new(false));
                let cancel = stop.clone();
                let id = tag.parse().map_err(|_| "Ticket RDM invalide.")?;
                self.usb.invalidate();
                let generation = self.usb.generation;
                let revision = self.revision;
                let worker = thread::Builder::new()
                    .name(name.into())
                    .spawn(move || port.survey(query, cancel))
                    .map_err(|_| error)?;
                self.usb.survey = Some(Survey {
                    query,
                    id,
                    generation,
                    revision,
                    started: Instant::now(),
                    stop,
                    worker: Some(worker),
                    result: None,
                    found: Default::default(),
                });
                Ok(format!(
                    "RUNNING job={id} generation={generation} revision={revision}"
                ))
            }
            [op @ ("POLL" | "CANCEL"), id] => {
                let job = self
                    .usb
                    .survey
                    .as_mut()
                    .filter(|s| s.id.to_string() == *id)
                    .ok_or("Recherche RDM inconnue.")?;
                if *op == "CANCEL" {
                    job.cancel();
                    return Ok(format!("CANCELLED job={id}"));
                }
                if job.generation != self.usb.generation
                    || job.revision != self.revision
                    || job.started.elapsed() > Duration::from_secs(180)
                {
                    job.cancel();
                    if job.query == Query::Widget {
                        return Err(
                            "Lecture du boîtier périmée. Relire la liaison et le patch.".into()
                        );
                    }
                    return Err("Relevé RDM périmé. Relire la liaison et le patch.".into());
                }
                if job.stop.load(Ordering::Acquire) {
                    if job.query == Query::Widget {
                        return Err("Lecture du boîtier annulée.".into());
                    }
                    return Err("Recherche RDM annulée.".into());
                }
                job.poll()
            }
            _ => Err("Commande de découverte RDM invalide.".into()),
        }
    }

    pub(in crate::control) fn usb_rdm(&mut self, line: &str) -> Reply {
        let mut parts = line.split(' ');
        let verb = parts.next();
        let tag = parts
            .next()
            .filter(|s| sheet_tag(s))
            .ok_or("USBRDM #0 ticket attendu")?;
        let head = format!("USBRDM #{tag}");
        if verb != Some("USBRDM") || line.len() > 96 {
            return Err(format!("{head} demande invalide"));
        }
        self.survey_action(tag, &parts.collect::<Vec<_>>())
            .map(|reply| format!("{head} {reply}"))
            .map_err(|reason| format!("{head} {reason}"))
    }
}
