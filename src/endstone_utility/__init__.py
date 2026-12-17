from endstone.plugin import Plugin

from endstone_utility.updater import run_auto_update

__version__ = "0.1.0"


class UtilityPlugin(Plugin):
    prefix = "Utility"
    api_version = "0.11"

    def on_load(self) -> None:
        run_auto_update()

    def on_enable(self) -> None:
        self.logger.info("Endstone-Utility active (v%s)", __version__)

    def on_disable(self) -> None:
        self.logger.info("Endstone-Utility desactive")
