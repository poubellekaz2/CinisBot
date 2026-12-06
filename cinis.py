"""Données CinisSync : lecture de l'export « Roster complet » écrit dans les SavedVariables."""

from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from luasv import load_savedvariables

DAYS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
DAYS_SHORT = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]

# « Main spé » de CinisSync -> rôle du bot
SPEC_TO_ROLE = {"tank": "tank", "soins": "heal", "heal": "heal", "dps": "dps"}


def norm(s: str) -> str:
    """Minuscules, sans accents ni ponctuation (Élyne -> elyne, Bjørn -> bjorn)."""
    s = s.replace("ø", "o").replace("Ø", "O").replace("æ", "ae").replace("œ", "oe")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^0-9a-zA-Z]+", " ", s)
    return " ".join(s.lower().split())


_RANGE = re.compile(r"(\d{1,2})h(\d{2})?\s*-\s*(\d{1,2})h(\d{2})?")


def parse_ranges(text: str) -> list[tuple[float, float]]:
    """« 0h-1h, 12h-24h » -> [(0, 1), (12, 24)]"""
    out = []
    for m in _RANGE.finditer(text or ""):
        a = int(m.group(1)) + int(m.group(2) or 0) / 60
        b = int(m.group(3)) + int(m.group(4) or 0) / 60
        if b <= a:
            b += 24
        out.append((a, b))
    return out


@dataclass
class Character:
    name: str
    classe: str = ""
    level: str = ""
    rank: str = ""
    main_spec: str = ""
    off_spec: str = ""
    profs: str = ""
    avail: dict[int, list[tuple[float, float]]] = field(default_factory=dict)
    has_avail: bool = False
    next_avail: str = ""
    status: str = ""
    note: str = ""
    gm_message: str = ""
    updated: str = ""
    has_addon: bool = False

    @property
    def main_role(self) -> str | None:
        return SPEC_TO_ROLE.get(norm(self.main_spec))

    @property
    def off_role(self) -> str | None:
        return SPEC_TO_ROLE.get(norm(self.off_spec))

    def covers(self, weekday: int, start: float, end: float) -> bool | None:
        """Dispo affichée qui couvre [start, end] ce jour-là ? None si pas de dispo renseignée."""
        if not self.has_avail:
            return None
        if end <= start:
            end += 24
        ranges = list(self.avail.get(weekday, []))
        ranges += [(a + 24, b + 24) for a, b in self.avail.get((weekday + 1) % 7, [])]
        t = start
        for a, b in sorted(ranges):
            if a <= t < b:
                t = b
            if t >= end:
                return True
        return t >= end


@dataclass
class Export:
    generated: str
    source: str  # "discord" (instantané auto) ou "export" (export manuel)
    chars: dict[str, Character]

    def find(self, name: str) -> Character | None:
        if not name:
            return None
        c = self.chars.get(name)
        if c:
            return c
        n = norm(name)
        for c in self.chars.values():
            if norm(c.name) == n:
                return c
        return None


def _rows_to_chars(lines: list[str], sep: str) -> dict[str, Character]:
    rows = list(csv.reader(lines, delimiter=sep or ";"))
    if not rows:
        return {}
    head = [h.strip() for h in rows[0]]
    idx = {h: i for i, h in enumerate(head)}

    def get(row, col):
        i = idx.get(col)
        return row[i].strip() if i is not None and i < len(row) else ""

    chars = {}
    for row in rows[1:]:
        name = get(row, "Nom")
        if not name:
            continue
        avail = {d: parse_ranges(get(row, day)) for d, day in enumerate(DAYS)}
        profs = []
        for k in ("1", "2"):
            if get(row, f"Métier {k}"):
                profs.append(f"{get(row, f'Métier {k}')} {get(row, f'Niveau {k}')}".strip())
        chars[name] = Character(
            name=name,
            classe=get(row, "Classe"),
            level=get(row, "Niveau"),
            rank=get(row, "Rang"),
            main_spec=get(row, "Main spé"),
            off_spec=get(row, "Off spé"),
            profs=", ".join(profs),
            avail=avail,
            has_avail=any(avail.values()),
            next_avail=get(row, "Prochaine dispo"),
            status=get(row, "Statut"),
            note=get(row, "Note de guilde"),
            gm_message=get(row, "Message pour le GM"),
            updated=get(row, "Profil mis à jour"),
            has_addon=get(row, "CinisSync").lower() == "oui",
        )
    return chars


def read_export(sv_path: str | Path) -> Export | None:
    """Lit le dernier roster exporté. Préfère l'instantané automatique (bloc « discord »)
    et se rabat sur l'export manuel s'il est de type « roster » et plus récent."""
    db = load_savedvariables(sv_path).get("CinisSyncDB") or {}
    candidates = []
    for key in ("discord", "export"):
        block = db.get(key)
        if isinstance(block, dict) and block.get("kind", "roster") == "roster" and block.get("lines"):
            candidates.append((str(block.get("generated", "")), key, block))
    if not candidates:
        return None
    generated, key, block = max(candidates, key=lambda c: c[0])
    lines = block["lines"] if isinstance(block["lines"], list) else list(block["lines"].values())
    return Export(generated=generated, source=key, chars=_rows_to_chars(lines, block.get("sep", ";")))


def find_savedvariables(wow_root: str | Path) -> Path | None:
    """Cherche WTF/Account/*/SavedVariables/CinisSync.lua (le plus récent)."""
    root = Path(wow_root)
    files = [p for p in (root / "WTF" / "Account").glob("*/SavedVariables/CinisSync.lua")]
    return max(files, key=lambda p: p.stat().st_mtime) if files else None
