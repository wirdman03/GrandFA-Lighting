"""MCP local sur stdin/stdout. Toute décision d'accès revient au pupitre."""
from contextlib import redirect_stdout
import json
import math
import queue
import sys
import threading
from time import monotonic


MODERN = "2026-07-28"
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
VERSIONS = (MODERN, *LEGACY)
PREFIX = "io.modelcontextprotocol/"
INFO = {"name": "lanterne", "version": "1.0"}
CAPABILITIES = {"tools": {}}
MAX_LINE = 64 * 1024
MAX_REPLY = 512 * 1024
CALLS_PER_SECOND = 32
MAX_BATCH = 8  # 2025-03-26 uniquement
MAX_PATCH_UNIVERSE = 16
_PARSE_ERROR = object()


def _number(low, high):
    return {"type": "integer", "minimum": low, "maximum": high}


def _text(high):
    return {"type": "string", "minLength": 1, "maxLength": high}


def _tool(description, fields, *, read=False, optional=()):
    arguments = fields if read else {
        "session": {**_text(64), "description": "Clé opaque de lanterne_status, à reprendre telle quelle."},
        "revision": {**_number(0, 2**64-1), "description": "Révision du même relevé lanterne_status."},
        **fields,
    }
    required = [k for k in arguments if k not in ("offset", "limit", *optional)]
    return {
        "description": description,
        "inputSchema": {"type": "object", "properties": arguments,
                        "required": required, "additionalProperties": False},
        "annotations": {"readOnlyHint": read, "openWorldHint": not read,
                        "destructiveHint": not read, "idempotentHint": read},
    }


_PAGE = {"offset": _number(0, 65535), "limit": _number(1, 50)}
_ID = _number(1, 65535)
_GROUP = {"group": _ID,
          "members": {"type": "array", "items": _ID, "minItems": 1, "maxItems": 64, "uniqueItems": True,
                      "description": "Liste complète et ordonnée des FID fournie par lanterne_groups."}}
_PRESET = {"bank": {"type": "string", "enum": ["attribute", "color", "palette"]}, "slot": _ID}
_LEVELS = {key: _number(0, 100) for key in ("red", "green", "blue", "white", "intensity")}
_TOOLS = {
    "lanterne_status": _tool(
        "Lire l’état, la session et la révision à utiliser pour une modification. "
        "Avant lanterne_playback, indiquer sequence pour obtenir la piste cible exacte dans target_track. "
        "Sans sequence, le relevé couvre les deux pistes affichées.",
        {"sequence": _ID}, read=True, optional=("sequence",)),
    "lanterne_fixtures": _tool(
        "Lister les projecteurs par FID croissant. L’index offset commence à zéro. "
        "color_mode vaut rgb ou rgbw si lanterne_color est pris en charge, sinon null. Vérifier la révision entre les pages.",
        _PAGE, read=True),
    "lanterne_library": _tool(
        "Chercher un modèle dans la bibliothèque locale et obtenir sa clé pour le patch.",
        {"query": _text(96), **_PAGE}, read=True),
    "lanterne_presets": _tool(
        "Lire les cases occupées des banques de presets, de couleurs et de palettes. "
        "color_16bit nomme chaque émetteur mémorisé, y compris les zéros, sans le dimmer. "
        "Un champ phaser décrit un cycle DIM à rappeler sur le pupitre. "
        "first est le premier numéro de case, count le nombre de numéros à examiner (jusqu’au 65535). "
        "Le champ name est un libellé du spectacle. Conserver bank, slot et revision pour un rappel.",
        {"first": _ID, "count": _number(1, 48)}, read=True),
    "lanterne_groups": _tool(
        "Lister les groupes par numéro croissant à partir de first inclus. Lire next jusqu’à null. "
        "Vérifier la révision et tous les FID de members avant toute action. Au-delà de 64 FID, "
        "members vaut null et les gestes de groupe sont indisponibles.",
        {"first": _ID, "count": _number(1, 12)}, read=True),
    "lanterne_sequences": _tool(
        "Lister les séquences à partir du numéro first inclus, par ordre croissant. "
        "Lire next jusqu’à null et vérifier la révision entre les pages. L’état de lecture peut changer.",
        {"first": _ID, "count": _number(1, 24)}, read=True),
    "lanterne_cues": _tool(
        "Lire les cues, les temps et la position de lecture d’une séquence. "
        "from_cue est une chaîne exacte, '0' au début, puis la chaîne next de la page précédente. "
        "Vérifier la révision et transport_stamp entre les pages.",
        {"sequence": _ID, "from_cue": _text(8), "count": _number(1, 24)}, read=True),
    "lanterne_fixture_output": _tool(
        "Lire les canaux calculés pour un seul projecteur du patch par son FID, y compris les octets fins. "
        "Indique le type de dimmer, le mode Blind et les valeurs nulles à contrôler. "
        "Pour comparer au pilote ou au simulateur, lire ensuite lanterne_usb_output sur les mêmes adresses. "
        "Cette lecture ne vérifie aucun appareil physique.",
        {"fid": _ID}, read=True),
    "lanterne_dmx": _tool(
        "Lire une nouvelle trame DMX calculée par le moteur. address est le premier canal (1 à 512). "
        "Ne confirme ni le passage par le boîtier ni l’allumage physique.",
        {"universe": _number(1, 32768), "address": _number(1, 512), "count": _number(1, 48)}, read=True),
    "lanterne_usb_output": _tool(
        "Lire la liaison USB et, si disponible, la dernière trame du pilote USB Pro ou du simulateur. "
        "Même plage que lanterne_dmx. frame_age_ms mesure l’âge au relevé. Comparer frame_sent sur deux lectures. "
        "N’ouvre aucun port, ne confirme pas l’allumage physique.",
        {"universe": _number(1, 32768), "address": _number(1, 512), "count": _number(1, 48)}, read=True),
    "lanterne_patch": _tool(
        "Ajouter une série de projecteurs avec la clé model renvoyée par lanterne_library. "
        "Indiquer le premier identifiant fid et la première adresse DMX. "
        f"Tout le lot doit tenir dans les univers 1 à {MAX_PATCH_UNIVERSE}. "
        "Le reçu donne les adresses de chaque projecteur.",
        {"model": _text(128), "name": _text(64), "quantity": _number(1, 64),
         "fid": _ID, "universe": _number(1, MAX_PATCH_UNIVERSE), "address": _number(1, 512)}),
    "lanterne_intensity": _tool(
        "Régler l’intensité en pourcentage entier. Ce FID devient la sélection du programmeur. "
        "Peut modifier la sortie.",
        {"fid": _ID, "percent": _number(0, 100)}),
    "lanterne_color": _tool(
        "Régler en une seule opération la sélection, la couleur et l’intensité du FID. "
        "Vérifier color_mode dans lanterne_fixtures. Pour rgb, indiquer white à zéro. "
        "Les cinq niveaux sont des pourcentages entiers de 0 à 100. Les sorties armées peuvent réagir immédiatement.",
        {"fid": _ID, **_LEVELS}),
    "lanterne_store_group": _tool(
        "Créer un groupe dans une case libre avec 1 à 64 FID distincts dans l’ordre fourni. "
        "Vérifier les FID via lanterne_fixtures et le numéro via lanterne_groups. "
        "La sélection, la grille courante et les niveaux restent inchangés.",
        {"group": _ID, "members": {**_GROUP["members"], "description": "FID à réunir dans l’ordre choisi."}}),
    "lanterne_group_preset": _tool(
        "Sélectionner le groupe et rappeler une case pour tous ses membres en une seule opération. "
        "Reprendre group et members de lanterne_groups, bank et slot de lanterne_presets, à la même révision. "
        "Tous les membres doivent être compatibles. Les sorties armées peuvent réagir immédiatement.",
        {**_GROUP, **_PRESET}),
    "lanterne_group_intensity": _tool(
        "Sélectionner tout le groupe et régler son intensité en pourcentage entier. "
        "Reprendre group, members et revision de lanterne_groups après vérification des cibles. "
        "Une seule opération. Les sorties armées peuvent réagir immédiatement.",
        {**_GROUP, "percent": _number(0, 100)}),
    "lanterne_group_color": _tool(
        "Sélectionner et régler la couleur et l’intensité de tout le groupe en une seule opération. "
        "Vérifier group, members et revision via lanterne_groups et color_mode via lanterne_fixtures. "
        "Tous rgb (white à zéro) ou tous rgbw. Cinq pourcentages entiers. Peut modifier la sortie immédiatement.",
        {**_GROUP, **_LEVELS}),
    "lanterne_preset": _tool(
        "Rappeler une seule case statique de lanterne_presets pour le projecteur fid. "
        "Utiliser le même bank, slot et la même revision. Ce FID devient la sélection. "
        "L’affectation peut modifier immédiatement la sortie.",
        {**_PRESET, "fid": _ID}),
    "lanterne_store_dimmer": _tool(
        "Créer un preset Dimmer sur une case attribute libre en direct, sans rappel. "
        "Vérifier que le numéro de preset est libre toutes familles confondues. Pourcentage entier de 0 à 100.",
        {"slot": _ID, "percent": _number(0, 100)}),
    "lanterne_name_slot": _tool(
        "Donner un premier nom à une case de groupe ou de preset en direct. "
        "Vérifier le nom vide et le numéro via lanterne_groups ou lanterne_presets. "
        "Pour group, slot est le numéro du groupe. Nom de 1 à 80 octets UTF-8. Aucun remplacement ni effacement.",
        {"bank": {"type": "string", "enum": ["group", "attribute", "color", "palette"]},
         "slot": _ID, "name": _text(80)}),
    "lanterne_store_palette": _tool(
        "Créer une palette dans une case Color libre, sans la rappeler ni modifier le programmeur. "
        "Vérifier la case avec lanterne_presets. Pourcentages entiers de 0 à 100. "
        "Omettre white pour RGB. Fournir white, même à zéro, pour RGBW. "
        "La création utilise trois ou quatre presets libres et s’annule en une opération.",
        {"slot": _ID, **{name: _LEVELS[name] for name in ("red", "green", "blue", "white")}},
        optional=("white",)),
    "lanterne_store_cue": _tool(
        "Créer une cue sans écrasement avec toutes les valeurs actives du programmeur, y compris hors sélection. "
        "Le numéro de cue est une chaîne exacte, par exemple '1' ou '2.125'. "
        "Les temps sont en millisecondes. Ne vide pas le programmeur et ne lance pas la séquence.",
        {"sequence": _ID, "cue": _text(8), "fade_ms": _number(0, 2**32-1), "delay_ms": _number(0, 2**32-1)}),
    "lanterne_playback": _tool(
        "Commander une séquence. go avance (NEXT), pause suspend (HOLDSEQ ON), off arrête (STOP). "
        "Vérifier target_track dans lanterne_status avec ce numéro de séquence avant d’agir. "
        "Un changement de lecture invalide la demande. Ne jamais répéter automatiquement un ordre sans réponse.",
        {"sequence": _ID, "action": {"type": "string", "enum": ["go", "pause", "off"]}}),
    "lanterne_clear": _tool(
        "Vider le programmeur. Peut rallumer des sources en retrouvant leurs valeurs par défaut. Ne garantit pas le noir.", {}),
}


def _clean(text):
    return text == text.strip() and not any(
        ord(c) < 32 or 127 <= ord(c) <= 159 or 0x2028 <= ord(c) <= 0x202E
        or 0x2066 <= ord(c) <= 0x2069 or 0xD800 <= ord(c) <= 0xDFFF for c in text)


def validate(name, arguments):
    """Même contrat pour le client stdio et le pupitre. Aucune coercition."""
    if type(name) is not str or name not in _TOOLS:
        raise ValueError("Outil GrandFA inconnu.")
    schema = _TOOLS[name]["inputSchema"]
    fields = schema["properties"]
    if type(arguments) is not dict or arguments.keys() - fields.keys():
        raise ValueError("Objet d’arguments attendu, sans champ supplémentaire.")
    for key in schema["required"]:
        if key not in arguments:
            raise ValueError(f"Le champ {key} est obligatoire.")
    for key, value in arguments.items():
        rule = fields[key]
        if rule["type"] == "integer":
            valid = type(value) is int and rule["minimum"] <= value <= rule.get("maximum", value)
        elif rule["type"] == "array":
            item = rule["items"]
            valid = (type(value) is list and rule["minItems"] <= len(value) <= rule["maxItems"]
                     and all(type(fid) is int and item["minimum"] <= fid <= item["maximum"] for fid in value)
                     and len(set(value)) == len(value))
        elif "enum" in rule:
            valid = type(value) is str and value in rule["enum"]
        else:
            valid = (type(value) is str and rule["minLength"] <= len(value) <= rule["maxLength"]
                     and _clean(value))
        if not valid:
            raise ValueError(f"Valeur de {key} invalide. Vérifier le schéma de l’outil.")
    if name == "lanterne_name_slot" and len(arguments["name"].encode("utf-8")) > 80:
        raise ValueError("Le nom dépasse 80 octets UTF-8.")
    if name in ("lanterne_cues", "lanterne_store_cue"):
        if __package__:
            from .surface_cue_number import parse_wire
        else:
            from surface_cue_number import parse_wire
        cursor = name == "lanterne_cues"
        parse_wire(arguments["from_cue" if cursor else "cue"], allow_zero=cursor)
    if name == "lanterne_presets" and arguments["first"] + arguments["count"] > 65536:
        raise ValueError("La plage dépasse la dernière case de la banque.")
    if name in ("lanterne_dmx", "lanterne_usb_output") and arguments["address"] + arguments["count"] > 513:
        raise ValueError("La plage dépasse le dernier canal de cet univers.")


def _pairs(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _integer(text):
    if len(text) > 256:
        raise ValueError
    return int(text)


def _real(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError
    return value


def _shape(value, depth=0):
    # Decode limits differ across Python versions. Reject lone escaped
    # surrogates too, even inside a client's otherwise opaque metadata.
    if depth > 32:
        raise ValueError
    if isinstance(value, dict):
        for key, field in value.items():
            key.encode("utf-8")
            _shape(field, depth + 1)
    elif isinstance(value, list):
        for field in value:
            _shape(field, depth + 1)
    elif isinstance(value, str):
        value.encode("utf-8")


def _lines(stream):
    while line := stream.readline(MAX_LINE + 1):
        if len(line) > MAX_LINE or not line.endswith(b"\n"):
            # Never reinterpret a suffix of an overlong line as a second call.
            while line and not line.endswith(b"\n"):
                line = stream.readline(MAX_LINE + 1)
            yield _PARSE_ERROR
            continue
        try:
            if b"\r" in line[:-2]:
                raise ValueError
            value = json.loads(line.decode("utf-8"), object_pairs_hook=_pairs, parse_int=_integer,
                               parse_float=_real, parse_constant=_real)
            _shape(value)
            yield value
        except (ValueError, RecursionError, OverflowError):
            yield _PARSE_ERROR


def _encode(value, limit):
    """Bound the serialized message before writing its first byte."""
    out = bytearray()
    encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    for piece in encoder.iterencode(value):
        if len(out) + len(piece) > limit:
            raise ValueError
        # Some clients split decoded strings on all Unicode line separators.
        if not piece.isascii():
            piece = piece.replace("\u0085", "\\u0085").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
        if len(out) + len(piece) > limit:
            raise ValueError
        out.extend(piece.encode("utf-8"))
        if len(out) > limit:
            raise ValueError
    return bytes(out)


def _id(packet):
    if isinstance(packet, dict):
        key = packet.get("id")
        if type(key) is int or (type(key) is str and len(key) <= 1024
                                and not any(0xD800 <= ord(c) <= 0xDFFF for c in key)):
            return key
    return None


def _error(key, code, message, **data):
    err = {"code": code, "message": message}
    if data:
        err["data"] = data
    reply = {"jsonrpc": "2.0", "error": err}
    if key is not None:
        reply["id"] = key
    return reply


def _internal(key):
    return _error(key, -32603, "Réponse indisponible. Vérifier l’état du pupitre avant de poursuivre.")


def _info(value):
    return (isinstance(value, dict) and isinstance(value.get("name"), str)
            and isinstance(value.get("version"), str))


def _content(text, failed):
    return {"isError": failed, "content": [{"type": "text", "text": text}]}


def _call(dispatch, name, arguments, version):
    try:
        validate(name, arguments)
        data = dispatch(name, arguments)
    except ValueError as exc:
        # JSONDecodeError and UnicodeError are ValueErrors too. Only the
        # explicit host contract ValueError(public_message) is publishable.
        if type(exc) is not ValueError or len(exc.args) != 1 or type(exc.args[0]) is not str:
            raise
        return _content(exc.args[0], True)
    if type(data) is not dict:
        raise TypeError
    answer = _content(_encode(data, MAX_REPLY).decode("utf-8"), False)
    if version >= "2025-06-18":
        answer["structuredContent"] = data
    return answer


class _Protocol:
    def __init__(self, dispatch):
        self.dispatch = dispatch
        self.legacy = None
        self.ready = False
        self.credit = CALLS_PER_SECOND
        self.last = monotonic()

    def call(self, name, arguments):
        now = monotonic()
        self.credit = min(CALLS_PER_SECOND, self.credit + (now - self.last) * CALLS_PER_SECOND)
        self.last = now
        if self.credit < 1:
            raise ValueError("Limite d’appels atteinte. Aucun ordre envoyé pour cette requête.")
        self.credit -= 1
        return self.dispatch(name, arguments)

    def reply(self, packet, batch=False):
        key = _id(packet)
        invalid = _error(key, -32602, "Paramètres MCP invalides.")
        if (not isinstance(packet, dict) or packet.get("jsonrpc") != "2.0"
                or not isinstance(packet.get("method"), str)
                or packet.keys() - {"jsonrpc", "id", "method", "params"}):
            return _error(key, -32600, "Requête JSON-RPC invalide.")
        method = packet["method"]
        params = packet.get("params", {})
        if "id" not in packet:
            if method == "notifications/initialized" and self.legacy and isinstance(params, dict):
                if not params.keys() - {"_meta"} and isinstance(params.get("_meta", {}), dict):
                    self.ready = True
            return None
        if key is None:
            return _error(None, -32600, "Identifiant de requête invalide.")
        if not isinstance(params, dict) or not isinstance(params.get("_meta", {}), dict):
            return invalid
        meta = params.get("_meta", {})
        fields = params.keys() - {"_meta"}
        version_key = PREFIX + "protocolVersion"
        caps_key = PREFIX + "clientCapabilities"
        info_key = PREFIX + "clientInfo"
        modern = any(k in meta for k in (version_key, caps_key, info_key))
        if modern:
            if batch:
                return invalid
            version = meta.get(version_key)
            if (type(version) is not str or not isinstance(meta.get(caps_key), dict)
                    or (info_key in meta and not _info(meta[info_key]))):
                return invalid
            if version != MODERN:
                return _error(key, -32022, "Version MCP non prise en charge.",
                              requested=version, supported=VERSIONS)
        elif method == "initialize":
            if (self.legacy or fields != {"protocolVersion", "clientInfo", "capabilities"}
                    or not _info(params["clientInfo"]) or not isinstance(params["capabilities"], dict)
                    or not isinstance(params["protocolVersion"], str)):
                return invalid
            requested = params["protocolVersion"]
            self.legacy = requested if requested in LEGACY else LEGACY[0]
            return {"jsonrpc": "2.0", "id": key,
                    "result": {"protocolVersion": self.legacy, "capabilities": CAPABILITIES,
                               "serverInfo": INFO}}
        elif method == "ping" and not fields:
            return {"jsonrpc": "2.0", "id": key, "result": {}}
        elif not self.ready:
            return _error(key, -32602, "Métadonnées MCP ou initialisation manquantes.")
        else:
            version = self.legacy

        if method == "server/discover" and modern:
            if fields:
                return invalid
            result = {"supportedVersions": VERSIONS, "capabilities": CAPABILITIES}
        elif method == "tools/list":
            if fields:  # All seven tools fit in a single page. No cursor was minted.
                return invalid
            tools = []
            for name, spec in _TOOLS.items():
                entry = {"name": name, **spec}
                if version == "2024-11-05":
                    entry.pop("annotations")
                tools.append(entry)
            result = {"tools": tools}
        elif method == "tools/call":
            name = params.get("name")
            arguments = params.get("arguments", {})
            if (fields - {"name", "arguments"} or type(name) is not str
                    or name not in _TOOLS or not isinstance(arguments, dict)):
                return invalid
            result = _call(self.call, name, arguments, version)
        else:
            return _error(key, -32601, "Méthode MCP inconnue.")
        if modern:
            if method in ("server/discover", "tools/list"):
                result.update(ttlMs=0, cacheScope="private")
            result.update(resultType="complete", _meta={PREFIX + "serverInfo": INFO})
        return {"jsonrpc": "2.0", "id": key, "result": result}


def _cancel(packet):
    if (not isinstance(packet, dict) or packet.get("method") != "notifications/cancelled"
            or packet.get("jsonrpc") != "2.0" or packet.keys() != {"jsonrpc", "method", "params"}):
        return None
    params = packet["params"]
    if (not isinstance(params, dict) or params.keys() - {"_meta", "requestId", "reason"}
            or type(params.get("reason", "")) is not str or not isinstance(params.get("_meta", {}), dict)):
        return None
    return _id({"id": params.get("requestId")})


class _Pipe:
    """One ordered consumer. The reader can cancel queued work while the host decides."""
    def __init__(self, output, dispatch):
        self.output = output
        self.protocol = _Protocol(dispatch)
        self.inbox = queue.Queue(maxsize=8)
        self.lock = threading.Lock()
        self.pending = {}  # id -> cancellable, None after a cancellation
        self.failed = threading.Event()

    def accept(self, packet):
        cancel = _cancel(packet)
        if cancel is not None:
            with self.lock:
                if self.pending.get(cancel) is True:
                    self.pending[cancel] = None
            return
        batch = isinstance(packet, list)
        items = packet if batch else [packet]
        if not 1 <= len(items) <= MAX_BATCH:
            items = []
        keys = [(key, item.get("method") == "tools/call")
                for item in items if (key := _id(item)) is not None]
        with self.lock:
            if len(dict(keys)) != len(keys) or any(k in self.pending for k, _ in keys):
                items = []
            else:
                self.pending.update(keys)
        self.inbox.put((items, batch))

    def response(self, items, batch):
        if not items:
            return _encode(_error(None, -32600, "Lot ou identifiant en cours invalide."), MAX_REPLY)
        if items[0] is _PARSE_ERROR:
            return _encode(_error(None, -32700, "Ligne JSON UTF-8 invalide ou incomplète."), MAX_REPLY)
        if batch and (self.protocol.legacy != "2025-03-26" or any(
                isinstance(item, dict) and item.get("method") == "initialize" for item in items)):
            return _encode(_error(None, -32600, "Lot MCP non pris en charge."), MAX_REPLY)
        replies = []
        limit = (MAX_REPLY - 2 - len(items)) // len(items) if batch else MAX_REPLY - 1
        for item in items:
            key = _id(item)
            with self.lock:
                if self.pending.get(key, False) is None:
                    continue
            try:
                reply = self.protocol.reply(item, batch)
                if reply is not None:
                    replies.append((key, _encode(reply, limit)))
            except (Exception, SystemExit, KeyboardInterrupt):
                # An adapter failure must never kill the worker and leave a
                # bounded inbox blocked. Ctrl-C in the reader still stops it.
                replies.append((key, _encode(_internal(key), limit)))
        with self.lock:
            # A committed action cannot be undone by a late cancellation.
            # Suppress its receipt; never replay or compensate automatically.
            encoded = [data for key, data in replies if self.pending.get(key, False) is not None]
        if encoded:
            return b"[" + b",".join(encoded) + b"]" if batch else encoded[0]
        return None

    def run(self):
        while (job := self.inbox.get()) is not None:
            try:
                if self.failed.is_set():
                    continue
                answer = self.response(*job)
                if answer is not None:
                    data = memoryview(answer + b"\n")
                    while data:
                        sent = self.output.write(data)
                        if not sent:
                            raise OSError
                        data = data[sent:]
                    self.output.flush()
            except Exception:
                self.failed.set()
            finally:
                # Keep every ID reserved until the previous reply has left
                # the pipe, including in the middle of a partial write.
                with self.lock:
                    for item in job[0]:
                        self.pending.pop(_id(item), None)


def main(dispatch=None):
    """Serve only the calling process's binary standard streams. EOF closes the link."""
    source = getattr(sys.stdin, "buffer", None)
    output = getattr(sys.stdout, "buffer", None)
    if source is None or output is None:
        return 1
    # Keep incidental prints (including imports in the adapter) off the protocol stream.
    with redirect_stdout(sys.stderr):
        if dispatch is None:
            try:
                if __package__:
                    from . import mcp_link
                else:
                    import mcp_link
                dispatch = mcp_link.call
            except Exception:
                return 1
        pipe = _Pipe(output, dispatch)
        worker = threading.Thread(target=pipe.run, name="lanterne-mcp")
        worker.start()
        try:
            for packet in _lines(source):
                if pipe.failed.is_set():
                    break
                pipe.accept(packet)
        except (OSError, KeyboardInterrupt):
            pipe.failed.set()
        finally:
            pipe.inbox.put(None)
            worker.join()
        return int(pipe.failed.is_set())


if __name__ == "__main__":
    # Isolated Python (-I) deliberately omits the directory of a script.
    # Only the sibling adapter shipped with this server belongs on that path.
    if not __package__:
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
