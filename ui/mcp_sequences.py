"""Bounded reads of groups, playback, programmed cues and fixture output."""
import re
if __package__:
    from . import profiles
    from .cues import decode_label
    from .surface_cue_number import parse_wire
else:
    import profiles
    from cues import decode_label
    from surface_cue_number import parse_wire


VERBS = {"lanterne_sequences": "AISEQ", "lanterne_cues": "AICUES", "lanterne_groups": "AIGROUPS",
         "lanterne_fixture_output": "AIFIXTURE"}
MAX_STAMP = 2**64-1
MAX_TIME = 2**32-1


def require(condition):
    if not condition:
        raise ValueError("Feuille de séquence incohérente.")


def number(text, low=0, high=65535):
    require(0 < len(text) <= 20 and text.isascii() and text.isdecimal())
    value = int(text)
    require(str(value) == text and low <= value <= high)
    return value


def query(name, tag, args):
    if name == "lanterne_fixture_output":
        return f"AIFIXTURE {tag} {args['fid']}"
    key = str(args["first"]) if name != "lanterne_cues" else f"{args['sequence']} {args['from_cue']}"
    return f"{VERBS[name]} {tag} {key} {args['count']}"


def valid_query(line):
    if len(line)>64 or not line.isascii() or not line.isprintable():
        return False
    try:
        verb, tag, *keys, limit = line.split(" ")
        number(tag,1,MAX_STAMP)
        if verb == "AIFIXTURE":
            number(limit,1)
            return not keys
        number(limit,1,12 if verb == "AIGROUPS" else 24)
        if verb in ("AISEQ","AIGROUPS") and len(keys)==1:
            number(keys[0],1)
        elif verb == "AICUES" and len(keys)==2:
            number(keys[0],1)
            parse_wire(keys[1],allow_zero=True)
        else:
            return False
    except ValueError:
        return False
    return True


def field(token, name):
    prefix, sep, value = token.partition("=")
    require(prefix == name and sep and value)
    return value


def label(raw):
    return "" if raw == "-" else decode_label(raw)


def playback(name, live, stamp, state, tracking):
    require(tracking in ("ON","OFF") and state in ("IDLE","RUNNING","HELD"))
    require((live == "-") == (state == "IDLE"))
    number(stamp,0,MAX_STAMP)
    if live != "-":
        parse_wire(live)
    # Keep cue numbers and u64 transport stamps exact even in JavaScript clients.
    return {"name":label(name), "tracking":tracking=="ON", "state":state.lower(),
            "current_cue":None if live=="-" else live, "transport_stamp":stamp}


def group_fields(raw):
    count, title, ids = raw
    size = number(count,1)
    if size > 64:
        require(ids == "-")
        members = None
    else:
        parts = ids.split(",")
        require(len(parts) == size)
        members = [number(fid,1) for fid in parts]
        require(len(set(members)) == size)
    return {"name":label(title), "size":size, "members":members}


def fixture_output(body, fid, revision):
    """Decode hardware addresses from the exact mode sampled in the same reply."""
    ident, universe, address, profile, master, blind, gain, clock, slots = body
    require(field(ident, "fid") == str(fid))
    universe = number(field(universe, "universe"), 1, 32768)
    address = number(field(address, "address"), 1, 512)
    profile = field(profile, "profile")
    require(profiles.valid((fid, address, profile)))
    layout = profiles.parse(profile)
    span = profiles.span(profile)
    master = number(field(master, "master"))
    blind = bool(number(field(blind, "blind"), 0, 1))
    gain = field(gain, "virtual")
    engine_ms = number(field(clock, "engine_ms"), 0, MAX_STAMP)
    raw = field(slots, "slots")
    require(len(raw) == span*2 and re.fullmatch("[0-9A-F]+", raw))
    values = bytes.fromhex(raw)
    emitters = profiles.ADDITIVE.intersection(layout)
    virtual = bool(emitters and "DIM" not in layout)
    require(virtual == (gain != "-"))
    gain = number(gain) if virtual else None
    channels = {}
    used = set()
    for attr, offsets in layout.items():
        octets = [values[i-1] for i in offsets]
        used.update(offsets)
        channels[attr] = {"addresses": [address+i-1 for i in offsets], "bytes": octets,
                          "code": int.from_bytes(bytes(octets), "big"), "bits": 8*len(offsets)}
    require(all(not value or i in used for i, value in enumerate(values, 1)))
    # Report facts, never infer a lit fixture. Unmodelled mode selectors,
    # shutters and the actual hardware state can override these values.
    checks = []
    if blind:
        checks.append("blind")
    if master == 0:
        checks.append("master_zero")
    if virtual and gain == 0:
        checks.append("virtual_dimmer_zero")
    if "DIM" in channels and channels["DIM"]["code"] == 0:
        checks.append("dimmer_zero")
    if emitters and all(channels[k]["code"] == 0 for k in emitters):
        checks.append("emitters_zero")
    return {"fid": fid, "revision": revision, "universe": universe, "address": address,
            "end": address+span-1, "engine_ms": engine_ms, "source": "engine",
            "physical_verified": False, "blind": blind, "master_16bit": master,
            "dimmer": "virtual" if virtual else "physical" if "DIM" in layout else "absent",
            "virtual_level_16bit": gain, "channels": channels, "values": list(values), "checks": checks}


def parse(message, tag, name, args, revision):
    require(0 < len(message) <= 10240 and message.isascii() and message.isprintable())
    ok, verb, nonce, *body, end = message.split(" ")
    require((ok,verb,nonce,end) == ("OK",VERBS[name],f"#{tag}",f"revision={revision}"))
    if verb == "AIFIXTURE":
        return fixture_output(body, args["fid"], revision)
    page = {"revision":revision}
    items = []
    if verb in ("AISEQ", "AIGROUPS"):
        first, after, *rows = body
        require(field(first,"first")==str(args["first"]))
        previous = args["first"]-1
        for row in rows:
            ident, *values = row.split("@")
            value = number(ident,1)
            require(value>previous)
            if verb == "AIGROUPS":
                items.append({"group":value, **group_fields(values)})
            else:
                count, title, live, stamp, state, tracking = values
                info = playback(title,live,stamp,state,tracking)
                size = number(count)
                require(size>0 or live=="-")
                items.append({"sequence":value,"cue_count":size,**info})
            previous = value
        cursor = field(after,"next")
        following = None if cursor=="-" else number(cursor,previous+1)
    else:
        seq, first, after, live, stamp, state, tracking, title, *rows = body
        require(field(seq,"seq")==str(args["sequence"]) and field(first,"first")==args["from_cue"])
        previous = parse_wire(args["from_cue"],allow_zero=True)
        page.update(sequence=args["sequence"], **playback(
            field(title,"name"), field(live,"live"), field(stamp,"stamp"),
            field(state,"state"), field(tracking,"tracking")))
        for row in rows:
            cue, fade, delay, follow, absolute, relative, video, text = row.split("@")
            key = parse_wire(cue)
            require(key>previous if items else key>=previous)
            items.append({"cue":cue,"name":label(text),
                          "fade_ms":number(fade,0,MAX_TIME), "delay_ms":number(delay,0,MAX_TIME),
                          "follow_ms":None if follow=="OFF" else number(follow,0,MAX_TIME),
                          "absolute_count":number(absolute,0,MAX_TIME),
                          "relative_count":number(relative,0,MAX_TIME),
                          "mapper_cue":None if video=="-" else number(video,1,65536)})
            previous = key
        cursor = field(after,"next")
        if cursor != "-":
            require(parse_wire(cursor)>previous)
        following = None if cursor=="-" else cursor
    require(len(items)<=args["count"] and (following is None or len(items)==args["count"]))
    return {**page, "items":items, "next":following}
