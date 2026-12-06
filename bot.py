"""CinisBot : rosters, calendrier, rappels et rôles du Discord de la guilde, alimentés par CinisSync."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import tasks

import render
from cinis import DAYS, Export, find_savedvariables, norm, read_export
from store import ROLES, Store, fmt_h

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
log = logging.getLogger("cinisbot")

DEFAULTS = {
    "token": "",
    "guild_id": 0,
    "wow_folder": "",
    "savedvariables": "",
    "timezone": "Europe/Paris",
    "officer_channel": "bot",
    "bot_channel": "bot",
    "officer_roles": ["Administrateur / GM", "Officier"],
    "role_names": {"tank": "TANK", "heal": "HEAL", "dps": "DPS"},
    "sync_roles": True,
    "discord_events": True,
    "horizon_days": 7,
    "reminder_hours": 3,
    "deficit_ping_hours": 72,
    "delete_finished_after_hours": 24,
    "test_channel": "",
    "blague_auteur": "",
}


def load_config() -> dict:
    path = BASE / "config.json"
    if not path.exists():
        sys.exit("config.json introuvable : copie config.example.json en config.json et remplis-le.")
    cfg = {**DEFAULTS, **json.loads(path.read_text(encoding="utf-8"))}
    if not cfg["token"] or "COLLE" in cfg["token"]:
        sys.exit("Le token du bot manque dans config.json (voir README.md, étape 1).")
    if not cfg["wow_folder"]:
        cfg["wow_folder"] = str(BASE.parents[1])  # ...\_forever_\CinisSync - Outils GM\CinisBot
    return cfg


def match_name(display: str, names: set[str]) -> str | None:
    """Associe un pseudo Discord à un perso : nom complet contenu dans le pseudo, sinon prénom seul s'il est unique."""
    nd = f" {norm(display)} "
    full = sorted((n for n in names if len(norm(n)) >= 3 and f" {norm(n)} " in nd),
                  key=lambda n: len(norm(n)), reverse=True)
    if len(full) == 1 or (len(full) > 1 and len(norm(full[0])) > len(norm(full[1]))):
        return full[0]
    if full:
        return None
    tokens = set(nd.split())
    first = [n for n in names if norm(n) and len(norm(n).split()[0]) >= 3 and norm(n).split()[0] in tokens]
    return first[0] if len(first) == 1 else None


def parse_days(text: str) -> list[int]:
    out = []
    for tok in norm(text).replace(",", " ").split():
        for i, d in enumerate(DAYS):
            if norm(d).startswith(tok[:3]):
                out.append(i)
                break
        else:
            raise ValueError(f"jour inconnu : {tok}")
    return sorted(set(out))


def parse_hour(text: str) -> str:
    t = norm(text).replace(" ", "")
    h, _, m = t.replace("h", ":").partition(":")
    h, m = int(h), int(m or 0)
    if not (0 <= h <= 24 and 0 <= m < 60):
        raise ValueError
    return f"{h:02d}:{m:02d}"


def embed_hash(e: discord.Embed, view: discord.ui.View | None = None) -> str:
    payload = json.dumps(e.to_dict(), sort_keys=True, ensure_ascii=False)
    if view is not None:
        payload += json.dumps([c.to_component_dict() for c in view.children], sort_keys=True)
    return hashlib.sha1(payload.encode()).hexdigest()


class CinisBot(discord.Client):
    def __init__(self, cfg: dict):
        intents = discord.Intents.default()
        intents.members = True
        self.test = bool(cfg.get("test_channel"))
        # aucun ping sonore : les @joueur restent affichés (visuel) mais ne notifient personne
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.cfg = cfg
        if self.test:  # mode test : un seul salon, ni ping, ni rôle, ni événement
            cfg["sync_roles"] = False
            cfg["discord_events"] = False
        self.tree = app_commands.CommandTree(self)
        DATA.mkdir(exist_ok=True)
        self.store = Store(DATA / "etat.json", cfg["timezone"])
        self.tz = self.store.tz
        self.sv_path = Path(cfg["savedvariables"]) if cfg["savedvariables"] else find_savedvariables(cfg["wow_folder"])
        self.export: Export | None = None
        self.export_mtime = 0.0
        self.lock = asyncio.Lock()
        self.pending: list = []  # effets Discord différés après la réponse à un clic
        self.char_to_uid: dict[str, int] = {}   # norm(perso) -> id Discord
        self.uid_to_char: dict[int, str] = {}
        self.identities_dirty = True

    # ------------------------------------------------------------------ démarrage
    async def setup_hook(self):
        from commands import register
        register(self)
        guild = discord.Object(id=self.cfg["guild_id"])
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)
        self.tick.start()

    async def on_ready(self):
        log.info("Connecté en tant que %s", self.user)
        if not self.guild:
            log.error("Le bot n'est pas sur le serveur %s (guild_id de config.json).", self.cfg["guild_id"])

    @property
    def guild(self) -> discord.Guild | None:
        return self.get_guild(self.cfg["guild_id"])

    def now(self) -> datetime:
        return datetime.now(self.tz)

    # ------------------------------------------------------------------ salons et rôles
    def text_channel(self, ref: str | int | None) -> discord.TextChannel | None:
        g = self.guild
        if not g or not ref:
            return None
        if str(ref).isdigit():
            ch = g.get_channel(int(ref))
            return ch if isinstance(ch, discord.TextChannel) else None
        return discord.utils.get(g.text_channels, name=str(ref))

    def roster_channel(self, r: dict) -> discord.TextChannel | None:
        """Salon du roster (ou le salon de test pour tous les rosters qui ont un salon)."""
        if not r.get("channel"):
            return None
        return self.text_channel(self.cfg["test_channel"] if self.test else r["channel"])

    def voice_channel(self, ref: str | None) -> discord.VoiceChannel | None:
        g = self.guild
        if not g or not ref:
            return None
        if str(ref).isdigit():
            ch = g.get_channel(int(ref))
            return ch if isinstance(ch, discord.VoiceChannel) else None
        return discord.utils.get(g.voice_channels, name=str(ref))

    def role(self, role: str) -> discord.Role | None:
        g = self.guild
        return discord.utils.get(g.roles, name=self.cfg["role_names"][role]) if g else None

    def role_mention(self, role: str) -> str:
        r = self.role(role)
        return r.mention if r else f"@{self.cfg['role_names'][role]}"

    def is_officer(self, member: discord.Member | discord.User) -> bool:
        if not isinstance(member, discord.Member):
            return False
        if member.guild_permissions.administrator:
            return True
        return any(r.name in self.cfg["officer_roles"] for r in member.roles)

    # ------------------------------------------------------------------ identités
    def known_names(self) -> set[str]:
        names = set(self.export.chars) if self.export else set()
        for r in self.store.rosters.values():
            names |= {m["name"] for m in r["members"]}
            if r.get("rl"):
                names.add(r["rl"])
        names |= set(self.store.data["links"].values())
        names.discard("")
        return names

    def rebuild_identities(self):
        g = self.guild
        if not g:
            return
        names = self.known_names()
        explicit = {int(uid): ch for uid, ch in self.store.data["links"].items()}
        auto: dict[str, list[int]] = {}
        auto_char: dict[int, str] = {}
        for m in g.members:
            if m.bot or m.id in explicit:
                continue
            ch = match_name(m.display_name, names)
            if ch:
                auto.setdefault(norm(ch), []).append(m.id)
                auto_char[m.id] = ch
        char_to = {norm(ch): uid for uid, ch in explicit.items()}
        uid_to = dict(explicit)
        for nc, ids in auto.items():
            if nc not in char_to and len(ids) == 1:
                char_to[nc] = ids[0]
                uid_to[ids[0]] = auto_char[ids[0]]
        self.char_to_uid, self.uid_to_char = char_to, uid_to
        self.identities_dirty = False

    def uid_of(self, name: str) -> int | None:
        return self.char_to_uid.get(norm(name))

    def mentions(self) -> dict[str, int]:
        out = {}
        for r in self.store.rosters.values():
            if r.get("rl") and self.uid_of(r["rl"]):
                out[r["rl"]] = self.uid_of(r["rl"])
        return out

    def identify(self, user: discord.abc.User, code: str) -> str | None:
        """Perso de ce membre pour ce roster (un alt du roster passe avant le perso lié)."""
        r = self.store.rosters[code]
        roster_names = {m["name"] for m in r["members"]}
        linked = self.store.data["links"].get(str(user.id))
        if linked and linked in roster_names:
            return linked
        for name in roster_names:
            if self.uid_of(name) == user.id:
                return name
        if roster_names and not linked:
            ch = match_name(getattr(user, "display_name", user.name), roster_names)
            if ch and self.uid_of(ch) in (None, user.id):
                return ch
        return self.uid_to_char.get(user.id) or linked

    # ------------------------------------------------------------------ données CinisSync
    async def reload_export(self, force: bool = False) -> bool:
        if not self.sv_path or not self.sv_path.exists():
            self.sv_path = Path(self.cfg["savedvariables"]) if self.cfg["savedvariables"] else find_savedvariables(self.cfg["wow_folder"])
            if not self.sv_path:
                return False
        mtime = self.sv_path.stat().st_mtime
        if mtime == self.export_mtime and not force:
            return False
        try:
            exp = await asyncio.to_thread(read_export, self.sv_path)
        except Exception as e:  # fichier en cours d'écriture par WoW : on réessaie au prochain tour
            log.warning("Lecture de CinisSync.lua impossible (%s), nouvel essai dans 1 min.", e)
            return False
        self.export_mtime = mtime
        if not exp:
            log.warning("Aucun export roster dans CinisSync.lua : en jeu, /cinis export (Roster complet) puis /reload.")
            return False
        changed = force or not self.export or exp.generated != self.export.generated
        self.export = exp
        if changed:
            log.info("Données CinisSync du %s chargées (%d persos, bloc %s).", exp.generated, len(exp.chars), exp.source)
            self.identities_dirty = True
            await self.post_gm_messages()
        return changed

    async def post_gm_messages(self):
        """Signale dans #officiers les nouveaux « Message pour le GM » de CinisSync."""
        if not self.export:
            return
        seen = self.store.data["gm_messages"]
        first = not self.store.data.get("gm_init")
        fresh = []
        for c in self.export.chars.values():
            if c.gm_message and seen.get(c.name) != c.gm_message:
                fresh.append(c)
            seen[c.name] = c.gm_message
        self.store.data["gm_init"] = True
        self.store.save()
        ch = self.text_channel(self.cfg["test_channel"] if self.test else self.cfg["officer_channel"])
        if not fresh or not ch:
            return
        lines = [f"📩 **{c.name}**{self.roster_tag(c.name)} : « {c.gm_message.strip()} »" for c in fresh]
        head = "📩 Messages pour le GM en cours (CinisSync) :" if first else None
        await self.send_chunks(ch, ([head] if head else []) + lines)

    def roster_tag(self, name: str) -> str:
        codes = [r["name"] for r in self.store.rosters.values() if self.store.find_member(r, name)]
        return f" ({', '.join(codes)})" if codes else ""

    @staticmethod
    async def post(ch: discord.abc.Messageable, *args, **kw):
        """Tous les messages du bot : silencieux (pas de son ni de notification), mentions visuelles seulement."""
        kw["silent"] = True
        kw["allowed_mentions"] = discord.AllowedMentions.none()
        return await ch.send(*args, **kw)

    async def send_chunks(self, ch: discord.abc.Messageable, lines: list[str]):
        buf = ""
        for line in lines:
            if len(buf) + len(line) + 1 > 1900:
                await self.post(ch, buf)
                buf = ""
            buf += line + "\n"
        if buf:
            await self.post(ch, buf)

    # ------------------------------------------------------------------ rôle unique TANK / HEAL / DPS, par format
    # Un joueur n'a qu'un rôle par format de raid : un pour les rosters fixes (R1 à R4, en 10), un pour R20,
    # un pour R40 (chaque roster ouvert est son propre format). DPS en R20 et heal en R10, c'est permis.
    # Le rôle Discord TANK/HEAL/DPS suit le rôle des rosters fixes.
    FIXED = "fixe"

    def scope_of(self, code: str) -> str:
        r = self.store.rosters.get(code) or {}
        return code if r.get("bench") else self.FIXED

    def scope_label(self, scope: str) -> str:
        if scope == self.FIXED:
            return "R1 à R4"
        return self.store.rosters.get(scope, {}).get("name", scope)

    def in_scope(self, code: str, scope: str) -> bool:
        return code in self.store.rosters and self.scope_of(code) == scope

    def owns(self, uid: int, name: str, user_field: int | None = None) -> bool:
        return user_field == uid or self.uid_of(name) == uid

    def role_choices(self, uid: int, create: bool = False) -> dict:
        """Rôles choisis par le joueur, par format ({"fixe": "heal", "R20": "dps"})."""
        roles = self.store.data["roles"]
        ch = roles.get(str(uid))
        if isinstance(ch, str):  # ancien format : un seul rôle global
            ch = roles[str(uid)] = {self.FIXED: ch}
        if ch is None:
            ch = roles.setdefault(str(uid), {}) if create else {}
        return ch

    def current_role(self, uid: int, name: str | None = None, scope: str = FIXED) -> tuple[str | None, str]:
        """(rôle du joueur dans ce format, origine).
        Rosters fixes : son choix, sinon sa place dans R1 à R4, sinon sa main spé CinisSync.
        Roster ouvert (R20, R40) : son choix dans ce roster, sinon aucun (le premier clic le fixe)."""
        choice = self.role_choices(uid).get(scope)
        if choice:
            return choice, "ton choix"
        if scope != self.FIXED:
            return None, ""
        placed = {m["role"] for code, r in self.store.rosters.items() if self.in_scope(code, scope)
                  for m in r["members"] if self.owns(uid, m["name"], m.get("user"))}
        if len(placed) == 1:
            return placed.pop(), "ta place dans ton roster"
        c = self.export.find(name or self.uid_to_char.get(uid) or "") if self.export else None
        if c and c.main_role:
            return c.main_role, f"ta main spé CinisSync, {c.main_spec}"
        return None, ""

    def holdings(self, uid: int, keep: str, scope: str = FIXED) -> list[tuple[str, str, object]]:
        """Inscriptions du joueur, dans ce format, dans un autre rôle que `keep` (places, bench, séances à venir)."""
        out = []
        for code, r in self.store.rosters.items():
            if not self.in_scope(code, scope):
                continue
            out += [("member", code, m) for m in r["members"]
                    if m["role"] != keep and self.owns(uid, m["name"], m.get("user"))]
            out += [("wait", code, w) for w in self.store.waitlist(r)
                    if w["role"] != keep and self.owns(uid, w["name"], w.get("user"))]
        for key, s in self.store.data["sessions"].items():
            if s.get("finished") or not self.in_scope(s["roster"], scope):
                continue
            out += [("signup", key, n) for n, i in s["signups"].items()
                    if i.get("role") in ROLES and i["role"] != keep and self.owns(uid, n, i.get("user"))]
        return out

    def holding_text(self, h: tuple[str, str, object]) -> str:
        kind, ref, obj = h
        if kind == "signup":
            s = self.store.data["sessions"][ref]
            r = self.store.rosters[s["roster"]]
            role = s["signups"][obj]["role"]
            return f"{r['name']} du {render.day_label(date.fromisoformat(s['date']))} ({render.ROLE_WORD[role]})"
        r = self.store.rosters[ref]
        return f"{'bench ' if kind == 'wait' else ''}{r['name']} ({render.ROLE_WORD[obj['role']]})"

    async def apply_role(self, uid: int, role: str) -> bool:
        """Donne le rôle Discord du joueur et retire les deux autres. False si le bot n'en a pas le droit."""
        if not self.cfg["sync_roles"] or not self.guild:
            return True
        roles = {r: self.role(r) for r in ROLES}
        m = self.guild.get_member(uid)
        if not all(roles.values()) or not m:
            return True
        drop = [roles[r] for r in ROLES if r != role and roles[r] in m.roles]
        try:
            if roles[role] not in m.roles:
                await m.add_roles(roles[role], reason="CinisBot : rôle du joueur")
            if drop:
                await m.remove_roles(*drop, reason="CinisBot : un seul rôle TANK/HEAL/DPS")
        except discord.Forbidden:
            log.warning("Pas le droit de gérer les rôles de %s : place le rôle du bot au-dessus de TANK/HEAL/DPS.", m)
            return False
        return True

    async def set_role(self, uid: int, role: str, label: str, source: str = "", scope: str = FIXED) -> list[str]:
        texts = self.set_role_state(uid, role, label, source, scope)
        await self.run_pending()
        return texts

    async def run_pending(self):
        """Effets Discord (rôles, messages, fiches) mis de côté pour répondre d'abord au clic."""
        while self.pending:
            await self.pending.pop(0)()

    def set_role_state(self, uid: int, role: str, label: str, source: str = "", scope: str = FIXED) -> list[str]:
        """Change le rôle du joueur dans ce format : il est retiré de tout ce qu'il y occupait dans un autre rôle.
        Les effets Discord sont mis dans self.pending (à lancer avec run_pending)."""
        old, _ = self.current_role(uid, scope=scope)
        hs = self.holdings(uid, role, scope)
        texts = [self.holding_text(h) for h in hs]
        codes = set()
        for kind, ref, obj in hs:
            if kind == "member":
                self.store.rosters[ref]["members"].remove(obj)
                codes.add(ref)
            elif kind == "wait":
                self.store.waitlist(self.store.rosters[ref]).remove(obj)
                codes.add(ref)
            else:
                s = self.store.data["sessions"][ref]
                day = date.fromisoformat(s["date"])
                self.init_moves(s["roster"], day)
                del s["signups"][obj]
                self.quiet_moves(s["roster"], day, [obj])
                codes.add(s["roster"])
        self.role_choices(uid, create=True)[scope] = role
        self.store.save()
        if scope == self.FIXED:
            self.pending.append(lambda: self.apply_role(uid, role))
        if old and old != role:
            note = (f"🔄 **{label}** passe de {render.ROLE_WORD[old]} à {render.ROLE_WORD[role]} "
                    f"en {self.scope_label(scope)}")
            if source:
                note += f" ({source})"
            if texts:
                note += " — retiré(e) de : " + ", ".join(texts)
            self.pending.append(lambda: self.notify_officers(note + "."))
        for code in codes:
            self.pending.append(lambda code=code: self.refresh_roster(code))
        return texts

    async def role_gate(self, inter: discord.Interaction, action: str, name: str | None, cid: str,
                        confirmed: bool, code: str) -> bool:
        """Avant une inscription : un changement de rôle (dans ce format) se confirme, puis désinscrit de l'ancien."""
        uid = inter.user.id
        scope = self.scope_of(code)
        cur, origin = self.current_role(uid, name, scope)
        if cur and cur != action and not confirmed:
            lost = [self.holding_text(h) for h in self.holdings(uid, action, scope)]
            text = (f"En {self.scope_label(scope)}, ton rôle est **{self.cfg['role_names'][cur]}** ({origin}). "
                    f"Un seul rôle par format : passer **{self.cfg['role_names'][action]}**")
            parts = []
            if scope == self.FIXED:
                parts.append("remplace ton rôle Discord")
            if lost:
                parts.append("te retire de : " + ", ".join(lost))
            text += (" " + " et ".join(parts) + "." if parts else " ne change rien d'autre.")
            text += "\nConfirmer ?"
            await self.respond(inter, text, render.confirm_view(cid))
            return False
        if self.role_choices(uid).get(scope) != action or self.holdings(uid, action, scope):
            self.set_role_state(uid, action, name or inter.user.display_name, scope=scope)
        return True

    @staticmethod
    async def respond(inter: discord.Interaction, text: str, view: discord.ui.View | None = None):
        """Réponse privée ; si on clique depuis un message privé du bot, on le remplace."""
        if inter.message is not None and inter.message.flags.ephemeral:
            await inter.response.edit_message(content=text, view=view)
        else:
            await inter.response.send_message(text, view=view, ephemeral=True)

    async def sync_roles(self):
        if not self.cfg["sync_roles"] or not self.guild:
            return
        if not all(self.role(r) for r in ROLES):
            log.warning("Rôles %s introuvables : synchro des rôles désactivée.", list(self.cfg["role_names"].values()))
            return
        uids = set(self.uid_to_char) | {int(u) for u in self.store.data["roles"]}
        for uid in uids:
            role, _ = self.current_role(uid)
            if role and not await self.apply_role(uid, role):
                return

    # ------------------------------------------------------------------ fiches et séances
    async def ensure_fiche(self, code: str):
        r = self.store.rosters[code]
        ch = self.roster_channel(r)
        if not ch:
            return
        fiches = self.store.data["fiches"]
        f = fiches.get(code) or {}
        embed = render.fiche_embed(self.store, code, self.export, self.mentions())
        view = None if r.get("bench") else render.fiche_view(code)
        h = embed_hash(embed, view)
        if f.get("channel") == ch.id and f.get("message"):
            if f.get("hash") == h:
                return
            try:
                await ch.get_partial_message(f["message"]).edit(embed=embed, view=view)
                f["hash"] = h
                return
            except discord.NotFound:
                pass
        msg = await self.post(ch, embed=embed, view=view)
        fiches[code] = {"channel": ch.id, "message": msg.id, "hash": h}
        self.store.save()

    async def refresh_session(self, code: str, day: date, finished: bool = False):
        s = self.store.session(code, day)
        r = self.store.rosters[code]
        ch = self.roster_channel(r)
        if not ch:
            return
        if not finished:
            await self.announce_moves(code, day, ch)
        embed = render.session_embed(self.store, code, day, self.export, self.mentions(), finished)
        view = None if finished else render.session_view(self.store, code, day)
        h = embed_hash(embed, view)
        if s.get("message") and s.get("channel") == ch.id:
            if s.get("hash") == h:
                return
            try:
                await ch.get_partial_message(s["message"]).edit(embed=embed, view=view)
                s["hash"] = h
                return
            except discord.NotFound:
                pass
        if finished:
            return
        if s.get("message"):  # message resté dans un autre salon (salon de roster changé)
            old = self.text_channel(s.get("channel"))
            if old:
                try:
                    await old.get_partial_message(s["message"]).delete()
                except discord.HTTPException:
                    pass
        msg = await self.post(ch, embed=embed, view=view)
        s.update(message=msg.id, channel=ch.id, hash=h)
        self.store.save()

    async def delete_session_artifacts(self, s: dict):
        ch = self.text_channel(s.get("channel"))
        if ch and s.get("message"):
            try:
                await ch.get_partial_message(s["message"]).delete()
            except discord.HTTPException:
                pass
        s["message"] = None
        await self.drop_event(s)

    async def get_event(self, s: dict) -> discord.ScheduledEvent | None:
        if not s.get("event") or not self.guild:
            return None
        ev = self.guild.get_scheduled_event(s["event"])
        if ev:
            return ev
        try:
            return await self.guild.fetch_scheduled_event(s["event"])
        except discord.HTTPException:
            return None

    async def drop_event(self, s: dict, ended: bool = False):
        ev = await self.get_event(s)
        if ev:
            try:
                if ev.status == discord.EventStatus.active:
                    await ev.end()
                elif not ended or ev.status == discord.EventStatus.scheduled:
                    await ev.delete()
            except discord.HTTPException:
                pass
        s["event"] = None

    async def ensure_event(self, code: str, day: date):
        s = self.store.session(code, day)
        r = self.store.rosters[code]
        start, end = self.store.session_times(code, day)
        if s.get("event") or start <= self.now() + timedelta(minutes=2) or not self.guild:
            return
        rl = r.get("rl") or "à trouver"
        desc = (f"{r['name']} — {render.schedule_text(r)}\nRL : {rl}\n"
                f"Présences, absences et remplacements dans #{r['channel']}.")
        voice = self.voice_channel(r.get("voice"))
        kwargs = dict(name=f"{r['name']} · RL {rl}", start_time=start, end_time=end, description=desc,
                      privacy_level=discord.PrivacyLevel.guild_only)
        try:
            if voice:
                ev = await self.guild.create_scheduled_event(entity_type=discord.EntityType.voice, channel=voice, **kwargs)
            else:
                ev = await self.guild.create_scheduled_event(entity_type=discord.EntityType.external,
                                                             location="En jeu — WoW: Forever", **kwargs)
            s["event"] = ev.id
            self.store.save()
        except discord.Forbidden:
            log.warning("Pas la permission « Gérer les événements » : événements Discord non créés.")
            self.cfg["discord_events"] = False

    async def send_reminder(self, code: str, day: date):
        r = self.store.rosters[code]
        s = self.store.session(code, day)
        ch = self.roster_channel(r)
        if not ch:
            return
        lu = self.store.lineup(code, day)
        start, _ = self.store.session_times(code, day)
        users, unlinked = [], []
        for role in ROLES:
            for name in lu["present"][role]:
                uid = self.uid_of(name)
                (users.append(f"<@{uid}>") if uid else unlinked.append(name))
            for name in lu["subs"][role]:
                uid = s["signups"].get(name, {}).get("user")
                (users.append(f"<@{uid}>") if uid else unlinked.append(name))
        when = "ce soir" if start.hour >= 18 else "aujourd'hui"
        if start.date() != self.now().date():
            when = render.day_label(day)
        text = f"⏰ **{r['name']}** {when}, {fmt_h(r['start'])}-{fmt_h(r['end'])}"
        if r.get("voice"):
            text += f" · 🔊 {r['voice']}"
        if users:
            text += "\n" + " ".join(users)
        if unlinked:
            text += f"\n(sans compte Discord lié : {', '.join(unlinked)})"
        if lu["bench"]:
            text += ("\n🪑 Bench, restez dispo, vous montez si quelqu'un se désiste : "
                     + " ".join(self.ping(self.signup_uid(s, n), n) for n, _ in lu["bench"]))
        missing = [(role, n) for role, n in lu["free"].items() if n > 0]
        if missing:
            link = f"https://discord.com/channels/{self.guild.id}/{ch.id}/{s['message']}" if s.get("message") else ""
            text += "\nIl manque " + ", ".join(render.plural(n, render.ROLE_WORD[role]) for role, n in missing)
            text += f" → {'inscription' if r.get('bench') else '🔁 Je remplace'} sous la séance {link}".rstrip()
        text += "\nUn empêchement ? ❌ Absent sous la séance."
        await self.post(ch, text)

    async def deficit_ping(self, code: str, day: date):
        """Absence qui ouvre une place, séance proche : ping du bench de ce rôle dans le roster (s'il y en a un)."""
        r = self.store.rosters[code]
        s = self.store.session(code, day)
        start, _ = self.store.session_times(code, day)
        now = self.now()
        if r.get("bench") or not (now < start <= now + timedelta(hours=self.cfg["deficit_ping_hours"])):
            return
        ch = self.roster_channel(r)
        if not ch or not s.get("message"):
            return
        lu = self.store.lineup(code, day)
        pinged = s.setdefault("deficit_pinged", {})
        for role, n in lu["free"].items():
            # pas de ping @TANK/@HEAL/@DPS : les rosters sont exclusifs, seul le bench du roster peut venir
            waiting = [w for w in self.store.waitlist(r) if w["role"] == role]
            if n > pinged.get(role, 0) and waiting:
                link = f"https://discord.com/channels/{self.guild.id}/{ch.id}/{s['message']}"
                await self.post(ch, "🪑 " + " ".join(self.ping(w.get("user") or self.uid_of(w["name"]), w["name"])
                                              for w in waiting)
                              + f" il manque {render.plural(n, render.ROLE_WORD[role])} pour **{r['name']}**, "
                                f"{render.day_label(day)} à {fmt_h(r['start'])}. 🔁 Je remplace sous la séance : {link}")
            pinged[role] = n

    async def notify_officers(self, text: str):
        ch = self.text_channel(self.cfg["test_channel"] if self.test else self.cfg["officer_channel"])
        if ch:
            await self.post(ch, text)

    # ------------------------------------------------------------------ bench
    def signup_uid(self, s: dict, name: str) -> int | None:
        return s["signups"].get(name, {}).get("user") or self.uid_of(name)

    def ping(self, uid: int | None, name: str) -> str:
        return f"<@{uid}>" if uid else f"**{name}**"

    def spec_warning(self, name: str | None, role: str) -> str:
        c = self.export.find(name) if self.export and name else None
        if c and c.main_role and role not in (c.main_role, c.off_role):
            specs = " / ".join(x for x in (c.main_spec, c.off_spec) if x)
            return f"\n⚠️ Dans CinisSync, {c.name} est {specs} : vérifie que c'est le bon perso ou la bonne spé."
        return ""

    def init_moves(self, code: str, day: date):
        """Mémorise qui a une place avant une modification (pour annoncer les montées du bench)."""
        s = self.store.session(code, day)
        if "tit" not in s:
            s["tit"] = self.store.titulars(code, day)

    def quiet_moves(self, code: str, day: date, names: list[str]):
        """Le joueur qui vient de cliquer a déjà sa réponse : pas d'annonce pour lui."""
        s = self.store.session(code, day)
        now = self.store.titulars(code, day)
        tit = s.setdefault("tit", {})
        for n in names:
            if n in now:
                tit[n] = now[n]
            else:
                tit.pop(n, None)

    async def announce_moves(self, code: str, day: date, ch: discord.TextChannel):
        """Annonce dans le salon du roster qui monte du bench ou y redescend."""
        s = self.store.session(code, day)
        r = self.store.rosters[code]
        now = self.store.titulars(code, day)
        before = s.get("tit")
        s["tit"] = now
        if before is None:
            return
        when = f"**{r['name']}**, {render.day_label(day)} à {fmt_h(r['start'])}"
        for n, role in now.items():
            if n not in before:
                await self.post(ch, f"⬆️ {self.ping(self.signup_uid(s, n), n)} une place de "
                              f"{render.ROLE_WORD[role]} s'est libérée : tu es titulaire pour {when}.")
        for n, role in before.items():
            if n not in now and n in s["signups"]:
                await self.post(ch, f"🪑 {self.ping(self.signup_uid(s, n), n)} tu repasses sur le bench pour {when} "
                              f"(un membre du roster est revenu ou les places ont changé). Tu remontes "
                              f"automatiquement si une place se libère.")

    async def fill_from_bench(self, code: str):
        """Roster fixe : les premiers du bench entrent quand une place de leur rôle se libère."""
        promoted = self.store.promote_waitlist(code)
        if not promoted:
            return
        r = self.store.rosters[code]
        self.store.save()
        ch = self.roster_channel(r)
        for w in promoted:
            word = render.ROLE_WORD[w["role"]]
            if ch:
                await self.post(ch, f"⬆️ {self.ping(w.get('user') or self.uid_of(w['name']), w['name'])} une place de "
                              f"{word} s'est libérée : tu fais maintenant partie de **{r['name']}** "
                              f"({render.schedule_text(r)}).")
            await self.notify_officers(f"⬆️ **{w['name']}** sort du bench et entre dans {r['name']} en {word}.")

    async def roster_click(self, inter: discord.Interaction, action: str, code: str, cid: str, confirmed: bool):
        """Boutons de la fiche d'un roster fixe : Tank / Heal / DPS / Quitter."""
        async def reply(text: str):
            await self.respond(inter, text)

        async with self.lock:
            r = self.store.rosters.get(code)
            if not r or r.get("bench"):
                return await reply("Ce roster prend les inscriptions séance par séance, sous chaque carte de séance.")
            name = self.identify(inter.user, code)
            if not name:
                return await reply("Je ne sais pas quel est ton perso. Tape `/cinis lier` avec le nom de ton perso, "
                                   "puis reclique.")
            other = self.store.fixed_roster_of(name, exclude=code)
            if action in ROLES and other and not self.store.find_member(r, name):
                o = self.store.rosters[other]
                where = "dans" if self.store.find_member(o, name) else "sur le bench de"
                return await reply(f"Tu es déjà {where} {o['name']}, et un joueur ne fait qu'un roster. "
                                   f"Pour changer, clique d'abord 🚪 Quitter le roster sous la fiche de {o['name']}.")
            if action in ROLES and not await self.role_gate(inter, action, name, cid, confirmed, code):
                return
            m = self.store.find_member(r, name)
            wl = self.store.waitlist(r)
            w = self.store.find_waiting(r, name)
            note = None
            if action == "leave":
                if m:
                    r["members"].remove(m)
                    msg = f"🚪 Tu as quitté {r['name']}."
                    note = f"🚪 **{name}** ({render.ROLE_WORD[m['role']]}) a quitté {r['name']}."
                elif w:
                    wl.remove(w)
                    msg = f"Tu n'es plus sur le bench de {r['name']}."
                    note = f"🚪 **{name}** a quitté le bench de {r['name']}."
                else:
                    msg = f"Tu n'es pas dans {r['name']}."
            elif action in ROLES:
                word = render.ROLE_WORD[action]
                if m and m["role"] == action:
                    msg = f"Tu es déjà dans {r['name']} en {word}."
                elif m:
                    old = render.ROLE_WORD[m["role"]]
                    if self.store.roster_free(r, action) > 0:
                        m["role"] = action
                        msg = f"✅ Tu passes de {old} à {word} dans {r['name']}."
                        note = f"🔄 **{name}** passe de {old} à {word} dans {r['name']}."
                    else:
                        msg = f"{word} est complet dans {r['name']} : tu restes en {old}."
                elif w and w["role"] == action:
                    msg = (f"🪑 Tu es déjà sur le bench {word} de {r['name']}, "
                           f"{render.ordinal(self.store.waiting_rank(r, name))}. Je te mentionne dès qu'une place se libère.")
                else:
                    if w:
                        wl.remove(w)
                    if self.store.roster_free(r, action) > 0:
                        r["members"].append({"name": name, "role": action, "user": inter.user.id})
                        msg = (f"✅ Bienvenue dans {r['name']} en {word} ! ({render.schedule_text(r)}) "
                               f"Tes séances apparaissent dans ce salon : préviens avec ❌ Absent si tu ne peux pas venir.")
                        note = f"➕ **{name}** a rejoint {r['name']} en {word}."
                    else:
                        wl.append({"name": name, "role": action, "user": inter.user.id})
                        rank = self.store.waiting_rank(r, name)
                        msg = (f"🪑 {word} est complet dans {r['name']} : tu es sur le bench, {render.ordinal(rank)} en {word}. "
                               f"Tu entres tout seul (avec une mention) dès qu'une place se libère. En attendant, "
                               f"🔁 Je remplace sous une séance te place sur une soirée.")
                        note = f"🪑 **{name}** est sur le bench {word} de {r['name']} ({render.ordinal(rank)})."
                warn = self.spec_warning(name, action)
                msg += warn
                if note and warn:
                    note += " ⚠️ Pas sa spé dans CinisSync."
            else:
                return await reply("Action inconnue.")
            self.store.save()
            await reply(msg)
            await self.run_pending()
            if note:
                await self.notify_officers(note)
            await self.refresh_roster(code)
            self.store.save()

    async def refresh_roster(self, code: str):
        """Après une modification de roster : bench, fiche et séances à venir."""
        await self.fill_from_bench(code)
        await self.ensure_fiche(code)
        for c, d in self.store.upcoming(self.now(), self.cfg["horizon_days"]):
            if c == code:
                await self.refresh_session(c, d)

    async def reset_roster_messages(self, code: str):
        """Salon changé : on supprime l'ancienne fiche et les séances, elles seront reposées."""
        f = self.store.data["fiches"].pop(code, None)
        if f:
            ch = self.text_channel(f.get("channel"))
            if ch:
                try:
                    await ch.get_partial_message(f["message"]).delete()
                except discord.HTTPException:
                    pass
        for key, s in list(self.store.data["sessions"].items()):
            if s["roster"] == code and s.get("message"):
                ch = self.text_channel(s.get("channel"))
                if ch:
                    try:
                        await ch.get_partial_message(s["message"]).delete()
                    except discord.HTTPException:
                        pass
                s.update(message=None, channel=None, hash=None)
        self.store.save()

    # ------------------------------------------------------------------ boucle principale
    @tasks.loop(seconds=60)
    async def tick(self):
        async with self.lock:
            try:
                await self.run_tick()
            except Exception:
                log.exception("Erreur pendant la mise à jour")

    @tick.before_loop
    async def before_tick(self):
        await self.wait_until_ready()

    async def run_tick(self):
        if not self.guild:
            return
        changed = await self.reload_export()
        if self.identities_dirty:
            self.rebuild_identities()
            await self.sync_roles()
        now = self.now()
        active = {r_code for r_code, r in self.store.rosters.items() if self.roster_channel(r)}
        for code in active:
            await self.fill_from_bench(code)
            await self.ensure_fiche(code)
        upcoming = [(c, d) for c, d in self.store.upcoming(now, self.cfg["horizon_days"]) if c in active]
        wanted = {self.store.key(c, d) for c, d in upcoming}
        # séances qui ne sont plus au planning (horaire ou salon changé)
        for key, s in list(self.store.data["sessions"].items()):
            start, end = self.store.session_times(s["roster"], date.fromisoformat(s["date"])) \
                if s["roster"] in self.store.rosters else (now, now)
            if key not in wanted and end > now and not s.get("finished"):
                await self.delete_session_artifacts(s)
                del self.store.data["sessions"][key]
        for code, day in upcoming:
            s = self.store.session(code, day)
            start, end = self.store.session_times(code, day)
            await self.refresh_session(code, day)
            if self.cfg["discord_events"]:
                await self.ensure_event(code, day)
            if not s["reminded"] and start - timedelta(hours=self.cfg["reminder_hours"]) <= now < start:
                s["reminded"] = True
                await self.send_reminder(code, day)
            if s.get("event") and not s["started"] and start <= now < end:
                s["started"] = True
                ev = await self.get_event(s)
                if ev and ev.status == discord.EventStatus.scheduled:
                    try:
                        await ev.start()
                    except discord.HTTPException:
                        pass
        # séances terminées
        for key, s in list(self.store.data["sessions"].items()):
            if s["roster"] not in self.store.rosters:
                continue
            day = date.fromisoformat(s["date"])
            _, end = self.store.session_times(s["roster"], day)
            if end <= now and not s.get("finished"):
                s["finished"] = True
                await self.refresh_session(s["roster"], day, finished=True)
                await self.drop_event(s, ended=True)
            if s.get("finished") and s.get("message") and \
                    now >= end + timedelta(hours=self.cfg["delete_finished_after_hours"]):
                await self.delete_session_artifacts(s)
        self.store.prune_sessions(now, keep_days=3)
        self.store.save()

    # ------------------------------------------------------------------ boutons
    async def on_interaction(self, inter: discord.Interaction):
        if inter.type != discord.InteractionType.component:
            return
        cid = (inter.data or {}).get("custom_id", "")
        if cid.startswith("cinisno|"):
            return await inter.response.edit_message(content="Annulé : rien n'a changé.", view=None)
        confirmed = cid.startswith("cinisok|")
        if confirmed:
            cid = cid[len("cinisok|"):]
        if cid.startswith("cinisr|"):
            _, action, code = cid.split("|", 2)
            return await self.roster_click(inter, action, code, cid, confirmed)
        if not cid.startswith("cinis|"):
            return
        _, action, key = cid.split("|", 2)
        code, _, ds = key.partition("@")

        async def reply(text: str, view: discord.ui.View | None = None):
            await self.respond(inter, text, view)

        async with self.lock:
            if code not in self.store.rosters or key not in self.store.data["sessions"]:
                return await reply("Cette séance n'existe plus.")
            day = date.fromisoformat(ds)
            _, end = self.store.session_times(code, day)
            if end <= self.now():
                return await reply("Cette séance est terminée.")
            r = self.store.rosters[code]
            s = self.store.session(code, day)
            self.init_moves(code, day)
            name = self.identify(inter.user, code)
            member = self.store.find_member(r, name) if name else None
            expected = bool(member) and member in self.store.expected_members(code, day)
            other = self.store.fixed_roster_of(name, exclude=code, bench_too=False) if name else None
            if (action == "sub" or action in ROLES) and not member and not r.get("bench") and other:
                return await reply(f"Tu joues dans {self.store.rosters[other]['name']} : un joueur ne fait qu'un "
                                   f"roster, tu ne peux pas remplacer ici.")
            if action == "sub":
                cur, _ = self.current_role(inter.user.id, name, self.scope_of(code))
                if not cur or expected:
                    return await reply("Tu remplaces sur quel rôle ?", render.sub_choice_view(key))
                action, cid = cur, f"cinis|{cur}|{key}"  # un seul rôle par joueur : on remplace dans le sien
            if action in ROLES and not expected:
                if not await self.role_gate(inter, action, name, cid, confirmed, code):
                    return
            who = name or inter.user.display_name
            mine = [n for n, i in s["signups"].items() if i.get("user") == inter.user.id or n == who]
            notify = None
            if action == "present":
                if expected:
                    s["status"][member["name"]] = "present"
                    msg = "✅ Noté : tu es présent(e)."
                else:
                    msg = "Tu n'es pas dans ce roster. Pour venir, clique 🔁 Je remplace."
            elif action == "absent":
                if expected:
                    was_absent = s["status"].get(member["name"]) == "absent"
                    s["status"][member["name"]] = "absent"
                    msg = "❌ Noté, merci d'avoir prévenu."
                    if not was_absent:
                        notify = member
                else:
                    for n in mine:
                        del s["signups"][n]
                    msg = "Inscription retirée." if mine else "Tu n'étais pas inscrit(e) à cette séance."
            elif action in ROLES:
                word = render.ROLE_WORD[action]
                if expected:
                    s["status"][member["name"]] = "present"
                    msg = f"✅ Noté : tu es présent(e), en {render.ROLE_WORD[member['role']]} comme prévu dans le roster."
                else:
                    cur = s["signups"].get(mine[0]) if mine else None
                    cur_role, cur_rank = self.store.bench_rank(code, day, mine[0]) if mine else (None, 0)
                    lu = self.store.lineup(code, day)
                    if cur and cur["role"] == action:
                        msg = None  # déjà inscrit dans ce rôle : on rappelle sa situation
                    elif cur and cur_rank == 0 and cur_role and lu["free"][action] == 0:
                        msg = (f"{word} est complet : tu gardes ta place en {render.ROLE_WORD[cur_role]}. "
                               f"(Pour aller sur le bench {word}, désinscris-toi puis reclique {word}.)")
                    else:
                        for n in mine:
                            del s["signups"][n]
                        s["signups"][who] = {"role": action, "user": inter.user.id}
                        msg = None
                    if msg is None:
                        role, rank = self.store.bench_rank(code, day, who)
                        if rank == 0:
                            msg = f"✅ {who} inscrit(e) en {word}, avec une place."
                        else:
                            msg = (f"🪑 {word} est complet : {who} est sur le bench, {render.ordinal(rank)} en {word}. "
                                   f"Tu montes tout seul (avec une mention) si une place se libère.")
                    msg += self.spec_warning(name, action)
                    if not name:
                        msg += "\n(Je n'ai pas reconnu ton perso : fais `/cinis lier` pour que ta classe s'affiche.)"
            elif action == "bench":  # ancien bouton, remplacé par le bench automatique
                msg = "Clique directement ton rôle : s'il est complet, tu passes sur le bench automatiquement."
            else:
                return await reply("Action inconnue.")
            if not name and action in ("present", "absent") and not expected:
                msg += "\n(Je n'ai pas reconnu ton perso : fais `/cinis lier` avec le nom de ton perso.)"
            self.quiet_moves(code, day, list({*mine, who}))
            self.store.save()
            await reply(msg)
            await self.run_pending()
            await self.refresh_session(code, day)
            if notify:
                lu = self.store.lineup(code, day)
                await self.notify_officers(
                    f"❌ **{notify['name']}** ({render.ROLE_WORD[notify['role']]}) sera absent(e) — "
                    f"{r['name']}, {render.day_label(day)}. {render.free_text(lu['free'])}.")
                await self.deficit_ping(code, day)
            self.store.save()

    async def on_member_update(self, before: discord.Member, after: discord.Member):
        if before.display_name != after.display_name:
            self.identities_dirty = True
        # rôle TANK/HEAL/DPS ajouté à la main sur Discord : c'est un changement de rôle
        if not self.cfg["sync_roles"] or after.bot:
            return
        ids = {self.role(r).id: r for r in ROLES if self.role(r)}
        added = [ids[x.id] for x in after.roles if x.id in ids and x not in before.roles]
        if len(added) != 1:
            return
        async with self.lock:
            cur, _ = self.current_role(after.id)
            if added[0] != cur:
                await self.set_role(after.id, added[0], self.uid_to_char.get(after.id) or after.display_name,
                                    "rôle changé sur Discord")
            else:
                await self.apply_role(after.id, cur)  # retire un éventuel second rôle

    async def on_member_join(self, member: discord.Member):
        self.identities_dirty = True


def main():
    DATA.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(DATA / "cinisbot.log", encoding="utf-8")])
    cfg = load_config()
    bot = CinisBot(cfg)
    bot.run(cfg["token"], log_handler=None)


if __name__ == "__main__":
    main()
