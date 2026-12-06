"""Le registre des blagues : nulles. Vraiment nulles."""

from __future__ import annotations

import random

JOKES = [
    "C'est deux œufs dans une poêle qui sont en train de frire. L'un dit : « AHHH JE SUIS EN TRAIN DE FRIRE ! » "
    "Et l'autre : « AHHH UN ŒUF QUI PARLE ! »",
    "Que dit un oignon quand il se cogne ? … Aïe.",
    "Pourquoi les plongeurs plongent-ils toujours en arrière ? … Parce que sinon ils tombent dans le bateau.",
    "Qu'est-ce qui est jaune et qui attend ? … Jonathan.",
    "Quel est le comble pour un électricien ? … Ne pas être au courant.",
    "Que fait une fraise sur un cheval ? … Tagada, tagada.",
    "Pourquoi les poissons détestent le tennis ? … Ils ont peur du filet.",
    "C'est l'histoire d'un pingouin qui respire par les fesses. Un jour, il s'assoit… et il meurt.",
    "Comment appelle-t-on un crocodile qui surveille la pharmacie ? … Un Lacoste-garde.",
    "Pourquoi les canards sont-ils toujours à l'heure ? … Parce qu'ils sont dans l'étang.",
    "Qu'est-ce qui est vert et qui monte et qui descend ? … Un petit pois dans un ascenseur.",
    "Que dit un escargot quand il croise une limace ? … « Oh, un naturiste. »",
    "Que se fait un Schtroumpf quand il tombe ? … Un bleu.",
    "Quel est le comble pour un jardinier ? … Se faire planter.",
    "Que dit une imprimante dans l'eau ? … « J'ai papier. »",
    "Qu'est-ce qu'un yaourt dans la forêt ? … Un yaourt nature.",
    "Qu'est-ce qui fait « Nioc nioc » ? … Un canard qui recule.",
    "Comment appelle-t-on un boomerang qui ne revient pas ? … Un bout de bois.",
    "Pourquoi les vaches ferment-elles les yeux pendant la traite ? … Pour faire du lait concentré.",
    "Que dit le zéro au huit ? … « Oh, t'as mis une ceinture. »",
    "Quel est le fruit préféré des profs d'histoire ? … Les dattes.",
    "Qu'est-ce qui est petit, carré et jaune ? … Un petit carré jaune.",
    "Que dit une noisette quand elle tombe à l'eau ? … « Je me noix. »",
    "Pourquoi les éléphants n'ont pas d'ordinateur ? … Ils ont peur de la souris.",
    "Quel est le comble pour un boulanger ? … Être dans le pétrin.",
    "Pourquoi le livre de maths est-il triste ? … Parce qu'il a trop de problèmes.",
    "Comment appelle-t-on un chien qui n'a pas de pattes ? … On ne l'appelle pas, on va le chercher.",
    "Que dit un citron qui fait un braquage ? … « Plus un zeste ! »",
    "Pourquoi le hibou est-il heureux en ménage ? … Parce que sa femme est chouette.",
    "Que dit un vampire après avoir mordu quelqu'un ? … « Merci pour le cou. »",
    "Pourquoi les squelettes ne se battent jamais ? … Ils n'ont pas de tripes.",
    "Comment appelle-t-on un lapin sourd ? … LAPIIIIIN !",
    "Pourquoi les moutons adorent le chewing-gum ? … Parce que c'est bon pour la laine.",
    "Qu'est-ce qui est jaune et qui court très vite ? … Un citron pressé.",
    "Pourquoi les fantômes mentent-ils si mal ? … Parce qu'on voit à travers eux.",
    "Que dit une banane à une autre banane ? … Rien. Les bananes ne parlent pas.",
    "Que fait un geek quand il a peur ? … Il URL.",
    "Quelle est la femelle du hamster ? … L'Amsterdam.",
    "Qu'est-ce qui est vert et qui dit « coucou » ? … Un petit pois caché derrière une frite.",
    "Pourquoi Napoléon n'a jamais acheté de maison ? … Parce qu'il avait déjà un Bonaparte.",
    "Qu'est-ce qu'un canif ? … Un petit fien.",
    "Comment appelle-t-on une chauve-souris avec une perruque ? … Une souris.",
    "Quel est le comble pour une horloge ? … Ne jamais avoir le temps.",
    "Pourquoi les bières sont-elles toujours stressées ? … Parce qu'elles ont la pression.",
    "Monsieur et Madame Térieur ont deux fils. Comment s'appellent-ils ? … Alain et Alex.",
    "Quel est le café le plus pressé ? … L'expresso.",
    "Que dit un tank quand il entre dans une taverne ? … « Personne ne bouge, j'ai l'aggro. »",
    "Pourquoi les heals ne racontent jamais de blagues ? … Ils ont peur que le raid meure de rire, "
    "et c'est encore eux qu'on accusera.",
    "Qu'est-ce qu'un murloc qui fait du yoga ? … Un Mrglglgl-asana.",
    "Pourquoi le chasseur a-t-il perdu son familier ? … Il l'a renvoyé.",
    "Quel est le plat préféré des gnomes ? … Tout ce qui arrive à hauteur de genou.",
    "Pourquoi le voleur ne paie jamais sa tournée ? … Parce qu'il est toujours en Camouflage quand l'addition arrive.",
    "Qu'est-ce qu'un mage sans mana ? … Un monsieur en robe.",
    "Pourquoi le druide n'est jamais sûr de lui ? … Parce qu'il change d'avis comme il change de forme.",
]

# Les pires émojis possibles. C'est voulu.
CRINGE = ["🤡", "👉👈", "🥴", "💀", "🫠", "😹", "🗿", "🦆", "🍳", "🥚", "🤌", "🧀", "🐸", "✨", "🦐", "🥁",
          "😎👍", "🙃", "🤪", "🐌", "🌭", "📯", "🎺", "🫡", "😬", "🧂", "🐓", "🥦🥕", "🚽", "🤠", "👁️👄👁️", "🦄💨"]


def pick(recent: list[int], author: str = "") -> tuple[int, str]:
    """Une blague qui n'est pas sortie récemment, avec sa ration d'émojis nuls."""
    pool = [i for i in range(len(JOKES)) if i not in recent] or list(range(len(JOKES)))
    i = random.choice(pool)
    emojis = " ".join(random.sample(CRINGE, random.randint(3, 6)))
    title = f"Blague du registre de {author}" if author else "Blague du registre"
    return i, f"📜 **{title}** : {JOKES[i]} {emojis}"
