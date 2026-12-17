"""Utility - plugin unique regroupant Pads, Warps, Spawn, Alias/SVS et Regions."""

from endstone.event import event_handler
from endstone.plugin import Plugin

from endstone_utility.updater import run_auto_update
from endstone_utility.pads import PadLeviPlugin
from endstone_utility.warps import WarpsPlugin
from endstone_utility.spawn import SpawnPlugin
from endstone_utility.aliases import OmniAliasPlugin
from endstone_utility.regions import RegionsPlugin

__version__ = "0.2.0"

_BASE_CLASSES = (
    PadLeviPlugin,
    WarpsPlugin,
    SpawnPlugin,
    OmniAliasPlugin,
    RegionsPlugin,
)


class UtilityPlugin(PadLeviPlugin, WarpsPlugin, SpawnPlugin, OmniAliasPlugin, RegionsPlugin):
    name = "Utility"
    version = __version__
    api_version = "0.11"
    description = "Plugin utilitaire complet : pads, warps, spawn, alias/SVS et regions."

    commands = {}
    permissions = {}
    for _cls in _BASE_CLASSES:
        commands.update(getattr(_cls, "commands", {}))
        permissions.update(getattr(_cls, "permissions", {}))

    def on_load(self) -> None:
        run_auto_update()
        for cls in _BASE_CLASSES:
            handler = getattr(cls, "on_load", None)
            if handler is not None:
                try:
                    handler(self)
                except Exception as exc:
                    self.logger.warning("Utility: on_load %s: %s", cls.__name__, exc)

    def on_enable(self) -> None:
        self.storage_folder = str(self.data_folder / "aliases")
        self.config_path = str(self.data_folder / "aliases" / "aliases.json")
        self.signs_path = str(self.data_folder / "aliases" / "signs.json")

        real_register_events = self.register_events
        self.register_events = lambda *args, **kwargs: None
        try:
            for cls in _BASE_CLASSES:
                handler = getattr(cls, "on_enable", None)
                if handler is not None:
                    handler(self)
        finally:
            self.register_events = real_register_events

        self.register_events(self)
        self.logger.info("Utility active (v%s) : %s modules.", __version__, len(_BASE_CLASSES))

    def on_disable(self) -> None:
        for cls in reversed(_BASE_CLASSES):
            handler = getattr(cls, "on_disable", None)
            if handler is not None:
                try:
                    handler(self)
                except Exception as exc:
                    self.logger.warning("Utility: on_disable %s: %s", cls.__name__, exc)
        self.logger.info("Utility desactive.")

    def on_command(self, sender, command, args) -> bool:
        for cls in _BASE_CLASSES:
            commands = getattr(cls, "commands", {})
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
            self_obj.logger.warning("Utility: %s: %s", module_name, exc)

    @event_handler
    def on_block_break(self, event) -> None:
        self._safe_call("aliases.on_block_break", OmniAliasPlugin.on_block_break, self, event)
        self._safe_call("regions.on_block_break", RegionsPlugin.on_block_break, self, event)

    @event_handler
    def on_player_command(self, event) -> None:
        self._safe_call("aliases.on_player_command", OmniAliasPlugin.on_player_command, self, event)
        self._safe_call("regions.on_player_command", RegionsPlugin.on_player_command, self, event)

    @event_handler
    def on_player_interact(self, event) -> None:
        self._safe_call("pads.on_player_interact", PadLeviPlugin.on_player_interact, self, event)
        self._safe_call("aliases.on_player_interact", OmniAliasPlugin.on_player_interact, self, event)
        self._safe_call("regions.on_player_interact", RegionsPlugin.on_player_interact, self, event)

    @event_handler
    def on_player_join(self, event) -> None:
        self._safe_call("spawn.on_player_join", SpawnPlugin.on_player_join, self, event)
        self._safe_call("regions.on_player_join", RegionsPlugin.on_player_join, self, event)

    @event_handler
    def on_player_move(self, event) -> None:
        self._safe_call("pads.on_player_move", PadLeviPlugin.on_player_move, self, event)
        self._safe_call("regions.on_player_move", RegionsPlugin.on_player_move, self, event)
