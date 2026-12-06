# CinisBot

Bot Discord de guilde, alimenté par l'addon CinisSync :

- **Fiche de chaque roster** dans #roster1 à #roster4 : RL, horaires, Tanks / Heals / DPS, places libres, et dispo affichée dans CinisSync pour chaque soir (✅ dispo, ⚠️ pas dispo sur le créneau, ❔ pas de dispo renseignée).
- **Inscription par les joueurs eux-mêmes**, avec leur rôle et un **bench automatique** (détails plus bas).
- **Une carte par séance de la semaine** : ✅ Présent, ❌ Absent, 🔁 Je remplace (R1 à R4) ; 🛡️ Tank, 💚 Heal, ⚔️ DPS, ❌ Me désinscrire (R20, R40).
- **Événements Discord** pour chaque séance, rattachés au vocal R1 à R4 (Raid pour R20/R40). Ils démarrent et se terminent tout seuls.
- **Notifications, sans aucun son** : les @joueur s'affichent en surbrillance, mais tous les messages du bot sont silencieux et ne déclenchent ni son ni notification :
  - rappel 3 h avant dans le salon du roster : il mentionne les joueurs attendus et le bench, et dit s'il manque quelqu'un (pas de `@TANK`, `@HEAL` ou `@DPS`, puisque les rosters sont exclusifs) ;
  - quand une absence ouvre une place à moins de 72 h, mention du bench de ce rôle dans le roster, s'il y en a un ;
  - message dans **#bot** pour chaque absence et chaque nouveau « Message pour le GM » de CinisSync.
- **Rôles TANK / HEAL / DPS exclusifs** : un seul rôle par format de raid, et le rôle Discord suit celui de R1 à R4 (voir « Un seul rôle par format »).

Le bot reconnaît chaque membre grâce à son pseudo serveur (règle « pseudo = nom du perso ») : « Pseudo (Arthas Menethil / GM) » → Arthas Menethil, « Pseudo ( Jaina ) » → Jaina Portvaillant. Si ça ne marche pas pour quelqu'un, il tape `/cinis lier`.

**Toutes les commandes passent par `/cinis`** (`/cinis aide` pour le rappel). Les commandes officiers ne marchent que dans le salon privé **#bot** (GM, Officier, CinisBot).

## D'où viennent les données

Le bot lit `WTF\Account\...\SavedVariables\CinisSync.lua` sur ce PC, et WoW n'écrit ce fichier qu'au `/reload` ou à la déconnexion.

- CinisSync écrit maintenant tout seul un instantané du roster complet à chaque `/reload` ou déco, uniquement sur le perso **maître de guilde**. Ton export manuel n'est pas touché.
- Le bot prend aussi en compte un export manuel « Roster complet » (`/cinis export`), s'il est plus récent.

Le bot doit donc tourner sur le PC où tu joues. Quand le PC est éteint, il n'y a ni rappel ni bouton actif.

## Installation

Déjà fait :
- l'application **CinisBot** (portail développeur Discord), avec *Server Members Intent* activé ;
- l'invitation sur le serveur avec ses permissions : voir les salons, envoyer des messages, intégrer des liens, lire l'historique, mentionner les rôles, gérer les rôles, créer et gérer les événements ;
- l'accès de CinisBot aux salons privés #roster1 à #roster4 ;
- la création du salon privé **#bot**.

Il te reste :
1. *Paramètres du serveur → Rôles* : glisse **CinisBot** au-dessus de DPS, HEAL et TANK, sinon il ne peut pas les donner.
2. Sur https://discord.com/developers/applications → CinisBot → **Bot** : *Réinitialiser le token*, copie-le et colle-le dans `config.json` à la place de `COLLE_ICI_LE_TOKEN_DU_BOT`. Ne le donne à personne.
3. Double-clic sur `Lancer CinisBot.bat`.

Si un jour il faut réinviter le bot : `https://discord.com/oauth2/authorize?client_id=ID_DE_L_APPLICATION&scope=bot+applications.commands&permissions=17601044630528`

## Mode test, puis mise en service

`config.json` démarre en **mode test** avec `"test_channel": "bot"`. Tout ce que le bot posterait dans les salons de roster arrive dans #bot, sans toucher aux rôles et sans créer d'événement. Tu peux tout vérifier et essayer les boutons et le panneau.

Quand c'est bon :
1. Mets `"test_channel": ""` dans `config.json`.
2. Relance le bot. Il publie les fiches et les séances dans les vrais salons, puis crée les événements et donne les rôles.
3. Supprime les messages de test restés dans #bot.

## Commandes

Tout le monde :

| Commande | Effet |
|---|---|
| `/cinis aide` | Rappel des commandes |
| `/cinis lier perso` | Associe ton compte à ton perso principal |
| `/cinis delier` | Retire l'association |
| `/cinis blague` | Une blague du registre (nulle, garanti) |

Officiers et GM, dans #bot :

| Commande | Effet |
|---|---|
| `/cinis roster` | **Panneau de composition** (voir ci-dessous) |
| `/cinis absence` | Marque un membre absent ou présent à une date (JJ/MM), ou retire un inscrit de la séance |
| `/cinis salon` | Choisit le salon existant où le bot poste la fiche et les séances d'un roster |
| `/cinis lier perso membre` | Lie le compte d'un autre membre |
| `/cinis statut` | Date des données, persos introuvables, membres sans compte reconnu |
| `/cinis sync` | Relit CinisSync tout de suite |

### Le panneau `/cinis roster`

Les joueurs s'inscrivent eux-mêmes : le panneau sert à corriger. Il n'est visible que par toi, et Discord ne permettant pas le glisser-déposer, on coche dans des menus.

- **En haut**, le menu des rosters (R1 · #roster1, R2 · #roster2…).
- **Tanks / Heals / DPS** côte à côte, le **bench** du roster, puis **Disponibles non placés** : les persos qui ont la spé et la dispo CinisSync sur tous les soirs du roster.
- **Trois menus à cocher**, un par rôle. Les joueurs déjà placés sont cochés. Chaque option affiche la classe, le niveau, la spé, les dispos (Lun ✅ Mer ⚠️) et « aussi R2 » si le joueur est dans un autre roster. Cocher un joueur dans un autre rôle le déplace.
- **➕ Autre perso / jours / retirer** : ajouter quelqu'un absent des menus (25 noms au plus par menu), limiter un joueur à certains jours (« sam »), ou le retirer.
- **⚙️ RL, horaires, places** : raid leader, jours, heures, places tank/heal/DPS.

La fiche et les séances du salon du roster se mettent à jour toutes seules. Retirer quelqu'un fait entrer le premier du bench de son rôle.

## Inscriptions et bench

Plus besoin de placer les gens à la main : chacun s'inscrit avec son rôle, et quand un rôle est complet il passe sur le **bench**. Dès qu'une place de ce rôle se libère, le premier du bench monte tout seul et le bot le mentionne dans le salon du roster.

**R1 à R4 (rosters fixes)** : la fiche du roster porte les boutons 🛡️ Tank, 💚 Heal, ⚔️ DPS et 🚪 Quitter le roster.
- Place libre : le joueur entre dans le roster, et ses séances l'attendent.
- Rôle complet : il va sur le bench du roster, affiché sous la fiche dans l'ordre d'arrivée. Il entre dès qu'un membre de ce rôle quitte le roster, change de rôle, ou qu'un officier le retire ou ajoute une place.
- Un membre peut changer de rôle si le nouveau rôle a une place libre.
- Chaque arrivée, départ ou entrée sur le bench est signalée dans #bot.
- **Un joueur ne fait qu'un roster fixe**, en place ou sur le bench. Pour passer de R3 à R1, il quitte d'abord R3 (🚪). Il ne peut pas non plus remplacer dans un autre roster fixe que le sien. Dans le panneau, cocher un joueur d'un autre roster le déplace, et `/cinis statut` signale ceux qui seraient dans deux rosters.

**Séances de R1 à R4** : 🔁 Je remplace prend une place libre, ou met le joueur sur le bench de la séance. Si un membre se met ❌ Absent, le premier du bench de son rôle prend sa place, avec une mention. Si le membre revient (✅ Présent), le remplaçant redescend sur le bench, lui aussi avec une mention. Quand une absence laisse une place vide, seul le bench de ce rôle dans le roster est mentionné.

**R20 et R40** (ouverts à tous, même aux joueurs de R1 à R4) : chacun s'inscrit à chaque séance avec 🛡️ Tank, 💚 Heal ou ⚔️ DPS, dans l'ordre d'arrivée. Ceux qui dépassent les places de leur rôle sont sur le bench de la séance, numérotés par rôle, et montent tout seuls si quelqu'un se désinscrit. Le rappel 3 h avant mentionne les titulaires et le bench.

Si le rôle choisi n'est pas une spé du perso dans CinisSync, le joueur est prévenu, et les officiers aussi pour les rosters fixes.

## Un seul rôle par format

Un joueur n'a qu'un rôle, TANK, HEAL ou DPS, **par format de raid** : un pour R1 à R4 (raids à 10), un pour R20, un pour R40. Être DPS en R20 et heal en R10, c'est permis. À l'intérieur d'un format, on ne peut pas être heal un soir et DPS un autre.

- **Le rôle Discord** TANK/HEAL/DPS suit le rôle de R1 à R4. C'est le rôle de sa place dans son roster, sinon sa main spé CinisSync. Le bot donne ce rôle et retire les deux autres.
- **En R20 et R40**, le premier clic fixe le rôle du joueur pour ce format. Il ne change pas son rôle Discord.
- **Si un joueur clique un autre rôle dans le même format**, le bot lui demande de confirmer, avec la liste de ce qu'il va perdre. S'il confirme :
  - il est désinscrit de tout ce qu'il occupait dans l'ancien rôle de ce format, et seulement de ce format ;
  - pour R1 à R4, son rôle Discord change aussi ;
  - #bot est prévenu ;
  - les places libérées font monter le bench.
- **🔁 Je remplace** inscrit directement dans le rôle du joueur en R1 à R4.
- **Les officiers** : placer un joueur dans un autre rôle via `/cinis roster` applique la même règle, dans le format de ce roster. Ajouter à la main un autre rôle TANK/HEAL/DPS sur Discord change son rôle en R1 à R4.
- `/cinis statut` signale les joueurs placés dans un rôle qui n'est pas le leur.

## R20 et R40

Ils sont déjà configurés : R20 le vendredi 21h-23h, R40 le dimanche 15h-18h, avec bench, vocal Raid. Ils restent inactifs tant qu'ils n'ont pas de salon. Pour les lancer : `/cinis salon R20 #roster20` et `/cinis salon R40 #roster40` : la fiche et les séances partent aussitôt.

## Réglages (`config.json`)

| Clé | Rôle |
|---|---|
| `reminder_hours` | Délai du rappel avant la séance (défaut 3) |
| `deficit_ping_hours` | Fenêtre où une absence qui ouvre une place est signalée au bench (défaut 72) |
| `horizon_days` | Nombre de jours de séances affichés à l'avance (défaut 7) |
| `delete_finished_after_hours` | Délai avant d'effacer la carte d'une séance terminée (défaut 24) |
| `sync_roles`, `discord_events` | Coupent la gestion des rôles ou des événements |
| `blague_auteur` | Nom affiché dans « Blague du registre de … » (vide : « Blague du registre ») |

L'état du bot (rosters, présences, liens) est dans `data\etat.json`, son journal dans `data\cinisbot.log`.

## Ce qui n'est jamais publié

Le dépôt ne contient aucun nom de joueur ni identifiant de serveur. Tout ça reste sur le PC, dans des fichiers ignorés par Git :
- `config.json` : token du bot, `guild_id` du serveur, `blague_auteur` ;
- `rosters.local.json` : les rosters de départ (membres, RL). Sans lui, le bot part de rosters vides ;
- `data\` : l'état du bot et son journal.
