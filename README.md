# Endstone-Utility

Plugin utilitaire pour serveur Endstone regroupant spawn, warps, alias/SVS et régions.

## Installation

Placez le fichier `endstone_utility-X.Y.Z-py3-none-any.whl` dans le dossier `plugins/` du serveur, puis redémarrez.

## Auto-update

Le plugin vérifie la dernière release stable GitHub :

- au démarrage ;
- à l'arrêt du serveur ;
- toutes les 5 minutes en arrière-plan.

Lorsqu'une version plus récente est disponible, le wheel est téléchargé dans `plugins/`, l'ancienne installation est supprimée, puis la nouvelle version est appliquée au redémarrage suivant. Les préreleases et versions bêta sont ignorées.

## Commandes

### Spawn

| Commande | Description |
|---|---|
| `/spawn` | Se téléporte au spawn |
| `/setspawn` | Définit le spawn à la position actuelle (OP) |
| `/spawnon` | Active le spawn (OP) |
| `/spawnoff` | Désactive le spawn (OP) |

Les joueurs sont téléportés au spawn à leur arrivée et leur point de réapparition est mis à jour. Permission : `spawn.admin`.

### Warps

| Commande | Description |
|---|---|
| `/warp` ou `/warps` | Ouvre le menu des warps |
| `/warp add <nom> [x y z] [true\|false]` | Crée un warp à la position actuelle ou aux coordonnées données |
| `/warp delete <nom>` | Supprime un warp (alias : `del`, `remove`) |
| `/warp list` | Liste les warps visibles |
| `/warp tp <nom>` | Se téléporte vers un warp (alias : `goto`) |

Le menu permet de se téléporter, créer, renommer, déplacer, changer la visibilité ou supprimer un warp. Noms autorisés : lettres, chiffres, `_` et `-`, 32 caractères maximum.

Permissions : `warps.command.warp`, `warps.command.add`, `warps.command.delete`, `warps.command.edit`, `warps.bypass_visibility`.

### Alias

| Commande | Description |
|---|---|
| `/sa list` | Liste les alias |
| `/sa create <nom> <commande>` | Crée un alias ; préfixe `*` pour le rendre public |
| `/sa delete <nom>` | Supprime un alias |
| `/sa rename <ancien> <nouveau>` | Renomme un alias |
| `/sa info <nom>` | Affiche la configuration |
| `/sa setting <nom> <réglage> <valeur>` | Modifie un réglage |

Réglages : `price`, `setbank`, `priceitems`, `permission`, `grant`, `revoke`, `errormsg`, `customerrormsg`, `globalcooldown`, `cooldown`, `setpricexp`, `executor`.

Les alias peuvent exécuter plusieurs commandes et facturer en argent, items ou XP.

### Panneaux SVS

| Commande | Description |
|---|---|
| `/svs add <cmd>` | Ajoute une commande au panneau cliqué |
| `/svs delete <ligne>` | Supprime une ligne |
| `/svs edit <ligne> <cmd>` | Modifie une ligne |
| `/svs remove` | Supprime la configuration du panneau |
| `/svs setprice <prix>` | Coût en monnaie |
| `/svs setbank <banque>` | Scoreboard utilisé |
| `/svs setpriceitems [item:montant]` | Coût en items |
| `/svs setpriceexp <xp>` | Coût en XP |
| `/svs setcooldown <sec>` | Cooldown personnel |
| `/svs setglobalcooldown <sec>` | Cooldown global |
| `/svs setpermission <perm>` | Restriction par permission |
| `/svs copy` | Copie une configuration vers un autre panneau |
| `/svs info` | Affiche les commandes d'un panneau |
| `/svs list` | Liste les panneaux SVS |

Un OP avec l'outil `omniworlds:outil_admin` accède au menu admin. Accroupi, il peut casser un panneau pour réinitialiser sa configuration.

### Messages

| Commande | Description |
|---|---|
| `/js <message>` | Message général |
| `/jp <joueur> <message>` | Message direct |
| `/jg <tag> <message>` | Message aux joueurs ayant un tag |

### Régions

| Commande | Description |
|---|---|
| `/rg set 1` / `/rg set 2` | Définit les positions de sélection |
| `/rg set <nom>` | Crée une région depuis la sélection |
| `/rg set <nom> <x1> <y1> <z1> <x2> <y2> <z2>` | Crée une région avec coordonnées (`~` accepté) |
| `/rg list` | Régions chevauchant la sélection |
| `/rg l` | Régions à la position actuelle |
| `/rg delete <nom>` | Supprime une région |
| `/rg config <nom>` | Affiche la configuration |
| `/rg config <nom> add <flags...>` | Active des flags |
| `/rg config <nom> delete <flags...>` | Désactive des flags |
| `/rg config <nom> copy` / `paste` | Copie ou colle la configuration |
| `/rg priority <nom> <valeur>` | Définit la priorité |
| `/rg menu` | Ouvre le menu interactif |

Flags disponibles :

- Anti-grief : `block-break`, `block-place`, `tnt-explosion`, `fire-spread`, `liquid-flow`
- Combats : `pvp`, `pve`, `damage-entities`, `fall-damage`, `environmental-damage`, `invincibility`, `no-hunger`
- Interactions : `use-doors`, `use-containers`, `use-redstone`, `use-items`, `interact-entities`, `use-commands`
- Inventaire : `item-drop`, `death-drops`
- Mobilité : `mob-spawning`, `entry`, `exit`, `use-enderpearl`

Permission : `regions.command`.

### Pads de lévitation

Aucune commande : le pad utilise le bloc `omniworlds:pad_levi`.

- Marcher sur le pad applique un effet.
- Un OP fait un clic droit sur le pad pour ouvrir la configuration.
- Effets : lévitation, saut amélioré, vitesse, chute ralentie, résistance, force, invisibilité, vision nocturne, régénération, résistance au feu, respiration aquatique, faiblesse, lenteur, nausée, hâte, fatigue minière.
- Durée en ticks et puissance réglables.

## Release

Pousser un tag `vX.Y.Z` déclenche le build et la publication du wheel via GitHub Actions.
