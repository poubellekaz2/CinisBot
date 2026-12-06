"""État persistant du bot : rosters, séances, inscriptions, liens Discord <-> perso."""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROLES = ("tank", "heal", "dps")
ROLE_LABEL = {"tank": "Tanks", "heal": "Heals", "dps": "DPS"}

# Rosters de départ, sans aucun nom. Les vrais (membres, RL) se mettent dans rosters.local.json,
# à côté de ce fichier : il n'est jamais publié (.gitignore) et remplace ce modèle au premier lancement.
_TEN = {"tank": 2, "heal": 2, "dps": 6}
SEED_ROSTERS = {
    "R1": {"name": "Roster 1", "days": [0, 2], "start": "21:00", "end": "23:00", "rl": "", "channel": "roster1",
           "voice": "R1", "bench": False, "slots": dict(_TEN), "members": []},
    "R2": {"name": "Roster 2", "days": [3, 5], "start": "21:00", "end": "23:00", "rl": "", "channel": "roster2",
           "voice": "R2", "bench": False, "slots": dict(_TEN), "members": []},
    "R3": {"name": "Roster 3", "days": [1, 6], "start": "21:00", "end": "23:00", "rl": "", "channel": "roster3",
           "voice": "R3", "bench": False, "slots": dict(_TEN), "members": []},
    "R4": {"name": "Roster 4", "days": [], "start": "21:00", "end": "23:00", "rl": "", "channel": "roster4",
           "voice": "R4", "bench": False, "slots": dict(_TEN), "members": []},
    "R20": {"name": "Roster 20", "days": [4], "start": "21:00", "end": "23:00", "rl": "", "channel": "",
            "voice": "Raid", "bench": True, "slots": {"tank": 2, "heal": 5, "dps": 13}, "members": []},
    "R40": {"name": "Roster 40", "days": [6], "start": "15:00", "end": "18:00", "rl": "", "channel": "",
            "voice": "Raid", "bench": True, "slots": {"tank": 4, "heal": 8, "dps": 28}, "members": []},
}
LOCAL_SEED = Path(__file__).resolve().parent / "rosters.local.json"


def seed_rosters() -> dict:
    """Rosters de départ : le fichier local s'il existe, sinon le modèle anonyme."""
    if LOCAL_SEED.exists():
        return json.loads(LOCAL_SEED.read_text(encoding="utf-8"))
    return json.loads(json.dumps(SEED_ROSTERS))


def hm(s: str) -> float:
    h, _, m = s.partition(":")
    return int(h) + int(m or 0) / 60


def fmt_h(s: str) -> str:
    h, _, m = s.partition(":")
    return f"{int(h)}h{m if m and m != '00' else ''}"


class Store:
    def __init__(self, path: Path, tz: str):
        self.path = Path(path)
        self.tz = ZoneInfo(tz)
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            self.data = {}
        self.data.setdefault("rosters", seed_rosters())
        self.data.setdefault("sessions", {})   # clé "R1@2026-12-07" -> séance
        self.data.setdefault("links", {})      # id Discord (str) -> nom du perso
        self.data.setdefault("roles", {})      # id Discord (str) -> rôle choisi (tank/heal/dps), un seul
        self.data.setdefault("fiches", {})     # code roster -> {"channel": id, "message": id}
        self.data.setdefault("gm_messages", {})  # perso -> dernier « Message pour le GM » vu
        self.data.setdefault("export_generated", "")

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    # --- rosters -------------------------------------------------------------
    @property
    def rosters(self) -> dict:
        return self.data["rosters"]

    def roster(self, code: str) -> dict | None:
        code = (code or "").upper().strip()
        return self.rosters.get(code)

    def roster_of_channel(self, channel_name: str) -> str | None:
        for code, r in self.rosters.items():
            if r.get("channel") and r["channel"] == channel_name:
                return code
        return None

    def find_member(self, r: dict, name: str) -> dict | None:
        from cinis import norm
        n = norm(name)
        return next((m for m in r["members"] if norm(m["name"]) == n), None)

    def fixed_roster_of(self, name: str, exclude: str | None = None, bench_too: bool = True) -> str | None:
        """Roster fixe (R1 à R4…) où joue ce perso, ou sur le bench duquel il est. Les rosters fixes sont exclusifs."""
        for code, r in self.rosters.items():
            if code == exclude or r.get("bench"):
                continue
            if self.find_member(r, name) or (bench_too and self.find_waiting(r, name)):
                return code
        return None

    # --- bench des rosters fixes : liste d'attente par rôle, dans l'ordre d'inscription
    @staticmethod
    def waitlist(r: dict) -> list[dict]:
        return r.setdefault("waitlist", [])

    def find_waiting(self, r: dict, name: str) -> dict | None:
        from cinis import norm
        n = norm(name)
        return next((w for w in self.waitlist(r) if norm(w["name"]) == n), None)

    @staticmethod
    def roster_free(r: dict, role: str) -> int:
        return max(0, r["slots"].get(role, 0) - len([m for m in r["members"] if m["role"] == role]))

    def waiting_rank(self, r: dict, name: str) -> int:
        """Rang (1, 2…) sur le bench de son rôle, 0 s'il n'y est pas."""
        w = self.find_waiting(r, name)
        if not w:
            return 0
        same = [x for x in self.waitlist(r) if x["role"] == w["role"]]
        return same.index(w) + 1

    def promote_waitlist(self, code: str) -> list[dict]:
        """Fait entrer dans le roster les premiers du bench dont le rôle a une place libre."""
        r = self.rosters[code]
        if r.get("bench"):
            return []
        out = []
        wl = self.waitlist(r)
        for w in list(wl):
            if self.find_member(r, w["name"]):
                wl.remove(w)
            elif self.roster_free(r, w["role"]) > 0:
                wl.remove(w)
                entry = {"name": w["name"], "role": w["role"]}
                if w.get("user"):
                    entry["user"] = w["user"]
                r["members"].append(entry)
                out.append(w)
        return out

    # --- séances -------------------------------------------------------------
    def session_times(self, code: str, day: date) -> tuple[datetime, datetime]:
        r = self.rosters[code]
        start = datetime.combine(day, datetime.min.time(), self.tz) + timedelta(hours=hm(r["start"]))
        end = datetime.combine(day, datetime.min.time(), self.tz) + timedelta(hours=hm(r["end"]))
        if end <= start:
            end += timedelta(days=1)
        return start, end

    def upcoming(self, now: datetime, horizon_days: int) -> list[tuple[str, date]]:
        """Séances à venir (pas encore terminées) dans l'horizon donné."""
        out = []
        today = now.astimezone(self.tz).date()
        for code, r in self.rosters.items():
            for k in range(horizon_days + 1):
                d = today + timedelta(days=k)
                if d.weekday() in r.get("days", []):
                    _, end = self.session_times(code, d)
                    if end > now:
                        out.append((code, d))
        out.sort(key=lambda cd: self.session_times(*cd)[0])
        return out

    def session(self, code: str, day: date) -> dict:
        key = f"{code}@{day.isoformat()}"
        s = self.data["sessions"].get(key)
        if s is None:
            s = {"roster": code, "date": day.isoformat(), "status": {}, "signups": {},
                 "message": None, "channel": None, "event": None,
                 "reminded": False, "started": False, "deficit_pinged": {}}
            self.data["sessions"][key] = s
        return s

    @staticmethod
    def key(code: str, day: date) -> str:
        return f"{code}@{day.isoformat()}"

    def expected_members(self, code: str, day: date) -> list[dict]:
        """Membres fixes du roster attendus ce jour-là (restriction de jours comprise)."""
        r = self.rosters[code]
        return [m for m in r["members"] if not m.get("days") or day.weekday() in m["days"]]

    def lineup(self, code: str, day: date) -> dict:
        """Composition effective de la séance.

        Les inscrits (remplaçants, ou tout le monde pour R20/R40) prennent les places libres de leur
        rôle dans l'ordre d'inscription ; les suivants vont sur le bench et montent dès qu'une place
        se libère. Un membre du roster qui revient prend le pas sur le dernier inscrit.
        """
        from cinis import norm
        r = self.rosters[code]
        s = self.session(code, day)
        present = {role: [] for role in ROLES}
        absent = []
        expected = set()
        for m in self.expected_members(code, day):
            expected.add(norm(m["name"]))
            if s["status"].get(m["name"]) == "absent":
                absent.append(m)
            else:
                present[m["role"]].append(m["name"])
        room = {role: max(0, r["slots"].get(role, 0) - len(present[role])) for role in ROLES}
        subs = {role: [] for role in ROLES}
        bench = []  # (nom, rôle) dans l'ordre d'inscription
        for name, info in s["signups"].items():
            if norm(name) in expected:
                continue
            role = info["role"] if info["role"] in ROLES else None
            if role and len(subs[role]) < room[role]:
                subs[role].append(name)
            else:
                bench.append((name, role))
        free = {role: room[role] - len(subs[role]) for role in ROLES}
        return {"present": present, "absent": absent, "subs": subs, "bench": bench, "free": free}

    def titulars(self, code: str, day: date) -> dict[str, str]:
        """Inscrits qui ont une place (nom -> rôle)."""
        lu = self.lineup(code, day)
        return {n: role for role in ROLES for n in lu["subs"][role]}

    def bench_rank(self, code: str, day: date, name: str) -> tuple[str | None, int]:
        """(rôle, rang sur le bench de ce rôle) d'un inscrit de la séance, rang 0 s'il a une place."""
        lu = self.lineup(code, day)
        for role in ROLES:
            if name in lu["subs"][role]:
                return role, 0
        for name_b, role in lu["bench"]:
            if name_b == name:
                return role, [n for n, rr in lu["bench"] if rr == role].index(name) + 1
        return None, 0

    def prune_sessions(self, now: datetime, keep_days: int = 2):
        limit = (now.astimezone(self.tz) - timedelta(days=keep_days)).date().isoformat()
        for k in [k for k, s in self.data["sessions"].items() if s["date"] < limit]:
            del self.data["sessions"][k]
