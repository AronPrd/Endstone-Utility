"""Configuration du module Spawn, compatible avec l'ancien spawn_plugin.py."""

import json
from pathlib import Path

try:
    from endstone.level import Location
except ImportError:
    from endstone import Location  # type: ignore


class SpawnConfig:
    def __init__(self, plugin):
        self.plugin = plugin
        self.path = Path(plugin.data_folder) / "spawn.json"
        self.spawn_enabled = True
        self.spawn_data = None
        self.load()

    def load(self):
        if not self.path.exists():
            return
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
            self.spawn_enabled = bool(data.get("enabled", True))
            self.spawn_data = data.get("spawn")
        except (OSError, ValueError, TypeError) as exc:
            self.plugin.logger.warning("Spawn: lecture impossible: %s", exc)
            self.spawn_enabled = True
            self.spawn_data = None

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("w", encoding="utf-8") as handle:
                json.dump(
                    {"enabled": self.spawn_enabled, "spawn": self.spawn_data},
                    handle,
                    indent=2,
                    ensure_ascii=False,
                )
        except OSError as exc:
            self.plugin.logger.error("Spawn: sauvegarde impossible: %s", exc)

    def set_spawn(self, location):
        self.spawn_data = {
            "x": location.x,
            "y": location.y,
            "z": location.z,
            "yaw": getattr(location, "yaw", 0.0),
            "pitch": getattr(location, "pitch", 0.0),
            "world": location.dimension.name,
        }

    def get_spawn_location(self, dimension):
        data = self.spawn_data or {}
        return Location(
            dimension,
            data.get("x", 0.0),
            data.get("y", 64.0),
            data.get("z", 0.0),
            data.get("pitch", 0.0),
            data.get("yaw", 0.0),
        )
