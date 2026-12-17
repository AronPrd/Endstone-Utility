"""
Warps - un plugin Endstone pour Minecraft Bedrock.

Fonctionnalites :
    /warp                                    -> ouvre le menu (GUI) des warps
    /warp add <nom> [op_only]                -> cree un warp a la position actuelle du joueur
    /warp add <nom> <x> <y> <z> [op_only]    -> cree un warp a une position donnee
                                                 (supporte les coordonnees relatives ~ ~ ~)
    /warp delete <nom>   (alias: del, remove) -> supprime un warp
    /warp list                               -> liste les warps visibles par l'expediteur
    /warp tp <nom>       (alias: goto)        -> se teleporte directement vers un warp

Le menu (/warp) affiche la liste des warps :
    - un clic d'un joueur simple le teleporte directement au warp
    - un clic d'un OP ouvre un sous-menu permettant de se teleporter, de renommer le warp,
      de modifier ses coordonnees, de modifier sa visibilite (OP uniquement ou public) ou
      de le supprimer.
    - un bouton "Creer un warp ici" est propose aux joueurs disposant de la permission
      de creation (OP par defaut).

Notes d'implementation (pour le developpeur qui reprend ce plugin) :
    - Les warps sont persistes en JSON dans le dossier de donnees du plugin
      (<data_folder>/warps.json), reecrit a chaque modification.
    - Le parametre de commande integre "pos" (type Bedrock natif) est utilise pour
      supporter la notation relative "~ ~ ~". Comme la representation exacte renvoyee
      dans `args` (une seule chaine "x y z" ou plusieurs tokens separes) n'est pas
      garantie selon la version d'Endstone installee, `_parse_coords_and_flag` gere
      les deux cas de maniere defensive. Si votre version d'Endstone se comporte
      differemment, c'est le seul endroit a ajuster.
    - Les imports de `endstone.form` / `endstone.level` sont entoures d'un fallback
      vers le paquet racine `endstone` au cas ou votre version installee re-exporte
      ces classes differemment.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from endstone.command import Command, CommandSender
from endstone.plugin import Plugin
from endstone import ColorFormat, Player

try:
    from endstone.level import Location
except ImportError:  # pragma: no cover - fallback selon la version d'Endstone installee
    from endstone import Location  # type: ignore

try:
    from endstone.form import ActionForm, ModalForm, TextInput, Toggle
except ImportError:  # pragma: no cover - fallback selon la version d'Endstone installee
    from endstone import ActionForm, ModalForm, TextInput, Toggle  # type: ignore


WARP_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_\-]{1,32}$")


class WarpsPlugin(Plugin):
    api_version = "0.10"

    commands = {
        "warp": {
            "description": "Gere et utilise les warps du serveur.",
            "usages": [
                "/warp",
                "/warp (add)<action: WarpAction> <name: str> [is_op_only: bool]",
                "/warp (add)<action: WarpAction> <name: str> <pos: pos> [is_op_only: bool]",
                "/warp (delete|del|remove)<action: WarpAction> <name: str>",
                "/warp (list)<action: WarpAction>",
                "/warp (tp|goto)<action: WarpAction> <name: str>",
            ],
            "aliases": ["warps"],
            "permissions": ["warps.command.warp"],
        }
    }

    permissions = {
        "warps.command.warp": {
            "description": "Autorise l'utilisation de /warp (menu, liste, teleportation).",
            "default": True,
        },
        "warps.command.add": {
            "description": "Autorise la creation d'un warp.",
            "default": "op",
        },
        "warps.command.delete": {
            "description": "Autorise la suppression d'un warp.",
            "default": "op",
        },
        "warps.command.edit": {
            "description": "Autorise la modification d'un warp existant (nom, coordonnees, visibilite).",
            "default": "op",
        },
        "warps.bypass_visibility": {
            "description": "Autorise a voir et a se teleporter vers les warps reserves aux OP.",
            "default": "op",
        },
    }

    def on_load(self) -> None:
        self.logger.info("Warps: chargement du plugin...")

    def on_enable(self) -> None:
        self._warps: Dict[str, Dict[str, Any]] = {}
        self._data_file = Path(self.data_folder) / "warps.json"
        self._load_warps()
        self.logger.info(f"Warps: {len(self._warps)} warp(s) charge(s).")

    def on_disable(self) -> None:
        self._save_warps()

    # ------------------------------------------------------------------
    # Persistance
    # ------------------------------------------------------------------

    def _load_warps(self) -> None:
        if not self._data_file.exists():
            self._warps = {}
            return
        try:
            with self._data_file.open("r", encoding="utf-8") as f:
                self._warps = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            self.logger.warning(f"Warps: impossible de lire warps.json ({exc}). Un fichier vide sera utilise.")
            self._warps = {}

    def _save_warps(self) -> None:
        try:
            self._data_file.parent.mkdir(parents=True, exist_ok=True)
            with self._data_file.open("w", encoding="utf-8") as f:
                json.dump(self._warps, f, indent=2, ensure_ascii=False)
        except OSError as exc:
            self.logger.error(f"Warps: impossible d'enregistrer warps.json ({exc}).")

    # ------------------------------------------------------------------
    # Utilitaires
    # ------------------------------------------------------------------

    @staticmethod
    def _is_valid_name(name: str) -> bool:
        return bool(WARP_NAME_PATTERN.fullmatch(name))

    def _visible_warps(self, sender: CommandSender) -> List[Dict[str, Any]]:
        can_see_hidden = sender.has_permission("warps.bypass_visibility")
        warps = [
            w for w in self._warps.values()
            if can_see_hidden or not w.get("op_only", False)
        ]
        return sorted(warps, key=lambda w: w["name"].lower())

    def _create_warp(
        self,
        name: str,
        x: float,
        y: float,
        z: float,
        yaw: float,
        pitch: float,
        dimension_name: str,
        op_only: bool,
    ) -> None:
        key = name.lower()
        self._warps[key] = {
            "name": name,
            "x": x,
            "y": y,
            "z": z,
            "yaw": yaw,
            "pitch": pitch,
            "dimension": dimension_name,
            "op_only": op_only,
        }
        self._save_warps()

    def _teleport_player_to_warp(self, player: Player, warp: Dict[str, Any]) -> bool:
        dimension = None
        try:
            dimension = player.level.get_dimension(warp["dimension"])
        except Exception:  # noqa: BLE001 - defensif, on retombe sur la dimension actuelle
            dimension = None
        if dimension is None:
            dimension = player.location.dimension
            player.send_message(
                f"{ColorFormat.YELLOW}Dimension du warp introuvable, teleportation dans votre dimension actuelle."
            )
        location = Location(
            dimension,
            warp["x"],
            warp["y"],
            warp["z"],
            warp.get("pitch", 0.0),
            warp.get("yaw", 0.0),
        )
        player.teleport(location)
        return True

    # ------------------------------------------------------------------
    # Dispatch des commandes
    # ------------------------------------------------------------------

    def on_command(self, sender: CommandSender, command: Command, args: List[str]) -> bool:
        if command.name != "warp":
            return False

        if not args:
            return self._handle_open(sender)

        action = args[0].lower()
        rest = args[1:]

        if action == "add":
            return self._handle_add(sender, rest)
        if action in ("delete", "del", "remove"):
            return self._handle_delete(sender, rest)
        if action == "list":
            return self._handle_list(sender)
        if action in ("tp", "goto"):
            return self._handle_tp(sender, rest)

        sender.send_message(
            f"{ColorFormat.RED}Sous-commande inconnue '{args[0]}'. "
            f"Utilisez /warp, /warp add, /warp delete, /warp list ou /warp tp."
        )
        return True

    # ------------------------------------------------------------------
    # /warp
    # ------------------------------------------------------------------

    def _handle_open(self, sender: CommandSender) -> bool:
        if not isinstance(sender, Player):
            self._handle_list(sender)
            sender.send_message(
                f"{ColorFormat.DARK_GRAY}Le menu graphique n'est disponible qu'en jeu. "
                f"Utilisez /warp add|delete|list|tp."
            )
            return True
        self._show_warp_list_form(sender)
        return True

    # ------------------------------------------------------------------
    # /warp add
    # ------------------------------------------------------------------

    def _handle_add(self, sender: CommandSender, rest: List[str]) -> bool:
        if not sender.has_permission("warps.command.add"):
            sender.send_message(f"{ColorFormat.RED}Vous n'avez pas la permission de creer un warp.")
            return True
        if not isinstance(sender, Player):
            sender.send_message(f"{ColorFormat.RED}Cette commande doit etre executee par un joueur en jeu.")
            return True
        if not rest:
            sender.send_message(f"{ColorFormat.RED}Utilisation: /warp add <nom> [x y z] [true|false]")
            return True

        name = rest[0]
        if not self._is_valid_name(name):
            sender.send_message(
                f"{ColorFormat.RED}Nom de warp invalide. Utilisez uniquement lettres, chiffres, '_' et '-' (1-32 caracteres)."
            )
            return True

        key = name.lower()
        if key in self._warps:
            sender.send_message(f"{ColorFormat.RED}Un warp nomme '{name}' existe deja.")
            return True

        parsed = self._parse_coords_and_flag(sender, rest[1:])
        if parsed is None:
            sender.send_message(
                f"{ColorFormat.RED}Coordonnees invalides. Utilisation: /warp add {name} [x y z] [true|false]"
            )
            return True
        x, y, z, dimension_name, yaw, pitch, is_op_only = parsed

        self._create_warp(name, x, y, z, yaw, pitch, dimension_name, is_op_only)
        visibility = "reserve aux OP" if is_op_only else "public"
        sender.send_message(f"{ColorFormat.GREEN}Warp '{name}' cree ({visibility}).")
        return True

    def _parse_coords_and_flag(self, player: Player, remaining: List[str]):
        """Retourne (x, y, z, dimension_name, yaw, pitch, is_op_only) ou None si invalide.

        Gere de maniere defensive les deux representations possibles du parametre
        de type "pos" cote Endstone : une seule chaine "x y z" ou trois tokens separes.
        """
        loc = player.location
        tokens = list(remaining)

        is_op_only = False
        if tokens and tokens[-1].lower() in ("true", "false"):
            is_op_only = tokens[-1].lower() == "true"
            tokens = tokens[:-1]

        if not tokens:
            # Pas de coordonnees fournies -> position actuelle du joueur
            return loc.x, loc.y, loc.z, loc.dimension.name, loc.yaw, loc.pitch, is_op_only

        coords_str = " ".join(tokens)
        parts = coords_str.split()
        if len(parts) != 3:
            return None
        try:
            x, y, z = (float(p) for p in parts)
        except ValueError:
            return None

        return x, y, z, loc.dimension.name, loc.yaw, loc.pitch, is_op_only

    # ------------------------------------------------------------------
    # /warp delete
    # ------------------------------------------------------------------

    def _handle_delete(self, sender: CommandSender, rest: List[str]) -> bool:
        if not sender.has_permission("warps.command.delete"):
            sender.send_message(f"{ColorFormat.RED}Vous n'avez pas la permission de supprimer un warp.")
            return True
        if not rest:
            sender.send_message(f"{ColorFormat.RED}Utilisation: /warp delete <nom>")
            return True

        key = rest[0].lower()
        warp = self._warps.get(key)
        if warp is None:
            sender.send_message(f"{ColorFormat.RED}Aucun warp nomme '{rest[0]}'.")
            return True

        del self._warps[key]
        self._save_warps()
        sender.send_message(f"{ColorFormat.GREEN}Warp '{warp['name']}' supprime.")
        return True

    # ------------------------------------------------------------------
    # /warp list
    # ------------------------------------------------------------------

    def _handle_list(self, sender: CommandSender) -> bool:
        visible = self._visible_warps(sender)
        if not visible:
            sender.send_message(f"{ColorFormat.DARK_GRAY}Aucun warp disponible.")
            return True

        sender.send_message(f"{ColorFormat.GOLD}Warps disponibles ({len(visible)}) :")
        for warp in visible:
            tag = f" {ColorFormat.DARK_GRAY}[OP]{ColorFormat.RESET}" if warp.get("op_only") else ""
            sender.send_message(f"{ColorFormat.YELLOW} - {warp['name']}{tag}")
        return True

    # ------------------------------------------------------------------
    # /warp tp
    # ------------------------------------------------------------------

    def _handle_tp(self, sender: CommandSender, rest: List[str]) -> bool:
        if not isinstance(sender, Player):
            sender.send_message(f"{ColorFormat.RED}Cette commande doit etre executee par un joueur en jeu.")
            return True
        if not rest:
            sender.send_message(f"{ColorFormat.RED}Utilisation: /warp tp <nom>")
            return True

        key = rest[0].lower()
        warp = self._warps.get(key)
        if warp is None or (warp.get("op_only") and not sender.has_permission("warps.bypass_visibility")):
            sender.send_message(f"{ColorFormat.RED}Aucun warp nomme '{rest[0]}'.")
            return True

        self._teleport_player_to_warp(sender, warp)
        sender.send_message(f"{ColorFormat.GREEN}Teleportation vers '{warp['name']}'.")
        return True

    # ------------------------------------------------------------------
    # Menu principal (GUI)
    # ------------------------------------------------------------------

    def _is_admin(self, player: Player) -> bool:
        return (
            player.has_permission("warps.command.edit")
            or player.has_permission("warps.command.delete")
            or player.has_permission("warps.command.add")
        )

    def _show_warp_list_form(self, player: Player) -> None:
        visible = self._visible_warps(player)
        is_admin = self._is_admin(player)

        content = "Selectionnez un warp pour vous y teleporter."
        if is_admin:
            content += "\nEn tant qu'OP, un clic ouvre aussi les options de gestion."

        form = ActionForm(
            title="Warps",
            content=content,
            on_submit=lambda p, idx: None,
            on_close=lambda p: None,
        )

        if not visible:
            form.add_button(f"{ColorFormat.DARK_GRAY}Aucun warp disponible")

        for warp in visible:
            label = warp["name"]
            if warp.get("op_only"):
                label += f" {ColorFormat.DARK_GRAY}[OP]"
            form.add_button(label, on_click=self._make_warp_click_handler(warp["name"].lower(), is_admin))

        if player.has_permission("warps.command.add"):
            form.add_button(f"{ColorFormat.GREEN}+ Creer un warp ici", on_click=self._show_create_warp_form)

        player.send_form(form)

    def _make_warp_click_handler(self, key: str, is_admin: bool):
        def handler(player: Player) -> None:
            warp = self._warps.get(key)
            if warp is None:
                player.send_message(f"{ColorFormat.RED}Ce warp n'existe plus.")
                return
            if is_admin:
                self._show_warp_admin_form(player, key)
            else:
                self._teleport_player_to_warp(player, warp)
                player.send_message(f"{ColorFormat.GREEN}Teleportation vers '{warp['name']}'.")

        return handler

    # ------------------------------------------------------------------
    # Sous-menu d'administration d'un warp
    # ------------------------------------------------------------------

    def _show_warp_admin_form(self, player: Player, key: str) -> None:
        warp = self._warps.get(key)
        if warp is None:
            player.send_message(f"{ColorFormat.RED}Ce warp n'existe plus.")
            self._show_warp_list_form(player)
            return

        access = "OP uniquement" if warp.get("op_only") else "Tout le monde"
        content = (
            f"Coordonnees : {warp['x']:.1f}, {warp['y']:.1f}, {warp['z']:.1f}\n"
            f"Dimension : {warp['dimension']}\n"
            f"Acces : {access}"
        )

        form = ActionForm(
            title=f"Warp: {warp['name']}",
            content=content,
            on_submit=lambda p, idx: None,
            on_close=lambda p: None,
        )

        form.add_button("Se teleporter", on_click=lambda p: self._admin_teleport(p, key))

        if player.has_permission("warps.command.edit"):
            form.add_button("Modifier le nom", on_click=lambda p: self._show_rename_form(p, key))
            form.add_button("Modifier la coordonnee", on_click=lambda p: self._show_recoord_form(p, key))
            form.add_button("Modifier l'accessibilite", on_click=lambda p: self._show_visibility_form(p, key))

        if player.has_permission("warps.command.delete"):
            form.add_button(f"{ColorFormat.RED}Supprimer", on_click=lambda p: self._show_confirm_delete_form(p, key))

        form.add_button(f"{ColorFormat.DARK_GRAY}<- Retour", on_click=lambda p: self._show_warp_list_form(p))

        player.send_form(form)

    def _admin_teleport(self, player: Player, key: str) -> None:
        warp = self._warps.get(key)
        if warp is None:
            player.send_message(f"{ColorFormat.RED}Ce warp n'existe plus.")
            return
        self._teleport_player_to_warp(player, warp)
        player.send_message(f"{ColorFormat.GREEN}Teleportation vers '{warp['name']}'.")

    # ------------------------------------------------------------------
    # Creation d'un warp (menu)
    # ------------------------------------------------------------------

    def _show_create_warp_form(self, player: Player) -> None:
        form = ModalForm(
            title="Creer un warp",
            controls=[
                TextInput(label="Nom du warp", placeholder="ex: spawn"),
                Toggle(label="Reserve aux OP uniquement", default_value=False),
            ],
            submit_button="Creer",
            on_submit=self._handle_create_submit,
            on_close=lambda p: self._show_warp_list_form(p),
        )
        player.send_form(form)

    def _handle_create_submit(self, player: Player, json_str: str) -> None:
        try:
            data = json.loads(json_str)
            name = str(data[0]).strip()
            op_only = bool(data[1])
        except (ValueError, IndexError, json.JSONDecodeError):
            player.send_message(f"{ColorFormat.RED}Reponse du formulaire invalide.")
            return

        if not player.has_permission("warps.command.add"):
            player.send_message(f"{ColorFormat.RED}Vous n'avez pas la permission de creer un warp.")
            return

        if not self._is_valid_name(name):
            player.send_message(
                f"{ColorFormat.RED}Nom de warp invalide. Utilisez uniquement lettres, chiffres, '_' et '-' (1-32 caracteres)."
            )
            self._show_warp_list_form(player)
            return

        key = name.lower()
        if key in self._warps:
            player.send_message(f"{ColorFormat.RED}Un warp nomme '{name}' existe deja.")
            self._show_warp_list_form(player)
            return

        loc = player.location
        self._create_warp(name, loc.x, loc.y, loc.z, loc.yaw, loc.pitch, loc.dimension.name, op_only)
        player.send_message(f"{ColorFormat.GREEN}Warp '{name}' cree a votre position actuelle.")
        self._show_warp_list_form(player)

    # ------------------------------------------------------------------
    # Renommage (menu)
    # ------------------------------------------------------------------

    def _show_rename_form(self, player: Player, key: str) -> None:
        warp = self._warps.get(key)
        if warp is None:
            player.send_message(f"{ColorFormat.RED}Ce warp n'existe plus.")
            self._show_warp_list_form(player)
            return

        form = ModalForm(
            title="Modifier le nom",
            controls=[TextInput(label="Nouveau nom", default_value=warp["name"])],
            submit_button="Valider",
            on_submit=lambda p, js: self._handle_rename_submit(p, key, js),
            on_close=lambda p: self._show_warp_admin_form(p, key),
        )
        player.send_form(form)

    def _handle_rename_submit(self, player: Player, key: str, json_str: str) -> None:
        warp = self._warps.get(key)
        if warp is None:
            player.send_message(f"{ColorFormat.RED}Ce warp n'existe plus.")
            self._show_warp_list_form(player)
            return

        try:
            data = json.loads(json_str)
            new_name = str(data[0]).strip()
        except (IndexError, json.JSONDecodeError):
            player.send_message(f"{ColorFormat.RED}Reponse du formulaire invalide.")
            self._show_warp_admin_form(player, key)
            return

        if not self._is_valid_name(new_name):
            player.send_message(
                f"{ColorFormat.RED}Nom de warp invalide. Utilisez uniquement lettres, chiffres, '_' et '-' (1-32 caracteres)."
            )
            self._show_warp_admin_form(player, key)
            return

        new_key = new_name.lower()
        if new_key != key and new_key in self._warps:
            player.send_message(f"{ColorFormat.RED}Un warp nomme '{new_name}' existe deja.")
            self._show_warp_admin_form(player, key)
            return

        del self._warps[key]
        warp["name"] = new_name
        self._warps[new_key] = warp
        self._save_warps()
        player.send_message(f"{ColorFormat.GREEN}Warp renomme en '{new_name}'.")
        self._show_warp_admin_form(player, new_key)

    # ------------------------------------------------------------------
    # Modification des coordonnees (menu)
    # ------------------------------------------------------------------

    def _show_recoord_form(self, player: Player, key: str) -> None:
        warp = self._warps.get(key)
        if warp is None:
            player.send_message(f"{ColorFormat.RED}Ce warp n'existe plus.")
            self._show_warp_list_form(player)
            return

        form = ModalForm(
            title="Modifier la coordonnee",
            controls=[
                Toggle(label="Utiliser ma position actuelle", default_value=False),
                TextInput(label="X", default_value=str(warp["x"])),
                TextInput(label="Y", default_value=str(warp["y"])),
                TextInput(label="Z", default_value=str(warp["z"])),
            ],
            submit_button="Valider",
            on_submit=lambda p, js: self._handle_recoord_submit(p, key, js),
            on_close=lambda p: self._show_warp_admin_form(p, key),
        )
        player.send_form(form)

    def _handle_recoord_submit(self, player: Player, key: str, json_str: str) -> None:
        warp = self._warps.get(key)
        if warp is None:
            player.send_message(f"{ColorFormat.RED}Ce warp n'existe plus.")
            self._show_warp_list_form(player)
            return

        try:
            data = json.loads(json_str)
            use_current = bool(data[0])
            if use_current:
                loc = player.location
                x, y, z = loc.x, loc.y, loc.z
                dimension_name = loc.dimension.name
                yaw, pitch = loc.yaw, loc.pitch
            else:
                x = float(data[1])
                y = float(data[2])
                z = float(data[3])
                dimension_name = warp["dimension"]
                yaw = warp.get("yaw", 0.0)
                pitch = warp.get("pitch", 0.0)
        except (ValueError, IndexError, json.JSONDecodeError):
            player.send_message(f"{ColorFormat.RED}Coordonnees invalides.")
            self._show_warp_admin_form(player, key)
            return

        warp.update({"x": x, "y": y, "z": z, "dimension": dimension_name, "yaw": yaw, "pitch": pitch})
        self._save_warps()
        player.send_message(f"{ColorFormat.GREEN}Coordonnees du warp '{warp['name']}' mises a jour.")
        self._show_warp_admin_form(player, key)

    # ------------------------------------------------------------------
    # Modification de la visibilite (menu)
    # ------------------------------------------------------------------

    def _show_visibility_form(self, player: Player, key: str) -> None:
        warp = self._warps.get(key)
        if warp is None:
            player.send_message(f"{ColorFormat.RED}Ce warp n'existe plus.")
            self._show_warp_list_form(player)
            return

        form = ModalForm(
            title="Modifier l'accessibilite",
            controls=[Toggle(label="Reserve aux OP uniquement", default_value=bool(warp.get("op_only", False)))],
            submit_button="Valider",
            on_submit=lambda p, js: self._handle_visibility_submit(p, key, js),
            on_close=lambda p: self._show_warp_admin_form(p, key),
        )
        player.send_form(form)

    def _handle_visibility_submit(self, player: Player, key: str, json_str: str) -> None:
        warp = self._warps.get(key)
        if warp is None:
            player.send_message(f"{ColorFormat.RED}Ce warp n'existe plus.")
            self._show_warp_list_form(player)
            return

        try:
            data = json.loads(json_str)
            op_only = bool(data[0])
        except (IndexError, json.JSONDecodeError):
            player.send_message(f"{ColorFormat.RED}Reponse du formulaire invalide.")
            self._show_warp_admin_form(player, key)
            return

        warp["op_only"] = op_only
        self._save_warps()
        visibility = "reserve aux OP" if op_only else "public"
        player.send_message(f"{ColorFormat.GREEN}Warp '{warp['name']}' desormais {visibility}.")
        self._show_warp_admin_form(player, key)

    # ------------------------------------------------------------------
    # Suppression (menu)
    # ------------------------------------------------------------------

    def _show_confirm_delete_form(self, player: Player, key: str) -> None:
        warp = self._warps.get(key)
        if warp is None:
            player.send_message(f"{ColorFormat.RED}Ce warp n'existe plus.")
            self._show_warp_list_form(player)
            return

        form = ActionForm(
            title="Confirmer la suppression",
            content=f"Supprimer le warp '{warp['name']}' ? Cette action est irreversible.",
            on_submit=lambda p, idx: None,
            on_close=lambda p: self._show_warp_admin_form(p, key),
        )
        form.add_button(f"{ColorFormat.RED}Oui, supprimer", on_click=lambda p: self._confirm_delete(p, key))
        form.add_button("Annuler", on_click=lambda p: self._show_warp_admin_form(p, key))
        player.send_form(form)

    def _confirm_delete(self, player: Player, key: str) -> None:
        warp = self._warps.pop(key, None)
        if warp is None:
            player.send_message(f"{ColorFormat.RED}Ce warp n'existe plus.")
            self._show_warp_list_form(player)
            return
        self._save_warps()
        player.send_message(f"{ColorFormat.GREEN}Warp '{warp['name']}' supprime.")
        self._show_warp_list_form(player)
