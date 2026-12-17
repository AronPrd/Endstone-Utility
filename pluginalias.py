import json
import os
import random
import re
import time
from datetime import datetime

from endstone import Player
from endstone.command import Command, CommandSender
from endstone.event import PlayerCommandEvent, ServerCommandEvent, PlayerInteractEvent, BlockBreakEvent, PlayerChatEvent, event_handler
from endstone.inventory import ItemStack
from endstone.plugin import Plugin
from endstone.scoreboard import Criteria

class OmniAliasPlugin(Plugin):
    name = "OmniAlias"
    version = "4.3.0"
    
    api_version = "0.11"
    
    commands = {
        "sa": {
            "description": "Gestion des alias de commandes (SimpleAlias).",
            "usages": [
                "/sa (list|create|delete|rename|info|setting)<action: SAAction> [name: str] [content: message]"
            ],
            "permissions": ["omnialias.command.sa"],
        },
        "svs": {
            "description": "Gestion des panneaux interactifs SVS.",
            "usages": [
                "/svs [action: str] [args: message]"
            ],
            "permissions": ["omnialias.command.svs"],
        },
        "js": {
            "description": "Message général dans le tchat.",
            "usages": ["/js <message: message>"],
            "permissions": ["omnialias.command.js"],
        },
        "jp": {
            "description": "Message direct à une personne.",
            "usages": ["/jp <player: target> <message: message>"],
            "permissions": ["omnialias.command.jp"],
        },
        "jg": {
            "description": "Message à un groupe de joueurs via un tag.",
            "usages": ["/jg <tag: str> <message: message>"],
            "permissions": ["omnialias.command.jg"],
        }
    }
    
    permissions = {
        "omnialias.command.sa": {
            "description": "Autorise l'utilisation de /sa.",
            "default": "op",
        },
        "omnialias.command.svs": {
            "description": "Autorise la configuration des panneaux SVS.",
            "default": "op",
        },
        "omnialias.command.js": {
            "description": "Autorise l'utilisation de /js.",
            "default": "op",
        },
        "omnialias.command.jp": {
            "description": "Autorise l'utilisation de /jp.",
            "default": "op",
        },
        "omnialias.command.jg": {
            "description": "Autorise l'utilisation de /jg.",
            "default": "op",
        }
    }
    
    DEFAULT_SETTINGS = {
        "executor": "player",
        "permission_required": True,
        "authorized_players": [],
        "price": 0.0,
        "bank": "money",
        "price_items": [],
        "price_xp": 0,
        "custom_error_enabled": False,
        "custom_error_msg": None,
        "global_cooldown": 0,
        "cooldown": 0,
    }

    DEFAULT_SIGN_DATA = {
        "commands": [],
        "executor": "player",
        "permission_required": False,
        "permission": "",
        "authorized_players": [],
        "price": 0.0,
        "bank": "money",
        "price_items": [],
        "price_xp": 0,
        "global_cooldown": 0,
        "cooldown": 0,
    }
    
    SETTING_KEYS = (
        "price", "setbank", "priceitems", "permission", "grant", "revoke",
        "errormsg", "customerrormsg", "globalcooldown", "cooldown",
        "setpricexp", "executor",
    )
    
    TAG_RE = re.compile(r"^\s*\[(d|r|%):([^\]]+)\]")
    ALL_RADIUS_RE = re.compile(r"<all:(\d+)>")

    def __init__(self):
        super().__init__()
        self.aliases = {}
        self.signs = {}
        self.storage_folder = os.path.join("plugins", "OmniAlias")
        self.config_path = os.path.join(self.storage_folder, "aliases.json")
        self.signs_path = os.path.join(self.storage_folder, "signs.json")
        self._global_cooldowns = {}
        self._player_cooldowns = {}
        self._pending_actions = {}

    def on_enable(self):
        self.logger.info("OmniAlias est en cours d'activation...")
        if not os.path.exists(self.storage_folder):
            try:
                os.makedirs(self.storage_folder, exist_ok=True)
            except Exception as e:
                self.logger.error(f"Impossible de créer le dossier de stockage : {e}")

        self.load_aliases()
        self.load_signs()
        self.register_events(self)
        self.logger.info(f"OmniAlias activé avec succès ! ({len(self.aliases)} alias, {len(self.signs)} panneaux SVS chargés)")

    def load_aliases(self):
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    self.aliases = json.load(f)
            except Exception as e:
                self.logger.error(f"Erreur lors du chargement des alias : {e}")
        else:
            self.save_aliases()
            
        for data in self.aliases.values():
            settings = data.setdefault("settings", {})
            for key, default in self.DEFAULT_SETTINGS.items():
                settings.setdefault(key, default)

    def save_aliases(self):
        try:
            os.makedirs(self.storage_folder, exist_ok=True)
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(self.aliases, f, indent=4, ensure_ascii=False)
        except Exception as e:
            self.logger.error(f"Erreur lors de la sauvegarde des alias : {e}")

    def load_signs(self):
        if os.path.exists(self.signs_path):
            try:
                with open(self.signs_path, "r", encoding="utf-8") as f:
                    raw_signs = json.load(f)
                    self.signs = {eval(k): v for k, v in raw_signs.items()}
            except Exception as e:
                self.logger.error(f"Erreur lors du chargement des panneaux SVS : {e}")
        else:
            self.save_signs()
        
        for sign_data in self.signs.values():
            for key, default in self.DEFAULT_SIGN_DATA.items():
                sign_data.setdefault(key, default)

    def save_signs(self):
        try:
            os.makedirs(self.storage_folder, exist_ok=True)
            raw_signs = {str(k): v for k, v in self.signs.items()}
            with open(self.signs_path, "w", encoding="utf-8") as f:
                json.dump(raw_signs, f, indent=4, ensure_ascii=False)
        except Exception as e:
            self.logger.error(f"Erreur lors de la sauvegarde des panneaux SVS : {e}")

    @event_handler
    def on_player_command(self, event: PlayerCommandEvent) -> None:
        self._intercept_dynamic_command(event.player, event.command, event)

    @event_handler
    def on_server_command(self, event: ServerCommandEvent) -> None:
        self._intercept_dynamic_command(event.sender, event.command, event)

    @event_handler
    def on_player_chat(self, event: PlayerChatEvent) -> None:
        message = event.message
        if "Script event" in message and "has been sent" in message:
            event.is_cancelled = True

    def _intercept_dynamic_command(self, sender: CommandSender, raw_command: str, event) -> None:
        if not raw_command:
            return
        parts = raw_command.strip().lstrip("/").split()
        if not parts:
            return
        cmd_name = parts[0].lower()
        if cmd_name in ("sa", "svs", "js", "jp", "jg") or cmd_name not in self.aliases:
            return
        event.is_cancelled = True
        self._run_alias(sender, cmd_name, parts[1:])

    @event_handler
    def on_block_break(self, event: BlockBreakEvent) -> None:
        block = event.block
        if not block:
            return
            
        block_type = str(getattr(block, "type", "")).lower()
        if "sign" not in block_type:
            return

        loc = block.location
        pos_key = (int(loc.x), int(loc.y), int(loc.z), getattr(loc.dimension, "name", "overworld"))

        if pos_key in self.signs:
            player = event.player
            is_op = getattr(player, "is_op", False)
            is_sneaking = getattr(player, "is_sneaking", False)
            
            held_item = player.inventory.item_in_main_hand if hasattr(player, "inventory") else None
            held_item_type = str(getattr(held_item, "type", "")).lower() if held_item else ""
            has_admin_tool = "omniworlds:outil_admin" in held_item_type

            if is_op and is_sneaking and has_admin_tool:
                del self.signs[pos_key]
                self.save_signs()
                player.send_message("§a[SVS] Panneau SVS cassé et configuration réinitialisée avec succès.")
            else:
                event.is_cancelled = True
                player.send_message("§c[SVS] Accroupissez-vous (sneak) et utilisez l'outil admin (§eomniworlds:outil_admin§c) pour casser ce panneau !")

    @event_handler
    def on_player_interact(self, event: PlayerInteractEvent) -> None:
        player = event.player
        block = event.block
        if not block:
            return
            
        block_type = str(getattr(block, "type", "")).lower()
        if "sign" not in block_type:
            return

        loc = block.location
        pos_key = (int(loc.x), int(loc.y), int(loc.z), getattr(loc.dimension, "name", "overworld"))

        if player.name in self._pending_actions:
            action_info = self._pending_actions.pop(player.name)
            action_type = action_info["action"]
            
            if action_type == "delete_sign":
                if pos_key in self.signs:
                    del self.signs[pos_key]
                    self.save_signs()
                    player.send_message("§a[SVS] Panneau SVS supprimé avec succès !")
                else:
                    player.send_message("§cCe panneau n'a pas de configuration SVS.")
                event.is_cancelled = True
                return

            if action_type == "config":
                if pos_key not in self.signs:
                    self.signs[pos_key] = dict(self.DEFAULT_SIGN_DATA)
                
                sub = action_info["sub"]
                val = action_info["val"]
                
                if sub == "add":
                    self.signs[pos_key]["commands"].append(val)
                    player.send_message(f"§a[SVS] Commande ajoutée au panneau (Ligne {len(self.signs[pos_key]['commands'])}) !")
                elif sub == "remove":
                    try:
                        idx = int(val) - 1
                        removed = self.signs[pos_key]["commands"].pop(idx)
                        player.send_message(f"§a[SVS] Ligne {idx+1} retirée ('{removed}') !")
                    except Exception:
                        player.send_message("§cNuméro de ligne invalide.")
                elif sub == "edit":
                    try:
                        parts = val.split(maxsplit=1)
                        idx = int(parts[0]) - 1
                        new_cmd = parts[1] if len(parts) > 1 else ""
                        self.signs[pos_key]["commands"][idx] = new_cmd
                        player.send_message(f"§a[SVS] Ligne {idx+1} modifiée avec succès !")
                    except Exception:
                        player.send_message("§cFormat : /svs edit <ligne> <nouvelle commande>")
                elif sub == "setprice":
                    self.signs[pos_key]["price"] = float(val)
                    player.send_message(f"§a[SVS] Prix défini à §e{val}§a.")
                elif sub == "setbank":
                    self.signs[pos_key]["bank"] = val.strip() or "money"
                    player.send_message(f"§a[SVS] Banque définie à §e{self.signs[pos_key]['bank']}§a.")
                elif sub == "setpriceitems":
                    item_spec = self._parse_item_spec(player, val)
                    self.signs[pos_key]["price_items"] = [item_spec]
                    player.send_message(f"§a[SVS] Prix en items configuré : {item_spec['amount']}x {item_spec['type']}")
                elif sub == "setpriceexp":
                    self.signs[pos_key]["price_xp"] = int(val)
                    player.send_message(f"§a[SVS] Prix en XP défini à §e{val}§a.")
                elif sub == "setcooldown":
                    self.signs[pos_key]["cooldown"] = int(val)
                    player.send_message(f"§a[SVS] Cooldown joueur défini à §e{val}s§a.")
                elif sub == "setglobalcooldown":
                    self.signs[pos_key]["global_cooldown"] = int(val)
                    player.send_message(f"§a[SVS] Cooldown global défini à §e{val}s§a.")
                elif sub == "setpermission":
                    self.signs[pos_key]["permission"] = val.strip()
                    player.send_message(f"§a[SVS] Permission requise définie à §e{val}§a.")
                
                self.save_signs()
                event.is_cancelled = True
                return

            elif action_type == "info":
                if pos_key in self.signs:
                    data = self.signs[pos_key]
                    player.send_message("§6--- Informations du Panneau SVS ---")
                    for i, cmd in enumerate(data["commands"], 1):
                        player.send_message(f"§7{i}. §f{cmd}")
                    player.send_message(f"§7Prix : §e{data['price']} ({data['bank']}) | XP : {data['price_xp']}")
                    player.send_message(f"§7Cooldown : {data['cooldown']}s (Global: {data['global_cooldown']}s)")
                else:
                    player.send_message("§cCe panneau n'est configuré par aucun SVS.")
                event.is_cancelled = True
                return

            elif action_type == "copy_source":
                if pos_key in self.signs:
                    self._pending_actions[player.name] = {"action": "copy_target", "source_data": self.signs[pos_key]}
                    player.send_message("§aSource copiée ! Tape maintenant sur le §bpanneau de destination§a.")
                else:
                    player.send_message("§cCe panneau n'a aucune configuration SVS à copier.")
                event.is_cancelled = True
                return

            elif action_type == "copy_target":
                source_data = action_info["source_data"]
                self.signs[pos_key] = json.loads(json.dumps(source_data))
                self.save_signs()
                player.send_message("§aConfiguration du panneau collée avec succès !")
                event.is_cancelled = True
                return

        if pos_key in self.signs:
            is_op = getattr(player, "is_op", False)
            held_item = player.inventory.item_in_main_hand if hasattr(player, "inventory") else None
            held_item_type = str(getattr(held_item, "type", "")).lower() if held_item else ""
            has_admin_tool = "omniworlds:outil_admin" in held_item_type

            if is_op and has_admin_tool:
                event.is_cancelled = True
                player.send_message("§6--- [Menu Admin SVS] ---")
                player.send_message("§eCe panneau contient un SVS.")
                player.send_message("§7Options disponibles :")
                player.send_message("§b- Tape §e/svs remove §bet clique sur le panneau pour le supprimer.")
                player.send_message("§b- Tape §e/svs info §bet clique pour voir les commandes.")
                player.send_message("§b- Ou accroupis-toi (sneak) et casse le panneau avec cet outil pour le réinitialiser.")
                return

            event.is_cancelled = True
            sign_data = self.signs[pos_key]
            self._run_sign_actions(player, pos_key, sign_data)

    def on_command(self, sender: CommandSender, command: Command, args: list[str]) -> bool:
        cmd_name = command.name.lower()
        
        while args and args[-1] == "":
            args = args[:-1]

        # Gestion de /js (Message Général)
        if cmd_name == "js":
            if not args:
                sender.send_message("§cUtilisation: /js <message>")
                return True
            msg = " ".join(args)
            self.server.broadcast_message(f"§f{msg}")
            return True

        # Gestion de /jp (Message Direct Brut)
        if cmd_name == "jp":
            if len(args) < 2:
                sender.send_message("§cUtilisation: /jp <joueur> <message>")
                return True
            target_name = args[0]
            msg = " ".join(args[1:])
            target = self.server.get_player(target_name)
            if not target:
                sender.send_message(f"§cJoueur '{target_name}' introuvable ou hors ligne.")
                return True
            target.send_message(f"§f{msg}")
            return True

        # Gestion de /jg (Message par Tag - Corrigé avec get_tags())
        if cmd_name == "jg":
            if len(args) < 2:
                sender.send_message("§cUtilisation: /jg <tag> <message>")
                return True
            tag_name = args[0]
            msg = " ".join(args[1:])
            count = 0
            for p in self.server.online_players:
                try:
                    player_tags = p.get_tags() if hasattr(p, "get_tags") else getattr(p, "tags", [])
                except Exception:
                    player_tags = []
                if tag_name in player_tags:
                    p.send_message(f"§f{msg}")
                    count += 1
            sender.send_message(f"§aMessage envoyé à §e{count}§a joueur(s) possédant le tag §e{tag_name}§a.")
            return True

        if cmd_name == "svs":
            if not isinstance(sender, Player):
                sender.send_message("§cCette commande est réservée aux joueurs.")
                return True

            if not args:
                sender.send_message("§6--- Aide SVS (Panneaux Interactifs) ---")
                sender.send_message("§e/svs add <cmd> §7- Ajoute une commande au panneau cliqué")
                sender.send_message("§e/svs remove §7- Supprime la configuration SVS d'un panneau")
                sender.send_message("§e/svs delete <ligne> §7- Supprime une ligne spécifique")
                sender.send_message("§e/svs edit <ligne> <cmd> §7- Modifie une ligne de commande")
                sender.send_message("§e/svs setprice <prix> §7- Définit un coût en monnaie")
                sender.send_message("§e/svs setbank <banque> §7- Définit l'objectif scoreboard")
                sender.send_message("§e/svs setpriceitems [item:montant] §7- Définit un coût en items")
                sender.send_message("§e/svs setpriceexp <exp> §7- Définit un coût en XP")
                sender.send_message("§e/svs setcooldown <sec> §7- Cooldown personnel")
                sender.send_message("§e/svs setglobalcooldown <sec> §7- Cooldown global")
                sender.send_message("§e/svs setpermission <perm> §7- Restreint par permission")
                sender.send_message("§e/svs copy §7- Copie la configuration d'un panneau")
                sender.send_message("§e/svs info §7- Affiche les infos d'un panneau")
                sender.send_message("§e/svs list §7- Liste tous les panneaux SVS")
                return True

            sub = args[0].lower()
            val = " ".join(args[1:]) if len(args) > 1 else ""

            if sub == "info":
                self._pending_actions[sender.name] = {"action": "info"}
                sender.send_message("§e[SVS] Tape sur le panneau dont tu veux voir les infos.")
                return True

            if sub == "remove" and not val:
                self._pending_actions[sender.name] = {"action": "delete_sign"}
                sender.send_message("§e[SVS] Tape sur le panneau SVS à supprimer/réinitialiser.")
                return True

            if sub == "list":
                if not self.signs:
                    sender.send_message("§7Aucun panneau SVS enregistré sur le serveur.")
                else:
                    sender.send_message(f"§6--- Liste des Panneaux SVS ({len(self.signs)}) ---")
                    for i, (pos, data) in enumerate(self.signs.items(), 1):
                        x, y, z, dim = pos
                        nb_cmds = len(data.get("commands", []))
                        sender.send_message(f"§7{i}. §bX:{x} Y:{y} Z:{z} §7({dim}) - §e{nb_cmds} commande(s)")
                return True

            if sub == "copy":
                self._pending_actions[sender.name] = {"action": "copy_source"}
                sender.send_message("§e[SVS] Tape sur le panneau SOURCE à copier.")
                return True

            if sub in ("add", "remove", "delete", "edit", "setprice", "setbank", "setpriceitems", "setpriceexp", "setcooldown", "setglobalcooldown", "setpermission"):
                actual_sub = "remove" if sub == "delete" else sub
                if actual_sub in ("add", "remove", "setprice", "setbank", "setpriceitems", "setpriceexp", "setcooldown", "setglobalcooldown", "setpermission") and not val and actual_sub != "setpriceitems":
                    sender.send_message(f"§cArgument manquant pour /svs {sub}.")
                    return True
                
                self._pending_actions[sender.name] = {"action": "config", "sub": actual_sub, "val": val}
                sender.send_message(f"§e[SVS] Tape maintenant sur le §bpanneau§e cible pour appliquer la modification.")
                return True

            sender.send_message("§cSous-commande SVS inconnue. Tapez §e/svs §cpour afficher l'aide.")
            return True

        if cmd_name != "sa":
            return False
            
        if not args:
            self._send_help(sender)
            return True
            
        action = args[0].lower()
        name = args[1] if len(args) > 1 else None
        content = args[2] if len(args) > 2 else None
        
        if action == "list":
            self._cmd_list(sender)
        elif action == "create":
            if name is None or content is None:
                sender.send_message("§cUtilisation: /sa create <nom> [*]<commande1> [# <commande2> ...]")
            else:
                self._cmd_create(sender, name, content)
        elif action == "delete":
            if name is None:
                sender.send_message("§cUtilisation: /sa delete <nom>")
            else:
                self._cmd_delete(sender, name)
        elif action == "rename":
            if name is None or content is None:
                sender.send_message("§cUtilisation: /sa rename <ancien> <nouveau>")
            else:
                self._cmd_rename(sender, name, content.split()[0] if content.strip() else "")
        elif action == "info":
            if name is None:
                sender.send_message("§cUtilisation: /sa info <nom>")
            else:
                self._cmd_info(sender, name)
        elif action == "setting":
            if name is None or content is None:
                sender.send_message("§cUtilisation: /sa setting <nom> <réglage> <valeur>")
                sender.send_message("§cDisponibles : " + ", ".join(self.SETTING_KEYS))
            else:
                self._cmd_setting(sender, name, content)
        else:
            self._send_help(sender)
        return True

    def _send_help(self, sender: CommandSender) -> None:
        sender.send_message("§cUtilisation: /sa <list|create|delete|rename|info|setting>")

    def _cmd_list(self, sender: CommandSender) -> None:
        if not self.aliases:
            sender.send_message("§7Aucun alias enregistré.")
        else:
            sender.send_message("§aListe des Alias : §f" + ", ".join(self.aliases.keys()))

    def _cmd_create(self, sender: CommandSender, name: str, content: str) -> None:
        alias_name = name.lower()
        settings = dict(self.DEFAULT_SETTINGS)
        settings["authorized_players"] = []
        settings["price_items"] = []
        
        if content.startswith("*"):
            settings["permission_required"] = False
            content = content[1:]
            
        self.aliases[alias_name] = {
            "commands": content,
            "settings": settings,
        }
        self.save_aliases()
        
        visibility = "§apublic§a (utilisable par tous)" if not settings["permission_required"] else "§6privé§a (operateur ou liste d'autorisation requis)"
        sender.send_message(f"§aL'alias '§e{alias_name}§a' a été créé/écrasé avec succès ! ({visibility})")

    def _cmd_delete(self, sender: CommandSender, name: str) -> None:
        alias_name = name.lower()
        if alias_name in self.aliases:
            del self.aliases[alias_name]
            self.save_aliases()
            sender.send_message(f"§aL'alias '§e{alias_name}§a' a été supprimé.")
        else:
            sender.send_message("§cCet alias n'existe pas.")

    def _cmd_rename(self, sender: CommandSender, old_name: str, new_name: str) -> None:
        old_name, new_name = old_name.lower(), new_name.lower()
        if not new_name:
            sender.send_message("§cUtilisation: /sa rename <ancien> <nouveau>")
            return
        if old_name in self.aliases:
            self.aliases[new_name] = self.aliases.pop(old_name)
            self.save_aliases()
            sender.send_message(f"§aAlias renommé de §e{old_name}§a vers §e{new_name}§a.")
        else:
            sender.send_message("§cCet alias n'existe pas.")

    def _cmd_info(self, sender: CommandSender, name: str) -> None:
        alias_name = name.lower()
        data = self.aliases.get(alias_name)
        if not data:
            sender.send_message("§cCet alias n'existe pas.")
            return
            
        settings = data.get("settings", {})
        for key, default in self.DEFAULT_SETTINGS.items():
            settings.setdefault(key, default)
            
        sender.send_message(f"§6--- Info Alias: §e{alias_name} §6---")
        sender.send_message(f"§7Commandes : §f{data['commands']}")
        sender.send_message(f"§7Exécuteur : §f{settings['executor']}")
        
        if settings["permission_required"]:
            authorized = ", ".join(settings["authorized_players"]) or "aucun"
            sender.send_message(f"§7Accès : §fopérateurs + [{authorized}]")
        else:
            sender.send_message("§7Accès : §fpublic (tout le monde)")
            
        sender.send_message(f"§7Prix : §f{settings['price']} (banque: {settings['bank']})")
        if settings["price_items"]:
            items_txt = ", ".join(f"{it['amount']}x {it['type']}" for it in settings["price_items"])
            sender.send_message(f"§7Prix (items) : §f{items_txt}")
        if settings["price_xp"]:
            sender.send_message(f"§7Prix (XP) : §f{settings['price_xp']}")
            
        sender.send_message(f"§7Cooldown joueur : §f{settings['cooldown']}s")
        sender.send_message(f"§7Cooldown global : §f{settings['global_cooldown']}s")
        
        if settings["custom_error_enabled"]:
            sender.send_message(f"§7Message d'erreur perso : §f{settings['custom_error_msg']}")

    def _cmd_setting(self, sender: CommandSender, name: str, content: str) -> None:
        alias_name = name.lower()
        if alias_name not in self.aliases:
            sender.send_message("§cCet alias n'existe pas.")
            return
            
        parts = content.split(maxsplit=1)
        key = parts[0].lower()
        value = parts[1] if len(parts) > 1 else ""
        settings = self.aliases[alias_name].setdefault("settings", {})
        
        for k, default in self.DEFAULT_SETTINGS.items():
            settings.setdefault(k, default)
            
        try:
            if key == "price":
                settings["price"] = float(value)
            elif key == "setbank":
                settings["bank"] = value.strip() or "money"
            elif key == "priceitems":
                settings["price_items"] = [self._parse_item_spec(sender, value)]
            elif key == "permission":
                settings["permission_required"] = self._parse_bool(value)
            elif key == "grant":
                player_name = value.strip()
                if not player_name:
                    raise ValueError("précise un joueur")
                players = settings.setdefault("authorized_players", [])
                if player_name not in players:
                    players.append(player_name)
            elif key == "revoke":
                player_name = value.strip()
                if not player_name:
                    raise ValueError("précise un joueur")
                players = settings.setdefault("authorized_players", [])
                if player_name in players:
                    players.remove(player_name)
            elif key == "errormsg":
                settings["custom_error_enabled"] = self._parse_bool(value)
            elif key == "customerrormsg":
                settings["custom_error_msg"] = None if value.strip().lower() == "<clear>" else value
            elif key == "globalcooldown":
                settings["global_cooldown"] = int(value)
            elif key == "cooldown":
                settings["cooldown"] = int(value)
            elif key == "setpricexp":
                settings["price_xp"] = int(value)
            elif key == "executor":
                v = value.strip().lower()
                if v not in ("server", "player"):
                    raise ValueError("doit être 'server' ou 'player'")
                settings["executor"] = v
            else:
                sender.send_message("§cRéglage inconnu. Disponibles : " + ", ".join(self.SETTING_KEYS))
                return
        except ValueError as e:
            sender.send_message(f"§cValeur invalide pour '{key}' : {e}")
            return
            
        self.save_aliases()
        sender.send_message(f"§aRéglage '§e{key}§a' mis à jour pour l'alias '§e{alias_name}§a'.")

    def _parse_bool(self, value: str) -> bool:
        v = value.strip().lower()
        if v in ("true", "1", "yes", "oui", "on"):
            return True
        if v in ("false", "0", "no", "non", "off"):
            return False
        raise ValueError("attendu true/false")

    def _parse_item_spec(self, sender: CommandSender, value: str) -> dict:
        value = value.strip()
        if value:
            if ":" in value:
                item_type, amount_str = value.split(":", 1)
                amount = int(amount_str)
            else:
                item_type, amount = value, 1
            if not item_type.startswith("minecraft:"):
                item_type = f"minecraft:{item_type}"
            return {"type": item_type, "amount": amount}
            
        if isinstance(sender, Player):
            held = sender.inventory.item_in_main_hand
            if held is not None and held.type:
                item_id = held.type.name if hasattr(held.type, "name") else str(held.type)
                if item_id != "minecraft:air":
                    return {"type": item_id, "amount": held.amount}
                    
        raise ValueError("précise un item (ex: diamond:5) ou tiens l'item en main")

    def _run_sign_actions(self, player: Player, pos_key: tuple, data: dict) -> None:
        if data.get("permission") and not player.is_op:
            if not player.has_permission(data["permission"]):
                player.send_message("§cVous n'avez pas la permission d'utiliser ce panneau.")
                return

        now = time.time()
        g_cd = data.get("global_cooldown", 0)
        if g_cd > 0:
            rem = g_cd - (now - self._global_cooldowns.get(pos_key, 0))
            if rem > 0:
                player.send_message(f"§cPanneau en recharge globale (encore {int(rem) + 1}s).")
                return

        p_key = (pos_key, player.name)
        p_cd = data.get("cooldown", 0)
        if p_cd > 0:
            rem = p_cd - (now - self._player_cooldowns.get(p_key, 0))
            if rem > 0:
                player.send_message(f"§cPatientez encore {int(rem) + 1}s avant de réutiliser ce panneau.")
                return

        price = data.get("price", 0.0)
        bank_name = data.get("bank", "money")
        score = None
        if price > 0:
            objective = self._get_or_create_objective(bank_name)
            if objective is None:
                player.send_message("§cErreur de système bancaire.")
                return
            score = objective.get_score(player.name)
            if score.value < price:
                player.send_message(f"§cIl vous manque de l'argent ({price} requis sur la banque {bank_name}).")
                return

        price_items = data.get("price_items", [])
        for entry in price_items:
            if not player.inventory.contains_at_least(entry["type"], entry["amount"]):
                player.send_message(f"§cIl vous manque {entry['amount']}x {entry['type']}.")
                return

        price_xp = data.get("price_xp", 0)
        if price_xp > 0 and player.total_exp < price_xp:
            player.send_message(f"§cIl vous manque de l'expérience ({price_xp} requis).")
            return

        if price > 0 and score is not None:
            score.value -= price
        for entry in price_items:
            player.inventory.remove_item(ItemStack(entry["type"], entry["amount"]))
        if price_xp > 0:
            player.give_exp(-price_xp)

        self._global_cooldowns[pos_key] = now
        self._player_cooldowns[p_key] = now

        for line in data.get("commands", []):
            if not line.strip():
                continue
            self._execute_single_sign_line(player, line)

    def _execute_single_sign_line(self, player: Player, line: str) -> None:
        if not line or not line.strip():
            return

        tags, text = self._parse_tags(line)
        chance = tags.get("chance")
        if chance is not None and random.randint(1, 1000) > chance:
            return

        as_server = False
        if text.startswith("<server>/"):
            as_server = True
            text = text[9:]
        elif text.startswith("*/"):
            as_server = True
            text = text[2:]

        text = text.strip()
        if not text:
            return

        cmd_name = text.lstrip("/").split()[0].lower()
        if cmd_name in self.aliases:
            args = text.lstrip("/").split()[1:]
            self._run_alias(player, cmd_name, args)
            return

        formatted_cmd = self._format_command(text, player, [])
        formatted_cmd = self._replace_all_placeholder(formatted_cmd, tags.get("radius"))
        
        target_sender = self.server.command_sender if as_server else player
        delay = tags.get("delay", 0)

        if delay > 0:
            self.server.scheduler.run_task(
                self,
                lambda c=formatted_cmd, s=target_sender: self.server.dispatch_command(s, c),
                delay=delay * 20,
            )
        else:
            self.server.dispatch_command(target_sender, formatted_cmd)

    def _fail(self, sender: CommandSender, settings: dict, default_msg: str) -> None:
        if settings.get("custom_error_enabled") and settings.get("custom_error_msg"):
            sender.send_message(settings["custom_error_msg"])
        else:
            sender.send_message(default_msg)

    def _run_alias(self, sender: CommandSender, cmd_name: str, args: list[str]) -> None:
        alias_data = self.aliases.get(cmd_name)
        if not alias_data:
            return
        
        settings = alias_data.setdefault("settings", {})
        for key, default in self.DEFAULT_SETTINGS.items():
            settings.setdefault(key, default)
            
        is_player = isinstance(sender, Player)
        
        if settings["permission_required"] and is_player and not sender.is_op:
            if sender.name not in settings.get("authorized_players", []):
                self._fail(sender, settings, "§cVous n'avez pas la permission d'utiliser cet alias.")
                return
                
        now = time.time()
        if settings["global_cooldown"] > 0:
            remaining = settings["global_cooldown"] - (now - self._global_cooldowns.get(cmd_name, 0))
            if remaining > 0:
                self._fail(sender, settings, f"§cCet alias est en recharge pour tout le serveur (encore {int(remaining) + 1}s).")
                return
                
        player_key = (cmd_name, sender.name)
        if settings["cooldown"] > 0:
            remaining = settings["cooldown"] - (now - self._player_cooldowns.get(player_key, 0))
            if remaining > 0:
                self._fail(sender, settings, f"§cVous devez attendre encore {int(remaining) + 1}s avant de réutiliser cet alias.")
                return
                
        price = settings["price"]
        bank_name = settings["bank"] or "money"
        score = None
        if price > 0 and is_player:
            objective = self._get_or_create_objective(bank_name)
            if objective is None:
                self._fail(sender, settings, "§cImpossible de vérifier votre solde (banque indisponible).")
                return
            score = objective.get_score(sender.name)
            if score.value < price:
                self._fail(sender, settings, f"§cIl vous manque de l'argent ({bank_name}) pour utiliser cet alias ({price} requis).")
                return
                
        price_items = settings["price_items"]
        if price_items and is_player:
            for entry in price_items:
                if not sender.inventory.contains_at_least(entry["type"], entry["amount"]):
                    self._fail(sender, settings, f"§cIl vous manque {entry['amount']}x {entry['type']} pour utiliser cet alias.")
                    return
                    
        price_xp = settings["price_xp"]
        if price_xp > 0 and is_player and sender.total_exp < price_xp:
            self._fail(sender, settings, f"§cIl vous manque de l'expérience pour utiliser cet alias ({price_xp} points requis).")
            return
            
        if price > 0 and is_player and score is not None:
            score.value -= price
        if price_items and is_player:
            for entry in price_items:
                sender.inventory.remove_item(ItemStack(entry["type"], entry["amount"]))
        if price_xp > 0 and is_player:
            sender.give_exp(-price_xp)
            
        self._global_cooldowns[cmd_name] = now
        self._player_cooldowns[player_key] = now
        
        executor_type = settings.get("executor", "player")
        raw_command_string = alias_data["commands"]
        sub_commands = [c.strip() for c in raw_command_string.split("#")]
        
        for sub_cmd in sub_commands:
            if not sub_cmd:
                continue
                
            tags, text = self._parse_tags(sub_cmd)
            chance = tags.get("chance")
            if chance is not None and random.randint(1, 1000) > chance:
                continue
                
            formatted_cmd = self._format_command(text, sender, args)
            formatted_cmd = self._replace_all_placeholder(formatted_cmd, tags.get("radius"))
            delay = tags.get("delay", 0)
            
            target_sender = self.server.command_sender if executor_type == "server" else sender
            
            if delay > 0:
                self.server.scheduler.run_task(
                    self,
                    lambda cmd=formatted_cmd, s=target_sender: self.server.dispatch_command(s, cmd),
                    delay=delay * 20,
                )
            else:
                self.server.dispatch_command(target_sender, formatted_cmd)

    def _parse_tags(self, sub_cmd: str) -> tuple[dict, str]:
        tags = {}
        text = sub_cmd
        while True:
            match = self.TAG_RE.match(text)
            if not match:
                break
            key, val = match.group(1), match.group(2)
            text = text[match.end():]
            try:
                if key == "d":
                    tags["delay"] = int(val)
                elif key == "r":
                    tags["radius"] = int(val)
                elif key == "%":
                    tags["chance"] = int(val)
            except ValueError:
                pass
                
        text = text.strip()
        if text.startswith("/"):
            text = text[1:]
        return tags, text

    def _format_command(self, text: str, sender: CommandSender, args: list[str]) -> str:
        formatted = text
        formatted = formatted.replace("<sender_name>", sender.name)
        formatted = formatted.replace("<date>", datetime.now().strftime("%Y-%m-%d"))
        
        if isinstance(sender, Player):
            loc = sender.location
            formatted = formatted.replace("<co>", f"{int(loc.x)} {int(loc.y)} {int(loc.z)}")
            formatted = formatted.replace("<world>", loc.dimension.name if hasattr(loc, "dimension") else "overworld")
        else:
            formatted = formatted.replace("<co>", "0 64 0")
            formatted = formatted.replace("<world>", "overworld")
            
        if args:
            formatted = formatted.replace("<args>", " ".join(args))
            for i, arg in enumerate(args, start=1):
                formatted = formatted.replace(f"<args:{i}>", arg)
        else:
            formatted = formatted.replace("<args>", "")
        return formatted

    def _replace_all_placeholder(self, text: str, radius: int | None) -> str:
        text = self.ALL_RADIUS_RE.sub(lambda m: f"@a[r={m.group(1)}]", text)
        if "<all>" in text:
            selector = f"@a[r={radius}]" if radius else "@a"
            text = text.replace("<all>", selector)
        return text

    def _get_or_create_objective(self, name: str):
        try:
            objective = self.server.scoreboard.get_objective(name)
            if objective is not None:
                return objective
        except Exception:
            pass
        try:
            return self.server.scoreboard.add_objective(name, Criteria.Type.DUMMY, name)
        except Exception as e:
            self.logger.error(f"Impossible de créer l'objectif scoreboard '{name}' : {e}")
            return None