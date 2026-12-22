"""Unicode NFKD folding, European transliteration, legal suffix stripping, and lexical similarity."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Applied before NFKD decomposition so ligatures and German/Romanian/Slavic forms fold predictably.
_EU_TRANSLITERATIONS: dict[str, str] = {
    "ș": "s",
    "ş": "s",
    "ț": "t",
    "ţ": "t",
    "ă": "a",
    "â": "a",
    "î": "i",
    "ä": "ae",
    "ö": "oe",
    "ü": "ue",
    "ß": "ss",
    "ł": "l",
    "đ": "d",
    "ø": "o",
    "æ": "ae",
    "œ": "oe",
    "ð": "d",
    "þ": "th",
    "ı": "i",
}

_TRANSLIT_TABLE = str.maketrans(_EU_TRANSLITERATIONS)

_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_MULTI_SPACE_RE = re.compile(r"\s+")

# Sorted longest first so multi-word suffixes strip cleanly from the end of a legal name.
_LEGAL_SUFFIX_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(rf"(?:^|\s){pattern}$")
    for pattern in (
        r"sp\s+z\s+o\s+o",
        r"s\s+r\s+l",
        r"s\s+a\s+r\s+l",
        r"s\s+p\s+a",
        r"b\s+v",
        r"n\s+v",
        r"s\s+a",
        r"s\s+e",
        r"limited",
        r"holding",
        r"holdings",
        r"gmbh",
        r"sarl",
        r"srl",
        r"spa",
        r"llc",
        r"inc",
        r"corp",
        r"corporation",
        r"company",
        r"ltd",
        r"sas",
        r"aps",
        r"kft",
        r"ag",
        r"ug",
        r"kg",
        r"bv",
        r"nv",
        r"sa",
        r"se",
        r"ou",
        r"ab",
        r"oy",
        r"oo",
    )
)

_PHONETIC_MAP = str.maketrans(
    {
        "b": "1",
        "f": "1",
        "p": "1",
        "v": "1",
        "c": "2",
        "g": "2",
        "j": "2",
        "k": "2",
        "q": "2",
        "s": "2",
        "x": "2",
        "z": "2",
        "d": "3",
        "t": "3",
        "l": "4",
        "m": "5",
        "n": "5",
        "r": "6",
    }
)


@dataclass(frozen=True)
class NormalizedName:
    raw: str
    normalized_full: str
    normalized_core: str
    tokens: tuple[str, ...]
    phonetic_tokens: tuple[str, ...]


def fold_european_text(value: str) -> str:
    """Lowercase, transliterate European characters, strip accents, and keep alphanumerics."""
    text = (value or "").strip().lower()
    if not text:
        return ""
    text = text.translate(_TRANSLIT_TABLE)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = text.replace("&", " and ")
    text = _NON_ALNUM_RE.sub(" ", text)
    return _MULTI_SPACE_RE.sub(" ", text).strip()


def _strip_legal_suffixes(normalized_full: str) -> str:
    core = normalized_full
    # Repeat because entities sometimes combine suffixes (e.g. "Holding GmbH" or "Holdings AG").
    for _ in range(4):
        updated = core
        for pattern in _LEGAL_SUFFIX_PATTERNS:
            candidate = pattern.sub("", updated)
            candidate = _MULTI_SPACE_RE.sub(" ", candidate).strip()
            if candidate and candidate != updated:
                updated = candidate
                break
        if not updated or updated == core:
            break
        core = updated
    return core or normalized_full


def phonetic_key(token: str) -> str:
    """Compute a compact Soundex-like phonetic key for an ASCII token."""
    cleaned = re.sub(r"[^a-z]", "", token.lower())
    if not cleaned:
        return ""
    # Normalize common European digraphs (e.g. Mueller -> Muller, Stephan -> Stefan)
    cleaned = (
        cleaned.replace("ue", "u")
        .replace("ae", "a")
        .replace("oe", "o")
        .replace("ph", "f")
        .replace("sch", "s")
        .replace("tz", "z")
        .replace("ck", "k")
        .replace("w", "v")
    )
    first = cleaned[0]
    rest = cleaned[1:].translate(_PHONETIC_MAP)
    compressed: list[str] = []
    prev = first.translate(_PHONETIC_MAP)
    for ch in rest:
        if ch.isdigit() and ch != prev:
            compressed.append(ch)
        prev = ch
    return (first + "".join(compressed))[:6]


def normalize_entity_name(value: str) -> NormalizedName:
    """Normalize a legal entity or natural person name for cross-border AML matching."""
    full = fold_european_text(value)
    core = _strip_legal_suffixes(full)
    tokens = tuple(tok for tok in core.split(" ") if tok)
    phonetic = tuple(dict.fromkeys(k for k in (phonetic_key(t) for t in tokens) if k))
    return NormalizedName(
        raw=(value or "").strip(),
        normalized_full=full,
        normalized_core=core,
        tokens=tokens,
        phonetic_tokens=phonetic,
    )


def normalize_identifier(value: str) -> str:
    """Normalize VAT, commercial registration, or tax identifiers."""
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def jaro_winkler_similarity(a: str, b: str, prefix_weight: float = 0.1) -> float:
    """Return Jaro-Winkler similarity in [0.0, 1.0]."""
    if a == b:
        return 1.0 if a else 0.0
    if not a or not b:
        return 0.0

    len_a, len_b = len(a), len(b)
    match_distance = max(0, max(len_a, len_b) // 2 - 1)
    a_matches = [False] * len_a
    b_matches = [False] * len_b

    matches = 0
    for i in range(len_a):
        start = max(0, i - match_distance)
        end = min(i + match_distance + 1, len_b)
        for j in range(start, end):
            if b_matches[j] or a[i] != b[j]:
                continue
            a_matches[i] = True
            b_matches[j] = True
            matches += 1
            break

    if matches == 0:
        return 0.0

    transpositions = 0
    k = 0
    for i in range(len_a):
        if not a_matches[i]:
            continue
        while not b_matches[k]:
            k += 1
        if a[i] != b[k]:
            transpositions += 1
        k += 1

    jaro = ((matches / len_a) + (matches / len_b) + ((matches - transpositions / 2.0) / matches)) / 3.0

    prefix = 0
    for ca, cb in zip(a, b, strict=False):
        if ca == cb and prefix < 4:
            prefix += 1
        else:
            break

    return min(1.0, jaro + prefix * prefix_weight * (1.0 - jaro))


def token_jaccard_similarity(
    tokens_a: tuple[str, ...] | set[str], tokens_b: tuple[str, ...] | set[str]
) -> float:
    """Compute Jaccard similarity between two token sets."""
    set_a = set(tokens_a)
    set_b = set(tokens_b)
    if not set_a or not set_b:
        return 0.0
    return len(set_a & set_b) / len(set_a | set_b)


def lexical_entity_similarity(norm_a: NormalizedName, norm_b: NormalizedName) -> float:
    """Combine Jaro-Winkler, token Jaccard, and exact phonetic alignment."""
    if not norm_a.normalized_core or not norm_b.normalized_core:
        return 0.0
    jw = jaro_winkler_similarity(norm_a.normalized_core, norm_b.normalized_core)
    # Also evaluate order-insensitive sorted tokens to handle "Popescu Stefan" vs "Stefan Popescu".
    sorted_a = " ".join(sorted(norm_a.tokens))
    sorted_b = " ".join(sorted(norm_b.tokens))
    jw_sorted = jaro_winkler_similarity(sorted_a, sorted_b)
    jw_best = max(jw, jw_sorted)

    jac = token_jaccard_similarity(norm_a.tokens, norm_b.tokens)
    base = 0.55 * jw_best + 0.45 * jac

    # Reward exact phonetic skeleton alignment for spelling variations (e.g. Mueller vs Muller).
    if norm_a.phonetic_tokens and set(norm_a.phonetic_tokens) == set(norm_b.phonetic_tokens):
        base = max(base, min(0.95, 0.78 + 0.17 * jw_best))
    return round(min(1.0, max(0.0, base)), 4)
