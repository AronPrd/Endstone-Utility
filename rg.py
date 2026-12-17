"""
Régions — plugin Endstone (Minecraft Bedrock) de gestion de zones type WorldGuard.

Emplacement : rg/src/rg/rg.py
Point d'entrée : rg/src/rg/__init__.py -> from rg.rg import RegionsPlugin
Build : rg/pyproject.toml (entry-point "endstone" -> rg = "rg:RegionsPlugin")

api_version testé contre Endstone v0.11.x (vérifiez `pip show endstone`).
"""

import json
import time
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Optional

from endstone import ColorFormat, Player
from endstone.actor import Item, Mob
from endstone.command import Command, CommandSender
from endstone.event import (
    ActorDamageEvent,
    ActorExplodeEvent,
    ActorSpawnEvent,
    BlockBreakEvent,
    BlockFromToEvent,
    BlockPlaceEvent,
    PlayerCommandEvent,
    PlayerDeathEvent,
    PlayerDropItemEvent,
    PlayerInteractActorEvent,
    PlayerInteractEvent,
    PlayerItemConsumeEvent,
    PlayerJoinEvent,
    PlayerMoveEvent,
    PlayerQuitEvent,
    PlayerTeleportEvent,
    event_handler,
)
from endstone.form import ActionForm, Header, MessageForm, ModalForm, TextInput, Toggle
from endstone.plugin import Plugin




# ============================================================================
# 1) FLAGS — registre des flags disponibles
# ============================================================================

@dataclass(frozen=True)
class FlagDefinition:
    key: str
    label: str
    description: str
    category: str


FLAG_DEFINITIONS: list[FlagDefinition] = [
    # --- Anti-grief -----------------------------------------------------
    FlagDefinition("block-break", "Casser des blocs", "Empêche de casser des blocs dans la région.", "Anti-Grief"),
    FlagDefinition("block-place", "Poser des blocs", "Empêche de poser des blocs dans la région.", "Anti-Grief"),
    FlagDefinition("tnt-explosion", "Explosions de TNT", "Empêche les explosions de TNT (dégâts terrain).", "Anti-Grief"),
    FlagDefinition("fire-spread", "Propagation du feu", "Empêche le feu de se propager (voir limitation, README).", "Anti-Grief"),
    FlagDefinition("liquid-flow", "Écoulement des liquides", "Empêche l'eau/la lave de s'écouler dans la région.", "Anti-Grief"),

    # --- Combats / Dégâts -------------------------------------------------
    FlagDefinition("pvp", "PVP", "Empêche les joueurs de se combattre entre eux.", "Combats/Dégâts"),
    FlagDefinition("pve", "PVE", "Empêche les créatures de blesser les joueurs.", "Combats/Dégâts"),
    FlagDefinition("damage-entities", "Dégâts aux entités", "Empêche les joueurs de faire des dégâts aux entités (mobs, PNJ...).", "Combats/Dégâts"),
    FlagDefinition("fall-damage", "Dégâts de chute", "Empêche les dégâts de chute.", "Combats/Dégâts"),
    FlagDefinition("environmental-damage", "Dégâts environnementaux", "Empêche feu, lave, noyade, suffocation, etc.", "Combats/Dégâts"),
    FlagDefinition("invincibility", "Invincibilité", "Les joueurs ne subissent plus aucun dégât.", "Combats/Dégâts"),
    FlagDefinition("no-hunger", "Faim désactivée", "Empêche la barre de faim des joueurs de diminuer dans la région (voir limitation, README).", "Combats/Dégâts"),

    # --- Interactions -----------------------------------------------------
    FlagDefinition("use-doors", "Portes", "Empêche l'ouverture des portes/trappes/portails.", "Interactions"),
    FlagDefinition("use-containers", "Coffres/conteneurs", "Empêche l'ouverture des coffres, barils, fours...", "Interactions"),
    FlagDefinition("use-redstone", "Redstone", "Empêche l'usage des boutons, leviers, plaques...", "Interactions"),
    FlagDefinition("use-items", "Utiliser des objets", "Empêche l'utilisation d'objets tenus en main.", "Interactions"),
    FlagDefinition("interact-entities", "Interagir avec entités", "Empêche d'interagir avec les entités (villageois...).", "Interactions"),
    FlagDefinition("use-commands", "Commandes", "Empêche les joueurs d'exécuter des commandes dans la région (sauf /rg).", "Interactions"),

    # --- Inventaire ---------------------------------------------------------
    FlagDefinition("item-drop", "Jeter des objets", "Empêche les joueurs de jeter volontairement des objets au sol (touche Q).", "Inventaire"),
    FlagDefinition("death-drops", "Objets perdus à la mort", "À la mort d'un joueur dans la région, ses objets ne tombent pas au sol (ils disparaissent).", "Inventaire"),

    # --- Mobilité & Mobs ----------------------------------------------------
    FlagDefinition("mob-spawning", "Apparition de mobs", "Empêche les créatures d'apparaître naturellement.", "Mobilité & Mobs"),
    FlagDefinition("entry", "Entrée", "Empêche les joueurs d'entrer dans la région.", "Mobilité & Mobs"),
    FlagDefinition("exit", "Sortie", "Empêche les joueurs de sortir de la région.", "Mobilité & Mobs"),
    FlagDefinition("use-enderpearl", "Perles de l'Ender", "Empêche la téléportation par perle de l'Ender (voir limitation, README).", "Mobilité & Mobs"),
]

FLAGS_BY_KEY: dict[str, FlagDefinition] = {f.key: f for f in FLAG_DEFINITIONS}

DEFAULT_FLAGS: dict[str, bool] = {f.key: False for f in FLAG_DEFINITIONS}


def is_valid_flag(key: str) -> bool:
    return key.lower() in FLAGS_BY_KEY


def normalize_flag(key: str) -> str:
    return key.strip().lower()


def categories() -> list[str]:
    seen: list[str] = []
    for f in FLAG_DEFINITIONS:
        if f.category not in seen:
            seen.append(f.category)
    return seen


def flags_in_category(category: str) -> list[FlagDefinition]:
    return [f for f in FLAG_DEFINITIONS if f.category == category]


# ============================================================================
# 2) MODELES — BoundingBox, Region, RegionManager
# ============================================================================

@dataclass
class BoundingBox:
    """Boîte englobante 3D, en coordonnées de bloc (entiers)."""

    min_x: int
    min_y: int
    min_z: int
    max_x: int
    max_y: int
    max_z: int

    @classmethod
    def from_points(
        cls, x1: float, y1: float, z1: float, x2: float, y2: float, z2: float
    ) -> "BoundingBox":
        return cls(
            min_x=int(min(x1, x2)),
            min_y=int(min(y1, y2)),
            min_z=int(min(z1, z2)),
            max_x=int(max(x1, x2)),
            max_y=int(max(y1, y2)),
            max_z=int(max(z1, z2)),
        )

    def contains(self, x: float, y: float, z: float) -> bool:
        """
        Les bornes sont inclusives sur les coordonnées données directement
        (simplification usuelle pour un plugin de régions ; si vous voulez
        que la borne max englobe tout le bloc [max, max+1), ajoutez +1 ici).
        """
        return (
            self.min_x <= x <= self.max_x
            and self.min_y <= y <= self.max_y
            and self.min_z <= z <= self.max_z
        )

    def intersects(self, other: "BoundingBox") -> bool:
        return (
            self.min_x <= other.max_x
            and self.max_x >= other.min_x
            and self.min_y <= other.max_y
            and self.max_y >= other.min_y
            and self.min_z <= other.max_z
            and self.max_z >= other.min_z
        )

    def volume(self) -> int:
        return (
            (self.max_x - self.min_x + 1)
            * (self.max_y - self.min_y + 1)
            * (self.max_z - self.min_z + 1)
        )

    def to_dict(self) -> dict:
        return {
            "min_x": self.min_x, "min_y": self.min_y, "min_z": self.min_z,
            "max_x": self.max_x, "max_y": self.max_y, "max_z": self.max_z,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "BoundingBox":
        return cls(
            min_x=data["min_x"], min_y=data["min_y"], min_z=data["min_z"],
            max_x=data["max_x"], max_y=data["max_y"], max_z=data["max_z"],
        )


@dataclass
class Region:
    name: str
    dimension: str  # nom de la dimension, ex: "Overworld", "Nether", "TheEnd"
    box: BoundingBox
    priority: int = 0
    owner: Optional[str] = None
    flags: dict = field(default_factory=dict)  # flag_name -> bool
    # Commandes exécutées via dispatch_command (sans "/") à l'entrée/sortie
    # de la région. Support du placeholder "{player}" (nom du joueur).
    entry_commands: list[str] = field(default_factory=list)
    exit_commands: list[str] = field(default_factory=list)

    def contains_point(self, dimension: str, x: float, y: float, z: float) -> bool:
        return self.dimension == dimension and self.box.contains(x, y, z)

    def get_flag(self, flag: str) -> bool:
        return bool(self.flags.get(flag, False))

    def set_flag(self, flag: str, value: bool) -> None:
        self.flags[flag] = value

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "dimension": self.dimension,
            "box": self.box.to_dict(),
            "priority": self.priority,
            "owner": self.owner,
            "flags": self.flags,
            "entry_commands": self.entry_commands,
            "exit_commands": self.exit_commands,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Region":
        return cls(
            name=data["name"],
            dimension=data["dimension"],
            box=BoundingBox.from_dict(data["box"]),
            priority=data.get("priority", 0),
            owner=data.get("owner"),
            flags=data.get("flags", {}),
            # .get(...) : compatibilité avec les regions.json créés avant
            # l'ajout de cette fonctionnalité (pas de KeyError).
            entry_commands=list(data.get("entry_commands", [])),
            exit_commands=list(data.get("exit_commands", [])),
        )


class RegionManager:
    """
    Gère l'ensemble des régions en mémoire + persistance.
    Le stockage est injecté (voir storage.py) pour rester testable/isolé.
    """

    def __init__(self, storage) -> None:
        self._storage = storage
        self._regions: dict[str, Region] = {}
        self.load()

    # ---- persistance -----------------------------------------------------

    def load(self) -> None:
        self._regions = self._storage.load()

    def save(self) -> None:
        self._storage.save(self._regions)

    # ---- CRUD --------------------------------------------------------

    def get(self, name: str) -> Optional[Region]:
        return self._regions.get(name.lower())

    def exists(self, name: str) -> bool:
        return name.lower() in self._regions

    def all(self) -> list[Region]:
        return list(self._regions.values())

    def save_region(self, region: Region) -> None:
        self._regions[region.name.lower()] = region
        self.save()

    def delete(self, name: str) -> bool:
        key = name.lower()
        if key in self._regions:
            del self._regions[key]
            self.save()
            return True
        return False

    # ---- requêtes spatiales --------------------------------------------

    def regions_at(self, dimension: str, x: float, y: float, z: float) -> list[Region]:
        return [r for r in self._regions.values() if r.contains_point(dimension, x, y, z)]

    def regions_intersecting(self, dimension: str, box: BoundingBox) -> list[Region]:
        return [
            r for r in self._regions.values()
            if r.dimension == dimension and r.box.intersects(box)
        ]

    def region_of_reference(self, regions: list[Region]) -> Optional[Region]:
        """
        Détermine la région "active" parmi une liste de régions qui se
        chevauchent en un point donné : priorité la plus haute, puis
        volume le plus petit en cas d'égalité (la région la plus
        spécifique l'emporte), puis ordre alphabétique pour être
        déterministe.
        """
        if not regions:
            return None
        return sorted(
            regions,
            key=lambda r: (-r.priority, r.box.volume(), r.name),
        )[0]

    def get_active_region(self, dimension: str, x: float, y: float, z: float) -> Optional[Region]:
        return self.region_of_reference(self.regions_at(dimension, x, y, z))

    def is_flag_active(self, dimension: str, x: float, y: float, z: float, flag: str) -> bool:
        region = self.get_active_region(dimension, x, y, z)
        return bool(region) and region.get_flag(flag)


# ============================================================================
# 3) STOCKAGE — persistance JSON
# ============================================================================

class RegionStorage:
    def __init__(self, data_folder: str, filename: str = "regions.json") -> None:
        self._path = Path(data_folder) / filename
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> dict[str, Region]:
        if not self._path.exists():
            return {}

        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            # Fichier corrompu ou illisible : on repart sur une base vide
            # plutôt que de faire planter le chargement du plugin.
            return {}

        regions: dict[str, Region] = {}
        for entry in raw.get("regions", []):
            try:
                region = Region.from_dict(entry)
                regions[region.name.lower()] = region
            except (KeyError, TypeError):
                continue
        return regions

    def save(self, regions: dict[str, Region]) -> None:
        payload = {"regions": [r.to_dict() for r in regions.values()]}
        # Le dossier peut avoir disparu entre l'init et cet appel (nettoyage
        # externe, redéploiement, etc.) : on le recrée systématiquement
        # avant d'écrire, sinon write_text lève FileNotFoundError.
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp_path.replace(self._path)  # écriture atomique


# ============================================================================
# 4) UTILITAIRES — parsing coordonnées, formatage
# ============================================================================

def parse_coordinate(token: str, base: float) -> Optional[float]:
    """
    Parse un token de coordonnée façon commande vanilla :
      "10"    -> 10.0
      "~"     -> base
      "~5"    -> base + 5
      "~-3.5" -> base - 3.5
    Renvoie None si le token n'est pas un nombre/relatif valide.
    """
    token = token.strip()
    if token.startswith("~"):
        rest = token[1:]
        if rest == "":
            return base
        try:
            return base + float(rest)
        except ValueError:
            return None
    try:
        return float(token)
    except ValueError:
        return None


def parse_xyz(tokens: list[str], base_x: float, base_y: float, base_z: float) -> Optional[tuple[float, float, float]]:
    """Parse 3 tokens consécutifs (x y z) avec support de ~."""
    if len(tokens) != 3:
        return None
    x = parse_coordinate(tokens[0], base_x)
    y = parse_coordinate(tokens[1], base_y)
    z = parse_coordinate(tokens[2], base_z)
    if x is None or y is None or z is None:
        return None
    return x, y, z


def block_position(block) -> tuple[str, float, float, float]:
    """
    Renvoie (dimension, x, y, z) pour un objet Block.

    L'API exacte de `Block` n'a pas pu être vérifiée à 100% (x/y/z directs vs
    via `.location`) : on essaie `.location` d'abord (comme documenté pour
    BlockState), puis on retombe sur des attributs directs par sécurité.
    """
    loc = getattr(block, "location", None)
    if loc is not None:
        return dimension_name(loc.dimension), loc.x, loc.y, loc.z
    return dimension_name(block.dimension), block.x, block.y, block.z


def dimension_name(dimension) -> str:
    """Nom de dimension utilisé comme clé de comparaison stable."""
    # Dimension expose normalement un attribut .name (ex: "Overworld").
    # On retombe sur str() par sécurité si jamais l'attribut n'existe pas.
    return getattr(dimension, "name", None) or str(dimension)


def format_bool(value: bool) -> str:
    return f"{ColorFormat.GREEN}Activé{ColorFormat.RESET}" if value else f"{ColorFormat.GRAY}Désactivé{ColorFormat.RESET}"


def error(message: str) -> str:
    return f"{ColorFormat.RED}{message}{ColorFormat.RESET}"


def success(message: str) -> str:
    return f"{ColorFormat.GREEN}{message}{ColorFormat.RESET}"


def info(message: str) -> str:
    return f"{ColorFormat.YELLOW}{message}{ColorFormat.RESET}"


def notify(target, message: str) -> None:
    """Envoie un message à `target` SANS passer par le chat.

    - Si `target` est un joueur (Player) : utilise send_popup(), qui
      affiche le message au-dessus de la barre d'objets pendant quelques
      secondes puis disparaît, sans jamais toucher à l'historique du chat.
    - Sinon (console/CommandSender non-joueur, qui n'a pas de popup) :
      on retombe sur send_message() car la console n'a pas d'affichage
      "popup".
    """
    if isinstance(target, Player):
        target.send_popup(message)
    else:
        target.send_message(message)


# ============================================================================
# 5) SELECTIONS — pos1/pos2 et presse-papier par joueur
# ============================================================================

class PlayerSelection:
    __slots__ = ("dimension", "x", "y", "z")

    def __init__(self, dimension: str, x: float, y: float, z: float) -> None:
        self.dimension = dimension
        self.x = x
        self.y = y
        self.z = z


class SelectionManager:
    def __init__(self) -> None:
        self._pos1: dict[str, PlayerSelection] = {}
        self._pos2: dict[str, PlayerSelection] = {}
        self._clipboard: dict[str, dict] = {}  # uuid -> {"priority": int, "flags": {...}}

    @staticmethod
    def _key(player) -> str:
        return str(player.unique_id)

    # ---- pos1 / pos2 -------------------------------------------------

    def set_pos1(self, player, dimension: str, x: float, y: float, z: float) -> None:
        self._pos1[self._key(player)] = PlayerSelection(dimension, x, y, z)

    def set_pos2(self, player, dimension: str, x: float, y: float, z: float) -> None:
        self._pos2[self._key(player)] = PlayerSelection(dimension, x, y, z)

    def get_pos1(self, player) -> Optional[PlayerSelection]:
        return self._pos1.get(self._key(player))

    def get_pos2(self, player) -> Optional[PlayerSelection]:
        return self._pos2.get(self._key(player))

    def get_selection(self, player) -> tuple[Optional[str], Optional[BoundingBox]]:
        """Renvoie (dimension, BoundingBox) si pos1 et pos2 sont définis
        et dans la même dimension, sinon (None, None)."""
        p1 = self.get_pos1(player)
        p2 = self.get_pos2(player)
        if p1 is None or p2 is None:
            return None, None
        if p1.dimension != p2.dimension:
            return None, None
        box = BoundingBox.from_points(p1.x, p1.y, p1.z, p2.x, p2.y, p2.z)
        return p1.dimension, box

    def clear(self, player) -> None:
        self._pos1.pop(self._key(player), None)
        self._pos2.pop(self._key(player), None)

    # ---- presse-papier de config --------------------------------------

    def copy_config(self, player, priority: int, flags: dict) -> None:
        self._clipboard[self._key(player)] = {"priority": priority, "flags": dict(flags)}

    def get_clipboard(self, player) -> Optional[dict]:
        return self._clipboard.get(self._key(player))


# ============================================================================
# 6) COMMANDES — routage de /rg
# ============================================================================

HELP_LINES = [
    "§6=== Régions - Aide ===",
    "§e/rg set 1§7 - Définit la position 1 sur votre position actuelle",
    "§e/rg set 2§7 - Définit la position 2 sur votre position actuelle",
    "§e/rg set <nom>§7 - Crée/MAJ une région depuis la sélection pos1/pos2",
    "§e/rg set <nom> <x1> <y1> <z1> <x2> <y2> <z2>§7 - Crée/MAJ une région (coords, ~ acceptés)",
    "§e/rg list§7 - Liste les régions dans la sélection courante",
    "§e/rg l§7 - Liste les régions à votre position",
    "§e/rg delete <nom>§7 - Supprime une région",
    "§e/rg config <nom>§7 - Affiche la configuration d'une région",
    "§e/rg config <nom> add <flag1> [flag2...]§7 - Active des flags",
    "§e/rg config <nom> delete <flag1> [flag2...]§7 - Désactive des flags",
    "§e/rg config <nom> copy§7 - Copie la config dans le presse-papier",
    "§e/rg config <nom> paste§7 - Colle le presse-papier sur la région",
    "§e/rg priority <nom> <valeur>§7 - Définit la priorité (int) de la région",
    "§e/rg menu§7 - Ouvre le menu interactif",
]


class RegionCommandHandler:
    def __init__(self, plugin) -> None:
        self.plugin = plugin
        self.region_manager = plugin.region_manager
        self.selections = plugin.selections

    # ------------------------------------------------------------------

    def handle(self, sender: CommandSender, command: Command, args: list[str]) -> bool:
        if command.name != "rg":
            return False

        # Double vérification (en plus de la déclaration "permissions" sur
        # la commande) : garantit que /rg reste inutilisable par un
        # non-OP même si la permission n'était pas appliquée en amont.
        if not sender.has_permission("regions.command"):
            notify(sender, error("Vous n'avez pas la permission d'utiliser cette commande."))
            return True

        raw = args[0] if args else ""
        tokens = raw.split()

        if not tokens:
            notify(sender, "\n".join(HELP_LINES))
            return True

        sub = tokens[0].lower()
        rest = tokens[1:]

        handlers = {
            "set": self._cmd_set,
            "list": self._cmd_list,
            "l": self._cmd_l,
            "delete": self._cmd_delete,
            "config": self._cmd_config,
            "priority": self._cmd_priority,
            "menu": self._cmd_menu,
        }

        handler = handlers.get(sub)
        if handler is None:
            notify(sender, error(f"Sous-commande inconnue : {sub}. Tapez /rg pour l'aide."))
            return True

        return handler(sender, rest)

    # ------------------------------------------------------------------
    # /rg set ...
    # ------------------------------------------------------------------

    def _cmd_set(self, sender: CommandSender, args: list[str]) -> bool:
        if not isinstance(sender, Player):
            notify(sender, error("Cette commande doit être exécutée par un joueur."))
            return True
        player: Player = sender

        if not args:
            notify(sender, error("Usage: /rg set 1 | /rg set 2 | /rg set <nom> [x1 y1 z1 x2 y2 z2]"))
            return True

        loc = player.location
        dim = dimension_name(player.dimension)

        # /rg set 1 | /rg set 2
        if args[0] in ("1", "2") and len(args) == 1:
            if args[0] == "1":
                self.selections.set_pos1(player, dim, loc.x, loc.y, loc.z)
                notify(sender, success(f"Position 1 définie à {loc.x:.1f}, {loc.y:.1f}, {loc.z:.1f}"))
            else:
                self.selections.set_pos2(player, dim, loc.x, loc.y, loc.z)
                notify(sender, success(f"Position 2 définie à {loc.x:.1f}, {loc.y:.1f}, {loc.z:.1f}"))
            return True

        name = args[0]

        # /rg set <nom>  (depuis la sélection pos1/pos2)
        if len(args) == 1:
            sel_dim, box = self.selections.get_selection(player)
            if box is None:
                notify(sender, error(
                    "Aucune sélection valide. Utilisez d'abord /rg set 1 et /rg set 2, "
                    "ou fournissez 6 coordonnées."
                ))
                return True
            self._create_or_update(sender, name, sel_dim, box)
            return True

        # /rg set <nom> <x1> <y1> <z1> <x2> <y2> <z2>
        if len(args) == 7:
            p1 = parse_xyz(args[1:4], loc.x, loc.y, loc.z)
            p2 = parse_xyz(args[4:7], loc.x, loc.y, loc.z)
            if p1 is None or p2 is None:
                notify(sender, error("Coordonnées invalides. Utilisez des nombres ou la notation ~ relative."))
                return True
            box = BoundingBox.from_points(*p1, *p2)
            self._create_or_update(sender, name, dim, box)
            return True

        notify(sender, error("Usage: /rg set <nom> [x1 y1 z1 x2 y2 z2]"))
        return True

    def _create_or_update(self, sender: CommandSender, name: str, dim: str, box: BoundingBox) -> None:
        existing = self.region_manager.get(name)
        if existing is not None:
            existing.dimension = dim
            existing.box = box
            self.region_manager.save_region(existing)
            notify(sender, success(f"Région '{name}' mise à jour."))
        else:
            owner = sender.name if isinstance(sender, Player) else None
            region = Region(name=name, dimension=dim, box=box, priority=0, owner=owner, flags={})
            self.region_manager.save_region(region)
            notify(sender, success(f"Région '{name}' créée."))

    # ------------------------------------------------------------------
    # /rg list
    # ------------------------------------------------------------------

    def _cmd_list(self, sender: CommandSender, args: list[str]) -> bool:
        if not isinstance(sender, Player):
            notify(sender, error("Cette commande doit être exécutée par un joueur."))
            return True
        player: Player = sender

        sel_dim, box = self.selections.get_selection(player)
        if box is None:
            notify(sender, error("Aucune sélection valide (utilisez /rg set 1 et /rg set 2 d'abord)."))
            return True

        regions = self.region_manager.regions_intersecting(sel_dim, box)
        if not regions:
            notify(sender, info("Aucune région ne chevauche votre sélection actuelle."))
            return True

        lines = [info(f"Régions dans la sélection ({len(regions)}) :")]
        for r in sorted(regions, key=lambda r: -r.priority):
            lines.append(f" §7- §f{r.name} §7(priorité {r.priority})")
        notify(sender, "\n".join(lines))
        return True

    # ------------------------------------------------------------------
    # /rg l
    # ------------------------------------------------------------------

    def _cmd_l(self, sender: CommandSender, args: list[str]) -> bool:
        if not isinstance(sender, Player):
            notify(sender, error("Cette commande doit être exécutée par un joueur."))
            return True
        player: Player = sender
        loc = player.location
        dim = dimension_name(player.dimension)

        regions = self.region_manager.regions_at(dim, loc.x, loc.y, loc.z)
        if not regions:
            notify(sender, info("Aucune région à votre position actuelle."))
            return True

        active = self.region_manager.region_of_reference(regions)
        lines = [info(f"Régions à votre position ({len(regions)}) :")]
        for r in sorted(regions, key=lambda r: -r.priority):
            marker = " §a(active)" if active and r.name == active.name else ""
            lines.append(f" §7- §f{r.name} §7(priorité {r.priority}){marker}")
        notify(sender, "\n".join(lines))
        return True

    # ------------------------------------------------------------------
    # /rg delete <nom>
    # ------------------------------------------------------------------

    def _cmd_delete(self, sender: CommandSender, args: list[str]) -> bool:
        if not args:
            notify(sender, error("Usage: /rg delete <nom>"))
            return True
        name = args[0]
        if self.region_manager.delete(name):
            notify(sender, success(f"Région '{name}' supprimée."))
        else:
            notify(sender, error(f"Région '{name}' introuvable."))
        return True

    # ------------------------------------------------------------------
    # /rg config <nom> [add|delete <flags...>|copy|paste]
    # ------------------------------------------------------------------

    def _cmd_config(self, sender: CommandSender, args: list[str]) -> bool:
        if not args:
            notify(sender, error("Usage: /rg config <nom> [add|delete <flags>|copy|paste]"))
            return True

        name = args[0]
        region = self.region_manager.get(name)
        if region is None:
            notify(sender, error(f"Région '{name}' introuvable."))
            return True

        if len(args) == 1:
            self._print_config(sender, region)
            return True

        action = args[1].lower()
        flag_tokens = args[2:]

        if action in ("add", "delete"):
            return self._config_toggle(sender, region, action, flag_tokens)
        if action == "copy":
            return self._config_copy(sender, region)
        if action == "paste":
            return self._config_paste(sender, region)

        notify(sender, error(f"Action inconnue : {action}. Utilisez add, delete, copy ou paste."))
        return True

    def _print_config(self, sender: CommandSender, region: Region) -> None:
        lines = [
            f"§6=== Configuration : {region.name} ===",
            f"§7Dimension: §f{region.dimension}  §7Priorité: §f{region.priority}",
        ]
        for cat in categories():
            lines.append(f"§e{cat}")
            for fdef in flags_in_category(cat):
                lines.append(f"  §f{fdef.key}: {format_bool(region.get_flag(fdef.key))}")
        notify(sender, "\n".join(lines))

    def _config_toggle(self, sender: CommandSender, region: Region, action: str, flag_tokens: list[str]) -> bool:
        if not flag_tokens:
            notify(sender, error(f"Usage: /rg config {region.name} {action} <flag1> [flag2...]"))
            return True

        # Les flags peuvent être séparés par espaces et/ou virgules.
        candidates: list[str] = []
        for tok in flag_tokens:
            candidates.extend(part for part in tok.split(",") if part)

        applied: list[str] = []
        invalid: list[str] = []
        for raw_flag in candidates:
            key = normalize_flag(raw_flag)
            if not is_valid_flag(key):
                invalid.append(raw_flag)
                continue
            region.set_flag(key, action == "add")
            applied.append(key)

        if applied:
            self.region_manager.save_region(region)
            verb = "activé(s)" if action == "add" else "désactivé(s)"
            notify(sender, success(f"Flags {verb} sur '{region.name}' : {', '.join(applied)}"))
        if invalid:
            notify(sender, error(f"Flags inconnus ignorés : {', '.join(invalid)}"))
        return True

    def _config_copy(self, sender: CommandSender, region: Region) -> bool:
        if not isinstance(sender, Player):
            notify(sender, error("Cette commande doit être exécutée par un joueur."))
            return True
        self.selections.copy_config(sender, region.priority, region.flags)
        notify(sender, success(f"Configuration de '{region.name}' copiée dans le presse-papier."))
        return True

    def _config_paste(self, sender: CommandSender, region: Region) -> bool:
        if not isinstance(sender, Player):
            notify(sender, error("Cette commande doit être exécutée par un joueur."))
            return True
        clip = self.selections.get_clipboard(sender)
        if clip is None:
            notify(sender, error("Votre presse-papier de configuration est vide (utilisez d'abord copy)."))
            return True
        region.priority = clip["priority"]
        region.flags = dict(clip["flags"])
        self.region_manager.save_region(region)
        notify(sender, success(f"Configuration collée sur '{region.name}'."))
        return True

    # ------------------------------------------------------------------
    # /rg priority <nom> <valeur>
    # ------------------------------------------------------------------

    def _cmd_priority(self, sender: CommandSender, args: list[str]) -> bool:
        if len(args) != 2:
            notify(sender, error("Usage: /rg priority <nom> <valeur entière>"))
            return True
        name, raw_value = args
        region = self.region_manager.get(name)
        if region is None:
            notify(sender, error(f"Région '{name}' introuvable."))
            return True
        try:
            value = int(raw_value)
        except ValueError:
            notify(sender, error("La priorité doit être un entier."))
            return True
        region.priority = value
        self.region_manager.save_region(region)
        notify(sender, success(f"Priorité de '{region.name}' définie à {value}."))
        return True

    # ------------------------------------------------------------------
    # /rg menu
    # ------------------------------------------------------------------

    def _cmd_menu(self, sender: CommandSender, args: list[str]) -> bool:
        if not isinstance(sender, Player):
            notify(sender, error("Cette commande doit être exécutée par un joueur."))
            return True
        self.plugin.forms.open_main_menu(sender)
        return True


# ============================================================================
# 7) LISTENERS — application des flags via les events
# ============================================================================

DOOR_KEYWORDS = ("door", "trapdoor", "fence_gate", "gate")
CONTAINER_KEYWORDS = (
    "chest", "barrel", "shulker_box", "hopper", "dispenser", "dropper",
    "furnace", "blast_furnace", "smoker", "brewing_stand", "beacon",
    "anvil", "loom", "cartography_table", "grindstone", "stonecutter",
    "crafting_table", "enchanting_table",
)
REDSTONE_KEYWORDS = (
    "button", "lever", "pressure_plate", "tripwire", "redstone",
    "observer", "daylight_detector", "target",
)

FALL_DAMAGE_TYPES = {"fall"}
ENVIRONMENTAL_DAMAGE_TYPES = {
    "fire", "fire_tick", "firetick", "lava", "drowning", "suffocation",
    "starve", "void", "magic", "poison", "wither", "freezing",
    "lightning", "hot_floor", "contact", "sonic_boom",
}


def _cancel(event) -> None:
    """Annule un event de façon défensive, quel que soit son mécanisme exact."""
    if hasattr(event, "cancel"):
        event.cancel()
    elif hasattr(event, "is_cancelled"):
        event.is_cancelled = True


@dataclass
class DeathDropZone:
    """Zone temporaire mémorisant l'endroit où un joueur est mort avec le
    flag "death-drops" actif (voir RegionListener.on_player_death).

    On se base sur la POSITION plutôt que sur l'identité du joueur mort :
    `Item.thrower` ne correspond pas de façon fiable au joueur pour les
    drops de mort (contrairement aux drops volontaires), c'est ce qui
    rendait l'ancien système par thrower peu fiable. Ici, tout item qui
    apparaît (ou est détecté) dans un petit rayon autour du point de mort,
    pendant une courte fenêtre de temps, est supprimé.
    """

    dimension: object  # objet endstone.level.Dimension, pour scanner .actors
    dimension_name: str
    x: float
    y: float
    z: float
    expires_at: float


class RegionListener:
    # Rayon (en blocs) autour du point de mort dans lequel les objets tombés
    # sont supprimés (flag "death-drops").
    DEATH_DROP_RADIUS = 4.0
    # Durée (secondes) pendant laquelle on continue de traquer/supprimer les
    # objets après la mort (couvre les drops qui apparaissent avec un léger
    # délai, ex: gros inventaires, latence serveur).
    DEATH_DROP_WINDOW_SECONDS = 3.0

    def __init__(self, plugin) -> None:
        self.plugin = plugin
        self.region_manager = plugin.region_manager
        # Zones de mort actives (voir DeathDropZone / on_player_death).
        self._death_drop_zones: list[DeathDropZone] = []
        # Tâche de balayage répétée en filet de sécurité (voir
        # _ensure_death_drop_sweeper) ; None quand aucune mort récente
        # n'est à traiter, pour ne pas tourner en continu inutilement.
        self._death_drop_task = None
        # ids des joueurs à qui l'on a actuellement appliqué l'effet
        # "faim désactivée" (voir _sync_no_hunger) — permet de ne (re)jouer
        # la commande /effect que lors d'un changement d'état, et non en
        # continu, pour ne pas spammer la console avec "Issued server command".
        self._no_hunger_active: set[int] = set()

    def _bypasses(self, player) -> bool:
        return isinstance(player, Player) and player.has_permission("regions.bypass")

    def _player_pos(self, player):
        loc = player.location
        return dimension_name(player.dimension), loc.x, loc.y, loc.z

    # ------------------------------------------------------------------
    # Anti-grief
    # ------------------------------------------------------------------

    @event_handler
    def on_block_break(self, event: BlockBreakEvent) -> None:
        if self._bypasses(event.player):
            return
        dim, x, y, z = block_position(event.block)
        if self.region_manager.is_flag_active(dim, x, y, z, "block-break"):
            _cancel(event)

    @event_handler
    def on_block_place(self, event: BlockPlaceEvent) -> None:
        if self._bypasses(event.player):
            return
        # NOTE: BlockPlaceEvent n'a pas d'attribut `block_placed` dans l'API
        # endstone (vérifié sur endstone 0.11.6) : le bloc posé est exposé via
        # l'attribut `block` hérité de BlockEvent (comme pour BlockBreakEvent).
        dim, x, y, z = block_position(event.block)
        if self.region_manager.is_flag_active(dim, x, y, z, "block-place"):
            _cancel(event)

    @event_handler
    def on_actor_explode(self, event: ActorExplodeEvent) -> None:
        actor_type = (getattr(event.actor, "type", "") or "").lower()
        if "tnt" not in actor_type:
            return
        loc = event.location
        dim = dimension_name(loc.dimension)
        if self.region_manager.is_flag_active(dim, loc.x, loc.y, loc.z, "tnt-explosion"):
            _cancel(event)

    @event_handler
    def on_block_from_to(self, event: BlockFromToEvent) -> None:
        dim, x, y, z = block_position(event.to_block)
        if self.region_manager.is_flag_active(dim, x, y, z, "liquid-flow"):
            _cancel(event)

    # ------------------------------------------------------------------
    # Combats / dégâts
    # ------------------------------------------------------------------

    @event_handler
    def on_actor_damage(self, event: ActorDamageEvent) -> None:
        victim = event.actor

        if not isinstance(victim, Player):
            # Victime = entité (mob, PNJ...) : seuls les dégâts infligés par
            # un joueur nous intéressent ici (flag damage-entities).
            source = event.damage_source
            attacker = getattr(source, "damaging_actor", None)
            if not isinstance(attacker, Player):
                return
            if self._bypasses(attacker):
                return
            loc = victim.location
            dim = dimension_name(victim.dimension)
            if self.region_manager.is_flag_active(dim, loc.x, loc.y, loc.z, "damage-entities"):
                _cancel(event)
            return

        if self._bypasses(victim):
            return

        dim, x, y, z = self._player_pos(victim)

        if self.region_manager.is_flag_active(dim, x, y, z, "invincibility"):
            _cancel(event)
            return

        source = event.damage_source
        dtype = (getattr(source, "type", "") or "").lower()
        attacker = getattr(source, "damaging_actor", None)

        if isinstance(attacker, Player) and attacker is not victim:
            if self.region_manager.is_flag_active(dim, x, y, z, "pvp"):
                _cancel(event)
            return

        if attacker is not None and not isinstance(attacker, Player):
            if self.region_manager.is_flag_active(dim, x, y, z, "pve"):
                _cancel(event)
            return

        if dtype in FALL_DAMAGE_TYPES:
            if self.region_manager.is_flag_active(dim, x, y, z, "fall-damage"):
                _cancel(event)
            return

        if dtype in ENVIRONMENTAL_DAMAGE_TYPES:
            if self.region_manager.is_flag_active(dim, x, y, z, "environmental-damage"):
                _cancel(event)
            return

    # ------------------------------------------------------------------
    # Interactions
    # ------------------------------------------------------------------

    @event_handler
    def on_player_interact(self, event: PlayerInteractEvent) -> None:
        player = event.player
        if self._bypasses(player):
            return

        if event.has_block and event.block is not None:
            dim, x, y, z = block_position(event.block)
            block_type = (getattr(event.block, "type", "") or "").lower()

            if any(k in block_type for k in DOOR_KEYWORDS):
                if self.region_manager.is_flag_active(dim, x, y, z, "use-doors"):
                    _cancel(event)
                    return

            if any(k in block_type for k in CONTAINER_KEYWORDS):
                if self.region_manager.is_flag_active(dim, x, y, z, "use-containers"):
                    _cancel(event)
                    return

            if any(k in block_type for k in REDSTONE_KEYWORDS):
                if self.region_manager.is_flag_active(dim, x, y, z, "use-redstone"):
                    _cancel(event)
                    return
        else:
            dim, x, y, z = self._player_pos(player)

        if event.has_item:
            if self.region_manager.is_flag_active(dim, x, y, z, "use-items"):
                _cancel(event)

    @event_handler
    def on_item_consume(self, event: PlayerItemConsumeEvent) -> None:
        player = event.player
        if self._bypasses(player):
            return
        dim, x, y, z = self._player_pos(player)
        if self.region_manager.is_flag_active(dim, x, y, z, "use-items"):
            _cancel(event)

    # ------------------------------------------------------------------
    # Inventaire
    # ------------------------------------------------------------------

    @event_handler
    def on_player_drop_item(self, event: PlayerDropItemEvent) -> None:
        """Flag "item-drop" : empêche le drop volontaire (touche Q)."""
        player = event.player
        if self._bypasses(player):
            return
        dim, x, y, z = self._player_pos(player)
        if self.region_manager.is_flag_active(dim, x, y, z, "item-drop"):
            _cancel(event)

    @event_handler
    def on_player_death(self, event: PlayerDeathEvent) -> None:
        """Flag "death-drops" : mémorise l'ENDROIT où le joueur vient de
        mourir dans une région où le flag est actif (voir DeathDropZone).
        Les items qui apparaissent ensuite à proximité sont supprimés à la
        fois immédiatement via on_actor_spawn, et via une tâche de balayage
        répétée en filet de sécurité (_sweep_death_drop_zones) au cas où
        l'event de spawn serait manqué. La PlayerDeathEvent d'Endstone
        n'expose ni liste de drops modifiable ni possibilité d'annulation,
        donc on ne peut pas empêcher le drop directement ici.
        """
        player = event.player
        if self._bypasses(player):
            return
        loc = player.location
        dim = dimension_name(player.dimension)
        if self.region_manager.is_flag_active(dim, loc.x, loc.y, loc.z, "death-drops"):
            self._death_drop_zones.append(
                DeathDropZone(
                    dimension=player.dimension,
                    dimension_name=dim,
                    x=loc.x,
                    y=loc.y,
                    z=loc.z,
                    expires_at=time.time() + self.DEATH_DROP_WINDOW_SECONDS,
                )
            )
            self._ensure_death_drop_sweeper()

    def _ensure_death_drop_sweeper(self) -> None:
        """Démarre (si besoin) la tâche répétée qui balaie les zones de mort
        récentes pour supprimer les items tombés à proximité. Une seule
        tâche partagée gère toutes les zones actives, pour ne pas empiler
        une tâche par mort."""
        if self._death_drop_task is not None:
            return
        self._death_drop_task = self.plugin.server.scheduler.run_task(
            self.plugin, self._sweep_death_drop_zones, delay=1, period=1
        )

    def _sweep_death_drop_zones(self) -> None:
        """Tâche exécutée chaque tick tant qu'il reste des zones de mort
        actives : supprime tout item (Item) présent dans le rayon
        DEATH_DROP_RADIUS d'une zone non expirée. S'arrête et se dés-
        enregistre elle-même dès qu'il n'y a plus aucune zone active."""
        now = time.time()
        self._death_drop_zones = [z for z in self._death_drop_zones if z.expires_at > now]

        if not self._death_drop_zones:
            if self._death_drop_task is not None:
                self._death_drop_task.cancel()
                self._death_drop_task = None
            return

        radius_sq = self.DEATH_DROP_RADIUS ** 2
        for zone in self._death_drop_zones:
            try:
                actors = list(zone.dimension.actors)
            except Exception:
                continue
            for actor in actors:
                if not isinstance(actor, Item):
                    continue
                try:
                    loc = actor.location
                    dx = loc.x - zone.x
                    dy = loc.y - zone.y
                    dz = loc.z - zone.z
                    if dx * dx + dy * dy + dz * dz <= radius_sq:
                        actor.remove()
                except Exception:
                    continue

    def _is_in_death_drop_zone(self, actor) -> bool:
        """Utilisé par on_actor_spawn pour supprimer un item dès son
        apparition (avant même le prochain passage du balayage), et donc
        éviter qu'il ne soit visible/ramassable un court instant."""
        if not self._death_drop_zones:
            return False
        try:
            loc = actor.location
            dim_name = dimension_name(actor.dimension)
        except Exception:
            return False
        now = time.time()
        radius_sq = self.DEATH_DROP_RADIUS ** 2
        for zone in self._death_drop_zones:
            if zone.expires_at <= now or zone.dimension_name != dim_name:
                continue
            dx = loc.x - zone.x
            dy = loc.y - zone.y
            dz = loc.z - zone.z
            if dx * dx + dy * dy + dz * dz <= radius_sq:
                return True
        return False

    def cancel_death_drop_sweeper(self) -> None:
        """Stoppe la tâche de balayage et vide les zones en attente. Appelé
        à la désactivation du plugin pour ne rien laisser tourner."""
        if self._death_drop_task is not None:
            self._death_drop_task.cancel()
            self._death_drop_task = None
        self._death_drop_zones.clear()

    # ------------------------------------------------------------------
    # Commandes de région (entrée / sortie)
    # ------------------------------------------------------------------

    def _run_region_commands(self, player, commands: list[str]) -> None:
        """Exécute une liste de commandes de région en tant que console,
        avec le placeholder "{player}" remplacé par le nom du joueur
        concerné. Le "/" initial éventuel est toléré et retiré."""
        if not commands:
            return
        server = self.plugin.server
        sender = server.command_sender
        for raw_cmd in commands:
            cmd = (raw_cmd or "").strip()
            if not cmd:
                continue
            cmd = cmd.replace("{player}", player.name).lstrip("/")
            try:
                server.dispatch_command(sender, cmd)
            except Exception as exc:
                self.plugin.logger.warning(
                    f"Erreur lors de l'exécution de la commande de région "
                    f"'{cmd}' pour {player.name}: {exc}"
                )

    # ------------------------------------------------------------------
    # Commandes
    # ------------------------------------------------------------------

    _OWN_COMMAND_TOKENS = {"rg", "region", "regions"}

    @event_handler
    def on_player_command(self, event: PlayerCommandEvent) -> None:
        """Flag "use-commands" : bloque les commandes des joueurs dans la
        région. La commande /rg (et ses alias) reste toujours autorisée,
        pour ne jamais couper l'accès à la gestion des régions elle-même.
        """
        player = event.player
        if self._bypasses(player):
            return

        first_token = event.command.strip().lstrip("/").split(" ", 1)[0].lower()
        if first_token in self._OWN_COMMAND_TOKENS:
            return

        dim, x, y, z = self._player_pos(player)
        if self.region_manager.is_flag_active(dim, x, y, z, "use-commands"):
            _cancel(event)
            notify(player, error("Les commandes sont désactivées dans cette région."))

    @event_handler
    def on_player_interact_actor(self, event: PlayerInteractActorEvent) -> None:
        player = event.player
        if self._bypasses(player):
            return
        dim, x, y, z = self._player_pos(player)
        if self.region_manager.is_flag_active(dim, x, y, z, "interact-entities"):
            _cancel(event)

    # ------------------------------------------------------------------
    # Mobilité & Mobs
    # ------------------------------------------------------------------

    @event_handler
    def on_actor_spawn(self, event: ActorSpawnEvent) -> None:
        actor = event.actor

        # Flag "death-drops" : l'entité Item qui vient d'apparaître est-elle
        # dans le rayon d'une mort récente (voir DeathDropZone) ? On la
        # supprime avant qu'elle ne soit visible/ramassable : c'est ce qui
        # produit l'effet "disparaît". Le balayage périodique
        # (_sweep_death_drop_zones) sert de filet de sécurité si jamais cet
        # event est manqué ou si l'item existait déjà.
        if isinstance(actor, Item):
            if self._is_in_death_drop_zone(actor):
                _cancel(event)
            return

        if isinstance(actor, Player) or not isinstance(actor, Mob):
            return
        loc = actor.location
        dim = dimension_name(actor.dimension)
        if self.region_manager.is_flag_active(dim, loc.x, loc.y, loc.z, "mob-spawning"):
            _cancel(event)

    @event_handler
    def on_player_move(self, event: PlayerMoveEvent) -> None:
        # NOTE performance : cet event se déclenche très fréquemment. Pour un
        # très grand nombre de régions, remplacez regions_at() par un index
        # spatial (grille par chunk) dans RegionManager.
        player = event.player
        if self._bypasses(player):
            return

        to = event.to_location
        frm = event.from_location
        dim_to = dimension_name(to.dimension)
        dim_from = dimension_name(frm.dimension)

        region_to = self.region_manager.get_active_region(dim_to, to.x, to.y, to.z)
        region_from = self.region_manager.get_active_region(dim_from, frm.x, frm.y, frm.z)

        if region_to is not None and region_to.get_flag("entry"):
            if region_from is None or region_from.name != region_to.name:
                _cancel(event)
                return

        if region_from is not None and region_from.get_flag("exit"):
            if region_to is None or region_to.name != region_from.name:
                _cancel(event)
                return

        # Commandes d'entrée/sortie : ne se déclenchent que lors d'un
        # véritable changement de région active (pas à chaque tick de
        # déplacement à l'intérieur d'une même région), et seulement une
        # fois que l'on sait que le mouvement n'a pas été annulé ci-dessus.
        to_name = region_to.name if region_to is not None else None
        from_name = region_from.name if region_from is not None else None
        if to_name != from_name:
            if region_from is not None:
                self._run_region_commands(player, region_from.exit_commands)
            if region_to is not None:
                self._run_region_commands(player, region_to.entry_commands)

        self._sync_no_hunger(player, bool(region_to) and region_to.get_flag("no-hunger"))

    @event_handler
    def on_player_teleport(self, event: PlayerTeleportEvent) -> None:
        player = event.player
        if self._bypasses(player):
            return
        to = getattr(event, "to_location", None)
        if to is None:
            return
        dim = dimension_name(to.dimension)
        if self.region_manager.is_flag_active(dim, to.x, to.y, to.z, "use-enderpearl"):
            _cancel(event)
            return

        region_to = self.region_manager.get_active_region(dim, to.x, to.y, to.z)

        # PlayerTeleportEvent hérite de PlayerMoveEvent : from_location est
        # normalement toujours présent, mais on reste défensif au cas où.
        frm = getattr(event, "from_location", None)
        region_from = None
        if frm is not None:
            dim_from = dimension_name(frm.dimension)
            region_from = self.region_manager.get_active_region(dim_from, frm.x, frm.y, frm.z)

        to_name = region_to.name if region_to is not None else None
        from_name = region_from.name if region_from is not None else None
        if to_name != from_name:
            if region_from is not None:
                self._run_region_commands(player, region_from.exit_commands)
            if region_to is not None:
                self._run_region_commands(player, region_to.entry_commands)

        self._sync_no_hunger(player, bool(region_to) and region_to.get_flag("no-hunger"))

    # ------------------------------------------------------------------
    # Faim (flag "no-hunger" — appliqué par transition, voir _sync_no_hunger)
    # ------------------------------------------------------------------

    # Durée (en secondes) de l'effet de saturation appliqué à l'entrée dans
    # la région. Très longue ("infinie" en pratique, ~11.5 jours = max
    # autorisé par la commande /effect) : on ne rejoue la commande qu'au
    # moment d'un changement d'état (entrée/sortie/connexion/déconnexion),
    # jamais en boucle, pour ne pas spammer la console avec "Issued server
    # command" à chaque tick.
    NO_HUNGER_EFFECT_SECONDS = 1_000_000

    def _sync_no_hunger(self, player, active: bool) -> None:
        """Flag "no-hunger".

        LIMITATION (voir README) : l'API Endstone (v0.11.x) n'expose pas le
        niveau de faim du joueur (pas de `Player.food_level`), donc on ne
        peut pas le lire/fixer directement comme pour la santé (`Mob.health`).
        On contourne cette limite avec l'effet de statut vanilla "saturation"
        (sans particules), qui restaure la faim/saturation en continu tant
        qu'il est actif. Pour éviter de spammer la console (une commande =
        une ligne de log serveur), on ne (re)joue la commande QUE lors d'un
        changement d'état (entrée/sortie de région, connexion/déconnexion),
        jamais à intervalle régulier — voir appels dans on_player_move,
        on_player_teleport, on_player_join et on_player_quit.
        """
        was_active = player.id in self._no_hunger_active
        if active == was_active:
            return  # rien n'a changé : on ne rejoue pas de commande

        server = self.plugin.server
        sender = server.command_sender
        if active:
            server.dispatch_command(
                sender,
                f'effect "{player.name}" saturation {self.NO_HUNGER_EFFECT_SECONDS} 255 true',
            )
            self._no_hunger_active.add(player.id)
        else:
            server.dispatch_command(sender, f'effect "{player.name}" clear saturation')
            self._no_hunger_active.discard(player.id)

    @event_handler
    def on_player_join(self, event: PlayerJoinEvent) -> None:
        """Applique l'effet dès la connexion si le joueur apparaît déjà
        dans une région avec le flag "no-hunger" actif (ex: /rg entry
        désactivé et point de spawn situé dans une telle région)."""
        player = event.player
        if self._bypasses(player):
            return
        dim, x, y, z = self._player_pos(player)
        self._sync_no_hunger(player, self.region_manager.is_flag_active(dim, x, y, z, "no-hunger"))

        region = self.region_manager.get_active_region(dim, x, y, z)
        if region is not None:
            self._run_region_commands(player, region.entry_commands)

    @event_handler
    def on_player_quit(self, event: PlayerQuitEvent) -> None:
        """Nettoie le suivi interne ; l'effet vanilla expirera de lui-même
        (le joueur n'est plus connecté, inutile de dispatcher une commande)."""
        player = event.player
        self._no_hunger_active.discard(player.id)

    def clear_all_no_hunger(self) -> None:
        """Retire l'effet de tous les joueurs actuellement suivis. Appelé à
        la désactivation du plugin pour ne rien laisser en place."""
        if not self._no_hunger_active:
            return
        server = self.plugin.server
        sender = server.command_sender
        for player in server.online_players:
            if player.id in self._no_hunger_active:
                server.dispatch_command(sender, f'effect "{player.name}" clear saturation')
        self._no_hunger_active.clear()


# TODO fire-spread : si une future version d'Endstone expose un événement de
# propagation du feu (ex: BlockIgniteEvent / BlockBurnEvent), ajoutez ici :
#
# @event_handler
# def on_block_ignite(self, event: BlockIgniteEvent) -> None:
#     dim, x, y, z = block_position(event.block)
#     if self.region_manager.is_flag_active(dim, x, y, z, "fire-spread"):
#         _cancel(event)


# ============================================================================
# 8) FORMS — menus interactifs /rg menu
# ============================================================================

class RegionForms:
    def __init__(self, plugin) -> None:
        self.plugin = plugin
        self.region_manager = plugin.region_manager

    # ------------------------------------------------------------------
    # Menu principal
    # ------------------------------------------------------------------

    def open_main_menu(self, player) -> None:
        form = ActionForm(title="§6Régions", content="Que souhaitez-vous faire ?")
        form.add_button("§lMes Régions", on_click=self.open_my_regions)
        form.add_button("§lCréer une région", on_click=self.open_create_region)
        player.send_form(form)

    # ------------------------------------------------------------------
    # Mes Régions
    # ------------------------------------------------------------------

    def open_my_regions(self, player) -> None:
        dim = dimension_name(player.dimension)
        loc = player.location
        regions = self.region_manager.regions_at(dim, loc.x, loc.y, loc.z)

        form = ActionForm(
            title="§6Mes Régions",
            content="Régions à votre position actuelle :" if regions else "Aucune région à votre position.",
        )
        for r in sorted(regions, key=lambda r: -r.priority):
            form.add_button(f"{r.name} §8(prio {r.priority})", on_click=partial(self.open_region_config, region_name=r.name))
        form.add_button("§8« Retour", on_click=self.open_main_menu)
        player.send_form(form)

    # ------------------------------------------------------------------
    # Créer Région
    # ------------------------------------------------------------------

    def open_create_region(self, player) -> None:
        _dim, box = self.plugin.selections.get_selection(player)
        if box is None:
            notify(player, error(
                "Aucune sélection valide. Utilisez d'abord /rg set 1 et /rg set 2 en jeu, puis rouvrez le menu."
            ))
            return

        form = ModalForm(
            title="Créer une région",
            controls=[TextInput(label="Nom de la région", placeholder="ma_region")],
            submit_button="§aCréer",
            on_submit=self._on_create_region_submit,
            on_close=self.open_main_menu,
        )
        player.send_form(form)

    def _on_create_region_submit(self, player, json_str: str) -> None:
        name = self._first_value(json_str)
        if not name or not str(name).strip():
            notify(player, error("Le nom de la région ne peut pas être vide."))
            return
        name = str(name).strip()

        if self.region_manager.exists(name):
            notify(player, error(f"Une région nommée '{name}' existe déjà."))
            return

        sel_dim, sel_box = self.plugin.selections.get_selection(player)
        if sel_box is None:
            notify(player, error("La sélection a expiré. Refaites /rg set 1 et /rg set 2."))
            return

        region = Region(name=name, dimension=sel_dim, box=sel_box, priority=0, owner=player.name, flags={})
        self.region_manager.save_region(region)
        notify(player, success(f"Région '{name}' créée."))
        self.open_region_config(player, name)

    # ------------------------------------------------------------------
    # Configuration d'une région
    # ------------------------------------------------------------------

    def open_region_config(self, player, region_name: str) -> None:
        region = self.region_manager.get(region_name)
        if region is None:
            notify(player, error(f"La région '{region_name}' n'existe plus."))
            return

        form = ActionForm(
            title=f"§6{region.name}",
            content=(
                f"§8Dimension: §f{region.dimension}\n"
                f"§8Priorité: §f{region.priority}\n"
                f"§8Propriétaire: §f{region.owner or 'inconnu'}"
            ),
        )
        form.add_button("§eModifier les flags", on_click=partial(self.open_flags_form, region_name=region.name))
        form.add_button("§eModifier la priorité", on_click=partial(self.open_priority_form, region_name=region.name))
        form.add_button("§eCommandes", on_click=partial(self.open_commands_menu, region_name=region.name))
        form.add_divider()
        form.add_button("§aCopier la configuration", on_click=partial(self._on_copy, region_name=region.name))
        form.add_button("§aColler la configuration", on_click=partial(self._on_paste, region_name=region.name))
        form.add_button("§cSupprimer la région", on_click=partial(self._confirm_delete, region_name=region.name))
        form.add_divider()
        form.add_button("§8« Retour", on_click=self.open_my_regions)
        player.send_form(form)

    # ---- Flags (toggles) -------------------------------------------------

    def open_flags_form(self, player, region_name: str) -> None:
        region = self.region_manager.get(region_name)
        if region is None:
            notify(player, error(f"La région '{region_name}' n'existe plus."))
            return

        controls = []
        ordered_keys: list[str] = []
        # is_toggle[i] indique si controls[i] est un Toggle (True) ou un
        # Header purement décoratif (False). Le client Bedrock renvoie une
        # entrée pour CHAQUE contrôle du formulaire (y compris les Header,
        # avec la valeur `null`), donc on doit filtrer sur cette liste
        # avant de réassocier les valeurs reçues aux bons flags — sans
        # quoi les valeurs se décalent d'un cran à chaque Header et les
        # mauvais flags finissent modifiés ("les flags changent tout seuls").
        is_toggle: list[bool] = []
        for cat in categories():
            controls.append(Header(f"§l{cat}"))
            is_toggle.append(False)
            for fdef in flags_in_category(cat):
                controls.append(Toggle(label=fdef.label, default_value=region.get_flag(fdef.key)))
                is_toggle.append(True)
                ordered_keys.append(fdef.key)

        form = ModalForm(
            title=f"Flags - {region.name}",
            controls=controls,
            submit_button="§aSauvegarder",
            on_submit=partial(
                self._on_flags_submit,
                region_name=region_name,
                ordered_keys=ordered_keys,
                is_toggle=is_toggle,
            ),
            on_close=partial(self.open_region_config, region_name=region_name),
        )
        player.send_form(form)

    def _on_flags_submit(
        self,
        player,
        json_str: str,
        region_name: str,
        ordered_keys: list[str],
        is_toggle: list[bool],
    ) -> None:
        region = self.region_manager.get(region_name)
        if region is None:
            notify(player, error(f"La région '{region_name}' n'existe plus."))
            return

        try:
            values = json.loads(json_str)
        except (json.JSONDecodeError, TypeError):
            notify(player, error("Réponse de formulaire illisible."))
            return

        if not isinstance(values, list) or len(values) != len(is_toggle):
            self.plugin.logger.warning(f"Réponse ModalForm inattendue pour '{region_name}': {json_str}")
            notify(player, error("Réponse de formulaire inattendue (voir logs serveur)."))
            return

        # On ne garde que les valeurs correspondant à un vrai Toggle
        # (on ignore donc les entrées associées aux Header), ce qui
        # rétablit l'alignement correct avec ordered_keys.
        toggle_values = [v for v, is_tog in zip(values, is_toggle) if is_tog]

        if len(toggle_values) != len(ordered_keys):
            self.plugin.logger.warning(f"Réponse ModalForm inattendue pour '{region_name}': {json_str}")
            notify(player, error("Réponse de formulaire inattendue (voir logs serveur)."))
            return

        for key, value in zip(ordered_keys, toggle_values):
            region.set_flag(key, bool(value))

        self.region_manager.save_region(region)
        notify(player, success(f"Flags de '{region.name}' mis à jour."))
        self.open_region_config(player, region_name)

    # ---- Priorité ----------------------------------------------------

    def open_priority_form(self, player, region_name: str) -> None:
        region = self.region_manager.get(region_name)
        if region is None:
            notify(player, error(f"La région '{region_name}' n'existe plus."))
            return

        form = ModalForm(
            title=f"Priorité - {region.name}",
            controls=[TextInput(label="Priorité (entier)", default_value=str(region.priority))],
            submit_button="§aSauvegarder",
            on_submit=partial(self._on_priority_submit, region_name=region_name),
            on_close=partial(self.open_region_config, region_name=region_name),
        )
        player.send_form(form)

    def _on_priority_submit(self, player, json_str: str, region_name: str) -> None:
        raw = self._first_value(json_str)
        try:
            new_priority = int(str(raw).strip())
        except (TypeError, ValueError):
            notify(player, error("La priorité doit être un nombre entier."))
            return

        region = self.region_manager.get(region_name)
        if region is None:
            notify(player, error(f"La région '{region_name}' n'existe plus."))
            return

        region.priority = new_priority
        self.region_manager.save_region(region)
        notify(player, success(f"Priorité de '{region.name}' définie à {new_priority}."))
        self.open_region_config(player, region_name)

    # ---- Commandes (entrée / sortie) ------------------------------------
    #
    # Note d'implémentation : les formulaires Bedrock (ModalForm) n'ont
    # qu'un seul bouton de validation, il n'est donc pas possible d'avoir un
    # vrai bouton "+" DANS un ModalForm à côté d'un bouton "Sauvegarder". Le
    # menu "Commandes" est donc un ActionForm listant les commandes déjà
    # enregistrées (chacune cliquable pour être modifiée/supprimée), avec
    # deux boutons "+ Ajouter..." qui ouvrent un petit ModalForm dédié à
    # l'ajout d'une seule commande. C'est l'équivalent, en respectant les
    # contraintes de l'API de formulaires, du "bouton + qui fait apparaître
    # une case supplémentaire" demandé.

    MAX_COMMANDS_PER_TYPE = 20
    COMMAND_LABEL_MAX_LEN = 32

    def _short_command_label(self, cmd: str) -> str:
        cmd = cmd.strip()
        if len(cmd) <= self.COMMAND_LABEL_MAX_LEN:
            return cmd
        return cmd[: self.COMMAND_LABEL_MAX_LEN - 1] + "…"

    def open_commands_menu(self, player, region_name: str) -> None:
        region = self.region_manager.get(region_name)
        if region is None:
            notify(player, error(f"La région '{region_name}' n'existe plus."))
            return

        form = ActionForm(
            title=f"§6Commandes - {region.name}",
            content=(
                "§8Commandes exécutées automatiquement (en tant que console) "
                "à l'entrée/sortie de la région.\n"
                "§8Astuce : §f{player}§8 est remplacé par le nom du joueur. "
                "Inutile de mettre le « / » au début."
            ),
        )

        form.add_header("§l§2» Commandes d'entrée")
        if not region.entry_commands:
            form.add_label("§8Aucune commande d'entrée.")
        for i, cmd in enumerate(region.entry_commands):
            form.add_button(
                f"§a{self._short_command_label(cmd)}",
                on_click=partial(self._open_edit_command, region_name=region.name, kind="entry", index=i),
            )
        form.add_button(
            "§2+ Ajouter une commande d'entrée",
            on_click=partial(self._open_add_command, region_name=region.name, kind="entry"),
        )

        form.add_divider()

        form.add_header("§l§4» Commandes de sortie")
        if not region.exit_commands:
            form.add_label("§8Aucune commande de sortie.")
        for i, cmd in enumerate(region.exit_commands):
            form.add_button(
                f"§c{self._short_command_label(cmd)}",
                on_click=partial(self._open_edit_command, region_name=region.name, kind="exit", index=i),
            )
        form.add_button(
            "§4+ Ajouter une commande de sortie",
            on_click=partial(self._open_add_command, region_name=region.name, kind="exit"),
        )

        form.add_divider()
        form.add_button("§8« Retour", on_click=partial(self.open_region_config, region_name=region.name))
        player.send_form(form)

    def _open_add_command(self, player, region_name: str, kind: str) -> None:
        region = self.region_manager.get(region_name)
        if region is None:
            notify(player, error(f"La région '{region_name}' n'existe plus."))
            return

        target = region.entry_commands if kind == "entry" else region.exit_commands
        if len(target) >= self.MAX_COMMANDS_PER_TYPE:
            notify(player, error(f"Limite de {self.MAX_COMMANDS_PER_TYPE} commandes atteinte pour ce type."))
            self.open_commands_menu(player, region_name)
            return

        label = "d'entrée" if kind == "entry" else "de sortie"
        form = ModalForm(
            title=f"Ajouter une commande {label}",
            controls=[
                TextInput(
                    label=f"Nouvelle commande {label}",
                    placeholder="say Bienvenue {player} !",
                )
            ],
            submit_button="§aAjouter",
            on_submit=partial(self._on_add_command_submit, region_name=region_name, kind=kind),
            on_close=partial(self.open_commands_menu, region_name=region_name),
        )
        player.send_form(form)

    def _on_add_command_submit(self, player, json_str: str, region_name: str, kind: str) -> None:
        region = self.region_manager.get(region_name)
        if region is None:
            notify(player, error(f"La région '{region_name}' n'existe plus."))
            return

        raw = self._first_value(json_str)
        cmd = str(raw).strip() if raw is not None else ""
        if not cmd:
            notify(player, error("La commande ne peut pas être vide."))
            self.open_commands_menu(player, region_name)
            return

        target = region.entry_commands if kind == "entry" else region.exit_commands
        if len(target) >= self.MAX_COMMANDS_PER_TYPE:
            notify(player, error(f"Limite de {self.MAX_COMMANDS_PER_TYPE} commandes atteinte pour ce type."))
            self.open_commands_menu(player, region_name)
            return

        target.append(cmd)
        self.region_manager.save_region(region)
        notify(player, success("Commande ajoutée."))
        self.open_commands_menu(player, region_name)

    def _open_edit_command(self, player, region_name: str, kind: str, index: int) -> None:
        region = self.region_manager.get(region_name)
        if region is None:
            notify(player, error(f"La région '{region_name}' n'existe plus."))
            return

        target = region.entry_commands if kind == "entry" else region.exit_commands
        if index < 0 or index >= len(target):
            notify(player, error("Cette commande n'existe plus."))
            self.open_commands_menu(player, region_name)
            return

        label = "d'entrée" if kind == "entry" else "de sortie"
        form = ModalForm(
            title=f"Commande {label} #{index + 1}",
            controls=[
                TextInput(label=f"Commande {label}", default_value=target[index]),
                Toggle(label="§cSupprimer cette commande", default_value=False),
            ],
            submit_button="§aSauvegarder",
            on_submit=partial(self._on_edit_command_submit, region_name=region_name, kind=kind, index=index),
            on_close=partial(self.open_commands_menu, region_name=region_name),
        )
        player.send_form(form)

    def _on_edit_command_submit(
        self, player, json_str: str, region_name: str, kind: str, index: int
    ) -> None:
        region = self.region_manager.get(region_name)
        if region is None:
            notify(player, error(f"La région '{region_name}' n'existe plus."))
            return

        target = region.entry_commands if kind == "entry" else region.exit_commands
        if index < 0 or index >= len(target):
            notify(player, error("Cette commande n'existe plus."))
            self.open_commands_menu(player, region_name)
            return

        try:
            values = json.loads(json_str)
        except (json.JSONDecodeError, TypeError):
            notify(player, error("Réponse de formulaire illisible."))
            return
        if not isinstance(values, list) or len(values) != 2:
            self.plugin.logger.warning(f"Réponse ModalForm inattendue (commande) pour '{region_name}': {json_str}")
            notify(player, error("Réponse de formulaire inattendue (voir logs serveur)."))
            return

        new_text, delete = values
        if delete:
            target.pop(index)
            self.region_manager.save_region(region)
            notify(player, success("Commande supprimée."))
            self.open_commands_menu(player, region_name)
            return

        new_text = str(new_text).strip() if new_text is not None else ""
        if not new_text:
            notify(player, error("La commande ne peut pas être vide (cochez « Supprimer » pour la retirer)."))
            self.open_commands_menu(player, region_name)
            return

        target[index] = new_text
        self.region_manager.save_region(region)
        notify(player, success("Commande mise à jour."))
        self.open_commands_menu(player, region_name)

    # ---- Copy / Paste / Delete -----------------------------------------

    def _on_copy(self, player, region_name: str) -> None:
        region = self.region_manager.get(region_name)
        if region is None:
            notify(player, error(f"La région '{region_name}' n'existe plus."))
            return
        self.plugin.selections.copy_config(player, region.priority, region.flags)
        notify(player, success(f"Configuration de '{region.name}' copiée dans le presse-papier."))
        self.open_region_config(player, region_name)

    def _on_paste(self, player, region_name: str) -> None:
        region = self.region_manager.get(region_name)
        if region is None:
            notify(player, error(f"La région '{region_name}' n'existe plus."))
            return
        clip = self.plugin.selections.get_clipboard(player)
        if clip is None:
            notify(player, error("Votre presse-papier est vide (utilisez d'abord Copier)."))
            return
        region.priority = clip["priority"]
        region.flags = dict(clip["flags"])
        self.region_manager.save_region(region)
        notify(player, success(f"Configuration collée sur '{region.name}'."))
        self.open_region_config(player, region_name)

    def _confirm_delete(self, player, region_name: str) -> None:
        form = MessageForm(
            title="Confirmation",
            content=f"Supprimer définitivement la région '{region_name}' ?\nCette action est irréversible.",
            button1="§cSupprimer",
            button2="§8Annuler",
            on_submit=partial(self._on_delete_submit, region_name=region_name),
        )
        player.send_form(form)

    def _on_delete_submit(self, player, index: int, region_name: str) -> None:
        if index == 0:
            if self.region_manager.delete(region_name):
                notify(player, success(f"Région '{region_name}' supprimée."))
            else:
                notify(player, error(f"La région '{region_name}' n'existe plus."))
            self.open_main_menu(player)
        else:
            self.open_region_config(player, region_name)

    # ------------------------------------------------------------------

    @staticmethod
    def _first_value(json_str: str):
        try:
            values = json.loads(json_str)
        except (json.JSONDecodeError, TypeError):
            return json_str
        if isinstance(values, list):
            return values[0] if values else None
        return values


# ============================================================================
# 9) PLUGIN — classe principale RegionsPlugin
# ============================================================================

class RegionsPlugin(Plugin):
    api_version = "0.11"  # ajustez si votre version d'Endstone diffère (pip show endstone)

    name = "Regions"
    version = "0.1.0"
    description = "Plugin de gestion de régions/zones (type WorldGuard) pour Endstone."

    commands = {
        "rg": {
            "description": "Gestion des régions (zones protégées).",
            "usages": ["/rg [args: message]"],
            "aliases": ["region", "regions"],
            # IMPORTANT : sans "permissions" explicite, Endstone ne
            # réserve PAS automatiquement la commande aux opérateurs.
            # On lie donc explicitement /rg à la permission "regions.command"
            # (default: op) définie ci-dessous.
            "permissions": ["regions.command"],
        }
    }

    permissions = {
        "regions.bypass": {
            "description": "Permet de contourner toutes les restrictions imposées par les régions.",
            "default": "op",
        },
        "regions.command": {
            "description": "Permet d'utiliser la commande /rg (gestion des régions).",
            "default": "op",
        },
    }

    def on_load(self) -> None:
        self.logger.info("Régions : chargement du plugin...")

    def on_enable(self) -> None:
        self.storage = RegionStorage(str(self.data_folder))
        self.region_manager = RegionManager(self.storage)
        self.selections = SelectionManager()
        self.command_handler = RegionCommandHandler(self)
        self.forms = RegionForms(self)

        self.listener = RegionListener(self)
        self.register_events(self.listener)

        self.logger.info(
            f"Régions activé ({len(self.region_manager.all())} région(s) chargée(s))."
        )

    def on_disable(self) -> None:
        listener = getattr(self, "listener", None)
        if listener is not None:
            listener.clear_all_no_hunger()
            listener.cancel_death_drop_sweeper()

        region_manager = getattr(self, "region_manager", None)
        if region_manager is not None:
            try:
                region_manager.save()
            except OSError as exc:
                self.logger.warning(
                    f"Impossible de sauvegarder regions.json lors de la désactivation : {exc}"
                )
        self.logger.info("Régions désactivé.")

    def on_command(self, sender: CommandSender, command: Command, args: list[str]) -> bool:
        return self.command_handler.handle(sender, command, args)
