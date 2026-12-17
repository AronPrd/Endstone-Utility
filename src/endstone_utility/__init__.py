"""Utility - plugin unique regroupant Pads, Warps, Spawn, Alias/SVS et Regions."""

from endstone.event import (
    BlockBreakEvent,
    PlayerCommandEvent,
    PlayerInteractEvent,
    PlayerJoinEvent,
    PlayerMoveEvent,
    event_handler,
)

from endstone_utility.updater import run_auto_update
from endstone_utility.pads import PadLeviPlugin
from endstone_utility.warps import WarpsPlugin
from endstone_utility.spawn import SpawnPlugin
from endstone_utility.aliases import OmniAliasPlugin
from endstone_utility.regions import RegionsPlugin

__version__ = "1.0.2"

YELLOW = "\033[33m"
GREEN = "\033[32m"
ORANGE = "\033[38;5;208m"
RED = "\033[31m"
RESET = "\033[0m"

_BASE_CLASSES = (
    PadLeviPlugin,
    WarpsPlugin,
    SpawnPlugin,
    OmniAliasPlugin,
    RegionsPlugin,
)


class _QuietLogger:
    def __init__(self, inner):
        self._inner = inner

    def info(self, *args, **kwargs):
        return None

    def __getattr__(self, name):
        return getattr(self._inner, name)


class UtilityPlugin(PadLeviPlugin, WarpsPlugin, SpawnPlugin, OmniAliasPlugin, RegionsPlugin):
    name = "Utility"
    version = __version__
    api_version = "0.11"
    description = "Plugin utilitaire complet : pads, warps, spawn, alias/SVS et regions."

    commands = {}
    permissions = {}
    for _cls in _BASE_CLASSES:
        commands.update(getattr(_cls, "commands", None) or {})
        permissions.update(getattr(_cls, "permissions", None) or {})

    def on_load(self) -> None:
        run_auto_update()
        for cls in _BASE_CLASSES:
            handler = getattr(cls, "on_load", None)
            if handler is not None:
                try:
                    handler(self)
                except Exception as exc:
                    self.logger.warning(f"{RED}[Utility] Erreur on_load {cls.__name__}: {exc}{RESET}")

    def on_enable(self) -> None:
        self.logger.info(f"{YELLOW}[Utility] Activation de Utility v{__version__}...{RESET}")

        self.storage_folder = str(self.data_folder / "aliases")
        self.config_path = str(self.data_folder / "aliases" / "aliases.json")
        self.signs_path = str(self.data_folder / "aliases" / "signs.json")

        real_register_events = self.register_events
        real_logger = self.logger
        self.register_events = lambda *args, **kwargs: None
        try:
            try:
                self.logger = _QuietLogger(real_logger)
            except Exception:
                pass
            for cls in _BASE_CLASSES:
                handler = getattr(cls, "on_enable", None)
                if handler is not None:
                    handler(self)
        except Exception as exc:
            self.logger = real_logger
            real_logger.error(f"{RED}[Utility] Echec de l'activation: {exc}{RESET}")
            raise
        finally:
            self.register_events = real_register_events
            self.logger = real_logger

        self.register_events(self)
        self.logger.info(f"{GREEN}[Utility] Active avec succes (v{__version__}).{RESET}")

    def on_disable(self) -> None:
        try:
            for cls in reversed(_BASE_CLASSES):
                handler = getattr(cls, "on_disable", None)
                if handler is not None:
                    handler(self)
        except Exception as exc:
            self.logger.error(f"{RED}[Utility] Erreur a la desactivation: {exc}{RESET}")
            return
        self.logger.info(f"{ORANGE}[Utility] Desactive (v{__version__}).{RESET}")

    def on_command(self, sender, command, args) -> bool:
        for cls in _BASE_CLASSES:
            commands = getattr(cls, "commands", None) or {}
            if command.name not in commands:
                continue
            handler = getattr(cls, "on_command", None)
            if handler is not None:
                return bool(handler(self, sender, command, args))
        return False

    @staticmethod
    def _safe_call(module_name, function, self_obj, event):
        try:
            function(self_obj, event)
        except Exception as exc:
            self_obj.logger.error(f"{RED}[Utility] Erreur {module_name}: {exc}{RESET}")

    @event_handler
    def on_block_break(self, event: BlockBreakEvent) -> None:
        self._safe_call("aliases.on_block_break", OmniAliasPlugin.on_block_break, self, event)
        self._safe_call("regions.on_block_break", RegionsPlugin.on_block_break, self, event)

    @event_handler
    def on_player_command(self, event: PlayerCommandEvent) -> None:
        self._safe_call("aliases.on_player_command", OmniAliasPlugin.on_player_command, self, event)
        self._safe_call("regions.on_player_command", RegionsPlugin.on_player_command, self, event)

    @event_handler
    def on_player_interact(self, event: PlayerInteractEvent) -> None:
        self._safe_call("pads.on_player_interact", PadLeviPlugin.on_player_interact, self, event)
        self._safe_call("aliases.on_player_interact", OmniAliasPlugin.on_player_interact, self, event)
        self._safe_call("regions.on_player_interact", RegionsPlugin.on_player_interact, self, event)

    @event_handler
    def on_player_join(self, event: PlayerJoinEvent) -> None:
        self._safe_call("spawn.on_player_join", SpawnPlugin.on_player_join, self, event)
        self._safe_call("regions.on_player_join", RegionsPlugin.on_player_join, self, event)

    @event_handler
    def on_player_move(self, event: PlayerMoveEvent) -> None:
        self._safe_call("pads.on_player_move", PadLeviPlugin.on_player_move, self, event)
        self._safe_call("regions.on_player_move", RegionsPlugin.on_player_move, self, event)
