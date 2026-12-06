"""Mise en forme des messages, au format des annonces de rosters de #orga."""

from __future__ import annotations

from datetime import date

import discord

from cinis import DAYS, DAYS_SHORT, Export
from store import ROLE_LABEL, ROLES, Store, fmt_h, hm

ORANGE = 0xFF8C1A  # couleur de CinisSync
GREY = 0x5C5F66
ICON = {"tank": "🛡️", "heal": "💚", "dps": "⚔️"}
ROLE_WORD = {"tank": "tank", "heal": "heal", "dps": "DPS"}
MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
          "septembre", "octobre", "novembre", "décembre"]


def day_label(d: date) -> str:
    return f"{DAYS[d.weekday()].lower()} {d.day} {MONTHS[d.month - 1]}"


def plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("s" if n > 1 and word not in ("DPS",) else "")


def ordinal(n: int) -> str:
    return "1er" if n == 1 else f"{n}e"


def free_text(free: dict) -> str:
    parts = [plural(n, ROLE_WORD[r]) for r, n in free.items() if n > 0]
    if not parts:
        return "Complet"
    total = sum(free.values())
    return ("1 place libre : " if total == 1 else f"{total} places libres : ") + ", ".join(parts)


def class_of(name: str, export: Export | None, member: dict | None = None) -> str:
    c = export.find(name) if export else None
    if c and c.classe:
        return c.classe.lower()
    return (member or {}).get("classe", "").lower()


def who(name: str, export: Export | None, member: dict | None = None) -> str:
    cls = class_of(name, export, member)
    return f"{name} ({cls})" if cls else name


def dispo_mark(name: str, export: Export | None, weekday: int, start: float, end: float) -> str:
    c = export.find(name) if export else None
    if not c:
        return " ❔"
    ok = c.covers(weekday, start, end)
    return "" if ok else (" ❔" if ok is None else " ⚠️")


def _chunks(lines: list[str], limit: int = 1000) -> list[str]:
    out, cur = [], ""
    for line in lines:
        if len(cur) + len(line) + 1 > limit:
            out.append(cur)
            cur = ""
        cur += line + "\n"
    if cur:
        out.append(cur)
    return out or ["—"]


def _add_field(embed: discord.Embed, title: str, lines: list[str]):
    for i, chunk in enumerate(_chunks(lines)):
        embed.add_field(name=title if i == 0 else "​", value=chunk, inline=False)


def rl_text(store: Store, r: dict, mentions: dict[str, int]) -> str:
    if not r.get("rl"):
        return "RL : ? **POSTULEZ.**"
    uid = mentions.get(r["rl"])
    return f"RL : <@{uid}>" if uid else f"RL : {r['rl']}"


def schedule_text(r: dict) -> str:
    days = " + ".join(DAYS[d] for d in sorted(r.get("days", [])))
    return f"{days or 'jours à définir'}, {fmt_h(r['start'])}-{fmt_h(r['end'])}"


def fiche_embed(store: Store, code: str, export: Export | None, mentions: dict[str, int]) -> discord.Embed:
    """Fiche permanente du roster : composition et dispos affichées dans CinisSync."""
    r = store.rosters[code]
    e = discord.Embed(title=f"{r['name'].upper()} — {schedule_text(r)}", color=ORANGE)
    desc = [rl_text(store, r, mentions)]
    if r.get("voice"):
        desc.append(f"🔊 Vocal : {r['voice']}")
    if r.get("bench"):
        desc.append("Inscriptions à chaque séance, sous la carte de la séance. Rôle complet → bench automatique.")
    e.description = " · ".join(desc)
    start, end = hm(r["start"]), hm(r["end"])
    days = sorted(r.get("days", []))
    for role in ROLES:
        members = [m for m in r["members"] if m["role"] == role]
        lines = []
        for m in members:
            only = f" · {' + '.join(DAYS[d] for d in m['days'])} uniquement" if m.get("days") else ""
            marks = " ".join(f"{DAYS_SHORT[d]}{dispo_mark(m['name'], export, d, start, end) or ' ✅'}"
                             for d in (m.get("days") or days))
            lines.append(who(m["name"], export, m) + only + (f" — {marks}" if marks else ""))
        _add_field(e, f"{ICON[role]} {ROLE_LABEL[role]} ({len(members)}/{r['slots'].get(role, 0)})",
                   lines or ["—"])
    if not r.get("bench"):
        per_day = {}
        for d in days or [None]:
            per_day[d] = free_text({role: max(0, r["slots"].get(role, 0) - len(
                [m for m in r["members"] if m["role"] == role and (d is None or not m.get("days") or d in m["days"])]))
                for role in ROLES})
        texts = set(per_day.values())
        if texts != {"Complet"}:
            value = texts.pop() if len(texts) == 1 else "\n".join(f"{DAYS[d]} : {t}" for d, t in per_day.items())
            e.add_field(name="➡️ Places", value=value, inline=False)
        wl = store.waitlist(r)
        if wl:
            lines = []
            for role in ROLES:
                for i, w in enumerate(x for x in wl if x["role"] == role):
                    lines.append(f"{ICON[role]} {i + 1}. {who(w['name'], export)}")
            _add_field(e, f"🪑 Bench ({len(wl)})", lines)
    foot = "✅ dispo affichée · ⚠️ pas dispo sur ce créneau · ❔ pas de dispo dans CinisSync"
    if not r.get("bench"):
        foot = ("Rejoins le roster avec ton rôle. Rôle complet : tu passes sur le bench et tu entres "
                "tout seul dès qu'une place se libère.\n" + foot)
    if export:
        foot += f"\nDonnées CinisSync du {export.generated}"
    e.set_footer(text=foot)
    return e



def session_embed(store: Store, code: str, day: date, export: Export | None,
                  mentions: dict[str, int], finished: bool = False) -> discord.Embed:
    r = store.rosters[code]
    lu = store.lineup(code, day)
    s = store.session(code, day)
    start, end = store.session_times(code, day)
    sh = start.hour + start.minute / 60
    eh = end.hour + end.minute / 60
    title = f"{r['name'].upper()} — {day_label(day).capitalize()}, {fmt_h(r['start'])}-{fmt_h(r['end'])}"
    e = discord.Embed(title=title, color=GREY if finished else ORANGE)
    desc = [rl_text(store, r, mentions)]
    if r.get("voice"):
        desc.append(f"🔊 {r['voice']}")
    desc.append(f"<t:{int(start.timestamp())}:R>")
    e.description = " · ".join(desc)
    for role in ROLES:
        lines = []
        for name in lu["present"][role]:
            # présence confirmée (✅ Présent) : elle passe avant la dispo CinisSync (❔ heures non remplies, ⚠️)
            mark = " ✅" if s["status"].get(name) == "present" else dispo_mark(name, export, day.weekday(), sh, eh)
            lines.append(who(name, export, store.find_member(r, name)) + mark)
        for name in lu["subs"][role]:
            # inscrit de lui-même : sa présence est confirmée
            lines.append(f"{'' if r.get('bench') else '🔁 '}{who(name, export)} ✅")
        count = len(lu["present"][role]) + len(lu["subs"][role])
        _add_field(e, f"{ICON[role]} {ROLE_LABEL[role]} ({count}/{r['slots'].get(role, 0)})", lines or ["—"])
    if lu["bench"]:
        lines, rank = [], {}
        for n, role in lu["bench"]:
            rank[role] = rank.get(role, 0) + 1
            lines.append(f"{ICON.get(role, '🪑')} {rank[role]}. {who(n, export)}")
        _add_field(e, f"🪑 Bench ({len(lu['bench'])}) — monte tout seul si une place se libère", lines)
    if lu["absent"]:
        _add_field(e, f"❌ Absents ({len(lu['absent'])})",
                   [f"{m['name']} ({ROLE_WORD[m['role']]})" for m in lu["absent"]])
    e.add_field(name="➡️ Places", value=free_text(lu["free"]), inline=False)
    if finished:
        e.set_footer(text="Séance terminée.")
    elif r.get("bench"):
        e.set_footer(text="Clique ton rôle. S'il est complet, tu passes sur le bench et tu montes tout seul "
                          "(avec une mention) dès qu'une place se libère.\n"
                          "✅ présence confirmée")
    else:
        e.set_footer(text="Un empêchement ? ❌ Absent. Envie de venir ? 🔁 Je remplace : place libre ou bench, "
                          "tu montes tout seul si quelqu'un se désiste.\n"
                          "✅ présence confirmée · ⚠️ pas dispo sur ce créneau dans CinisSync · "
                          "❔ pas de dispo renseignée (✅ Présent pour confirmer)")
    return e


def session_view(store: Store, code: str, day: date) -> discord.ui.View:
    """Boutons (sans callback : traités par on_interaction, donc persistants après redémarrage)."""
    r = store.rosters[code]
    key = store.key(code, day)
    v = discord.ui.View(timeout=None)

    def btn(label, action, style, emoji=None):
        v.add_item(discord.ui.Button(label=label, emoji=emoji, style=style, custom_id=f"cinis|{action}|{key}"))

    if r.get("bench"):
        btn("Tank", "tank", discord.ButtonStyle.secondary, "🛡️")
        btn("Heal", "heal", discord.ButtonStyle.secondary, "💚")
        btn("DPS", "dps", discord.ButtonStyle.secondary, "⚔️")
        btn("Me désinscrire", "absent", discord.ButtonStyle.danger, "❌")
    else:
        btn("Présent", "present", discord.ButtonStyle.success, "✅")
        btn("Absent", "absent", discord.ButtonStyle.danger, "❌")
        btn("Je remplace", "sub", discord.ButtonStyle.primary, "🔁")
    return v


def confirm_view(cid: str) -> discord.ui.View:
    """Confirmation d'un changement de rôle : rejoue le clic d'origine (cid) si on confirme."""
    v = discord.ui.View(timeout=300)
    v.add_item(discord.ui.Button(label="Confirmer", emoji="✅", style=discord.ButtonStyle.success,
                                 custom_id=f"cinisok|{cid}"))
    v.add_item(discord.ui.Button(label="Annuler", style=discord.ButtonStyle.secondary, custom_id=f"cinisno|{cid}"))
    return v


def fiche_view(code: str) -> discord.ui.View:
    """Inscription au roster fixe, directement sous sa fiche (traitée par on_interaction)."""
    v = discord.ui.View(timeout=None)
    for role, label in (("tank", "Tank"), ("heal", "Heal"), ("dps", "DPS")):
        v.add_item(discord.ui.Button(label=label, emoji=ICON[role], style=discord.ButtonStyle.secondary,
                                     custom_id=f"cinisr|{role}|{code}"))
    v.add_item(discord.ui.Button(label="Quitter le roster", emoji="🚪", style=discord.ButtonStyle.danger,
                                 custom_id=f"cinisr|leave|{code}"))
    return v


def sub_choice_view(key: str) -> discord.ui.View:
    v = discord.ui.View(timeout=300)
    for role, label in (("tank", "Tank"), ("heal", "Heal"), ("dps", "DPS")):
        v.add_item(discord.ui.Button(label=label, emoji=ICON[role], style=discord.ButtonStyle.secondary,
                                     custom_id=f"cinis|{role}|{key}"))
    return v
