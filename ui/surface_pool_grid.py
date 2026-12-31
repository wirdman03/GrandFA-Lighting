"""Pool tiles drawn from the current show. No inference from live DMX levels."""
import math
import unicodedata

if __package__:
    from .surface_views import EFFECTS
    from .surface_data import visible_rgb
    from .surface_paint import BLACK, WHITE, SOFT, YELLOW, CYAN, BAR, KEY, SELECT
else:
    from surface_views import EFFECTS
    from surface_data import visible_rgb
    from surface_paint import BLACK, WHITE, SOFT, YELLOW, CYAN, BAR, KEY, SELECT


GROUP, PRESET = "#004080", "#008080"
EMPTY, FILLED = "#0f0f12", "#26262c"
INACTIVE, FAINT = "#73737e", "#50505a"
ACTIVE, PARTIAL = "#00cb49", "#ffdc12"
DISPLAY = {"both": "Text and Symbol", "text": "Text", "symbol": "Symbol"}
ACTIONS = {"auto": "SelFix/At", "at": "At", "extract": "SelFix/Extract", "none": "None"}
BADGES = {"at": "At", "extract": "X", "none": "–"}
LABELS = {"R":"Red", "G":"Green", "B":"Blue", "W":"White", "UV":"UV", "CTO":"CTO",
          "CTB":"CTB", "CCT":"CCT", "A":"Amber", "C":"Cyan", "M":"Magenta", "Y":"Yellow"}


def bar(cell, selected):
    if cell.kind == "H":
        return ACTIVE if cell.compatible and cell.compatible == cell.members else PARTIAL if cell.compatible else GROUP
    if not selected:
        return PRESET
    if not cell.compatible:
        return "#515155"
    return ACTIVE if selected == cell.compatible else PARTIAL


def swatch(cell):
    if cell.phaser:
        return None
    if cell.color:
        if cell.mode:
            channels = dict(zip(cell.color_attrs, cell.color))
            rgb = visible_rgb(*(channels.get(a) for a in ("R", "G", "B", "W", "A", "LIME", "UV")))
            return tuple((v+128)//257 for v in rgb)
        rgb = tuple((v+128)//257 for v in cell.color)
        w = rgb[3] if len(rgb)==4 else 0
        return tuple(min(v+w,255) for v in rgb[:3])
    if not cell.relative and cell.attr in ("DIM", "R", "G", "B", "W"):
        return tuple((cell.level+128)//257 if cell.attr in (c, "W", "DIM") else 0 for c in "RGB")
    return None


def percent(cell):
    if cell.phaser:
        return "Phaser"
    val = round(100*cell.level/65535, 1)
    return ("+" if cell.relative and val>0 else "") + f"{val:g}%"


def description(c, n, color):
    """Keep the full label and values available regardless of the tile face."""
    if c.effect:
        fx = c.effect
        direction = "inverse" if fx.reverse else "direct"
        step = f"{fx.steps} pas" if fx.steps.isdigit() else fx.steps
        group = f"XGroup {fx.groups}" if fx.groups else "Sélection"
        mirror = "  ·  miroir" if fx.mirror else ""
        return (f"Effet E.{n}  ·  {fx.layout}  ·  {step}  ·  {fx.timing}  ·  "
                f"{group}  ·  {direction}  ·  Phase {fx.phase}°{mirror}")
    if c.phaser:
        steps, period, phase, spread, clock = c.phaser
        return (f"Preset 1.{n}   ·   Phaser DIM   ·   {steps} pas   ·   {period} ms   ·   "
                f"{clock}   ·   Phase {phase}°   +{spread}° par rang")
    if c.kind == "H":
        return f"Group {n}   ·   {c.members} projecteur(s)   ·   {c.compatible} sélectionné(s)"
    if c.color:
        name = "Palette" if c.kind=="G" else "Preset RGB"
        levels = "   ".join(f"{a} {round(v/257)}" for a,v in zip(c.color_attrs, c.color))
        return f"{name} {n}   ·   {levels}"
    if color is not None:
        if c.attr == "DIM":
            return f"Preset 1.{n}   ·   Dimmer {percent(c)}"
        return f"Preset 4.{n}   ·   {c.attr} {percent(c)}"
    return f"Preset {n}   ·   {LABELS.get(c.attr, c.attr.title())} {percent(c)}"


def _effect_name(p,name,tag,width,height):
    """Keep variations distinguishable when several chases share a long prefix."""
    if p.face(tag,True).measure(name)<=width:
        return name,tag
    words = name.split()
    if height>=60 and len(words)>1:
        splits = [(" ".join(words[:n])," ".join(words[n:])) for n in range(1,len(words))]
        for pixels in range(min(14,round(tag*p.scale),max(10,int(height*.15))),9,-1):
            font = p.face(pixels/p.scale,True)
            def longest(pair):
                return max(font.measure(s) for s in pair)
            first,second = min(splits,key=longest)
            if longest((first,second))<=width:
                return first+"\n"+second,pixels/p.scale
    face = p.face(tag,True)
    if len(words)>1 and face.measure("…"+words[-1])<=width:
        tail = "…"+words[-1]
        prefix = name[:-len(words[-1])].rstrip()
        while prefix and face.measure(prefix+tail)>width:
            prefix = prefix[:-1]
        return prefix+tail,tag
    return name,tag


def effect_symbol(p, x, y, rad, tint, mode):
    if mode == "LOOP":
        p.arc(x,y,rad,287,-296,tint,2)
        p.line(x+rad*.62,y-rad*.31,x+rad,y+rad*.17,
               x+rad*1.32,y-rad*.39,color=tint,w=2)
        return
    # The head and tail are separated to leave room for the step count.
    def arrow(side, height):
        a, b = x-rad*side, x+rad*side
        p.line(a,height,b,height,color=tint,w=2)
        p.line(b-.46*rad*side,height-.4*rad,b,height,
               b-.46*rad*side,height+.4*rad,color=tint,w=2)
    arrow(1,y-rad*.74)
    if mode == "ALT":
        arrow(-1,y+rad*.74)
    else:
        p.line(x-rad,y+rad*.74,x+rad,y+rad*.74,color=tint,w=2)
        p.line(x+rad,y+rad*.35,x+rad,y+rad*1.1,color=tint,w=2)


# Le nom libre du preset peut annoncer un dessin. Un niveau seul ne donne
# jamais la forme d'un gobo, ni l'angle réel d'une lyre.
_GOBO_SAMPLES = {
    "triangle": "triangle", "étoile": "star", "etoile": "star", "star": "star",
    "ouvert": "open", "open": "open", "cercle": "ring", "ring": "ring",
    "carré": "square", "carre": "square", "square": "square",
    "croix": "cross", "cross": "cross",
}


def gobo_sample(name):
    label = unicodedata.normalize("NFC", name.strip()).casefold()
    return _GOBO_SAMPLES.get(label.removeprefix("gobo "))


def _gobo(p, cell, x, y, radius, ink, tag):
    sample = gobo_sample(cell.name)
    p.circle(x, y, radius, EMPTY, FAINT)
    stroke = max(1, radius*.105)
    if sample == "open":
        p.circle(x, y, radius*.77, ink, ink)
    elif sample == "ring":
        p.circle(x, y, radius*.60, "", ink, max(1, radius*.24))
    elif sample == "cross":
        for dx, dy in ((0, radius*.68), (radius*.68, 0)):
            p.line(x-dx, y-dy, x+dx, y+dy, color=ink, w=max(1, radius*.30))
    elif sample:
        n = {"triangle": 3, "star": 10, "square": 4}[sample]
        start = -math.pi/4 if n == 4 else -math.pi/2
        vertices = []
        for j in range(n+1):
            a = start + j*math.tau/n
            length = radius*(.37 if n == 10 and j%2 else .74)
            vertices.extend((x+length*math.cos(a), y+length*math.sin(a)))
        p.line(*vertices, color=ink, w=stroke)
    elif radius >= 10:
        p.txt(x, y, (cell.level+128)//257, ink, tag, bold=True, width=radius*1.90)
    else:
        p.arc(x, y, radius*.62, 90, -359*cell.level/65535, ink, stroke)


def _axis(p, cell, x, y, radius, ink):
    # Axe du preset seul. Pas de position déduite pour l'autre axe.
    dx, dy = (radius*.8, 0) if cell.attr == "PAN" else (0, -radius*.8)
    fraction = 2*cell.level/65535 - 1
    p.circle(x, y, radius, EMPTY, FAINT)
    p.line(x-dx, y-dy, x+dx, y+dy, color=SOFT)
    p.line(x-.19*dy, y+.19*dx, x+.19*dy, y-.19*dx, color=FAINT)
    p.circle(x+fraction*dx, y+fraction*dy, max(1.7, radius*.19), ink, ink)


def tile(p, c, box, selected, n, family, enabled, prefix="pbank:", display="both"):
    x,y,r,b = box
    size = min(r-x,b-y)
    cx, cy = (x+r)/2, (y+b)/2
    strip = max(2, round(size*.043))
    pad = max(3, round(size*.055))
    font = min(16, max(10, size*.176))/p.scale
    tag = min(15, max(10, size*.157))/p.scale
    fill = FILLED if c else EMPTY
    edge = bar(c, selected) if c else "#003435" if family else "#001934"
    p.bevel(x,y,r,b,fill, min(3,pad))
    p.box(x+1,y,r-1,y+strip,edge)
    if n>65535:
        return
    lit = c and (not selected or c.kind=="H" or c.compatible)
    ink = WHITE if lit else INACTIVE
    hint = ""
    if c:
        color = swatch(c)
        hint = description(c, n, color)
        marker = "U" if c.kind in ("P","C") else ""
        white_note = ""
        if c.mode:
            # Keep UV explicit even when it is the only emitter above zero.
            # The visible swatch never assigns a blue hue to ultraviolet.
            a = c.color_attrs[-1]
            value = round(c.color[-1]*100/65535)
            legend = f"{a} {value}%"
            face = p.face(tag, True)
            for note in (legend, a, f"{len(c.color)}ch"):
                if face.measure(str(n)) + face.measure(note) + 3 <= r-x-2*pad:
                    marker = note
                    break
            hint += "   ·   " + c.color_mode
        elif c.kind == "G" and len(c.color) == 4:
            white_note = "W" if c.color[3] else "W0"
            # Leave the colour itself legible. Keep the full slot number
            # on narrow tiles, shifting the note down when it would overlap.
            if (display == "text" and c.name) or (display != "text" and not c.color[3]):
                face = p.face(tag, True)
                if face.measure(str(n)) + face.measure(white_note) + 3 <= r-x-2*pad:
                    marker = white_note
        if c.kind=="H":
            label = c.name or "Group "+str(n)
            p.txt(cx,cy+2,label,WHITE,font,bold=True,width=r-x-5)
            count = str(c.members)
            p.txt(r-pad,b-pad,count,CYAN,tag,"se",True,width=r-x-8)
        elif c.phaser or c.effect:
            # The summary has timing, not step levels. Use a cycle glyph
            # rather than fabricating a miniature waveform or a static level.
            tint = CYAN if lit else INACTIVE
            steps = c.effect.steps if c.effect else c.phaser[0]
            title = c.name or (c.effect.layout if c.effect else f"{steps} pas")
            label,points = _effect_name(p,title,tag,r-x-5,b-y) if display!="symbol" else ("",tag)
            wrapped = "\n" in label
            sy = cy + size*(.07 if display=="symbol" else -.125 if wrapped else -.01)
            if display == "text":
                p.txt(cx,sy,c.effect.layout if c.effect else "Phaser",tint,tag,bold=True,width=r-x-5)
            else:
                rad = size*(.224 if display=="symbol" else .125 if wrapped else .15)
                mode = c.effect.mode if c.effect else "LOOP"
                effect_symbol(p,cx,sy,rad,tint,mode)
                if size >= (48 if display == "symbol" else 64):
                    p.txt(cx,sy,steps,tint,tag,bold=True,width=rad*1.58)
            if display != "symbol":
                p.txt(cx,b-size*(.235 if wrapped else .16),label,ink,points,bold=True,width=r-x-5)
        elif display == "text" and c.name:
            p.txt(cx,cy+2,c.name,ink,font,bold=True,width=r-x-5)
            if white_note and not marker:
                p.txt(r-pad,b-pad,white_note,ink,tag,"se",True)
        elif display == "text" and c.color:
            # Unnamed colors retain a readable RGB value. White is separate,
            # even when the preview would saturate one or more RGB channels.
            rgb = "".join(f"{round(v/257):02X}" for v in c.color[:3])
            if c.mode:
                label = c.color_mode.replace("+", "").replace("LIME", "L")
            else:
                label = f"W {round(c.color[3]/257)}" if len(c.color)==4 else "RGB"
            p.txt(cx,cy-size*.035,label,ink,font,bold=True,width=r-x-5)
            p.txt(cx,cy+size*.205,rgb,SOFT if lit else INACTIVE,tag,width=r-x-5,mono=True)
        elif display != "text" and color is not None:
            if not lit:
                color = tuple(v*3//8 for v in color)
            dim = c.attr=="DIM"
            named = c.name and display == "both"
            rad = size * (.236 if named else .334 if dim else .35)
            sx = cx - size*.027 if dim else cx
            sy = cy - size*.035 if named else cy + size*.04
            sample = "#%02x%02x%02x" % color
            p.circle(sx,sy,rad+1,BLACK,BLACK)
            p.circle(sx,sy,rad,sample,"#606068" if max(color)<65 else sample)
            if dim:
                gx, top, end = r-size*.088, y+size*.265, b-size*(.29 if named else .105)
                p.box(gx-1,top-1,r-2,end+1,BLACK)
                if c.level:
                    p.box(gx,end-(end-top)*c.level/65535,r-3,end,WHITE if lit else INACTIVE)
                if display == "both":
                    tone = "#121216" if color[0]>144 else WHITE
                    p.txt(sx,sy,percent(c),tone,tag if named else font,bold=True,width=rad*2)
            elif white_note and not marker:
                r8, g8, b8 = color
                ink_w = BLACK if 299*r8 + 587*g8 + 114*b8 > 142000 else WHITE
                p.txt(sx, sy, white_note, ink_w, font, bold=True)
            if named:
                p.txt(cx,b-size*.155,c.name,ink,tag,bold=True,width=r-x-5)
        elif (display != "text" and size >= 40 and c.kind == "P" and not c.relative
              and c.attr in ("PAN", "TILT", "GOBO", "GOBO2")):
            symbol = display == "symbol"
            rad = size*(.30 if symbol else .196)
            sy = cy+size*(.06 if symbol else -.008)
            if c.attr in ("PAN", "TILT"):
                _axis(p, c, cx, sy, rad, CYAN if lit else INACTIVE)
                label = c.attr.title()+" "+percent(c)
            else:
                _gobo(p, c, cx, sy, rad, ink, tag)
                label = "Gobo 2" if c.attr == "GOBO2" else "Gobo"
                hint += f"   ·   DMX 8 bits {(c.level+128)//257}"
                if gobo_sample(c.name):
                    hint += "   ·   Symbole d’après le nom"
            if not symbol:
                p.txt(cx,b-size*.155,c.name or label,ink,tag,bold=True,width=r-x-5)
        elif display == "text" and c.links:
            p.txt(cx,cy,percent(c),ink,font,bold=True,width=r-x-5)
        else:
            label = LABELS.get(c.attr, c.attr.title())
            text = percent(c)
            p.txt(cx,cy-size*.035,c.name or label,ink,font,bold=True,width=r-x-5)
            p.txt(cx,cy+size*.205,text,SOFT if lit else INACTIVE,font,width=r-x-5)
        if c.mode and not marker and display != "text":
            p.txt(cx,cy,c.color_attrs[-1],BLACK if sum(color)>408 else WHITE,tag,bold=True,width=r-x-6)
        if c.name:
            hint = c.name+"   ·   "+hint
        if marker:
            p.txt(r-pad,y+strip+1,marker,ink,tag,"ne",True)
        if c.links:
            if c.name:
                p.box(x+pad,b-2,r-pad,b,CYAN)
            # Under the slot number when the left margin is wide enough.
            # A long count must not cover the dimmer, the name or the U.
            badge = min(tag, 12/p.scale)
            digits = p.face(badge, True).measure(str(c.links))
            top = y+strip+1
            beside = x+pad+p.face(tag, True).measure(str(n))+5
            margin = (r-x)/2 - size*(.22 if display == "both" and c.name else .335)
            if size >= 68 and pad+digits <= margin and (display != "text" or size >= 88):
                p.txt(x+pad,top+round(tag*p.scale*1.26),c.links,CYAN,badge,"nw",True)
            elif beside+digits+3 <= r-pad-p.face(tag,True).measure(marker):
                p.txt(beside,top,c.links,CYAN,badge,"nw",True)
            elif not c.name:
                p.txt(x+pad,b-1,c.links,CYAN,badge,"sw",True,width=r-x-2*pad)
            hint += f"   ·   {c.links} référence(s) dans le programmeur"
        if selected and c.kind != "H":
            hint += f"   ·   {c.compatible}/{selected} compatibles"
            if c.kind == "C" and 0 < c.compatible < selected:
                hint += "   ·   Premier appui pour sélectionner les compatibles, sans changer la lumière"
    p.txt(x+pad,y+strip+1,n,ink,tag,"nw",True,width=r-x-2*pad-(12 if c and c.kind in ("P","C") else 0))
    if enabled:
        p.region(f"{prefix}slot:{family}:{n}",box,hint or f"Emplacement {n}   ·   Préparer un enregistrement")


def title(p, box, row, name, source, prefix="pbank:", dynamic=False, mode="auto"):
    x,y,r,b = box
    cx,cy = (x+r)/2,(y+b)/2
    size = min(r-x,b-y)
    face = max(10,min(17,size*.175))/p.scale
    p.bevel(x,y,r,b,PRESET if row else GROUP,3)
    universal = row and (row != 4 or source in ("P", "C"))
    if row:
        index = str(row) if row!=8 else "…"
        if dynamic:
            p.txt(cx,cy-size*.145,"DYN "+index,YELLOW,face,bold=True,width=r-x-4)
        else:
            p.txt(cx,cy-size*.145,index,WHITE,face*1.17,bold=True)
        if row==4 and source!="auto":
            name = {"C":"RGB","G":"Palette","P":"Channels"}[source]
        p.txt(cx,cy+size*.15,name,WHITE,face,bold=True,width=r-x-4)
        if mode in BADGES:
            p.txt(x+3,y+2,BADGES[mode],YELLOW,face*.8,"nw",True)
        if universal and size >= 40 and (not dynamic or r-x >= 56):
            p.txt(r-3,y+2,"U",SOFT,face*.8,"ne",True)
    else:
        p.txt(cx,cy,name,WHITE,face,bold=True,width=r-x-4)
    hint = "Dynamic   ·   Suit les encodeurs" if dynamic else "Options de la banque"
    if row:
        hint += "   ·   " + ACTIONS[mode]
    if universal:
        hint += "   ·   U universel"
    p.region(f"{prefix}title:{row}",box,f"{name}   ·   {hint}")


def options(view, p, box, names):
    row = view.menu
    x,y,r,b = box
    w = min(530*p.scale,r-x-8)
    left = (x+r-w)/2
    right = left+w
    rows = [[("label", "Label"), ("first", "Premier écran"), ("refresh", "Relire")]]
    if view.v.screen.views.can_split_presets():
        rows.append([("mix", "Fixture Sheet + Presets"), ("dynamic", "Fixture Sheet + Dynamic")])
    if row == 4:
        rows.insert(0,[("source:auto","Auto"),("source:G","Palettes"),("source:C","RGB"),("source:P","Channels")])
        editors = [("edit:palette","Edit Palette"),("edit:rgb","Color Presets")]
        if view.source in ("auto","G"):
            editors.insert(0,("store","Store Color"))
        rows.insert(1,editors)
    if row == EFFECTS:
        rows = [[("display:"+mode, caption) for mode, caption in DISPLAY.items()],
                [("gesture:at", "At"), ("gesture:none", "None"), ("label", "Label")],
                [("first", "Premier écran"), ("refresh", "Relire")]]
    elif row == 0:
        rows.insert(0,[("edit:fixture","Fixtures"),("edit:group","Create Groups")])
    else:
        rows.insert(0,[("edit:dimmer","Create Presets"),("edit:batch","Edit Presets")])
        rows.insert(1,[("display:"+mode, caption) for mode, caption in DISPLAY.items()])
        rows.insert(2,[("gesture:"+mode, caption) for mode, caption in ACTIONS.items()])
    h = min(55*p.scale,(b-y-14)/(1+len(rows)))
    t = (y+b-(1+len(rows))*h)/2
    p.region("pbank:back", box)
    p.box(left-3,t-3,right+3,t+(1+len(rows))*h+3,BLACK)
    p.box(left,t,right,t+h,PRESET if row else GROUP)
    label = ("Dynamic   /   "+names[row]) if view.dynamic else names[row]+"   /   Pool"
    p.txt(left+13,t+h/2,label,WHITE,16,"w",True,width=w-70)
    p.region("pbank:back",(right-h,t,right,t+h))
    p.txt(right-h/2,t+h/2,"×",WHITE,21)
    for j,items in enumerate(rows,1):
        d = w/len(items)
        for i,(op,label) in enumerate(items):
            on = (op=="source:"+view.source or op=="display:"+view.display
                  or op=="gesture:"+view.actions.get(row, "auto"))
            p.button((left+i*d,t+j*h,left+(i+1)*d,t+(j+1)*h),"pbank:"+op,label,on,
                     bg=SELECT if on else BAR,fg=YELLOW if on else WHITE,size=14)


def layout(width, height, scale, fixed, limit):
    """Return rows and columns including the title. One read must cover every tile."""
    if fixed:
        # A tall pool wraps numbers onto successive rows. Strips reserve
        # only their first cell for the title, even when the view is resized.
        target = max(53, 85*scale)
        def score(pair):
            rows, columns = pair
            w, h = width/columns, height/rows
            return abs(w-h) + .48*abs((w+h)/2-target), -rows*columns
        candidates = ((r,c) for r in range(1, min((limit+1)//2, max(1,int(height/44)))+1)
                      for c in range(2, min((limit+1)//r, max(2,int(width/44)))+1))
        return min(candidates, key=score)
    rows = max(1, min(7, int(height/48)))
    minimum = min(5,max(2,int(width/46)))
    return rows, max(minimum, min(33, round(width/max(57,height/rows))))


def draw(view, p, box, names, limit):
    # Cell hit areas are otherwise disabled behind a modal. The destination
    # selector can only use visible numbers from a fresh, validated read.
    view.addresses = {}
    x,y,r,b = box
    scale = p.scale
    p.box(x,y,r,b,BLACK)
    p.region("blank",box)
    width, height = r-x, b-y
    fixed = view.family is not None
    if width<78 or height<30:
        p.txt((x+r)/2,(y+b)/2,names[view.family] if fixed else "Preset",SOFT,14,width=width-5)
        return
    nav = min(27*scale, max(16,width*.04), width*.19)
    lines, cols = layout(width-nav, height, scale, fixed, limit)
    view.rows = 1 if fixed else lines
    view.top = min(view.top,len(names)-view.rows)
    view.capacity = lines*cols-1 if fixed else cols-1
    gap = 0 if lines==1 else 2 if fixed else min(8*scale, max(3, height/lines*.07))
    dy = (height+gap)/lines
    w = (width-nav)/cols
    live = view.current() and view.owner.menu is None
    selected = view.v.data.selected if view.v.data else 0
    valid = view.review is not None and view.review == view.stamp(display=True)
    choosing = (valid and view.v.modal == "poolcase"
                and getattr(getattr(view.v, "cases", None), "panel", "") in ("copy", "move"))
    held = None if valid else view.retained()
    if held:
        live = False
        selected = held[1]
    for i in range(lines):
        family = view.family if fixed else i+view.top
        a, z = round(y+i*dy), round(y+(i+1)*dy-gap)
        first_col = 0 if fixed and i else 1
        if first_col:
            title(p,(x,a,round(x+w)-1,z),family,names[family],view.source,view.prefix,view.dynamic,
                  view.actions.get(family, "auto"))
        for j in range(first_col,cols):
            l, end = round(x+j*w), round(x+(j+1)*w)-1
            num = view.first+j-1+(i*cols if fixed else 0)
            value = view.cell(family,num) if valid else view.cell(family,num,held[0]) if held else None
            tile(p,value,(l,a,end,z),selected,num,family,live,view.prefix,view.display)
            if choosing and num <= 65535:
                view.addresses[family,num] = (l,a,end,z)
        if not fixed:
            for d in (3,7,11):
                p.line(r-nav-d,z-1,r-nav-1,z-d,color="#777781",w=1)
    x0 = r-nav+1
    controls = [("prev","◀",view.first>1,"Numéros précédents"),
                ("next","▶",view.first+view.capacity<=65535,"Numéros suivants")]
    if not fixed:
        controls.insert(0,("up","▲",view.top>0,"Banques précédentes"))
        controls.append(("down","▼",view.top+view.rows<len(names),"Banques suivantes"))
    for j,(key,arrow,on,tip) in enumerate(controls):
        a, z = y+height*j/len(controls),y+height*(j+1)/len(controls)-1
        p.box(x0,a,r,z,"#212127")
        p.txt((x0+r)/2,(a+z)/2,arrow,SOFT if on else FAINT,12,width=nav-2)
        if on:
            p.region(view.prefix+key,(x0,a,r,z),tip)
    if view.issue and view.owner.menu is None:
        p.button((x+w,y+2,x+min(7,cols)*w,y+dy-gap),view.prefix+"refresh",view.issue+"   ↻",fg=YELLOW)
