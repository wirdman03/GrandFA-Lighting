"""Numéros de cue exacts du pupitre. Aucune dépendance à Tk ou au moteur.

Seul le numéro de cue est concerné. Les séquences, pages, cases, parties,
cellules et repères externes conservent chacun leur propre grammaire.
"""

from dataclasses import dataclass
from functools import total_ordering
import re


# For native command detection only. Existing integer spellings remain separate.
WIRE_FRACTION = r"(?:0|[1-9][0-9]{0,3})\.[0-9]{0,2}[1-9]"
_INPUT = re.compile(r"(0|[1-9][0-9]{0,4})(?:\.([0-9]{1,3}))?")
_ERROR = (
    "Cue attend un numéro de 0.001 à 9999.999 avec trois décimales maximum, "
    "ou un entier de 1 à 65535, sans signe ni zéro initial."
)


@total_ordering
@dataclass(frozen=True, slots=True)
class CueNumber:
    """Clé fractionnaire. Les entiers restent des int, sans alias concurrent."""

    thousandths: int

    def __post_init__(self):
        n = self.thousandths
        if type(n) is not int or not 0 < n < 10_000_000 or not n % 1000:
            raise ValueError(_ERROR)

    def __lt__(self, other):
        if type(other) is int:
            return self.thousandths < other * 1000
        if type(other) is CueNumber:
            return self.thousandths < other.thousandths
        return NotImplemented

    def __str__(self):
        whole, fraction = divmod(self.thousandths, 1000)
        return f"{whole}.{fraction:03d}".rstrip("0")


CueId = int | CueNumber


def valid(value, *, allow_zero=False):
    """Valider une clé déjà lue, sans convertir une chaîne ni un flottant."""
    return (
        type(value) is CueNumber or type(value) is int and (1 <= value <= 65535 or allow_zero and value == 0)
    )


def parse_input(word: str) -> CueId:
    """Saisie opérateur. Les zéros terminaux sont admis jusqu’au troisième chiffre."""
    m = _INPUT.fullmatch(word) if type(word) is str and len(word) <= 9 else None
    if not m:
        raise ValueError(_ERROR)
    whole = int(m[1])
    fraction = int((m[2] or "").ljust(3, "0"))
    if fraction:
        return CueNumber(1000 * whole + fraction)
    if not valid(whole):
        raise ValueError(_ERROR)
    return whole


def parse_wire(word: str, *, allow_zero=False) -> CueId:
    """Lecture canonique stricte. Zéro désigne l’absence uniquement sur demande."""
    if allow_zero and type(word) is str and word == "0":
        return 0
    value = parse_input(word)
    if str(value) != word:
        raise ValueError("Numéro de cue non canonique.")
    return value


def parse_address(word: str) -> tuple[int, CueId]:
    """Adresse canonique séquence:cue. Ne pas employer pour une page:case."""
    if type(word) is not str or len(word) > 14:
        raise ValueError("Adresse de cue invalide.")
    seq, _, cue = word.partition(":")
    if not re.fullmatch(r"[1-9][0-9]{0,4}", seq) or int(seq) > 65535:
        raise ValueError("Numéro de séquence invalide.")
    return int(seq), parse_wire(cue)


def ordinal(value: CueId) -> int:
    """Rang dans l’ensemble des numéros possibles, pour contrôler les pages.

    Après 9999.999 viennent 10000 et 10001. Le zéro précède le premier rang.
    Il s’agit d’une borne de capacité, jamais d’un index de ligne du spectacle.
    """
    if type(value) is CueNumber:
        return value.thousandths
    if not valid(value, allow_zero=True):
        raise ValueError(_ERROR)
    return value * 1000 if value < 10000 else 10_000_000 + value - 10000


# Wire adapter, applied AFTER the caller has checked its own read allowlist.
# Keep untagged commands, all writes, COOKCHECK and other protocol versions
# untouched. Limit the match to the known shapes, including LOADCUE VIEW only.
_ID = r"[1-9][0-9]{0,4}"
_INDEX = r"(?:0|[1-9][0-9]{0,4})"
_TAG = r"[1-9][0-9]{0,19}"
_COUNT = r"(?:0|[1-9][0-9]{0,19})"
_CUE = rf"(?:{_ID}|{WIRE_FRACTION})"
_READ = re.compile(
    rf"STATUS|TC LIST|WING|REMOTE LIST|MCLIVE STATUS {_TAG}(?: PLANS)?|"
    rf"HISTORY (?:PAST|FUTURE) {_COUNT} {_TAG}|"
    rf"REFS {_ID} {_COUNT} {_TAG}|"
    rf"SURFACE {_TAG} {_ID} {_INDEX} {_ID} {_ID} {_INDEX}(?: POOLS 48)?(?: RGBW| EMITTERS)?|"
    rf"SURFLAYER {_TAG} {_COUNT} {_ID} {_INDEX} {_ID} (?:0|{_CUE}) [A-Z]{{1,14}} [0-9]|"
    rf"(?:PLAYBACKS|WING) {_TAG}(?: WINGID {_ID})?|"
    rf"ASSIGNLIST {_TAG} (?:0 {_ID}|{_ID} {_CUE})|"
    rf"(?:SHEET|RATEVIEW|HOLDVIEW) {_ID} {_TAG}|"
    rf"LOADCUE VIEW {_TAG} {_ID}|"
    rf"TRACKVIEW {_ID}:{_CUE} {_ID} {_ID} {_COUNT} {_TAG}|"
    rf"(?:PARTS|RECIPES) {_ID}:{_CUE} {_COUNT} {_TAG}|"
    rf"DESKVIEW {_TAG} {_INDEX} {_INDEX}(?: TRANSPORT)?|"
    rf"TCVIEW {_INDEX} {_COUNT} {_COUNT} {_TAG}|"
    rf"MIXVIEW {_INDEX} [A-Z][A-Z0-9]{{0,31}} {_COUNT} {_TAG}|"
    rf"COOKPAGE {_TAG} {_ID} {_COUNT}|"
    rf"COOKPROOF {_TAG} {_COUNT} {_ID} {_CUE} {_COUNT}"
    rf"(?: CONTEXT(?:FX)?| (?:LOCAL|INCOMING)(?: STEPS {_ID})?| STEPS {_ID})?"
)


def versioned(query: str) -> str:
    """Ajouter CUES3 aux lectures compatibles déjà autorisées, au plus une fois."""
    if type(query) is str and len(query) <= 128 and _READ.fullmatch(query):
        return query + " CUES3"
    return query
