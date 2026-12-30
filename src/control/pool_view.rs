//! Preset view on the same detached journal snapshot as the palette editor.
//! All edits publish one revision-checked, undoable command. A one-shot
//! recall is transport only and never adds a start to the show.
use super::{edit_alarm, sheet_tag, Editor, Reply};

impl Editor {
    pub(super) fn pool_view(&mut self, cmd: &str) -> Reply {
        let tag = cmd
            .split_ascii_whitespace()
            .nth(1)
            .filter(|s| sheet_tag(s))
            .ok_or("POOLVIEW #0 numéro de requête invalide")?;
        if cmd.len() > 64 {
            return Err(format!("POOLVIEW #{tag} requête trop longue"));
        }
        let revision = self.revision;
        self.review_copy("POOLVIEW", tag)?
            .preset_pools(cmd, revision)
    }

    // Preview and publication resolve the same journal revision independently.
    // Only explicit OVERWRITE may touch existing preset definitions.
    pub(super) fn pool_store(&mut self, verb: &'static str, cmd: &str) -> Reply {
        let tag = cmd
            .split_ascii_whitespace()
            .nth(1)
            .filter(|s| sheet_tag(s))
            .ok_or_else(|| format!("{verb} #0 numéro de requête invalide"))?;
        let fail = |why: &str| format!("{verb} #{tag} {why}");
        if verb == "POOLSTORE" {
            if let Some(kind @ ("P" | "E")) = cmd.split_ascii_whitespace().nth(3) {
                return self.store_pool_card(cmd, tag, kind);
            }
        }
        let invalid = "numéro, révision et case G attendus, OVERWRITE pour remplacer";
        if cmd.len() > 72 {
            return Err(fail(invalid));
        }
        let fields: Vec<_> = cmd.split(' ').collect();
        let (token, rev, slot, overwrite) = match fields.as_slice() {
            ["POOLSTORE", token, rev, "G", slot] => (token, rev, slot, false),
            ["POOLPLAN" | "POOLSTORE", token, rev, "G", slot, "OVERWRITE"] => {
                (token, rev, slot, true)
            }
            _ => return Err(fail(invalid)),
        };
        let number = slot
            .parse::<u16>()
            .ok()
            .filter(|&id| id != 0 && id.to_string() == *slot)
            .ok_or_else(|| fail(invalid))?;
        if tag != *token || self.revision == u64::MAX || *rev != self.revision.to_string() {
            return Err(fail("révision périmée, relire la couleur et la case"));
        }
        if verb == "POOLPLAN" {
            let report = self
                .review_copy(verb, tag)?
                .pool_overwrite_preview(number)
                .map_err(|e| fail(&e))?;
            return Ok(format!("POOLPLAN #{tag} {report} revision={rev}"));
        }
        self.live_save.guard(cmd).map_err(|e| fail(&e))?;
        let next = self
            .journal
            .stage_pool_color(number, overwrite)
            .map_err(|e| fail(&e))?;
        self.publish_pool_edit("POOLSTORE", tag, &format!("G{number}"), next)
    }

    fn store_pool_card(&mut self, cmd: &str, tag: &str, kind: &str) -> Reply {
        let fail = |why: &str| format!("POOLSTORE #{tag} {why}");
        let prefix = format!("POOLSTORE {tag} {} {kind} ", self.revision);
        if cmd.len() > 4096 || self.revision == u64::MAX || !cmd.starts_with(&prefix) {
            return Err(fail(
                "requête incorrecte ou révision périmée, relire la case",
            ));
        }
        let (raw, body) = cmd[prefix.len()..].split_once(' ').ok_or_else(|| {
            fail(if kind == "E" {
                "numéro de case et description FX1 attendus"
            } else {
                "numéro de case et Phaser DIM attendus"
            })
        })?;
        let slot = raw
            .parse::<u16>()
            .ok()
            .filter(|&n| n != 0 && n.to_string() == raw)
            .ok_or_else(|| fail("numéro de preset de 1 à 65535 attendu"))?;
        self.live_save.guard(cmd).map_err(|e| fail(&e))?;
        let next = if kind == "E" {
            self.journal.stage_pool_effect(slot, body)
        } else {
            self.journal.stage_pool_phaser(slot, body)
        }
        .map_err(|e| fail(&e))?;
        self.publish_pool_edit("POOLSTORE", tag, &format!("{kind}{slot}"), next)
    }

    fn publish_pool_edit(
        &mut self,
        verb: &'static str,
        tag: &str,
        action: &str,
        next: lanterne::session::Session,
    ) -> Reply {
        let previous = self.revision;
        self.replace(next, true)
            .map_err(|e| format!("{verb} #{tag} {e}"))?;
        let reply = format!("{verb} #{tag} {action} revision={}", self.revision);
        self.after_edit(verb, previous, reply)
            .map_err(|e| edit_alarm(e, verb, tag.parse().unwrap()))
    }

    pub(super) fn pool_change(&mut self, cmd: &str) -> Reply {
        let tag = cmd
            .split_ascii_whitespace()
            .nth(1)
            .filter(|s| sheet_tag(s))
            .ok_or("POOLCHANGE #0 numéro de requête invalide")?;
        let fail = |reason: &str| format!("POOLCHANGE #{tag} {reason}");
        let prefix = format!("POOLCHANGE {tag} {} ", self.revision);
        if cmd.len() > 72 || self.revision == u64::MAX || !cmd.starts_with(&prefix) {
            return Err(fail(
                "requête incorrecte ou révision périmée, relire les banques",
            ));
        }
        self.live_save.guard(cmd).map_err(|e| fail(&e))?;
        let (next, action) = self
            .journal
            .stage_pool_change(&cmd[prefix.len()..])
            .map_err(|e| fail(&e))?;
        self.publish_pool_edit("POOLCHANGE", tag, action, next)
    }

    pub(super) fn pool_touch(&mut self, cmd: &str) -> Reply {
        let tag = cmd
            .split_ascii_whitespace()
            .nth(1)
            .filter(|s| sheet_tag(s))
            .ok_or("POOLTOUCH #0 numéro de requête invalide")?;
        let fail = |why: &str| format!("POOLTOUCH #{tag} {why}");
        let invalid = "numéro, révision, banque et objet attendus";
        if cmd.len() > 72 {
            return Err(fail(invalid));
        }
        let fields: Vec<_> = cmd.split(' ').collect();
        let ["POOLTOUCH", token, rev, kind @ ("H" | "P" | "C" | "G" | "E"), raw, options @ ..] =
            fields.as_slice()
        else {
            return Err(fail(invalid));
        };
        let number = raw
            .parse::<u16>()
            .ok()
            .filter(|&id| id != 0 && id.to_string() == *raw)
            .ok_or_else(|| fail(invalid))?;
        if tag != *token || self.revision == u64::MAX || *rev != self.revision.to_string() {
            return Err(fail("révision périmée, relire les banques"));
        }
        if *kind == "E" && options != ["AT"] {
            return Err(fail("rappel d’effet sur la sélection, préciser AT"));
        }
        let extract = match options {
            [] => false,
            ["AT"] if *kind != "H" => false,
            ["EXTRACT"] if *kind != "H" => true,
            _ => return Err(fail(invalid)),
        };
        if *kind == "E" {
            self.live_save.guard(cmd).map_err(|e| fail(&e))?;
            let temporary = self
                .review_copy("POOLTOUCH", tag)?
                .prepare_moment(number)
                .map_err(|e| fail(&e))?;
            if let Some(next) = temporary {
                let (retire, old) = std::sync::mpsc::sync_channel(1);
                self.ask(super::Request::Moment {
                    revision: self.revision,
                    next,
                    retire,
                })
                .map_err(|e| fail(&e))?;
                drop(old);
                // The card is already on disk or in the undoable show.
                // Only the live token advanced. Keep the detached copy.
                self.revision += 1;
                if let Some((rev, _)) = &mut self.tracking {
                    *rev = self.revision;
                }
                return Ok(format!("POOLTOUCH #{tag} APPLY revision={}", self.revision));
            }
        }
        let gesture = self
            .review_copy("POOLTOUCH", tag)?
            .pool_gesture(kind, number)
            .map_err(|e| fail(&e))?;
        // The editor verifies eligibility even if a client bypasses the
        // controls. AT never substitutes an implicit selection. EXTRACT
        // follows SelFix on the first tap and copies on actual application.
        let (action, command) = match gesture.split(' ').next() {
            Some("SELECT" | "GROUP") if options != ["AT"] => {
                ("SELECT", format!("SURFEDIT {rev} {gesture}"))
            }
            Some("SELECT") => return Err(fail("At demande une sélection compatible")),
            Some("POOLCYCLE" | "POOLEFFRUN") => {
                self.live_save.guard(cmd).map_err(|e| fail(&e))?;
                let next = if *kind == "E" {
                    self.journal.stage_effect_run(number)
                } else {
                    self.journal.stage_pool_cycle(number)
                }
                .map_err(|e| fail(&e))?;
                let action = if extract { "EXTRACT" } else { "APPLY" };
                return self.publish_pool_edit("POOLTOUCH", tag, action, next);
            }
            Some("PRESETKEY") if extract => {
                ("EXTRACT", format!("PROGEDIT {rev} USE {number} COPY"))
            }
            Some("PRESETKEY") => ("APPLY", format!("PROGEDIT {rev} {gesture}")),
            // Native RGB swatches always copy their three raw levels.
            Some("COLORPRESET") => (
                if extract { "EXTRACT" } else { "APPLY" },
                format!("PRESETEDIT {rev} {tag} {gesture}"),
            ),
            Some("APPLYPALETTE") if extract => {
                ("EXTRACT", format!("PALCHANGE {rev} {tag} {gesture} COPY"))
            }
            Some("APPLYPALETTE") => ("APPLY", format!("PALCHANGE {rev} {tag} {gesture}")),
            _ => return Err(fail(invalid)),
        };
        match self.process(&command) {
            Ok(_) => Ok(format!(
                "POOLTOUCH #{tag} {action} revision={}",
                self.revision
            )),
            Err(e) if e.starts_with("commande appliquée ") => {
                Err(edit_alarm(e, "POOLTOUCH", tag.parse().unwrap()))
            }
            Err(e) => Err(fail(&e)),
        }
    }
}

#[cfg(test)]
mod effects;
#[cfg(test)]
mod overwrite;
#[cfg(test)]
mod tests;
