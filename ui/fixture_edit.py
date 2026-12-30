"""A tagged, non-blocking patch transaction owned by a single desk process."""
from time import monotonic

if __package__:
    from . import fixture_library as lib, patch_bulk
else:
    import fixture_library as lib, patch_bulk


def show_rows(d, plan):
    row = plan.rows[0]
    d.note(f"Patch · {len(plan.rows)} projecteur(s) · {row.name} · {row.universe}.{row.start:03d}")
    v = getattr(d, "surface", None)
    if v and v.active and not v.guard.active and v.modal in (None, "patch"):
        if row.universe != v.universe:
            v.universe = row.universe
            d.universe.delete(0, "end")
            d.universe.insert(0, str(v.universe))
        v.start = 0
        v.reset()
        v.open_sheet("patch")
        v.patch.fixed = row.universe
        v.patch.full = True
        v.patch.map = False
        v.patch.order = "id"
    d.dispatch("STATUS")


class PatchJob:
    def __init__(self, desk, changed, applied):
        self.desk, self.changed, self.applied = desk, changed, applied
        self.process = self.book = self.pending = self.plan = self.timer = None
        self.error = ""
        self.closed = False

    def connected(self):
        d = self.desk
        try:
            return (not self.closed and self.process is not None and self.process is d.proc
                    and not d.lost and not d.closing and d.proc.poll() is None)
        except (ValueError, RuntimeError, OSError):
            return False

    def ready(self):
        return (self.connected() and self.pending is None and self.book is not None
                and self.book.scan.scene_done and not self.error)

    def valid(self):
        v = getattr(self.desk, "surface", None)
        return (self.ready() and self.book.scan.revision >= self.desk.readout.feed.floor
                and not (v and (v.guard.active or (v.active and
                         (v.process is not self.process or v.data and
                          v.data.revision > self.book.scan.revision)))))

    def stop(self):
        if self.timer is not None:
            self.desk.root.after_cancel(self.timer)
        self.pending = self.timer = None

    def close(self):
        self.closed = True
        self.stop()

    def fail(self, reason):
        self.stop()
        self.error, self.plan, self.book = reason, None, None
        self.changed()

    def timeout(self):
        self.timer = None
        self.fail("Résultat inconnu. Relis le patch avant tout nouvel ajout." if self.plan else
                  "Le moteur ne répond pas. Relis le patch.")

    def read(self):
        if self.closed or self.plan:
            return
        self.stop()
        self.process = self.desk.proc
        self.error, self.book = "", lib.Book()
        self.request()

    def submit(self, plan):
        if self.closed or self.pending or self.plan:
            return
        if not self.valid() or plan.revision != self.book.scan.revision:
            self.fail("Le spectacle ou le verrouillage a changé. Relis le patch.")
            return
        self.plan = plan
        self.request()

    def request(self):
        if not self.connected():
            self.fail("Connexion au moteur perdue. Relis le patch.")
            return
        tag = next(patch_bulk.TAGS)
        self.pending = tag, monotonic()
        self.timer = self.desk.root.after(10000, self.timeout)
        if self.plan:
            sent = self.desk.dispatch(self.plan.message(tag)) is not False
        else:
            sent = self.desk.poll_display(f"SCENEGET {tag} {self.book.cursor}")
        if not sent:
            self.fail("Envoi non confirmé. Relis le patch.")
            return
        self.changed()

    def receive(self, msg):
        if not self.pending:
            return False
        tag, since = self.pending
        if not self.plan:
            if not msg.startswith((f"OK SCENEGET #{tag} ", f"ERR SCENEGET #{tag} ")):
                return False
            self.stop()
            if not self.connected() or not 0 <= monotonic() - since < 10:
                self.timeout()
            elif not msg.startswith("OK ") or len(msg) > 65536 or not msg.isascii() or not msg.isprintable():
                self.fail("Lecture du patch impossible. Relis le spectacle.")
            else:
                try:
                    more = self.book.accept(msg.split(" ")[3:])
                except (ValueError, KeyError, OverflowError, IndexError):
                    self.fail("Le patch a changé ou sa lecture est incomplète. Relis le spectacle.")
                else:
                    if more:
                        self.request()
                    else:
                        self.changed()
            return True
        # Preserve the receipt for all other observers, especially autosave alerts.
        verb = getattr(self.plan, "operation", "PATCHSET")
        if msg.startswith(f"ERR PATCHEDIT #{tag} "):
            self.fail(msg.split(" ", 3)[3])
        elif msg.startswith("ERR commande appliquée ") and f"[PATCHEDIT #{tag}]" in msg:
            self.fail(("Ajout" if verb == "PATCHSET" else "Changement") +
                      " appliqué, sauvegarde en défaut. Vérifie le spectacle avant de continuer.")
        elif msg.startswith(f"OK {verb} ") and msg.endswith(f" #{tag}"):
            plan = self.plan
            revision = plan.revision + 1
            if (not self.connected() or not 0 <= monotonic() - since < 10 or
                    msg != f"OK {verb} count={len(plan.rows)} revision={revision} #{tag}"):
                self.timeout()
            else:
                self.stop()
                self.plan = self.book = None
                self.desk.readout.feed.observe_revision(self.process, revision, refresh=True)
                self.applied(plan)
        return False
