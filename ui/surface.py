"""Programming desk. All DMX and show edits pass through the existing desk controller."""

from collections import deque
from itertools import count
import time
import tkinter as tk
from tkinter import messagebox

if __package__:
    from . import desk_prompt as simpledialog
    from . import surface_data as data, surface_panels as panels
    from .surface_color import ColorPicker
    from .surface_sequence import SequenceSheet
    from .surface_screen import Screen
    from .surface_display import Display
    from .surface_displays import Displays
    from .surface_windows import Windows
    from .surface_quickeys import Quickeys
    from .surface_align import Align
    from .surface_encoder_feed import EncoderFeed
    from .surface_timing import Timing, BUTTONS as TIME_LAYERS, feedback as time_feedback
    from .surface_encoders import ScreenEncoder
    from .surface_preset_strip import PresetConsole
    from .surface_selection import SelectionGrid
    from .selection_tools import translate_tool
    from .surface_layout import LayoutViewer
    from .surface_spread import SpreadEditor
    from .surface_dmx import DmxSheet
    from .surface_extension import Extension, LIMIT as DIMMER_LIMIT
    from .surface_content import ContentSheet
    from .surface_recipes import RecipeSheet
    from .surface_timeline import TimelineSheet
    from .surface_patch import PatchSheet
    from .surface_mapper import MapperSheet
    from .surface_group_creator import GroupCreator
    from .surface_preset_creator import PresetCreator
    from .surface_swatches import Swatches
    from .surface_preset_pools import Banks, capture_command
    from .surface_pool_actions import CaseActions
    from .surface_executor import Playbacks
    from .surface_keys import CommandSection
    from .surface_time_controls import TimeControls
    from .surface_fast import Prompt as FastPrompt, executor as fast_executor
    from .surface_recent import Recent, InputLine
    from .surface_typing import CommandKeyboard, identity as line_identity
    from .surface_guard import DeskGuard
    from .surface_filter import AtFilter
    from .surface_audition import Audition
    from .surface_masters import Masters
    from .surface_operator import Operator
    from .surface_menu import MainMenu, DIALOGS
    from .surface_phaser import PhaseEditor
    from .surface_macros import MacroPool
    from .surface_sheet import FixtureSheet
    from .surface_sheet_settings import FixtureSettings
    from .surface_number import Calculator
    from .surface_stage import Stage
    from .surface_programmer import translate_programmer, CLEAR_STEP, blind_command
    from .surface_commands import translate
    from .surface_individual import translate_individual
    from .surface_autocreate import translate_autocreate
    from .surface_labels import translate as translate_label, feedback as label_feedback
    from .surface_presets import translate_preset, touch_preset
    from .surface_paint import Paint, BLACK, WHITE, YELLOW, RED, SOFT, KEY, GREEN
else:
    import desk_prompt as simpledialog
    import surface_data as data
    import surface_panels as panels
    from surface_color import ColorPicker
    from surface_sequence import SequenceSheet
    from surface_screen import Screen
    from surface_display import Display
    from surface_displays import Displays
    from surface_windows import Windows
    from surface_quickeys import Quickeys
    from surface_align import Align
    from surface_encoder_feed import EncoderFeed
    from surface_timing import Timing, BUTTONS as TIME_LAYERS, feedback as time_feedback
    from surface_encoders import ScreenEncoder
    from surface_preset_strip import PresetConsole
    from surface_selection import SelectionGrid
    from selection_tools import translate_tool
    from surface_layout import LayoutViewer
    from surface_spread import SpreadEditor
    from surface_dmx import DmxSheet
    from surface_extension import Extension, LIMIT as DIMMER_LIMIT
    from surface_content import ContentSheet
    from surface_recipes import RecipeSheet
    from surface_timeline import TimelineSheet
    from surface_patch import PatchSheet
    from surface_mapper import MapperSheet
    from surface_group_creator import GroupCreator
    from surface_preset_creator import PresetCreator
    from surface_swatches import Swatches
    from surface_preset_pools import Banks, capture_command
    from surface_pool_actions import CaseActions
    from surface_executor import Playbacks
    from surface_keys import CommandSection
    from surface_time_controls import TimeControls
    from surface_fast import Prompt as FastPrompt, executor as fast_executor
    from surface_recent import Recent, InputLine
    from surface_typing import CommandKeyboard, identity as line_identity
    from surface_guard import DeskGuard
    from surface_filter import AtFilter
    from surface_audition import Audition
    from surface_masters import Masters
    from surface_operator import Operator
    from surface_menu import MainMenu, DIALOGS
    from surface_phaser import PhaseEditor
    from surface_macros import MacroPool
    from surface_sheet import FixtureSheet
    from surface_sheet_settings import FixtureSettings
    from surface_number import Calculator
    from surface_stage import Stage
    from surface_programmer import translate_programmer, CLEAR_STEP, blind_command
    from surface_commands import translate
    from surface_individual import translate_individual
    from surface_autocreate import translate_autocreate
    from surface_labels import translate as translate_label, feedback as label_feedback
    from surface_presets import translate_preset, touch_preset
    from surface_paint import Paint, BLACK, WHITE, YELLOW, RED, SOFT, KEY, GREEN

TAGS = count(1)
TTL = 1.55
PERIOD = 0.24
VIEWS = {"stage": "scene", "phaser": "pattern", "time": "timeline", "layout": "layouts", "wing": "wing"}
ACTIONS = {
    "rail:3D": "scene",
    "play:edit": "wing",
    "cmd:ports": "port_overview",
    "bar:grid": "gridview",
    "bar:selection": "gridview",
    "bar:phaser": "pattern",
    "bar:steps": "pattern",
    "bar:motion": "motion",
    "bar:timing": "parts",
    "bar:fade": "cues",
    "bar:delay": "cues",
    "editor:macro": "action_editor",
    "editor:group": "gridview",
    "editor:preset": "programmer",
    "editor:seq": "cues",
    "cue:details": "cues",
}


class Surface:
    def __init__(self, desk, *, view_path=None, top=None, displays=None, number=1):
        self.desk = desk
        self.number = number
        self.displays = displays or Displays(self)
        self.root = root = desk.root if top is None else top
        self.frame = tk.Frame(root, bg=BLACK, borderwidth=0)
        self.canvas = tk.Canvas(self.frame, background=BLACK, borderwidth=0, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.paint = Paint(self.canvas)
        if displays is None:
            self.displays.attach_line()
        self.entry = tk.Entry(
            self.frame,
            textvariable=self.displays.command_line,
            exportselection=False,
            relief="flat",
            background=KEY,
            foreground=WHITE,
            borderwidth=0,
            insertbackground=YELLOW,
            selectbackground="#555568",
            highlightthickness=0,
        )
        self.canvas.bind("<Configure>", self.request)
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<Motion>", self.hover)
        self.canvas.bind("<B1-Motion>", self.motion)
        self.canvas.bind("<MouseWheel>", self.wheel)
        self.canvas.bind("<Button-4>", self.wheel)
        self.canvas.bind("<Button-5>", self.wheel)
        self.canvas.bind("<Leave>", self.leave)
        self.frame.bind("<Destroy>", self.destroyed, add="+")
        self.focused = None
        self.lines = deque(maxlen=2048)
        self.history = deque(maxlen=2048)
        self.pos = self.feature = self.bank = 0
        self.recall_draft = ""
        self.feedback, self.shade = "GrandFA", SOFT
        self.warning = self.tip = ""
        self.unit = "Percent"
        self.rail = self.encoders = True
        self.keys = self.relative = self.cards = self.active = False
        self.page = "fixture"
        self.universe, self.start, self.base, self.sequence, self.cue_start = 1, 0, 1, 1, 0
        self.visible = data.FIXTURES
        self.data = self.pending = self.process = self.redraw = None
        self.expire = self.next_read = 0
        self.geometry = None
        self.dirty = False
        self.save_phase = "ready"
        self.ready = False
        self.last_event = 0
        self.screen = Screen(self, view_path, self.displays.pin(number) if displays else None)
        self.hidden = []
        self.cue_visible = data.CUES
        self.pool_visible = data.POOLS
        self.indicators = ()
        self.alerts = ()
        self.stage = Stage()
        self.stage_until = 0
        self.play = Playbacks(self)
        self.display = Display(self)
        self.wheels = {}
        self.calc = Calculator(self)
        self.guard = displays.main.guard if displays else DeskGuard(self)
        self.at_filter = AtFilter(self)
        self.audition = Audition(self)
        self.main_menu = MainMenu(self)
        self.section = CommandSection(self)
        self.typing = CommandKeyboard(self)
        self.recent = Recent(self)
        self.fast = FastPrompt(self)
        self.times = TimeControls(self,TAGS)
        self.windows = Windows(self)
        self.quickeys = Quickeys(self)
        self.sheet = FixtureSheet(self)
        self.sheet_settings = FixtureSettings(self)
        self.dimmer = FixtureSheet(self, True)
        self.extension = Extension(self, TAGS)
        self.selection = SelectionGrid(self)
        self.spread = SpreadEditor(self)
        self.layout = LayoutViewer(self)
        self.dmx = DmxSheet(self)
        self.content = ContentSheet(self)
        self.recipes = RecipeSheet(self)
        self.timeline = TimelineSheet(self)
        self.patch = PatchSheet(self)
        self.mapper = MapperSheet(self)
        self.creategroups = GroupCreator(self)
        self.createpresets = PresetCreator(self)
        self.swatches = Swatches(self)
        self.banks = Banks(self)
        self.cases = CaseActions(self)
        self.macros = MacroPool(self)
        self.phase = PhaseEditor(self)
        self.color = ColorPicker(self)
        self.masters = Masters(self)
        self.operator = Operator(self)
        self.cues = SequenceSheet(self)
        self.align = Align(self)
        self.cursor = ScreenEncoder(self)
        self.preset_console = PresetConsole(self)
        self.knobs = EncoderFeed(self)
        self.timing = Timing(self)
        self.link_values = False
        for event in ("<Button-2>", "<Button-3>"):
            self.canvas.bind(event, self.secondary)
        for button in (2, 3):
            self.canvas.bind(f"<Button-{button}>", self.selection.setup.pan_start, add="+")
            self.canvas.bind(f"<B{button}-Motion>", self.selection.setup.pan_motion)
            self.canvas.bind(f"<ButtonRelease-{button}>", self.selection.setup.pan_end)
        self.modal = None
        self.stage_query = None
        self.refetch = True
        self.moving = None
        self.padding = (0, 0)
        if self.screen.alert:
            self.feedback = self.screen.alert
            self.shade = RED
        root.bind("<F3>", self.keyboard, add="+")
        root.bind("<Escape>", self.escape, add="+")
        root.bind("<FocusOut>", self.blur, add="+")
        root.bind("<Deactivate>", self.blur, add="+")
        root.bind("<Unmap>", self.blur, add="+")

    def context(self):
        return (self.universe, self.start, self.base, self.sequence, self.cue_start)

    def pool_count(self):
        if not (self.screen.quick or self.screen.editing or self.screen.history or self.keys):
            for pane in self.screen.views.panes:
                if pane.kind in ("group", "preset", "seq") and (pane.w >= 6 or pane.h >= 4):
                    return data.WIDE_POOLS
        return data.POOLS

    @property
    def live(self):
        return (
            self.active
            and self.data is not None
            and self.desk.proc is self.process
            and not self.refetch
            and not self.desk.lost
            and not self.desk.closing
            and time.monotonic() < self.expire
            and self.data.revision >= self.desk.readout.feed.floor
        )

    def show(self):
        if not self.active:
            self.padding = self.root.cget("padx"), self.root.cget("pady")
            self.hidden = [(w, w.pack_info()) for w in self.root.pack_slaves()]
            for w, _ in self.hidden:
                w.pack_forget()
            self.root.configure(padx=0, pady=0)
            self.frame.place(x=0, y=0, relwidth=1, relheight=1)
            self.frame.lift()
            self.active = True
            self.reset()
        (self.entry if self.display.state.command else self.canvas).focus_set()

    def hide(self):
        if not self.active or self.guard.active:
            return
        if self.number != 1:
            self.displays.close(self.number)
            return
        self.displays.close_all()
        if self.main_menu.network:
            self.main_menu.network.reset()
        self.blur()
        self.active = False
        self.frame.place_forget()
        self.root.configure(padx=self.padding[0], pady=self.padding[1])
        for w, layout in self.hidden:
            if w.winfo_exists():
                w.pack(**layout)
        self.hidden = []
        self.calc.cancel()
        self.section.reset()
        self.entry.delete(0, "end")
        self.keys = False
        self.reset()
        if self.audition.indicators():
            self.desk.note("Programmeur · Vérifier les pas temporaires de la surface avec F2.")
        self.desk.command.focus_set()

    def destroyed(self, event):
        if event.widget is self.frame:
            self.cases.close(refresh=False)
            self.active = False
            self.section.cancel(True)
            self.play.cancel()
            self.display.cancel_notice()
            self.dmx.reset()
            self.selection.reset()
            if self.redraw is not None:
                self.root.after_cancel(self.redraw)
                self.redraw = None

    def reset(self):
        if self.main_menu.network:
            self.main_menu.network.reset()
        self.cases.close(refresh=False)
        self.times.reset()
        self.fast.close()
        if self.modal == "typing":
            self.modal = None
        if self.modal == "recent":
            self.recent.close()
        self.blur()
        self.calc.cancel()
        self.at_filter.reset()
        self.audition.reset()
        self.color.reset()
        self.preset_console.cancel()
        self.masters.reset()
        self.operator.reset()
        self.play.editor.reset()
        self.cues.reset()
        self.align.reset()
        self.align.curve = "Linear"
        self.link_values = False
        self.cursor.cancel(clear=True)
        self.timing.reset()
        self.knobs.reset()
        self.macros.reset()
        self.windows.reset()
        self.quickeys.reset()
        self.sheet.detail.reset()
        self.sheet_settings.reset()
        self.dimmer.detail.reset()
        self.extension.reset()
        self.selection.reset()
        self.layout.reset()
        self.spread.reset()
        self.dmx.reset()
        self.content.reset()
        self.recipes.reset()
        self.timeline.reset()
        self.patch.reset()
        self.mapper.reset()
        self.creategroups.reset()
        self.createpresets.reset()
        self.swatches.reset()
        self.banks.reset()
        self.pending = self.data = self.focused = None
        self.refetch = True
        self.stage_query = None
        if self.phase.process is not None:
            self.phase.reset()
        else:
            self.phase.cancel(True)
        if self.stage:
            self.stage.reset()
        if self.play:
            self.play.reset()
        self.tip = self.warning = ""
        self.expire = self.next_read = 0
        self.request()

    def request(self, _event=None):
        if self.active and self.redraw is None and not self.desk.closing:
            self.redraw = self.root.after_idle(self.render)

    def log(self, line):
        if self.number == 1:
            if not isinstance(line,InputLine) and self.displays.local_echo==line:
                return
            for v in tuple(self.displays.extra.values()):
                v.log(line)
        if line.startswith(("OK SURFACE ", "ERR SURFACE ", "OK page=")):
            return
        if self.screen.history_offset:
            self.screen.history_offset = min(self.lines.maxlen, self.screen.history_offset + 1)
        self.lines.append(line)
        self.display.saved(line)
        if line.startswith(("OK ", "ERR ")):
            self.feedback = line[:140]
            fields = line.split()
            if line.startswith(("OK PTIME ", "OK PPHASE ", "OK PSPEED ", "OK PSMASTER ", "OK PMEASURE ", "OK PSTEP ", "OK PCSTEP ")):
                self.feedback = time_feedback(fields) or self.feedback
            elif line.startswith("OK EXEC ") and len(fields) >= 4:
                self.feedback = "Executor  " + fields[2] + "   ·   " + fields[3]
            elif (
                len(fields) == 7
                and fields[2].startswith("#")
                and fields[5].startswith("count=")
                and fields[1] in ("CREATEGROUPS", "CREATEPRESETS")
            ):
                many = fields[5].partition("=")[2]
                if fields[1] == "CREATEPRESETS":
                    self.feedback = f"{many} presets {fields[3]}   ·   At {fields[4]}"
                else:
                    self.feedback = f"{many} groupe(s)   ·   At {fields[3]}"
            elif len(fields) == 6 and fields[1] == "COLORPRESET" and fields[2].startswith("#"):
                self.feedback = f"Color Preset {fields[3]}   ·   {fields[4]}"
            elif line.startswith("OK LABEL "):
                self.feedback = label_feedback(fields) or self.feedback
            elif line.startswith(("OK POOLTOUCH ", "OK POOLCHANGE ")):
                self.feedback = self.banks.feedback(line)
            elif line.startswith("OK POOLSTORE ") and len(fields) == 5 and fields[3].startswith("G"):
                self.feedback = f"Store   Color {fields[3][1:]}   ·   Palette enregistrée"
            elif line.startswith("OK POOLSTORE ") and len(fields) == 5 and fields[3].startswith("P"):
                self.feedback = f"Store   Dimmer {fields[3][1:]}   ·   Phaser enregistré"
            elif line.startswith("OK POOLSTORE ") and len(fields) == 5 and fields[3].startswith("E"):
                self.feedback = f"Effet E.{fields[3][1:]} enregistré   ·   Preset → Effets"
            elif line.startswith(("ERR POOLTOUCH ", "ERR POOLSTORE ", "ERR POOLCHANGE ")):
                self.feedback = line.split(" ", 3)[-1][:140]
            elif line in ("OK PROGMUTE ON", "OK PROGMUTE OFF"):
                self.feedback = "Blind   ·   Programmeur masqué" if fields[-1] == "ON" else "Blind Off   ·   Programmeur en sortie"
            elif line.startswith(("OK SURFEDIT ", "OK PROGEDIT ")):
                self.feedback = " ".join(fields[:4])
            self.shade = RED if line.startswith("ERR ") else GREEN
        self.request()

    def tick(self, running):
        self._tick(running)
        if self.number == 1 and self.displays.extra and not self.guard.active:
            self.displays.refresh()
            for v in tuple(self.displays.extra.values()):
                v._tick(running)

    def _tick(self, running):
        if not self.active:
            return
        now = time.monotonic()
        if self.process is not self.desk.proc:
            self.process = self.desk.proc
            self.display.cancel_notice()
            self.reset()
        self.refresh_save_phase()
        if not running or self.desk.lost:
            self.selection.reset()
            self.layout.reset()
            self.spread.reset()
            self.dmx.reset()
            self.extension.reset()
            self.content.reset()
            self.recipes.reset()
            self.timeline.reset()
            self.patch.reset()
            self.mapper.reset()
            self.creategroups.reset()
            self.createpresets.reset()
            self.swatches.reset()
            self.cases.close()
            self.banks.reset()
            if self.guard.active:
                if self.data is not None:
                    self.data = None
                    self.request()
                return
            self.hide()
            return
        self.fast.tick(now)
        self.times.tick(now)
        self.align.held(now)
        self.timing.links.tick(now)
        self.knobs.tick(now)
        self.audition.tick(now)
        self.timeline.tick(now)
        self.patch.tick(now)
        self.mapper.tick(now)
        self.creategroups.tick(now)
        self.createpresets.tick(now)
        self.swatches.tick(now)
        self.cases.tick()
        self.banks.tick(now)
        self.recipes.tick(now)
        self.check_indicators()
        self.at_filter.tick(now)
        if self.main_menu.network:
            self.main_menu.network.tick(now)
        self.sheet.detail.tick(now)
        self.dimmer.detail.tick(now)
        if not self.guard.active:
            self.extension.tick(now)
            self.content.tick(now)
            self.selection.tick(now)
            self.spread.tick(now)
            self.dmx.tick(now)
        else:
            self.selection.setup.cancel()
        self.masters.tick(now)
        self.color.tick(now)
        self.cues.tick(now)
        self.macros.tick(now)
        self.phase.tick(now)
        if self.play:
            self.play.tick(now)
            self.play.editor.tick(now)
        if self.data is not None and now >= self.expire:
            self.data = None
            self.warning = "Données périmées"
            self.request()
        if self.pending:
            if now < self.pending[0] + TTL:
                return
            self.pending = None
            self.warning = "Aucune réponse du moteur"
            self.request()
        if now < self.next_read:
            return
        shared = self.displays.read(self, now, PERIOD)
        if shared is not None:
            self.pending = shared
            self.next_read = shared[0] + PERIOD
            return
        args = (next(TAGS), *self.context(), self.pool_count())
        self.next_read = now + PERIOD
        line = "SURFACE " + " ".join(map(str, args[:-1]))
        if args[-1] == data.WIDE_POOLS:
            line += f" POOLS {data.WIDE_POOLS}"
        line += " EMITTERS"
        if self.desk.poll_display(line):
            self.pending = now, args
        else:
            self.data = None
            self.warning = "Lecture indisponible"
            self.request()

    def route(self, line):
        used = self._route(line)
        if self.number == 1:
            for v in tuple(self.displays.extra.values()):
                used = v._route(line) or used
        return used

    def _route(self, line):
        if self.times.receive(line) or self.fast.receive(line):
            return True
        self.spread.receive(line)
        if self.active and line.startswith(("OK ENCVIEW ", "ERR ENCVIEW ")) and self.color.receive(line):
            return True
        if self.knobs.receive(line):
            return True
        if self.cases.receive(line) or self.banks.receive(line):
            return True
        if self.creategroups.receive(line) or self.createpresets.receive(line) or self.swatches.receive(line):
            return True
        if (
            self.timeline.receive(line)
            or self.recipes.receive(line)
            or self.patch.receive(line)
            or self.mapper.receive(line)
        ):
            return True
        if (
            self.extension.receive(line)
            or self.content.receive(line)
            or self.selection.receive(line)
            or self.masters.receive(line)
            or self.audition.receive(line)
            or self.at_filter.receive(line)
            or self.dimmer.detail.receive(line)
            or self.sheet.detail.receive(line)
        ):
            return True
        if self.active and (
            self.color.receive(line)
            or self.cues.receive(line)
            or self.macros.receive(line)
            or self.phase.receive(line)
        ):
            return True
        if line.startswith("OK SCENE RIG ") and self.stage and self.active:
            if line.split(" ", 4)[3:4] == [str(self.universe)]:
                if self.stage.receive(self.universe, line) and self.stage._last:
                    self.stage_query = (self.universe, self.stage._last[1][0])
                    self.stage_until = time.monotonic() + 3
                else:
                    self.stage_until = time.monotonic() + 0.8
                self.request()
        return self.play.receive(line)

    def receive(self, line):
        if self.number == 1:
            for v in tuple(self.displays.extra.values()):
                v.receive(line)
        if (
            self.extension.receive(line)
            or self.content.receive(line)
            or self.recipes.receive(line)
            or self.mapper.receive(line)
        ):
            return
        if not self.pending or not self.active or self.process is not self.desk.proc:
            return
        sent, args = self.pending
        now = time.monotonic()
        fields = line.split(" ", 3)
        if len(fields) < 3 or fields[2] != "#" + str(args[0]):
            return
        self.pending = None
        if args[1:-1] != self.context() or args[-1] != self.pool_count() or not 0 <= now - sent < TTL:
            return
        try:
            page = data.parse(line, *args, emitters=True)
        except ValueError:
            self.data = None
            self.warning = "Relevé de conduite refusé"
            self.request()
            return
        feed = self.desk.readout.feed
        if feed.process is self.process and page.revision < feed.floor:
            self.data = None
            self.warning = "Actualisation de la feuille"
            self.request()
            return
        if (self.start and page.total <= self.start) or (self.cue_start and page.cue_total <= self.cue_start):
            self.start = self.cue_start = 0
            self.reset()
            return
        dirty = bool(feed.view and feed.view.main in ("CHANGED", "ERROR"))
        refresh = self.data != page or bool(self.warning) or dirty != self.dirty or self.refetch
        self.refetch = False
        self.dirty = dirty
        self.data = page
        panels.normalize_bank(self)
        self.warning = ""
        self.expire = sent + TTL
        if (self.screen.uses("stage") or self.screen.uses("layout")) and (
            self.stage_query != (page.universe, page.revision) or now >= self.stage_until
        ):
            if self.desk.poll_display(f"SCENE {self.universe}"):
                self.stage_query = (page.universe, page.revision)
                self.stage_until = now + 0.95
        if refresh:
            self.request()

    def render(self):
        self.redraw = None
        if not self.active or self.desk.closing:
            return
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if w < 300 or h < 230:
            return
        p = self.paint
        p.begin(w, h)
        if self.guard.active:
            self.guard.draw(p, w, h)
            p.end()
            return
        left, top, right, above, bar_bottom, has_line = self.display.layout(p, w, h)
        s = p.scale
        self.visible = DIMMER_LIMIT if self.screen.uses("dimmer") else data.FIXTURES
        self.extent = data.FIXTURES
        self.pool_visible = self.pool_count()
        self.cue_visible = data.CUES
        self.sheet.begin()
        self.dimmer.begin()
        panels.navigation(p, self, w, bar_bottom, left, right, above)
        # An armed USB link always retains a dedicated cut. Dock it in the
        # command bar on a normal desktop, so arming cannot shift pool cells
        # under a finger. The lock screen and compact displays keep the strip.
        dock = next((label for key,label,cut in self.indicators if key=="usb" and cut), None)
        if not has_line or w < max(750, 980*s):
            dock = None
        top = self.safety(p, left, right, top, dock_usb=bool(dock))
        if not self.keys:
            area = self.display.viewport(p, (left + 1, top, right - 1, above - 1))
            self.screen.draw(p, area)
            self.cursor.outline(p)
        self.extension.capacity = self.extent
        geometry = panels.command_bar(p, self, left, above, w, bar_bottom, dock) if has_line else None
        if geometry is None:
            if self.geometry is not None:
                self.entry.place_forget()
                self.geometry = None
                self.canvas.focus_set()
        elif self.geometry != geometry:
            self.geometry = geometry
            x, y, width, height = geometry
            self.entry.configure(font=p.face(15))
            self.entry.place(x=x, y=y, width=width, height=height)
        self.wheels = {}
        if self.encoders:
            panels.encoders(p, self, 0, bar_bottom, w, h)
        if self.keys:
            self.section.draw(p, (left, top, right, above))
        self.display.message(p, (left, top, right, above))
        if self.modal=="typing":
            self.typing.draw(p,(0,top if self.indicators else self.display.head,w,above))
        elif self.modal=="timecontrol":
            self.times.draw(p,(0,top if self.indicators else self.display.head,w,above))
        elif self.modal=="fast":
            self.fast.draw(p,(0,top if self.indicators else self.display.head,w,above))
        elif self.modal=="recent":
            self.recent.draw(p,(0,top if self.indicators else self.display.head,w,above))
        elif self.modal == "align":
            self.align.draw(p,(left,top,right,above))
        elif self.modal == "timing":
            self.timing.draw(p, (left, top, right, above))
        elif self.modal == "calc":
            self.calc.draw(p, (left, top, right, above))
        elif self.modal == "clock":
            self.audition.draw(p, (left, top, right, above))
        elif self.modal == "filter":
            self.at_filter.draw(p, (left, top, right, above))
        elif self.modal == "quickey":
            self.quickeys.popup(p, (0, top if self.indicators else self.display.head, w, above))
        elif self.modal == "poolcase":
            self.cases.draw(p, (0, top if self.indicators else self.display.head, w, above))
        elif self.modal == "phasepreset":
            self.phase.preset.draw(p, (0, top if self.indicators else self.display.head, w, above))
        elif self.modal == "windows":
            self.windows.draw(p, (0, top if self.indicators else self.display.head, w, above))
        elif self.modal == "fixture_settings":
            self.sheet_settings.draw(p, (0, top if self.indicators else self.display.head, w, above))
        elif self.modal == "display":
            self.display.draw(p, (0, top if self.indicators else self.display.head, w, above))
        elif self.modal and self.modal != "macro":
            self.draw_popup(p, (left, top, right, above))
        p.end()

    def hover(self, event):
        key, tip = self.paint.at(event.x, event.y)
        if key and key.startswith("fixture:"):
            tip = self.dimmer.tip(event.x, event.y, self.sheet.tip(event.x, event.y, tip))
        if tip != self.tip:
            self.tip = tip
            self.canvas.configure(cursor="hand2" if key else "")
            self.request()

    def leave(self, _):
        self.cases.cancel_hold(drop=True)
        self.tip = ""
        self.request()

    def blur_all(self):
        for v in self.displays.all():
            v.section.cancel(True)
            v.selection.setup.cancel()
            v.creategroups.cancel()
            v.swatches.blur()
            v.createpresets.blur()
            v.blur()

    def blur(self, event=None):
        if not event or event.widget in (self.root, self.canvas):
            self.cases.cancel_hold(drop=True)
            if event and self.modal == "poolcase":
                self.cases.close()
            self.timing.drag = None
            self.preset_console.cancel()
            self.timing.links.contact = None
        if event and event.widget is self.root:
            self.timing.cancel()
        if event and event.widget is self.canvas:
            if self.focused and self.focused[0]=="bar:align":
                self.focused=None
            self.cursor.cancel(clear=True)
            if self.calc.drag:
                self.calc.abandon()
                self.focused = None
            self.request()
        if not event or event.widget is self.root:
            self.focused = self.moving = None
            if event and self.modal == "timecontrol":
                self.times.close()
            if event and self.modal == "calc":
                self.calc.cancel()
            self.calc.abandon()
            self.section.cancel(bool(event))
            if event:
                self.play.editor.cancel()
            if event and self.modal == "operator":
                self.operator.cancel()
            if event:
                self.creategroups.cancel()
                self.createpresets.blur()
                self.swatches.blur()
                self.macros.cancel()
            self.screen.cancel()
            self.sheet.cancel()
            self.dimmer.cancel()
            self.cursor.cancel(clear=event is not None)
            self.masters.cancel(bool(event))
            self.color.cancel()
            self.cues.cancel(bool(event))
            self.selection.setup.cancel(bool(event))
            self.phase.cancel(bool(event))
            if self.play:
                self.play.cancel()
            self.request()

    def wheel(self, event):
        if self.guard.active:
            return "break"
        if not self.active or self.screen.editing or self.focused:
            return
        delta = getattr(event, "delta", 0)
        reverse = event.num == 4 or (isinstance(delta, (int, float)) and delta > 0)
        if self.modal:
            if (self.modal == "patch" and (event.num in (4, 5) or delta)
                    and self.patch.wheel(reverse, bool(getattr(event, "state", 0) & 1))):
                return "break"
            return
        key, _ = self.paint.at(event.x, event.y)
        key = key or ""
        if self.keys:
            if key == "edit:DIM" and (event.num in (4, 5) or delta):
                self.section.wheel(event, reverse)
            return "break"
        end = "prev" if reverse else "next"
        if key.startswith("prenc:") and (event.num in (4, 5) or delta):
            self.preset_console.wheel(key,reverse,bool(getattr(event, "state", 0) & 1))
        elif key.startswith("color:") and ":book:" in key and (event.num in (4, 5) or delta):
            self.color.page_book(key,end)
        elif key.startswith("cursor:"):
            self.cursor.wheel(key,reverse)
        elif key.startswith("history:"):
            self.action("history:up" if reverse else "history:down")
        elif key.startswith("selection:") and (event.num in (4, 5) or delta):
            setup = self.selection.setup
            if not setup.drag and not setup.panning and (setup if setup.active else self.selection).zoom != reverse:
                self.action("selection:zoom")
        elif key.startswith(("fixture:", "universe")):
            self.action("fixture:" + end)
        elif key.startswith(("cuepick:", "cue:", "seqsheet:")):
            self.action("cue:" + end)
        elif key.startswith("pbank:"):
            self.action(self.banks.wheel(key,reverse))
        elif key.startswith(("bank:", "editor:")):
            self.action("bar:" + end)
        return "break"

    def escape(self, event=None):
        if self.guard.active:
            return "break"
        if self.active:
            if self.preset_console.drag:
                self.preset_console.cancel()
                self.request()
                return "break"
            if self.screen.frames.drag:
                self.screen.cancel()
                self.request()
                return "break"
            if self.cases.held:
                self.cases.cancel_hold(drop=True)
                return "break"
            if self.banks.menu is not None and self.banks.visible():
                self.banks.action("pbank:back")
                return "break"
            setup = self.selection.setup
            if not self.modal and (setup.drag or setup.panning):
                self.blur()
                return "break"
            self.blur()
            if self.modal == "patch" and self.patch.back():
                return "break"
            if not self.modal and self.windows.escape_delete():
                self.keys = self.section.latched = False
                self.request()
                return "break"
            if self.modal=="timecontrol":
                self.times.close()
                return "break"
            if self.modal=="typing":
                self.typing.close()
                return "break"
            if self.modal=="fast":
                self.fast.close()
                return "break"
            if self.modal=="recent":
                self.recent.close()
                return "break"
            if self.modal == "timing":
                self.timing.cancel()
                return "break"
            if self.modal == "createpresets":
                self.close_creator()
                return "break"
            if self.modal == "swatches":
                if self.swatches.field or self.swatches.confirm:
                    self.swatches.blur()
                else:
                    self.modal = None
                    self.request()
                return "break"
            if self.modal == "creategroups":
                if self.creategroups.preview:
                    self.creategroups.cancel()
                elif self.creategroups.input is not None:
                    self.creategroups.input = None
                    self.request()
                else:
                    self.close_creator()
                return "break"
            if self.modal == "quickey":
                return self.quickeys.back()
            if self.modal == "poolcase":
                return self.cases.back()
            if self.modal == "phasepreset":
                return self.phase.preset.back()
            if self.modal == "windows":
                return self.windows.back()
            if self.modal == "fixture_settings":
                return self.sheet_settings.back()
            if self.modal == "display":
                return self.display.back()
            if self.play.editor.marking:
                self.play.editor.cancel()
                return "break"
            if self.modal == "assign":
                return self.play.editor.back()
            if self.modal == "operator":
                return self.operator.back()
            if self.section.latched:
                self.section.latched = False
                self.request()
                return "break"
            if self.modal == "filter":
                self.at_filter.cancel()
                return "break"
            if self.modal == "macro":
                self.macros.cancel()
                return "break"
            self.macros.cancel()
            if self.cues.menu or self.cues.detail or self.cues.form or self.cues.renumber.selection:
                self.cues.cancel()
                return "break"
            if not self.modal and self.selection.setup.escape():
                return "break"
            if self.screen.quick:
                self.screen.leave()
                return "break"
            if self.phase.menu or self.phase.review:
                self.phase.cancel(True)
                return "break"
            self.phase.cancel(True)
            if self.modal:
                self.calc.cancel()
                self.modal = None
                self.request()
                return "break"
            if self.screen.composer.active:
                return self.screen.composer.escape()
            if self.screen.editing or self.screen.history:
                self.screen.leave()
                return "break"
            self.keys = False
            self.tip = ""
            self.entry.delete(0, "end")
            self.request()
            return "break"

    def keyboard(self, event=None):
        if self.active:
            if self.modal or self.guard.active:
                return "break"
            self.blur()
            self.screen.leave()
            self.calc.cancel()
            self.section.latched = False
            self.keys = not self.keys
            self.entry.focus_set()
            self.request()
            return "break"

    def signature(self, key, area):
        if not self.modal and key and key.startswith("frame:"):
            return self.screen.frames.signature(key,area)
        if not self.modal and key and (key.startswith("pedit:") or key == "screen:customize"):
            return self.screen.composer.signature(key,area)
        if self.modal == "poolcase" and key and key.startswith("case:"):
            return self.cases.signature(key, area)
        if self.modal == "phasepreset" and key and key.startswith("phasepreset:"):
            return self.phase.preset.signature(key, area)
        if self.modal == "windows" and key and key.startswith("win:"):
            return self.windows.signature(key, area)
        if self.windows.delete_touch(key):
            stamp = self.windows.delete_stamp()
            return (key, area, stamp, self.keys, self.modal) if stamp is not None else None
        # A local display draft is independent of the show revision. Losing
        # a SURFACE refresh must not drop a release on an unchanged keypad.
        if key and key.startswith("fixturecfg:"):
            return self.sheet_settings.signature(key, area)
        if self.modal == "display" and key and key.startswith("display:"):
            d = self.display
            return (
                key,
                area,
                self.modal,
                self.process,
                self.desk.proc,
                d.state,
                d.draft,
                d.popup,
                d.digits,
                self.screen.views.screen,
                self.screen.views.panes,
            )
        return (
            key,
            (self.typing.intent() if self.modal=="typing" else
             self.times.intent() if self.modal=="timecontrol" else
             self.fast.intent() if self.modal=="fast" else
             (self.align.state(),self.section.latched) if key in ("key:Align","key:Align Transition") else
             self.recent.intent() if self.modal=="recent" else
             (self.displays.line_revision,line_identity(self.entry)) if key in ("cmd:enter","key:Please","key:Enter") else None),
            (self.timing.layer, self.timing.phase_bank, self.timing.unit, self.timing.step, self.timing.links.snapshot(), self.timing.intent(key))
            if key and (key.startswith(("time:", "timelink:", "ptime:", "pphase:", "pspeed:", "psmaster:", "pmeasure:", "pwidth:", "ptransition:", "paccel:", "pdecel:", "bar:step", "bar:phase"))
                        or key in ("bar:link", "bar:motion", "bar:values")) else None,
            # A second display can turn a draft into a direct recall, or
            # replace the draft that a cue touch was about to overwrite.
            self.displays.line_revision if key and (
                key.startswith(("bank:", "cuepick:", "pbank:"))
                or (key.startswith("fixture:") and key[8:].isdecimal())
            ) else None,
            self.context(),
            self.data.revision if self.live else None,
            self.process,
            self.screen.views.screen,
            self.screen.views.panes,
            area,
            self.keys,
            self.modal,
            self.banks.stamp_key(key) if key and key.startswith("pbank:") else None,
            self.play.identity() if key and key.startswith("exec:") else None,
            (
                self.audition.identity()
                if key
                and key.startswith(
                    (
                        "clock:",
                        "stop:clock",
                        "bar:single",
                        "bar:steps",
                        "bar:step_audition",
                        "bar:sync",
                        "phase:step:",
                        "phase:next",
                        "phase:prev",
                    )
                )
                else None
            ),
        )

    def secondary(self, event):
        if self.screen.frames.second_contact(event.x,event.y):
            return "break"
        if self.cases.secondary(event):
            return "break"
        if self.active and not self.guard.active and not self.modal:
            self.sheet.inspect(event.x, event.y)
            self.dimmer.inspect(event.x, event.y)

    def press(self, event):
        if not self.active:
            return
        if self.screen.frames.second_contact(event.x,event.y):
            return "break"
        self.blur()
        name, _, area = self.paint.hit(event.x, event.y)
        self.canvas.focus_set()
        if self.guard.active:
            self.focused = ("lock", name, area)
            return
        if not self.modal and self.screen.composer.active:
            if self.screen.composer.press(name,event.x,event.y):
                return
            if name and (name.startswith(("pedit:","stop:")) or name=="view:views"):
                self.focused = self.signature(name,area)
            return
        if not self.modal:
            if getattr(event, "state", 0) & 4 and self.cases.secondary(event):
                return "break"
            if self.keys:
                self.section.start(name, event.x, event.y)
            if not self.keys and (
                self.timing.press(name, event)
                or self.preset_console.press(name,area,event)
                or self.cursor.press(name,area,event)
                or self.masters.press(name, area, event.x, event.y)
                or self.color.press(name, area, event.x, event.y)
                or self.cues.press(name, area, event.x, event.y)
                or self.phase.press(name, event.x, event.y)
                or self.selection.setup.press(name, area, event.x, event.y)
                or self.play.press(name, event.x, event.y)
                or self.screen.press(name, event.x, event.y)
            ):
                return
            self.sheet.press(name, event.x, event.y, getattr(event, "state", 0))
            self.dimmer.press(name, event.x, event.y, getattr(event, "state", 0))
            self.calc.press(name, event)
        self.focused = self.signature(name, area)
        self.last_event = time.monotonic()
        if not self.modal and not self.keys:
            self.cases.watch(name, area, event)
        if self.keys or self.modal in ("menu", "operator", "typing", "recent", "fast", "timecontrol") or (name or "").startswith(("seqsheet:", "history:pick:")):
            self.request()

    def motion(self, event):
        if self.cases.moved(event):
            return
        if self.guard.active:
            return
        if self.focused and (self.windows.delete_touch(self.focused[0]) or (self.focused[0] or "").startswith(
            ("case:", "phasepreset:", "type:", "recent:", "fast:", "tm:", "history:pick:", "cmd:enter", "key:Please", "key:Enter", "swatch:", "creategrp:", "makepreset:", "creator:", "seqsheet:", "selection:apply:", "bar:align", "key:Align", "fixturecfg:")
        )):
            name, _, area = self.paint.hit(event.x, event.y)
            if self.signature(name, area) != self.focused:
                self.focused = None
                self.request()
            return
        if (
            self.timing.motion(event.x, event.y)
            or self.preset_console.motion(event.x,event.y)
            or self.cursor.motion(event.x,event.y)
            or self.masters.motion(event.x, event.y)
            or self.color.motion(event.x, event.y)
            or self.cues.motion(event.x, event.y)
            or self.phase.motion(event.x, event.y)
            or self.selection.setup.motion(event.x, event.y)
            or self.sheet.motion(event.x, event.y)
            or self.dimmer.motion(event.x, event.y)
            or self.calc.motion(event.x, event.y)
            or self.play.motion(event.x, event.y)
            or self.screen.motion(event.x, event.y)
        ):
            return

    def release(self, event):
        if self.cases.released(event):
            return
        if self.guard.active:
            pressed, self.focused = self.focused, None
            name, _, area = self.paint.hit(event.x, event.y)
            if name and pressed == ("lock", name, area):
                self.guard.action(name)
            return
        if (
            self.timing.release(event.x, event.y)
            or self.preset_console.release(event.x,event.y)
            or self.cursor.release(event.x,event.y)
            or self.section.finish(event.x, event.y)
            or self.masters.release(event.x, event.y)
            or self.color.release(event.x, event.y)
            or self.cues.release(event.x, event.y)
            or self.phase.release(event.x, event.y)
            or self.selection.setup.release(event.x, event.y)
            or self.sheet.release(event.x, event.y)
            or self.dimmer.release(event.x, event.y)
            or self.calc.release(event.x, event.y)
            or self.play.release(event.x, event.y)
            or self.screen.release(event.x, event.y)
        ):
            return
        pressed, self.focused = self.focused, None
        if (self.keys or self.modal in ("menu", "operator", "typing", "recent", "fast", "timecontrol")
                or pressed and (pressed[0] or "").startswith(("seqsheet:", "history:pick:"))):
            self.request()
        key, _, area = self.paint.hit(event.x, event.y)
        if not pressed or not key or not self.active:
            return
        if self.signature(key, area) != pressed:
            return
        self.tip = ""
        if key.startswith("history:pick:") and not self.modal:
            if time.monotonic()-self.last_event>=.55:
                self.recent.show(key)
        elif key in ("key:Align","key:Align Transition") and not self.modal and time.monotonic()-self.last_event>=.55:
            self.align.control(transition=key=="key:Align Transition",reset=True)
        elif key=="bar:align" and not self.modal and time.monotonic()-self.last_event>=.55:
            self.align.show()
        elif not self.modal and key in ("key:At", "rail:At") and time.monotonic() - self.last_event >= 0.7:
            self.at_filter.open()
        elif (
            not self.modal and key in ("key:Clear", "bar:clear") and time.monotonic() - self.last_event >= 0.7
        ):
            self.clear(True)
        else:
            self.action(key)

    def recall(self, delta):
        if self.history:
            if self.pos==len(self.history):
                if delta>0:
                    return "break"
                self.recall_draft=self.entry.get()
            self.pos = max(0, min(len(self.history), self.pos + delta))
            self.entry.delete(0, "end")
            text=self.history[self.pos] if self.pos<len(self.history) else self.recall_draft
            self.entry.insert(0,text)
            self.entry.icursor("end")
            self.entry.xview_moveto(1.0)
        return "break"

    def execute(self, _event=None, *, repeat=None):
        if self.guard.active:
            return "break"
        if self.modal:
            if self.modal=="typing":
                self.typing.submit()
            elif self.modal == "timing":
                self.timing.action("time:apply")
            elif self.modal == "calc":
                self.calc.key("Please")
            return "break"
        if not self.active or self.desk.closing or self.desk.lost:
            return "break"
        current = self.entry.get()
        line_revision = self.displays.line_revision
        text = current if repeat is None else repeat
        if not text.strip():
            return "break"
        if not text.replace("\t"," ").isprintable():
            self.reject("Une seule ligne, sans caractère de contrôle.")
            return "break"
        try:
            read=fast_executor(text)
        except ValueError as exc:
            self.reject(str(exc))
            return "break"
        if read is not None:
            self.fast.begin(read,text,repeat is not None,next(TAGS))
            return "break"
        if text.upper().split()[0] in ("TIMEVIEW","TIMEEDIT"):
            self.reject("Utiliser Prog Time ou Exec Time depuis la barre des encodeurs.")
            return "break"
        if text.upper().split()[0] in ("FASTVIEW","FASTEXEC"):
            self.reject("Utiliser >>> ou <<< suivi de Executor et de son numéro.")
            return "break"
        menu = " ".join(text.strip().lower().split())
        if menu in ("menu displays", 'menu "displays"'):
            self.history.append(text)
            self.pos = len(self.history)
            self.entry.delete(0, "end")
            self.windows.outputs()
            return "break"
        if menu in ("menu displayconfig", 'menu "displayconfig"'):
            self.history.append(text)
            self.pos = len(self.history)
            self.entry.delete(0, "end")
            self.display.open()
            return "break"
        if text.upper().split()[:1] == ["STEP"]:
            try:
                self.audition.command(text, repeat=repeat is not None)
            except ValueError as exc:
                self.reject(str(exc))
            else:
                self.history.append(text)
                self.pos = len(self.history)
                self.entry.delete(0, "end")
            return "break"
        if self.align.execute(text,repeat=repeat is not None):
            return "break"
        if self.windows.execute(text):
            return "break"
        if self.at_filter.execute(text):
            return "break"
        if text.upper().split()[:2] == ["SELECT", "SEQUENCE"]:
            words = text.split()
            if (
                len(words) != 3
                or not words[2].isascii()
                or not words[2].isdigit()
                or len(words[2]) > 5
                or not 1 <= int(words[2]) <= 65535
            ):
                self.reject("Utilise Select Sequence suivi d’un numéro de 1 à 65535.")
            else:
                self.sequence = int(words[2])
                self.cue_start = 0
                self.entry.delete(0, "end")
                self.history.append(text)
                self.pos = len(self.history)
                self.reset()
            return "break"
        process = self.process
        revision = self.data.revision if self.live else None
        try:
            command = translate_label(text, self.sequence)
            if command is not None:
                command = f"PARTEDIT {revision} {command}"
            if command is None:
                command = translate_autocreate(text, revision)
            if command is None:
                command = translate_tool(text, revision)
            if command is None:
                command = translate_individual(text, revision)
            if command is None:
                command = capture_command(text, revision)
            if command is None:
                command = translate_preset(text, revision)
            if command is None:
                command = blind_command(text, self.data if self.live else None)
            if command is None:
                command = translate_programmer(text, self.sequence)
            if command is None:
                command = translate(text, self.sequence)
        except ValueError as exc:
            self.reject(str(exc))
            return "break"
        if command is None and text.upper().split()[:1] == ["GROUP"]:
            command = " ".join(text.upper().split())
        if repeat is not None and (not command or revision is None):
            self.reject("Relire la commande avant de la rejouer.")
            return "break"
        if command and revision is None:
            self.reject("Attendre la lecture du pupitre puis valider de nouveau.")
            return "break"
        if command and (command.startswith(("STOREGROUP ", "STORE ")) or " PRESETKEY OVERWRITE " in command):
            note = (
                "Ce remplacement affecte tous les appareils liés, y compris hors sélection."
                if " PRESETKEY " in command
                else "Une entrée portant le même numéro peut être remplacée."
            )
            if not messagebox.askyesno(
                "Store", "Enregistrer avec cette commande ? " + note + "\n\n" + text[:156], parent=self.root
            ):
                return "break"
            if (
                not self.live
                or self.process is not process
                or revision != self.data.revision
                or self.guard.active or self.modal or current != self.entry.get()
                or line_revision!=self.displays.line_revision
            ):
                self.reject("Le spectacle ou le pupitre a changé. Enregistrement annulé.")
                return "break"
        if repeat is None:
            self.entry.delete(0, "end")
        self.history.append(text)
        self.pos = len(self.history)
        if command is None:
            self.desk.execute_line(text)
            self.pending = None
            self.refetch = True
            self.next_read = 0
        elif text.isprintable() and len(text.encode("utf-8"))<=1024:
            # Only translated operator input can be recalled from the on-screen log.
            display=self.displays
            display.main.log(InputLine(text))
            display.local_echo=""
            try:
                self.send(command)
            finally:
                display.local_echo=None
        else:
            self.send(command)
        self.request()
        return "break"

    def focus_line(self):
        if not self.active or self.guard.active or self.modal:
            return
        if self.geometry is None:
            self.display.restore_line = True
            self.request()
            self.root.after_idle(self._focus_available_line)
        else:
            self.entry.focus_set()

    def _focus_available_line(self):
        if self.active and not self.guard.active and not self.modal and self.geometry is not None:
            self.entry.focus_set()

    def insert(self, text):
        entry = self.entry
        current = entry.get()
        if (
            current
            and not current.endswith(" ")
            and not (current[-1] in "0123456789." and text in "0123456789.")
        ):
            entry.insert("end", " ")
        entry.insert("end", text)
        entry.icursor("end")
        self.focus_line()

    def open_creator(self, kind="creategroups"):
        if (
            kind not in ("creategroups", "createpresets")
            or self.guard.active
            or not self.active
            or self.desk.lost
            or self.desk.closing
        ):
            return
        self.blur()
        self.keys = False
        self.modal = kind
        self.canvas.focus_set()
        self.request()

    def close_creator(self):
        self.creategroups.cancel()
        self.createpresets.blur()
        self.modal = None
        self.request()

    def draw_creator(self, p, box):
        x, y, r, b = box
        s = min(p.scale, (r - x) / 780, (b - y) / 300)
        h = round(39 * s)
        p.region("blank", box)
        p.box(x, y, r, b, BLACK)
        panels.heading(
            p,
            (x, y, r, y + h),
            "Show Creator",
            "blank",
            (("creator:menu", "Menu", 80, False), ("creator:close", "×", 49, False)),
            "grid",
        )
        y += h
        left = x + round(min(152 * s, (r - x) * 0.18))
        items = [
            ("creategroups", "Create Groups"),
            ("createpresets", "Create Presets"),
            ("swatches", "Color Presets"),
            ("patch", "Patch"),
            ("gridview", "Selection Grid"),
            ("preset_batch", "Edit Presets"),
            ("tools", "More…"),
        ]
        side = min(max(28, round(54 * s)), (b - y) / len(items))
        for i, (op, label) in enumerate(items):
            on = self.modal == op
            p.button(
                (x, y + i * side, left - 1, y + (i + 1) * side),
                "creator:" + op,
                label,
                on,
                size=13,
                bg="#565663" if on else KEY,
                edge=YELLOW if on else "",
                bold=on,
            )
        getattr(self, self.modal).draw(p, (left, y, r, b))

    def creator_action(self, key):
        if key.startswith("creator:"):
            op = key.split(":", 1)[1]
            if op == self.modal:
                return
            self.close_creator()
            if op in ("creategroups", "createpresets"):
                self.open_creator(op)
            elif op == "swatches":
                self.open_swatches()
            elif op == "menu":
                self.menu()
            elif op == "tools":
                self.menu()
                self.main_menu.open("create")
            elif op == "patch":
                self.open_sheet("patch")
            elif op in ("preset_batch", "gridview"):
                self.pick_menu(op)
            return
        getattr(self, self.modal).action(key)

    def open_swatches(self):
        self.open_sheet("swatches")

    def open_sheet(self, kind):
        if self.guard.active or not self.active or self.desk.lost or self.desk.closing:
            return
        self.blur()
        self.keys = False
        self.modal = kind
        self.request()

    def sheet_overlay(self, p, box):
        x, y, r, b = box
        stop = y + round(38 * p.scale)
        name, icon = {
            "patch": ("Patch", "lamp"),
            "mapper": ("MadMapper", "display"),
            "swatches": ("Color Presets", "wheel"),
        }[self.modal]
        p.region("blank", box)
        controls = ()
        if self.modal == "patch":
            controls = (("sheetwin:insert", "Insert New Fixtures", 173, True), ("sheetwin:rdm", "RDM", 76, False))
        controls += (("sheetwin:menu", "Menu", 86, False), ("sheetwin:close", "×", 50, False))
        if (self.modal == "patch" and not self.patch.in_types and not self.patch.edit
                and r-x >= max(720, 876*p.scale) and b-y >= 267):
            # Live Patch uses one heading across the table and its navigation.
            # The same patch pane embedded in a view still owns its own bar.
            stop = y+round(46*p.scale)
            p.box(x,y,r,stop,BLACK)
            edge = r
            for action, caption, width, lit in reversed(controls):
                start = edge-round(width*p.scale)
                p.button((start,y,edge,stop),action,caption,lit,size=21 if caption=="×" else 13)
                edge=start
            self.patch.draw(p, (x, stop, r, b), overlay=True, toolbar=(x,y,edge,stop))
            return
        panels.heading(
            p,
            (x, y, r, stop),
            name,
            "blank",
            controls,
            icon,
        )
        if self.modal == "patch":
            self.patch.draw(p, (x, stop, r, b), overlay=True)
        else:
            getattr(self, self.modal).draw(p, (x, stop, r, b))

    def open_patch_mode(self, universe, fid, model=None, *, delete=False):
        sheet = self.patch
        if (not self.live or not self.active or self.modal != "patch" or self.guard.active
                or sheet.universe != universe or not sheet.key or sheet.key != sheet._context()):
            return
        if sheet.in_types:
            if delete or not model:
                return
            match = sheet.types.replacement()
            if not match or match[1] != model:
                return
            row = match[0]
        else:
            row = sheet.selected
            if not row or not sheet.rows or row not in sheet.rows:
                return
        if row.ident != fid or row.universe != universe or self.data.revision != sheet.key[1]:
            return
        self.blur()
        self.desk.open_fixture_review(row, sheet.key[1], delete=delete, model=model)

    def open_patch(self, universe, fid):
        if (
            not self.live
            or self.guard.active
            or self.modal not in (None, "patch")
            or self.patch.universe != universe
            or not self.patch.key
            or self.patch.key[1] != self.data.revision
        ):
            return
        row = self.patch.selected
        if (row.ident if row else None) != fid:
            return
        self.blur()
        desk = self.desk
        if desk.patchbay is not None:
            desk.patchbay.win.lift()
            if desk.patchbay.current != universe or (fid and desk.patchbay.chosen != (str(fid),)):
                self.reject("Éditeur de patch déjà ouvert. Sa sélection a été conservée.")
            return
        desk.open_patchbay()
        editor = desk.patchbay
        if editor and editor.session is self.process:
            editor.current = universe
            editor.universe.set(universe)
            editor.destination.set(universe)
            if fid:
                editor.lookup.set(fid)
            editor.refresh(expected=row)

    def open_mapper(self, sequence, cue):
        if (
            not self.live
            or self.guard.active
            or self.modal not in (None, "mapper")
            or self.sequence != sequence
            or not self.mapper.key
            or self.mapper.key[0] != self.data.revision
            or self.mapper.key[2] != cue
            or not cue
        ):
            return
        self.blur()
        desk = self.desk
        if desk.mapper_link is None:
            desk.open_mapper_link()
        bridge = desk.mapper_link
        if not bridge or bridge.closed:
            return
        if bridge.cues:
            editor = bridge.cues
            editor.win.lift()
            if (editor.seq.get(), editor.cue.get()) != (str(sequence), str(cue)):
                self.reject("L’éditeur MadMapper est déjà ouvert sur une autre cue.")
            return
        if bridge.pending or bridge.confirm:
            bridge.win.lift()
            self.reject("Termine la commande MadMapper en cours.")
            return
        bridge.open_cues()
        if bridge.cues:
            editor = bridge.cues
            editor.seq.set(str(sequence))
            editor.cue.set(str(cue))
            editor.open()

    def open_timeline(self):
        if self.live and not self.guard.active and not self.modal:
            self.blur()
            self.desk.open_timeline()

    def open_recipes(self, sequence, cue):
        if not self.live or self.guard.active or self.modal or self.sequence != sequence:
            return
        self.blur()
        editor = self.desk.recipes
        target = f"{sequence}:{cue}"
        if editor is not None:
            editor.win.lift()
            if editor.target == target:
                return
            if (
                editor.closed
                or editor.sending
                or editor.pending
                or editor.batch
                or editor.confirm
                or editor.reload_task
                or editor.dirty
                or (not editor.target and (editor.cue.get() or editor.sequence.get() != "1"))
            ):
                self.reject("Édition en cours. Termine la recette ouverte avant de changer de cue.")
                return
        else:
            self.desk.open_recipes()
            editor = self.desk.recipes
        if editor is not None and not editor.closed:
            editor.sequence.set(str(sequence))
            editor.cue.set(str(cue))
            editor.open()

    def reject(self, reason):
        self.tip = ""
        self.desk.note("ERR " + reason)

    def send(self, command):
        if self.guard.active and command != "STOP ALL":
            return
        if not self.active or self.desk.lost or self.desk.closing:
            return
        if command.split(" ", 1)[0] in ("STORE", "STOREGROUP", "BATCH", "GROUP", "CLEAR", "SET", "SELECT"):
            if not self.live:
                self.reject("Attendre la nouvelle lecture du pupitre.")
                return
            command = f"SURFEDIT {self.data.revision} {command}"
        if self.displays.local_echo is not None:
            self.displays.local_echo="> "+command.strip()
        self.desk.dispatch(command)
        self.refetch = True
        self.pending = None
        self.next_read = 0
        self.request()

    def input_code(self, attr):
        self.calc.begin(attr)

    def check_indicators(self):
        d = self.desk
        override = d.override_status
        notes = self.audition.indicators()
        if override.last and override.last[0]:
            notes.append(("repere", str(override.action.cget("text")), False))
        if override.stop.winfo_manager():
            notes.append(("override", "Stop · Repérage", True))
        for key, button in (("tempo", d.tempo_stop), ("mtc", d.mtc_stop), ("ltc", d.line_stop)):
            if button.winfo_manager():
                notes.append((key, str(button.cget("text")), True))
        usb = getattr(d, "usb_stop", None)
        if usb is not None and usb.winfo_manager():
            notes.append(("usb", str(usb.cget("text")), True))
        if tuple(notes) != self.indicators:
            self.indicators = tuple(notes)
            self.request()

    def safety(self, p, left, right, top=0, *, dock_usb=False):
        notes = tuple(note for note in self.indicators if not dock_usb or note[0] != "usb")
        if not notes:
            return top
        step = (right - left) / len(notes)
        height = round(36 * p.scale)
        for i, (key, title, stop) in enumerate(notes):
            a = left + i * step
            p.button(
                (a, top + 1, a + step, top + height),
                "stop:" + key,
                title,
                fg=WHITE if stop else YELLOW,
                bg="#a33334" if stop else "#513e23",
                bold=True,
                tip=title,
            )
        return top + height

    def release_safety(self, key):
        d = self.desk
        self.blur()
        if key == "stop:all":
            for peer in self.displays.all():
                peer.times.reset()
            self.fast.close()
            self.send("STOP ALL")
        elif key == "stop:clock":
            self.audition.edit("OFF")
        elif key.startswith("stop:clock"):
            if not self.guard.active and not self.modal:
                self.audition.action("bar:steps")
        elif key == "stop:repere":
            d.open_overrides()
        elif key == "stop:override":
            d.override_status.request("OFF")
        elif key == "stop:usb":
            d.usb_watch.cut()
        elif key == "stop:mtc":
            d.stop_mtc()
        elif key == "stop:tempo":
            d.stop_tempo()
        elif key == "stop:ltc":
            d.stop_line_time()
        self.check_indicators()

    def menu(self, help_only=False, power=False):
        if self.guard.active:
            return
        self.blur()
        self.main_menu.open("power" if power else "")
        self.keys = False
        self.modal = "help" if help_only else "menu"
        self.request()

    def recall_panel(self, kind):
        for number, view in self.screen.views.slots.items():
            if any(w.kind == kind for w in view.panes):
                self.screen.choose(number)
                return True
        return False

    def draw_help(self, p, box):
        x, y, r, b = box
        s = p.scale
        w = r - x
        head = 36 * s
        tools = (("help:guides", "Guides", 86, False), ("rail:Menu", "Menu", 74, False))
        if w < 251*s:
            tools = tools[:1] if w >= 168*s else ()
        panels.heading(p, (x, y, r, y + head), "Help", "rail:Help", tools, "?")
        self.help_lines(p, (x, y + head, r, b))

    def help_lines(self, p, box):
        x, y, r, b = box
        s = p.scale
        w = r - x
        lines = (
            ("F2  /  F3  /  F10", "Menu  /  Command Section  /  ShCuts"),
            ("F1  /  F4  /  F7", "At Filter  /  Masters  /  Custom Masters"),
            ("F5  /  F8  /  F9", "Playbacks  /  Encodeurs  /  Desk Lock"),
            ("Fixture 1 Thru 8 At 75", "Sélection et intensité en une commande"),
            ("Next  /  Previous  /  Set", "Parcourir les rangs et retrouver la sélection"),
            ("Store Group 1", "Enregistrer la sélection dans un groupe"),
            ("Store Preset 1.5", "Mémoriser le niveau du dimmer au preset 5"),
            ("At Preset 1.5", "Lier le dimmer au preset 5"),
            ("Store Sequence 1 Cue 1 Fade 1.5", "Créer une mémoire avec un fondu de 1,5 s"),
            ("Clear", "Touche · Sélection, activation, puis valeurs"),
            ("Goto Sequence 1 Cue 1", "Lancer la cue 1 de la séquence 1"),
            ("Go+  /  Pause  /  Go-", "Cue suivante, pause ou reprise, cue précédente"),
            ("Off Sequence 1", "Arrêter la séquence 1"),
            ("Ctrl L  /  Esc", "Ligne de commande  /  Fermer ou effacer"),
            ("View", "L’œil à droite ouvre la grille des fenêtres"),
            ("Shift F2", "Diagnostic DMX ou retour au pupitre"),
        )
        if (b - y) < len(lines) * 20 * s:
            lines = lines[: max(1, int((b - y) / (20 * s)))]
        for i, (code, label) in enumerate(lines):
            step = (b - y) / len(lines)
            a = y + i * step
            p.box(x + 4, a + 1, r - 4, a + step - 1, "#27272e" if i % 2 else "#1d1d22")
            p.txt(x + 15 * s, a + step / 2, code, YELLOW, 14, "w", width=w * 0.45 - 20 * s, mono=True)
            p.txt(x + w * 0.45, a + step / 2, label, WHITE, 14, "w", width=w * 0.55 - 14 * s)

    def draw_popup(self, p, box):
        if self.modal == "assign":
            self.play.editor.draw(p, box)
            return
        if self.modal == "operator":
            self.operator.draw(p, box)
            return
        if self.modal in ("creategroups", "createpresets"):
            self.draw_creator(p, box)
            return
        if self.modal in ("patch", "mapper", "swatches"):
            self.sheet_overlay(p, box)
            return
        if self.modal == "menu":
            self.main_menu.draw(p, box)
            return
        left, top, right, bottom = box
        p.region("menu:close", box, "Fermer")
        s = p.scale
        w = min(right - left - 36 * s, 1020 * s)
        h = min(bottom - top - 20 * s, 470 * s)
        x, y = (left + right - w) / 2, (top + bottom - h) / 2
        r, b = x + w, y + h
        p.box(x - 5, y - 5, r + 5, b + 5, "#020203")
        p.box(x, y, r, b, "#16161b", "#787983")
        p.region("blank", (x, y, r, b))
        head = 38 * s
        panels.heading(
            p,
            (x + 1, y + 1, r - 1, y + head),
            "Help",
            "blank",
            (("menu:guides", "Guides", 88, False), ("menu:home", "Menu", 80, False), ("menu:close", "×", 48, False)),
            "?",
        )
        self.help_lines(p, (x, y + head, r, b))

    def refresh_save_phase(self):
        phase = getattr(getattr(self.desk, "live_save", None), "surface_phase", "ready")
        if phase != self.save_phase:
            self.save_phase = phase
            if phase != "ready":
                self.display.cancel_notice()
            self.request()

    def quick_save(self, operation):
        """A held Verify key can never become a Start, even on another display."""
        if not self.active or self.guard.active or self.desk.lost or self.desk.closing:
            return
        if self.process is None or self.process is not self.desk.proc:
            self.reject("Attendre la reconnexion du pupitre.")
            return
        save = self.desk.live_save
        self.refresh_save_phase()
        if self.save_phase == "check":
            if operation == "save_check":
                save.check()
            else:
                self.reject("Vérifier le dernier enregistrement avant de sauvegarder.")
        elif self.save_phase == "ready" and operation == "save":
            # Preserve the existing manual path when autosave is enabled.
            # The engine forbids LIVESAVE START in this mode. Never send
            # SAVE after a refusal, a delayed reply or a lost ticket.
            feed = self.desk.readout.feed
            if (feed.process is self.process and feed.view and not feed.refreshing
                    and feed.view.auto == "ON"):
                self.send("SAVE")
            else:
                self.display.cancel_notice()
                save.start()
        self.refresh_save_phase()

    def pick_menu(self, key):
        if key == "create" and self.modal == "menu" and not self.main_menu.page:
            self.open_creator()
            return
        if self.modal == "menu" and self.main_menu.select(key):
            return
        if key == "display":
            self.display.open()
            return
        if key == "fixture_types":
            self.open_sheet("patch")
            if self.modal == "patch":
                self.patch.open_types()
            return
        if key in ("patch", "mapper"):
            self.open_sheet(key)
            if (key == "patch" and self.live and self.data.revision == 0 and not self.data.total
                    and self.modal == "patch" and hasattr(self.desk, "open_fixture_add")):
                self.desk.open_fixture_add(universe=self.patch.universe)
            return
        if key == "operator":
            self.operator.open()
            return
        self.modal = None
        self.request()
        if key == "close":
            return
        if key == "home":
            self.menu()
        elif key == "help":
            self.menu(True)
        elif key == "guides":
            self.desk.open_guides()
        elif key in ("save", "save_check", "save_busy"):
            self.quick_save(key)
        elif key == "load":
            self.send("LOAD")
        elif key == "lock":
            self.guard.toggle()
        elif key == "spaces":
            self.desk.workspaces.organize()
        elif key == "classic":
            self.hide()
        elif key == "keys":
            self.keyboard()
        elif key == "views":
            self.screen.action("view:views")
        elif key == "detach" and self.desk.shared:
            self.desk.detach()
        elif key == "exit":
            self.desk.close()
        elif key in DIALOGS:
            getattr(self.desk, "open_" + key)()

    def action(self, key):
        if not self.active or self.guard.active or not key or key == "blank":
            return
        if key.startswith("calc:"):
            if self.modal == "calc":
                self.calc.key(key[5:])
            return
        if key.startswith("stop:"):
            self.release_safety(key)
            return
        if not self.modal and self.screen.composer.active:
            if key.startswith("pedit:"):
                self.screen.composer.act(key[6:])
            elif key in ("view:views","screen:done"):
                self.screen.composer.escape()
            return
        if self.modal=="typing":
            self.typing.action(key)
            return
        if self.modal=="timecontrol":
            self.times.action(key)
            return
        if self.modal=="fast":
            self.fast.action(key)
            return
        if self.modal=="recent":
            self.recent.action(key)
            return
        if self.modal == "timing":
            self.timing.action(key)
            return
        if self.modal=="align" and not key.startswith("stop:"):
            self.align.action(key)
            return
        if self.modal == "quickey":
            self.quickeys.action(key)
            return
        if self.modal == "poolcase":
            self.cases.action(key)
            return
        if self.modal == "phasepreset":
            self.phase.preset.action(key)
            return
        if self.modal == "windows":
            if key == "rail:Displays" and self.windows.mode == "output":
                self.windows.close()
                return
            self.windows.action(key)
            return
        if self.modal == "fixture_settings":
            self.sheet_settings.action(key)
            return
        if self.modal == "display":
            self.display.action(key)
            return
        if self.modal in ("creategroups", "createpresets"):
            self.creator_action(key)
            return
        if self.modal in ("patch", "mapper", "swatches"):
            if key == "sheetwin:rdm" and self.modal == "patch":
                self.desk.open_rdm(universe=self.patch.universe)
            elif key == "sheetwin:insert" and self.modal == "patch":
                self.desk.open_fixture_add(universe=self.patch.universe)
            elif key == "sheetwin:menu":
                self.menu()
            elif key == "sheetwin:close":
                self.escape()
            else:
                getattr(self, self.modal).action(key)
            return
        if key.startswith("menu:"):
            if self.modal in ("menu", "help"):
                self.pick_menu(key[5:])
            return
        if self.modal == "clock" and key.startswith("clock:"):
            self.audition.action(key)
            return
        if self.modal == "assign" and self.play.editor.action(key):
            return
        if self.modal == "operator" and self.operator.action(key):
            return
        if self.modal == "filter" and self.at_filter.action(key):
            return
        if self.modal:
            return
        if key == "fixture:add":
            if self.live and self.modal is None:
                self.blur()
                self.desk.open_fixture_add(universe=self.universe)
            return
        if key == "fixturecfg:open":
            self.sheet_settings.open()
            return
        if key == "rail:Patch":
            self.open_sheet("patch")
            return
        if key == "rail:Displays":
            self.windows.outputs()
            return
        if key == "rail:Configure":
            self.display.open()
            return
        if key == "display:line":
            self.focus_line()
            return
        if key == "rail:Filter":
            self.at_filter.open()
            return
        if key == "rail:Keys":
            self.keyboard()
            return
        if key == "cmd:keyboard":
            self.typing.open()
            return
        if key == "cmd:views":
            self.display.toggle_views()
            return
        if key == "history:close":
            if self.screen.history:
                self.screen.leave()
            return
        if key == "cmd:shcuts":
            self.section.action("ShCuts")
            return
        if (
            self.preset_console.action(key)
            or self.spread.action(key)
            or self.layout.action(key)
            or self.content.action(key)
            or self.recipes.action(key)
            or self.timeline.action(key)
            or self.patch.action(key)
            or self.mapper.action(key)
            or self.swatches.action(key)
            or self.banks.action(key)
            or self.quickeys.action(key)
            or self.dmx.action(key)
            or self.selection.action(key)
            or self.masters.action(key)
            or self.color.action(key)
            or self.cues.action(key)
            or self.macros.action(key)
            or self.phase.action(key)
            or self.dimmer.action(key)
            or self.sheet.action(key)
            or self.play.action(key)
            or self.screen.action(key)
        ):
            return
        if self.stage and self.stage.action(key):
            self.request()
            return
        if key == "rail:Hide":
            self.rail = not self.rail
            self.request()
            return
        if key == "rail:Xkeys":
            if not self.keys:
                self.keyboard()
            else:
                self.desk.open_action_editor()
            return
        if key == "bar:steps" and self.display.state.screen_encoder and self.encoders and not self.timing.is_step:
            if not (self.audition.state and self.audition.state.step):
                self.timing.choose(self.timing.last_step)
                return
        if key.startswith("bar:step_"):
            self.timing.step_key(key)
            return
        if key in ("bar:sync", "bar:single", "bar:steps"):
            self.audition.action(key)
            return
        if key in ("bar:prog_time","bar:exec_time"):
            self.times.open("EXEC" if key=="bar:exec_time" else "PROG")
            return
        if key == "bar:phaser" and self.recall_panel("phaser"):
            return
        if key == "bar:motion" and self.display.state.screen_encoder and self.encoders and not self.timing.overall:
            self.timing.choose(self.timing.last_overall)
            return
        if key.startswith("bar:phase_"):
            if not self.timing.overall:
                return
            if key == "bar:phase_unit":
                self.timing.cycle_rate_unit()
            elif key == "bar:phase_editor":
                self.desk.open_motion()
            elif key in ("bar:phase_abs", "bar:phase_rel"):
                self.relative = key == "bar:phase_rel"
                self.timing.choose(self.timing.layer)
            elif key in ("bar:phase_angle", "bar:phase_speed", "bar:phase_master", "bar:phase_measure"):
                self.timing.overall_key(key)
            return
        if key == "bar:values" and self.timing.phaser:
            self.timing.choose(None)
            return
        if key in TIME_LAYERS and self.display.state.screen_encoder:
            self.timing.choose(TIME_LAYERS[key])
            return
        if key.startswith(("ptime:", "pphase:", "pspeed:", "psmaster:", "pmeasure:", "pwidth:", "ptransition:", "paccel:", "pdecel:")):
            if not self.timing.layer or not key.startswith(self.timing.prefix) or key.count(":")!=2:
                return
            _, operation, target = key.split(":", 2)
            if operation == "edit":
                self.timing.open(target)
            elif operation == "dim":
                self.timing.shortcut(target)
            return
        if key in ACTIONS:
            getattr(self.desk, "open_" + ACTIONS[key])()
        elif key == "help:guides":
            self.desk.open_guides()
        elif key in ("rail:Menu", "rail:Power", "rail:Help"):
            self.menu(key == "rail:Help", key == "rail:Power")
        elif key == "rail:At":
            self.insert("At")
        elif key == "rail:Encoders":
            self.encoders = not self.encoders
            self.timing.reset()
            self.align.reset()
            self.link_values = False
        elif key == "classic":
            self.hide()
        elif key.startswith("view:"):
            getattr(self.desk, "open_" + VIEWS[key.split(":")[1]])()
        elif key == "cmd:enter":
            self.execute()
        elif key == "history:focus":
            self.focus_line()
        elif key == "history:clear":
            self.lines.clear()
            self.screen.history_offset = 0
        elif key in ("history:up", "history:down", "history:bottom"):
            shift = 3 if key == "history:up" else -3
            end = max(0, len(self.lines) - self.screen.history_size)
            self.screen.history_offset = (
                0 if key == "history:bottom" else max(0, min(end, self.screen.history_offset + shift))
            )
        elif key in ("cmd:save", "cmd:save_check", "cmd:save_busy"):
            self.quick_save(key[4:])
        elif key in ("cmd:undo", "cmd:redo"):
            self.send(key[4:].upper())
        elif key == "fixture:grid":
            self.sheet_settings.cycle()
        elif key in ("bar:unit", "fixture:unit"):
            modes = ("Percent", "DMX", "16 Bit")
            self.unit = modes[(modes.index(self.unit) + 1) % 3]
        elif key.startswith("feature:"):
            self.feature = int(key[8:])
            self.bank = 0
            panels.normalize_bank(self)
        elif key == "bar:link":
            if self.timing.layer:
                self.timing.linked()
                return
            self.align.reset()
            self.link_values = not self.link_values
            self.feedback = "Link Values · Feature" if self.link_values else "Link Values · Single"
            self.shade = YELLOW if self.link_values else SOFT
        elif key in ("bar:relative", "bar:absolute"):
            if self.timing.layer:
                self.timing.choose(None)
            self.relative = key == "bar:relative"
        elif key == "bar:bank":
            width = panels.encoder_capacity(self)
            self.bank = (self.bank + 1) % max(
                1, (len(panels.available_groups(self.data)[self.feature][1]) + width - 1) // width
            )
        elif key in ("bar:prev", "bar:next"):
            if self.banks.visible():
                self.banks.action("pbank:"+key[4:])
                return
            self.base = 1 + step(self.base - 1, 65535, self.pool_visible, key.endswith("prev"))
            self.reset()
        elif key.startswith("universe"):
            if key == "universe":
                n = simpledialog.askinteger(
                    "Univers",
                    "Univers DMX",
                    minvalue=1,
                    maxvalue=32768,
                    initialvalue=self.universe,
                    parent=self.root,
                )
            else:
                n = self.universe + (-1 if key.endswith("prev") else 1)
            if n and 1 <= n <= 32768:
                self.universe = n
                self.desk.universe.delete(0, "end")
                self.desk.universe.insert(0, str(n))
                self.start = 0
                self.reset()
        elif key == "bar:align":
            if self.timing.layer:
                return
            self.align.control()
        elif key == "bar:values":
            self.desk.open_programmer()
        elif key.startswith("edit:"):
            self.input_code(key[5:])
        elif key.startswith("key:"):
            self.section.action(key[4:])
        elif not self.live:
            self.reject("Lecture en attente. Vérifier la liaison.")
        elif key in ("fixture:next", "fixture:prev", "cue:prev", "cue:next"):
            reverse = key.endswith(":prev")
            if key.startswith("cue:"):
                self.cue_start = step(self.cue_start, self.data.cue_total, self.cue_visible, reverse)
            else:
                self.start = step(self.start, self.data.total, self.visible, reverse)
            self.reset()
        elif key.startswith("fixture:"):
            ident = key[8:]
            if not any(str(f.id) == ident for f in self.data.fixtures + self.extension.fixtures()):
                self.reject("Fiche périmée. Relire la feuille.")
                return
            if self.entry.get().strip():
                self.insert(
                    ident
                    if self.entry.get().strip().lower().endswith(("fixture", "+", "thru"))
                    else "Fixture " + ident
                )
            else:
                self.send("SELECT " + ident)
        elif key.startswith("bank:"):
            self.pool(key)
        elif key.startswith("at:"):
            self.send(f"PROGEDIT {self.data.revision} SET DIM " + str((int(key[3:]) * 65535 + 50) // 100))
        elif key == "bar:clear":
            self.clear()
        elif key == "bar:blind":
            self.send(blind_command("Preview Off" if self.data.blind else "Blind", self.data))
        elif key.startswith("cuepick:"):
            self.entry.delete(0, "end")
            self.insert(f"Goto Sequence {self.sequence} Cue " + key.split(":")[1])
        elif key in ("cue:go", "cue:back", "cue:off"):
            self.send({"cue:go": "NEXT ", "cue:back": "BACK ", "cue:off": "STOP "}[key] + str(self.sequence))
        self.request()

    def clear(self, long=False):
        if self.entry.get():
            self.entry.delete(0, "end")
            return
        if not self.live:
            self.reject("Vérifier la feuille avant d’effacer.")
        elif long or self.data.clear != "EMPTY":
            self.send(f"PROGEDIT {self.data.revision} " + ("CLEAR" if long else CLEAR_STEP))

    def pool(self, key):
        _, kind, number = key.split(":")
        item = next((cell for cell in self.data.pools if cell.id == int(number)), None)
        if not item:
            return
        if self.entry.get().strip():
            title = {"group": "Group", "preset": "Preset", "seq": "Sequence"}[kind]
            self.insert(
                number if self.entry.get().strip().lower().endswith(title.lower()) else title + " " + number
            )
        elif kind == "group":
            if item.group:
                self.send("GROUP " + number)
            else:
                self.insert("Store Group " + number)
        elif kind == "preset":
            if item.preset:
                self.send(touch_preset(number, self.data.revision))
            else:
                self.insert("Store Preset " + number)
        else:
            self.sequence = int(number)
            self.cue_start = 0
            if not self.screen.uses("sequence") and 3 in self.screen.views.slots:
                self.screen.choose(3)
            self.reset()


def step(start, total, count, reverse):
    candidate = start + (-count if reverse else count)
    return max(0, candidate) if candidate < total else start
