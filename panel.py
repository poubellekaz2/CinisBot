"""Panneau de composition des rosters (/cinis roster) : menu des rosters + un menu par rôle."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

import render
from cinis import DAYS, DAYS_SHORT, norm
from store import ROLE_LABEL, ROLES, hm

if TYPE_CHECKING:
    from bot import CinisBot

SPEC_SHORT = {"tank": "Tank", "heal": "Heal", "dps": "DPS"}


def _cut(s: str, n: int = 100) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


def _days_cover(bot: "CinisBot", r: dict, name: str, days: list[int]) -> tuple[int, str]:
    """(nombre de soirs couverts, repères « Lun ✅ Mer ⚠️ »)."""
    c = bot.export.find(name) if bot.export else None
    start, end = hm(r["start"]), hm(r["end"])
    marks, n = [], 0
    for d in days:
        ok = c.covers(d, start, end) if c else None
        n += 1 if ok else 0
        marks.append(f"{DAYS_SHORT[d]} {'✅' if ok else ('❔' if ok is None else '⚠️')}")
    return n, " ".join(marks)


def _other_rosters(bot: "CinisBot", code: str, name: str) -> list[str]:
    return [c for c, r in bot.store.rosters.items() if c != code and bot.store.find_member(r, name)]


def candidates(bot: "CinisBot", code: str, role: str) -> list[tuple[str, str, bool]]:
    """Options du menu d'un rôle : (nom, description, déjà placé). 25 au plus, les placés d'abord."""
    r = bot.store.rosters[code]
    days = sorted(r.get("days", []))
    exp = bot.export
    current = [m["name"] for m in r["members"] if m["role"] == role]
    pool: dict[str, object] = {}
    if exp:
        for c in exp.chars.values():
            if role in (c.main_role, c.off_role):
                pool[c.name] = c

    def describe(name: str) -> str:
        c = exp.find(name) if exp else None
        parts = []
        if c:
            spec = "/".join(s for s in (c.main_spec, c.off_spec) if s) or "spé ?"
            parts.append(f"{c.classe} {c.level} · {spec}")
        else:
            parts.append("pas dans CinisSync")
        if days:
            parts.append(_days_cover(bot, r, name, days)[1])
        m = bot.store.find_member(r, name)
        if m and m["role"] != role:
            parts.append(f"ici en {render.ROLE_WORD[m['role']]}")
        if m and m.get("days"):
            parts.append(" + ".join(DAYS_SHORT[d] for d in m["days"]) + " seulement")
        others = _other_rosters(bot, code, name)
        if others and not r.get("bench") and bot.store.fixed_roster_of(name, exclude=code):
            parts.append(f"dans {bot.store.fixed_roster_of(name, exclude=code)} → déplacé si coché")
        elif others:
            parts.append("aussi " + ", ".join(others))
        return _cut(" · ".join(parts))

    def score(name: str):
        c = exp.find(name) if exp else None
        covered = _days_cover(bot, r, name, days)[0] if days else 0
        lvl = int(c.level) if c and str(c.level).isdigit() else 0
        return (-covered, -lvl, 0 if c and c.main_role == role else 1, norm(name))

    rest = sorted((n for n in pool if n not in current), key=score)
    names = current + rest
    return [(n, describe(n), n in current) for n in names[:25]]


def panel_embed(bot: "CinisBot", code: str) -> discord.Embed:
    r = bot.store.rosters[code]
    where = f"#{r['channel']}" if r.get("channel") else "pas encore de salon"
    e = discord.Embed(title=f"Composition — {r['name']} ({code})", color=render.ORANGE,
                      description=f"{render.schedule_text(r)} · RL : {r.get('rl') or 'à trouver'} · {where}"
                                  + (" · inscriptions avec bench" if r.get("bench") else ""))
    for role in ROLES:
        members = [m for m in r["members"] if m["role"] == role]
        lines = [render.who(m["name"], bot.export, m)
                 + (f" · {' + '.join(DAYS_SHORT[d] for d in m['days'])}" if m.get("days") else "")
                 for m in members]
        value = "\n".join(lines) or "—"
        e.add_field(name=f"{render.ICON[role]} {ROLE_LABEL[role]} ({len(members)}/{r['slots'].get(role, 0)})",
                    value=_cut(value, 1024), inline=True)
    wl = bot.store.waitlist(r)
    if wl:
        lines = [f"{render.ICON[w['role']]} {render.who(w['name'], bot.export)}" for role in ROLES
                 for w in wl if w["role"] == role]
        e.add_field(name=f"🪑 Bench ({len(wl)}) — entrent tout seuls quand une place se libère",
                    value=_cut("\n".join(lines), 1024), inline=False)
    # colonne « disponibles » : persos de la guilde qui ont la spé et la dispo sur tous les soirs du roster
    days = sorted(r.get("days", []))
    if bot.export and days:
        placed = {norm(m["name"]) for m in r["members"]}
        free = []
        for c in bot.export.chars.values():
            if norm(c.name) in placed or not (c.main_role or c.off_role):
                continue
            if not r.get("bench") and bot.store.fixed_roster_of(c.name, exclude=code):
                continue  # rosters fixes exclusifs : déjà pris ailleurs
            n, _ = _days_cover(bot, r, c.name, days)
            if n == len(days):
                spec = "/".join(SPEC_SHORT[x] for x in (c.main_role, c.off_role) if x)
                others = _other_rosters(bot, code, c.name)
                tag = f" · déjà {', '.join(others)}" if others else ""
                free.append((c.main_role or "", f"{c.name} — {spec} ({c.classe.lower()} {c.level}){tag}"))
        free.sort(key=lambda x: (ROLES.index(x[0]) if x[0] in ROLES else 9, x[1]))
        text = "\n".join(line for _, line in free)
        e.add_field(name=f"👥 Disponibles non placés ({len(free)}) — dispo {' + '.join(DAYS[d] for d in days)}",
                    value=_cut(text or "Personne d'autre n'a cette dispo dans CinisSync.", 1024), inline=False)
    e.set_footer(text="Les joueurs s'inscrivent eux-mêmes depuis la fiche du roster. Ici tu corriges : "
                      "coche ou décoche pour placer ou retirer quelqu'un (une place libérée fait entrer le bench). "
                      "Un joueur n'a qu'un rôle par format (R1-R4, R20, R40) : le placer dans un autre rôle le retire de l'ancien.")
    return e


def take_from_other_roster(bot: "CinisBot", code: str, name: str) -> str | None:
    """Rosters fixes exclusifs : placer un joueur ici le retire de son autre roster fixe (place ou bench)."""
    if bot.store.rosters[code].get("bench"):
        return None
    other = bot.store.fixed_roster_of(name, exclude=code)
    if other:
        o = bot.store.rosters[other]
        o["members"] = [m for m in o["members"] if norm(m["name"]) != norm(name)]
        o["waitlist"] = [w for w in bot.store.waitlist(o) if norm(w["name"]) != norm(name)]
    return other


def enforce_role(bot: "CinisBot", code: str, name: str, role: str):
    """Un rôle par format : le placer dans un autre rôle le retire de son ancien rôle dans ce format."""
    uid = bot.uid_of(name)
    scope = bot.scope_of(code)
    if uid and (bot.role_choices(uid).get(scope) != role or bot.holdings(uid, role, scope)):
        bot.set_role_state(uid, role, name, "placé par un officier", scope)


class RosterPick(discord.ui.Select):
    def __init__(self, bot: "CinisBot", code: str):
        opts = []
        for c, r in bot.store.rosters.items():
            where = f"#{r['channel']}" if r.get("channel") else "sans salon"
            opts.append(discord.SelectOption(label=_cut(f"{c} · {where}"), value=c, default=(c == code),
                                             description=_cut(f"{r['name']} — {render.schedule_text(r)}")))
        super().__init__(placeholder="Choisir le roster", options=opts[:25], row=0)
        self.bot = bot

    async def callback(self, inter: discord.Interaction):
        code = self.values[0]
        await inter.response.edit_message(embed=panel_embed(self.bot, code), view=PanelView(self.bot, code))


class RoleSelect(discord.ui.Select):
    def __init__(self, bot: "CinisBot", code: str, role: str, row: int):
        self.bot, self.code, self.role = bot, code, role
        cands = candidates(bot, code, role)
        if cands:
            opts = [discord.SelectOption(label=_cut(n), value=n, description=d or None, default=placed)
                    for n, d, placed in cands]
            super().__init__(placeholder=f"{render.ICON[role]} {ROLE_LABEL[role]} : coche les joueurs",
                             min_values=0, max_values=len(opts), options=opts, row=row)
        else:
            super().__init__(placeholder=f"{render.ICON[role]} {ROLE_LABEL[role]} : aucun candidat dans CinisSync",
                             options=[discord.SelectOption(label="—", value="-")], disabled=True, row=row)

    async def callback(self, inter: discord.Interaction):
        bot, code, role = self.bot, self.code, self.role
        r = bot.store.rosters[code]
        selected = set(self.values)
        shown = {o.value for o in self.options}
        async with bot.lock:
            for m in list(r["members"]):
                if m["role"] == role and m["name"] in shown and m["name"] not in selected:
                    r["members"].remove(m)
            moved = set()
            for name in self.values:
                m = bot.store.find_member(r, name)
                if m:
                    m["role"] = role
                else:
                    r["members"].append({"name": name, "role": role})
                    moved.add(take_from_other_roster(bot, code, name))
                enforce_role(bot, code, name, role)
            bot.store.save()
        await inter.response.edit_message(embed=panel_embed(bot, code), view=PanelView(bot, code))
        async with bot.lock:
            await bot.run_pending()
            for other in moved - {None}:
                await bot.refresh_roster(other)
            await bot.refresh_roster(code)
            bot.store.save()


class OtherModal(discord.ui.Modal, title="Ajouter ou modifier un joueur"):
    perso = discord.ui.TextInput(label="Perso", placeholder="Nom du perso, ex. Arthas Menethil", max_length=60)
    role = discord.ui.TextInput(label="Rôle dans ce roster", placeholder="tank, heal ou dps", max_length=10)
    jours = discord.ui.TextInput(label="Seulement certains jours (facultatif)", required=False,
                                 placeholder="ex. sam — vide = tous les jours du roster", max_length=40)
    retirer = discord.ui.TextInput(label="Retirer du roster ? (facultatif)", required=False,
                                   placeholder="écris « oui » pour le retirer", max_length=5)

    def __init__(self, bot: "CinisBot", code: str):
        super().__init__()
        self.bot, self.code = bot, code

    async def on_submit(self, inter: discord.Interaction):
        from bot import parse_days
        bot, code = self.bot, self.code
        r = bot.store.rosters[code]
        raw = self.perso.value.strip()
        c = bot.export.find(raw) if bot.export else None
        name = c.name if c else raw
        role = {"tank": "tank", "heal": "heal", "soins": "heal", "soin": "heal", "dps": "dps"}.get(norm(self.role.value))
        other = None
        async with bot.lock:
            m = bot.store.find_member(r, name)
            if norm(self.retirer.value) in ("oui", "o", "yes"):
                if m:
                    r["members"].remove(m)
            else:
                if not role:
                    return await inter.response.send_message("Rôle illisible : écris tank, heal ou dps.", ephemeral=True)
                try:
                    days = parse_days(self.jours.value) if self.jours.value.strip() else None
                except ValueError as e:
                    return await inter.response.send_message(f"Jours illisibles ({e}).", ephemeral=True)
                if m:
                    r["members"].remove(m)
                entry = {"name": name, "role": role}
                if days:
                    entry["days"] = days
                r["members"].append(entry)
                other = take_from_other_roster(bot, code, name)
                enforce_role(bot, code, name, role)
            bot.store.save()
        await inter.response.edit_message(embed=panel_embed(bot, code), view=PanelView(bot, code))
        async with bot.lock:
            await bot.run_pending()
            if other:
                await bot.refresh_roster(other)
            await bot.refresh_roster(code)
            bot.store.save()


class SettingsModal(discord.ui.Modal, title="Réglages du roster"):
    def __init__(self, bot: "CinisBot", code: str):
        super().__init__()
        self.bot, self.code = bot, code
        r = bot.store.rosters[code]
        self.rl = discord.ui.TextInput(label="Raid leader (perso)", default=r.get("rl", ""), required=False,
                                       placeholder="vide = à trouver", max_length=60)
        self.jours = discord.ui.TextInput(label="Jours", placeholder="ex. lun mer",
                                          default=" ".join(DAYS_SHORT[d].lower() for d in r.get("days", [])),
                                          required=False, max_length=60)
        self.debut = discord.ui.TextInput(label="Début", default=render.fmt_h(r["start"]), max_length=6)
        self.fin = discord.ui.TextInput(label="Fin", default=render.fmt_h(r["end"]), max_length=6)
        s = r["slots"]
        self.places = discord.ui.TextInput(label="Places tank / heal / DPS",
                                           default=f"{s.get('tank', 0)}/{s.get('heal', 0)}/{s.get('dps', 0)}",
                                           max_length=12)
        for item in (self.rl, self.jours, self.debut, self.fin, self.places):
            self.add_item(item)

    async def on_submit(self, inter: discord.Interaction):
        from bot import parse_days, parse_hour
        bot, code = self.bot, self.code
        r = bot.store.rosters[code]
        try:
            days = parse_days(self.jours.value) if self.jours.value.strip() else []
            start, end = parse_hour(self.debut.value), parse_hour(self.fin.value)
            t, h, d = (int(x) for x in self.places.value.replace(" ", "").split("/"))
        except ValueError:
            return await inter.response.send_message(
                "Réglage illisible. Exemples : jours « lun mer », début « 21h », fin « 23h », places « 2/2/6 ».",
                ephemeral=True)
        rl = self.rl.value.strip()
        c = bot.export.find(rl) if bot.export and rl else None
        async with bot.lock:
            r.update(rl=c.name if c else rl, days=days, start=start, end=end,
                     slots={"tank": t, "heal": h, "dps": d})
            bot.store.save()
        await inter.response.edit_message(embed=panel_embed(bot, code), view=PanelView(bot, code))
        async with bot.lock:
            await bot.refresh_roster(code)
            bot.store.save()


class PanelView(discord.ui.View):
    def __init__(self, bot: "CinisBot", code: str):
        super().__init__(timeout=900)
        self.bot, self.code = bot, code
        self.add_item(RosterPick(bot, code))
        for row, role in enumerate(ROLES, start=1):
            self.add_item(RoleSelect(bot, code, role, row))

    @discord.ui.button(label="Autre perso / jours / retirer", emoji="➕", style=discord.ButtonStyle.secondary, row=4)
    async def other(self, inter: discord.Interaction, button: discord.ui.Button):
        await inter.response.send_modal(OtherModal(self.bot, self.code))

    @discord.ui.button(label="RL, horaires, places", emoji="⚙️", style=discord.ButtonStyle.secondary, row=4)
    async def settings(self, inter: discord.Interaction, button: discord.ui.Button):
        await inter.response.send_modal(SettingsModal(self.bot, self.code))
