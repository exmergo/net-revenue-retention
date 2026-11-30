"""Deterministic, Dune-flavoured company and person names. Every company is fictional."""

from __future__ import annotations

import random
import re

PREFIXES = [
    "Arrakis",
    "Caladan",
    "Giedi",
    "Kaitain",
    "Salusa",
    "Ecaz",
    "Chusuk",
    "Gamont",
    "Ginaz",
    "Harmonthep",
    "Lankiveil",
    "Poritrin",
    "Tupile",
    "Wallach",
    "Hagal",
    "Ophelion",
    "Sikun",
    "Romo",
    "Corrin",
    "Rossak",
    "Zanovar",
    "Naraj",
    "Parmentier",
    "Balut",
    "Buzzell",
    "Cammar",
    "Delambre",
    "Ishia",
    "Jongleur",
    "Kirana",
    "Lampadas",
    "Muritan",
    "Niushe",
    "Pilargo",
    "Rhisso",
    "Sansin",
    "Tleilaxu",
    "Unsidor",
    "Vertree",
    "Yorba",
    "Anbus",
    "Bellos",
    "Cedran",
    "Dur",
    "Elacca",
    "Faldor",
    "Gansireed",
    "Hulasa",
    "Indari",
    "Jenning",
    "Kreutz",
    "Lernaeus",
    "Mordan",
    "Novebruns",
    "Orvak",
    "Quaal",
]
SUFFIXES = [
    "Analytics",
    "Logistics",
    "Dynamics",
    "Labs",
    "Software",
    "Networks",
    "Cloud",
    "Devices",
    "Health",
    "Foundry",
    "Works",
    "AI",
    "Data",
    "Security",
    "Energy",
    "Mobility",
    "Systems",
    "Robotics",
    "Fintech",
    "Media",
    "Aerospace",
    "Payments",
    "Genomics",
    "Materials",
]
LEGAL = {
    "US": ["Inc.", "Inc.", "LLC", "Corp."],
    "CA": ["Inc.", "Ltd."],
    "DE": ["GmbH", "GmbH", "AG"],
    "AT": ["GmbH"],
    "FR": ["SAS", "SA"],
    "NL": ["B.V."],
    "GB": ["Ltd", "Ltd", "Limited", "plc"],
}
FIRST = [
    "Paul",
    "Jessica",
    "Duncan",
    "Gurney",
    "Thufir",
    "Chani",
    "Stilgar",
    "Irulan",
    "Liet",
    "Alia",
    "Leto",
    "Feyd",
    "Margot",
    "Wellington",
    "Shadout",
    "Esmar",
    "Harah",
    "Jamis",
    "Otheym",
    "Korba",
    "Farok",
    "Tessia",
    "Ilban",
    "Bijaz",
    "Edric",
    "Hwi",
    "Moneo",
    "Siona",
]
LAST = [
    "Atreides",
    "Idaho",
    "Halleck",
    "Hawat",
    "Kynes",
    "Fenring",
    "Yueh",
    "Rabban",
    "Tuek",
    "Marty",
    "Nefud",
    "Corrino",
    "Vernius",
    "Richese",
    "Ordos",
    "Ecaz",
    "Moritani",
    "Taligari",
]

LEGAL_TOKENS = {
    "inc",
    "incorporated",
    "ltd",
    "limited",
    "llc",
    "gmbh",
    "ag",
    "corp",
    "corporation",
    "co",
    "plc",
    "sa",
    "sas",
    "bv",
}


def normalize_company_name(raw: str) -> str:
    """The documented name-matching rule (also implemented in SQL in Phase 3).

    lowercase; '&' -> 'and'; every char outside [a-z0-9] becomes a space (so 'B.V.' -> 'b v');
    collapse spaces; then drop trailing legal-form tokens (with 'b v' first folded to 'bv').
    """
    s = raw.lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    s = re.sub(r"\bb v\b", "bv", s)
    tokens = s.split()
    while tokens and tokens[-1] in LEGAL_TOKENS:
        tokens.pop()
    return " ".join(tokens)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


class NameBook:
    """Hands out unique base names (prefix + suffix) in a fixed order."""

    RESERVED = frozenset({"Ixian Robotics", "Tleilax Biolabs", "Richese Systems"})

    def __init__(self, rng: random.Random):
        combos = [f"{p} {s}" for p in PREFIXES for s in SUFFIXES]
        rng.shuffle(combos)
        self._combos = [c for c in combos if c not in self.RESERVED]
        self._used: set[str] = set()

    def take(self) -> str:
        while True:
            name = self._combos.pop()
            if name not in self._used:
                self._used.add(name)
                return name


def legal_name(base: str, country: str, rng: random.Random) -> str:
    return f"{base} {rng.choice(LEGAL[country])}"


def person(rng: random.Random) -> tuple[str, str]:
    return rng.choice(FIRST), rng.choice(LAST)
