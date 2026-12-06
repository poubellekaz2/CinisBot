"""Toutes les commandes passent par /cinis. Les commandes officiers ne marchent que dans #bot."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import discord
from discord import app_commands

import jokes
import render
from cinis import norm
from panel import PanelView, panel_embed

if TYPE_CHECKING:
    from bot import CinisBot

STATUS_CHOICES = [app_commands.Choice(name="Absent", value="absent"),
                  app_commands.Choice(name="Présent", value="present")]

HELP_ALL = [
    ("/cinis lier `perso`", "Associe ton compte Discord à ton perso principal (classe, rôle TANK/HEAL/DPS, mentions)."),
    ("/cinis delier", "Retire cette association."),
    ("/cinis aide", "Ce rappel des commandes."),
    ("/cinis blague", "Une blague du registre. Nulle. Vraiment."),
]
HELP_OFFICERS = [
    ("/cinis roster `[roster]`", "Panneau d'un roster : joueurs, RL, jours, horaires, places."),
    ("/cinis salon `roster` `#salon`", "Poste la fiche et les séances d'un roster dans un salon existant (ex. R20 → #roster20)."),
    ("/cinis absence `roster` `perso` `JJ/MM`", "Marque un membre absent ou présent, ou retire un inscrit d'une séance."),
    ("/cinis lier `perso` `membre`", "Lier le compte d'un autre membre."),
    ("/cinis statut", "Date des données CinisSync, persos introuvables, comptes non reconnus."),
    ("/cinis sync", "Relit CinisSync tout de suite."),
]


def register(bot: "CinisBot"):
    store = bot.store
    cinis = app_commands.Group(name="cinis", description="CinisBot : rosters, présences, liens")

    # ---------------------------------------------------------------- outils
    def bot_channel_name() -> str:
        return bot.cfg.get("bot_channel") or ""

    def officer_only():
        async def pred(inter: discord.Interaction) -> bool:
            if not bot.is_officer(inter.user):
                raise app_commands.CheckFailure("Commande réservée aux officiers.")
            want = bot_channel_name()
            if want and getattr(inter.channel, "name", None) != want:
                ch = bot.text_channel(want)
                raise app_commands.CheckFailure(f"À utiliser dans {ch.mention if ch else '#' + want}.")
            return True
        return app_commands.check(pred)

    async def ac_roster(inter: discord.Interaction, current: str):
        cur = current.lower()
        return [app_commands.Choice(name=f"{code} — {r['name']}", value=code)
                for code, r in store.rosters.items() if cur in f"{code} {r['name']}".lower()][:25]

    async def ac_perso(inter: discord.Interaction, current: str):
        cur = norm(current)
        return [app_commands.Choice(name=n, value=n)
                for n in sorted(bot.known_names(), key=norm) if cur in norm(n)][:25]

    def canon(name: str) -> str:
        c = bot.export.find(name) if bot.export else None
        return c.name if c else name.strip()

    def get_roster(code: str) -> tuple[str, dict]:
        r = store.roster(code)
        if not r:
            raise app_commands.AppCommandError(f"Roster inconnu : {code}")
        return code.upper().strip(), r

    async def done(inter: discord.Interaction, code: str, text: str):
        store.save()
        await inter.response.send_message(text, ephemeral=True)
        async with bot.lock:
            await bot.refresh_roster(code)
            store.save()

    @bot.tree.error
    async def on_error(inter: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CommandInvokeError):
            text = f"Erreur : {error.original}"
        else:
            text = str(error) or "Commande refusée."
        if inter.response.is_done():
            await inter.followup.send(text, ephemeral=True)
        else:
            await inter.response.send_message(text, ephemeral=True)

    # ---------------------------------------------------------------- pour tout le monde
    @cinis.command(name="aide", description="Rappel des commandes CinisBot")
    async def aide(inter: discord.Interaction):
        e = discord.Embed(title="CinisBot — commandes", color=render.ORANGE)
        e.add_field(name="Pour tout le monde", inline=False,
                    value="\n".join(f"**{c}** — {d}" for c, d in HELP_ALL))
        e.add_field(name="Dans les salons roster", inline=False,
                    value="**Fiche du roster** (R1 à R4) : 🛡️ Tank · 💚 Heal · ⚔️ DPS pour rejoindre le roster, "
                          "🚪 Quitter.\n**Sous chaque séance** : ✅ Présent · ❌ Absent · 🔁 Je remplace. "
                          "R20/R40 : 🛡️ Tank · 💚 Heal · ⚔️ DPS · ❌ Me désinscrire.\n"
                          "Rôle complet → 🪑 bench : tu montes tout seul, avec une mention, dès qu'une place se libère.\n"
                          "**Un seul roster fixe par joueur** (R1 à R4) ; R20/R40 ouverts à tous.\n"
                          "**Un seul rôle par format** (R1-R4, R20, R40 : DPS en R20 et heal en R10, c'est permis) : "
                          "changer de rôle (après confirmation) te retire de l'ancien dans ce format. "
                          "Ton rôle Discord suit celui de R1-R4.")
        if bot.is_officer(inter.user):
            ch = bot.text_channel(bot_channel_name())
            e.add_field(name=f"Officiers — dans {ch.mention if ch else '#' + bot_channel_name()}", inline=False,
                        value="\n".join(f"**{c}** — {d}" for c, d in HELP_OFFICERS))
        await inter.response.send_message(embed=e, ephemeral=True)

    @cinis.command(name="blague", description="Une blague du registre (nulle, c'est garanti)")
    async def blague(inter: discord.Interaction):
        recent = store.data.setdefault("jokes_recent", [])
        i, text = jokes.pick(recent, bot.cfg.get("blague_auteur", ""))
        recent.append(i)
        del recent[:-20]  # pas deux fois la même avant 20 blagues
        store.save()
        await inter.response.send_message(text, allowed_mentions=discord.AllowedMentions.none(), silent=True)

    @cinis.command(name="lier", description="Associe un compte Discord à son perso principal")
    @app_commands.autocomplete(perso=ac_perso)
    @app_commands.describe(perso="Ton perso principal", membre="(officiers) lier quelqu'un d'autre")
    async def lier(inter: discord.Interaction, perso: str, membre: discord.Member | None = None):
        target = membre or inter.user
        if target.id != inter.user.id and not bot.is_officer(inter.user):
            raise app_commands.CheckFailure("Seuls les officiers peuvent lier le compte de quelqu'un d'autre.")
        name = canon(perso)
        store.data["links"][str(target.id)] = name
        store.save()
        bot.identities_dirty = True
        c = bot.export.find(name) if bot.export else None
        bot.rebuild_identities()
        role, origin = bot.current_role(target.id, name)
        info = f" Rôle R1-R4 et Discord : **{bot.cfg['role_names'][role]}** ({origin})." if role else ""
        if not c:
            info += " (Ce perso n'est pas encore dans les données CinisSync.)"
        await inter.response.send_message(f"{target.mention} ↔ **{name}**.{info}", ephemeral=True)

    @cinis.command(name="delier", description="Retire l'association compte Discord ↔ perso")
    async def delier(inter: discord.Interaction, membre: discord.Member | None = None):
        target = membre or inter.user
        if target.id != inter.user.id and not bot.is_officer(inter.user):
            raise app_commands.CheckFailure("Seuls les officiers peuvent délier le compte de quelqu'un d'autre.")
        store.data["links"].pop(str(target.id), None)
        store.save()
        bot.identities_dirty = True
        await inter.response.send_message(
            "Association retirée (le pseudo serveur reste utilisé s'il correspond à un perso).", ephemeral=True)

    # ---------------------------------------------------------------- officiers
    @cinis.command(name="roster", description="Panneau de composition des rosters (officiers)")
    @app_commands.autocomplete(code=ac_roster)
    @app_commands.describe(code="Roster à ouvrir (R1 par défaut)")
    @officer_only()
    async def roster(inter: discord.Interaction, code: str | None = None):
        code = (code or next(iter(store.rosters))).upper().strip()
        if code not in store.rosters:
            raise app_commands.AppCommandError(f"Roster inconnu : {code}")
        await inter.response.send_message(embed=panel_embed(bot, code), view=PanelView(bot, code), ephemeral=True)

    @cinis.command(name="salon", description="Choisit le salon où le bot poste la fiche et les séances d'un roster")
    @app_commands.autocomplete(code=ac_roster)
    @app_commands.rename(code="roster")
    @app_commands.describe(code="Roster à poster", salon="Salon existant où poster sa fiche et ses séances")
    @officer_only()
    async def salon(inter: discord.Interaction, code: str, salon: discord.TextChannel):
        code, r = get_roster(code)
        used = store.roster_of_channel(salon.name)
        if used and used != code:
            raise app_commands.AppCommandError(f"{salon.mention} est déjà le salon de {store.rosters[used]['name']}.")
        if bot.test:
            where = f"🧪 Mode test : postés dans #{bot.cfg['test_channel']} (puis dans {salon.mention} une fois le test coupé)."
        else:
            where = f"Fiche et séances de la semaine postées dans {salon.mention}."
        text = f"✅ {r['name']} → {salon.mention}. {where}"
        me = salon.guild.me
        perms = salon.permissions_for(me) if me else None
        if perms and not (perms.view_channel and perms.send_messages and perms.embed_links):
            text += (f"\n⚠️ Je n'ai pas accès à {salon.mention} : ajoute le rôle CinisBot dans ses autorisations "
                     f"(Voir le salon, Envoyer des messages, Intégrer des liens).")
        await inter.response.send_message(text, ephemeral=True)
        async with bot.lock:
            await bot.reset_roster_messages(code)
            r["channel"] = salon.name
            store.save()
            await bot.refresh_roster(code)
            store.save()

    @cinis.command(name="absence", description="Marque un joueur absent ou présent à une séance")
    @app_commands.describe(date_seance="JJ/MM", statut="Absent ou présent")
    @app_commands.autocomplete(code=ac_roster, perso=ac_perso)
    @app_commands.choices(statut=STATUS_CHOICES)
    @officer_only()
    async def absence(inter: discord.Interaction, code: str, perso: str, date_seance: str,
                      statut: app_commands.Choice[str]):
        code, r = get_roster(code)
        m = store.find_member(r, perso)
        try:
            dd, mm = (int(x) for x in date_seance.replace("-", "/").split("/")[:2])
            today = bot.now().date()
            day = date(today.year, mm, dd)
            if day < today:
                day = date(today.year + 1, mm, dd)
        except ValueError:
            raise app_commands.AppCommandError("Date illisible : écris-la JJ/MM, ex. 12/12.")
        if day.weekday() not in r["days"]:
            raise app_commands.AppCommandError(f"{r['name']} ne joue pas le {render.day_label(day)}.")
        s = store.session(code, day)
        bot.init_moves(code, day)
        signed = next((n for n in s["signups"] if norm(n) == norm(perso)), None)
        if m:
            if statut.value == "absent":
                s["status"][m["name"]] = "absent"
            else:
                s["status"][m["name"]] = "present"
            text = f"{m['name']} noté(e) {statut.name.lower()}"
        elif signed and statut.value == "absent":
            del s["signups"][signed]
            text = f"{signed} retiré(e) des inscrits"
        else:
            raise app_commands.AppCommandError(f"{perso} n'est ni dans {r['name']} ni inscrit(e) à cette séance.")
        store.save()
        await inter.response.send_message(f"{text} — {r['name']}, {render.day_label(day)}.", ephemeral=True)
        async with bot.lock:
            upcoming = {store.key(c, d) for c, d in store.upcoming(bot.now(), bot.cfg["horizon_days"])}
            if store.key(code, day) in upcoming:
                await bot.refresh_session(code, day)
                if statut.value == "absent":
                    await bot.deficit_ping(code, day)
            store.save()

    @cinis.command(name="statut", description="État de la synchro CinisSync")
    @officer_only()
    async def statut(inter: discord.Interaction):
        e = bot.export
        lines = [f"Fichier : `{bot.sv_path}`"]
        if e:
            lines.append(f"Données du **{e.generated}** ({len(e.chars)} persos, "
                         f"{'instantané auto' if e.source == 'discord' else 'export manuel'}).")
        else:
            lines.append("Aucun export roster lu : en jeu, `/cinis export` (Roster complet) puis `/reload`.")
        if bot.test:
            lines.append(f"⚠️ Mode test : tout est posté dans #{bot.cfg['test_channel']}, sans rôle ni événement.")
        missing, unlinked = [], []
        for code, r in store.rosters.items():
            for m in r["members"]:
                if e and not e.find(m["name"]):
                    missing.append(f"{m['name']} ({code})")
                if not bot.uid_of(m["name"]):
                    unlinked.append(f"{m['name']} ({code})")
        lines.append(f"Comptes Discord reconnus : {len(bot.uid_to_char)}.")
        clash = []
        for code, r in store.rosters.items():
            for m in r["members"]:
                uid = bot.uid_of(m["name"])
                role = bot.current_role(uid, scope=bot.scope_of(code))[0] if uid else None
                if role and role != m["role"]:
                    clash.append(f"{m['name']} ({bot.cfg['role_names'][role]}, placé {render.ROLE_WORD[m['role']]} dans {code})")
        if clash:
            lines.append("Rôle différent de la place (un joueur n'a qu'un rôle) : " + ", ".join(clash))
        twice = sorted({f"{m['name']} ({code}, {store.fixed_roster_of(m['name'], exclude=code)})"
                        for code, r in store.rosters.items() if not r.get("bench")
                        for m in r["members"] if store.fixed_roster_of(m["name"], exclude=code, bench_too=False)
                        and code < store.fixed_roster_of(m["name"], exclude=code, bench_too=False)})
        if twice:
            lines.append("Dans deux rosters fixes (un seul autorisé) : " + ", ".join(twice))
        if missing:
            lines.append("Absents de l'export CinisSync : " + ", ".join(missing))
        if unlinked:
            lines.append("Membres de roster sans compte Discord reconnu (pas de mention, `/cinis lier`) : " + ", ".join(unlinked))
        await inter.response.send_message("\n".join(lines)[:1990], ephemeral=True)

    @cinis.command(name="sync", description="Relit tout de suite les données CinisSync")
    @officer_only()
    async def sync(inter: discord.Interaction):
        await inter.response.defer(ephemeral=True, thinking=True)
        async with bot.lock:
            await bot.reload_export(force=True)
            bot.rebuild_identities()
            await bot.sync_roles()
            await bot.run_tick()
        gen = bot.export.generated if bot.export else "aucune donnée"
        await inter.followup.send(f"Synchro faite (données CinisSync du {gen}).", ephemeral=True)

    bot.tree.add_command(cinis)
