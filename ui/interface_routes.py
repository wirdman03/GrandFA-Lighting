"""Préremplissage local depuis le catalogue, sans ordre de sortie ni détection.

Les deux fenêtres de destination gardent l'exclusivité de l'enregistrement,
des confirmations et du choix d'un port. Seul leur premier relevé d'état
peut différer la préparation d'un brouillon.
"""
from dataclasses import dataclass
import time

if __package__:
    from .interface_catalog import ART, OLA, OPEN, PRO, SACN, Plan
else:
    from interface_catalog import ART, OLA, OPEN, PRO, SACN, Plan


def check_desk(desk, process):
    if getattr(getattr(getattr(desk, "surface", None), "guard", None), "active", False):
        raise ValueError("Le pupitre est verrouillé.")
    if (desk.closing or getattr(desk, "lost", False) or process is None
            or desk.proc is not process or process.poll() is not None):
        raise ValueError("Vérifie la liaison au moteur avant de préparer cette sortie.")


def network_form(profile, slots):
    """N'invente ni adresse IPv4, ni préfixe, ni identité de l'émetteur."""
    if not profile.network:
        raise ValueError("Ce modèle demande une autre liaison.")
    slot = next((n for n in range(1, 17) if n not in slots), None)
    if slot is None:
        raise ValueError("Les 16 lignes réseau sont occupées. Aucune n’a été remplacée.")
    if sum(f.spec.universes for f in slots.values()) + profile.count > 128:
        raise ValueError("Cette ligne dépasserait la limite de 128 univers cumulés.")
    port = "6454" if profile.route == ART else "5568"
    return dict(slot=str(slot), direction="Sortie", protocol=profile.route, first=str(profile.first),
                last=str(profile.last), local="", prefix="", local_port=port, peer="", peer_port=port,
                priority="100" if profile.route == SACN else "", source="")


def wiring(profile):
    """Fiche de câblage sans adresse du poste ni donnée du spectacle."""
    m = profile.model
    rows = [f"GrandFA · {m.title}", f"{profile.route} · {profile.span}", m.note]
    if profile.route == OLA:
        if __package__:
            from .net_ola import ola_address
        else:
            from net_ola import ola_address
        a = ola_address(profile.first)
        rows.extend(("Entrée Art-Net d’OLA sur le même poste · 127.0.0.1 · UDP 6454",
                     f"Net {a.net} · Sub-Net {a.subnet} · univers {a.universe} · port logique {a.device}",
                     f"Dans OLA, affecter cette entrée à l’univers {a.ola}, puis au port de sortie du pilote {m.plugin}.",
                     "Vérifier le port de sortie dans OLA avant l’armement. Utiliser un seul pilote par port USB."))
        if m.key == "eu-mk2":
            rows.append("Identifier uniquement la MK2 par eurolite_mk2_serial dans ola-usbdmx.conf. "
                        "Ne pas activer la détection de toutes les puces FTDI.")
        elif m.key == "ent-mk2":
            rows.append("Pour la deuxième prise, préparer une seconde ligne avec un univers différent "
                        "du même Net et Sub-Net, puis choisir le deuxième port dans OLA.")
    elif profile.network:
        rows.append("Régler le boîtier en réception du protocole choisi. Vérifier les univers affichés sur place.")
        for u in range(profile.first, profile.last + 1):
            if profile.route == ART:
                a = u - 1
                rows.append(f"U{u} → Art-Net {a} · Net {a >> 8} · Sub-Net {(a >> 4) & 15} · univers {a & 15}")
            else:
                rows.append(f"U{u} → sACN {u} · priorité proposée 100")
    else:
        rows.append("Sélectionner le port série virtuel du boîtier. Ne pas ouvrir le même port dans OLA.")
    if m.driver_for(profile.route):
        rows.append(m.driver_for(profile.route))
    rows.append(m.source)
    return "\n".join(dict.fromkeys(rows))


def prepare_network(panel, profile, ola):
    reason = ola.available(panel)
    if reason:
        raise ValueError(reason)
    if panel.contact or panel.ola is not None:
        raise ValueError("Termine le geste en cours ou ferme l’assistant OLA.")
    if profile.route == OLA:
        candidate = ola.plan(panel.view, profile.first)
        address = ola.ola_address(profile.first)
        panel.draft_ola(candidate)
        return (f"{profile.model.title} · {profile.span} → OLA {address.ola} "
                f"(Net {address.net}, Sub-Net {address.subnet}). Vérifie le patch du pilote dans OLA.")
    if profile.route == SACN and not panel.view.cid:
        panel.book.select(panel.profile)
        raise ValueError("Définis d’abord l’identité sACN dans DMX réseau, puis reprends cette fiche.")
    values = network_form(profile, panel.view.slots)
    panel.draft_network(values, f"{profile.model.title} · complète les adresses et le préfixe avant validation.")
    return f"Ligne {values['slot']} en brouillon. {profile.summary()}"


def prepare_usb(panel, profile):
    if profile.route not in (PRO, OPEN):
        raise ValueError("Ce n’est pas un protocole USB direct.")
    state = panel.state
    if (state is None or state.mode != "NONE" or state.device != "-" or state.armed or state.fault != "-"
            or not panel.connected() or panel.error):
        raise ValueError("USB occupé ou état incertain. Vérifie USB DMX sans changer de protocole.")
    if (panel.pending or panel.approval or panel.contact or panel.pad is not None
            or panel.fixture.active or panel.guide or panel.prepared or panel.index
            or panel.probe.box is not None):
        raise ValueError("Termine d’abord la sélection ou l’opération en cours dans USB DMX.")
    panel.direction = "RAW" if profile.route == OPEN else "OUT"
    panel.universe = profile.first
    panel.tab = ""
    panel.message = f"{profile.model.title} · {profile.span} · vérifie le pilote puis choisis le port."
    panel.draw()
    return panel.message


@dataclass(frozen=True)
class Draft:
    """Une demande explicite est liée au panneau, au processus et à la sélection d'origine."""
    profile: Plan
    process: object
    panel: object
    target: str
    expires: float
    first_read: object

    @classmethod
    def start(cls, desk, profile):
        if type(profile) is not Plan:
            raise ValueError("Fiche de sortie invalide.")
        process = desk.proc
        check_desk(desk, process)
        target = "usb_link" if profile.route in (PRO, OPEN) else "net_dmx"
        opened = getattr(desk, target) is not None
        getattr(desk, "open_" + target)()
        panel = getattr(desk, target)
        if not panel or panel.closed or panel.desk is not desk:
            raise ValueError("La fenêtre demandée n’est pas disponible.")
        return cls(profile, process, panel, target, time.monotonic() + 2.5, None if opened else panel.pending)

    def apply(self, desk, selected, ola=None):
        """None pendant la première lecture passive. Toute autre opération est refusée."""
        p = self.panel
        check_desk(desk, self.process)
        if (time.monotonic() >= self.expires or selected != self.profile or p.closed or p.desk is not desk
                or getattr(desk, self.target) is not p or p.process is not self.process):
            raise ValueError("La fenêtre, la sélection ou la liaison a changé. Reprends la préparation.")
        ready = p.state is not None if self.target == "usb_link" else p.ready
        if not ready:
            if self.first_read is not None and p.pending is self.first_read:
                return None
            raise ValueError("Attends un relevé valide dans la fenêtre de sortie avant de continuer.")
        if self.target == "usb_link":
            return prepare_usb(p, self.profile)
        if ola is None:
            if __package__:
                from . import net_ola as ola
            else:
                import net_ola as ola
        return prepare_network(p, self.profile, ola)
