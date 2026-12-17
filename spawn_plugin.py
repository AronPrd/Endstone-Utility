from endstone.plugin import Plugin
from endstone.command import Command, CommandSender
from endstone.event import event_handler, PlayerJoinEvent

from .config import SpawnConfig


class SpawnPlugin(Plugin):
    api_version = "0.5"

    commands = {
        "spawn": {
            "description": "Teleport to spawn",
            "usages": ["/spawn"],
        },
        "setspawn": {
            "description": "Set the spawn",
            "usages": ["/setspawn"],
            "permissions": ["spawn.admin"],
        },
        "spawnon": {
            "description": "Enable spawn",
            "usages": ["/spawnon"],
            "permissions": ["spawn.admin"],
        },
        "spawnoff": {
            "description": "Disable spawn",
            "usages": ["/spawnoff"],
            "permissions": ["spawn.admin"],
        },
    }

    permissions = {
        "spawn.admin": {
            "description": "Allows use of admin commands",
            "default": "op",
        },
    }

    def on_enable(self):
        self.spawn_config = SpawnConfig(self)
        self.register_events(self)
        self.logger.info("§a[Spawn] Plugin enabled.")

    def on_disable(self):
        self.logger.info("§c[Spawn] Plugin disabled.")

    def on_command(self, sender: CommandSender, command: Command, args: list[str]) -> bool:
        cmd = command.name.lower()

        if cmd == "spawn":
            return self.cmd_spawn(sender)
        elif cmd == "setspawn":
            return self.cmd_setspawn(sender)
        elif cmd == "spawnon":
            return self.cmd_spawnon(sender)
        elif cmd == "spawnoff":
            return self.cmd_spawnoff(sender)

        return False

    def log_spawn_teleport(self, player_name: str):
        self.logger.info(f"§d[Spawn] {player_name} teleported to spawn")

    def log_spawn_set(self, player_name: str):
        self.logger.info(f"§9[Spawn] {player_name} set the server spawn")

    def log_spawn_enabled(self, player_name: str):
        self.logger.info(f"§a[Spawn] {player_name} enabled spawn")

    def log_spawn_disabled(self, player_name: str):
        self.logger.info(f"§6[Spawn] {player_name} disabled spawn")

    def log_spawn_join_teleport(self, player_name: str):
        self.logger.info(f"§d[Spawn] {player_name} was teleported to spawn on join")

    def schedule_spawnpoint_update(self, player):
        if not self.spawn_config.spawn_data:
            return

        x = self.spawn_config.spawn_data["x"]
        y = self.spawn_config.spawn_data["y"]
        z = self.spawn_config.spawn_data["z"]
        player_name = player.name

        def delayed_spawnpoint():
            try:
                command_line = f'spawnpoint "{player_name}" {x} {y} {z}'
                result = self.server.dispatch_command(self.server.command_sender, command_line)

                if result:
                    self.logger.info(f"§d[Spawn] Spawnpoint updated for {player_name}")
                else:
                    self.logger.info(f"§c[Spawn] Failed to update spawnpoint for {player_name}")
            except Exception as e:
                self.logger.info(f"§c[Spawn] Spawnpoint update error for {player_name}: {e}")

        try:
            self.server.scheduler.run_task(self, delayed_spawnpoint, delay=10)
        except Exception as e:
            self.logger.info(f"§c[Spawn] Failed to schedule spawnpoint task for {player_name}: {e}")

    def cmd_spawn(self, sender: CommandSender):
        if not hasattr(sender, "teleport"):
            sender.send_message("§cThis command is for players only!")
            return True

        if not self.spawn_config.spawn_enabled:
            sender.send_message("§c✗ Spawn is currently disabled!")
            return True

        if not self.spawn_config.spawn_data:
            sender.send_message("§cSpawn has not been set yet!")
            return True

        try:
            world_name = self.spawn_config.spawn_data["world"]
            world = self.server.level.get_dimension(world_name)

            if world is None:
                sender.send_message(f"§cWorld not found: {world_name}")
                self.logger.info(f"§c[Spawn] World not found for /spawn: {world_name}")
                return True

            loc = self.spawn_config.get_spawn_location(world)
            sender.teleport(loc)
            self.log_spawn_teleport(sender.name)
            self.schedule_spawnpoint_update(sender)
            sender.send_message("§a✓ Teleported to spawn!")
        except Exception as e:
            sender.send_message(f"§cTeleport error: {e}")
            self.logger.info(f"§c[Spawn] Teleport error for {sender.name}: {e}")

        return True

    def cmd_setspawn(self, sender: CommandSender):
        if not hasattr(sender, "is_op") or not sender.is_op:
            sender.send_message("§cPermission denied!")
            return True

        if not hasattr(sender, "location"):
            sender.send_message("§cThis command is for players only!")
            return True

        try:
            self.spawn_config.set_spawn(sender.location)
            self.spawn_config.save()
            self.log_spawn_set(sender.name)
            sender.send_message("§a✓ Spawn set!")
        except Exception as e:
            sender.send_message(f"§cError: {e}")
            self.logger.info(f"§c[Spawn] Spawn set error for {sender.name}: {e}")

        return True

    def cmd_spawnon(self, sender: CommandSender):
        if not hasattr(sender, "is_op") or not sender.is_op:
            sender.send_message("§cPermission denied!")
            return True

        try:
            self.spawn_config.spawn_enabled = True
            self.spawn_config.save()
            name = sender.name if hasattr(sender, "name") else "Console"
            self.log_spawn_enabled(name)
            sender.send_message("§a✓ Spawn enabled!")
        except Exception as e:
            sender.send_message(f"§cError: {e}")
            self.logger.info(f"§c[Spawn] Spawn enable error: {e}")

        return True

    def cmd_spawnoff(self, sender: CommandSender):
        if not hasattr(sender, "is_op") or not sender.is_op:
            sender.send_message("§cPermission denied!")
            return True

        try:
            self.spawn_config.spawn_enabled = False
            self.spawn_config.save()
            name = sender.name if hasattr(sender, "name") else "Console"
            self.log_spawn_disabled(name)
            sender.send_message("§6✓ Spawn disabled!")
        except Exception as e:
            sender.send_message(f"§cError: {e}")
            self.logger.info(f"§c[Spawn] Spawn disable error: {e}")

        return True

    @event_handler
    def on_player_join(self, event: PlayerJoinEvent):
        if self.spawn_config.spawn_enabled and self.spawn_config.spawn_data:
            try:
                world_name = self.spawn_config.spawn_data["world"]
                world = self.server.level.get_dimension(world_name)

                if world is None:
                    self.logger.info(f"§c[Spawn] World not found on join: {world_name}")
                    return

                loc = self.spawn_config.get_spawn_location(world)
                event.player.teleport(loc)
                self.log_spawn_join_teleport(event.player.name)
                self.schedule_spawnpoint_update(event.player)
            except Exception as e:
                self.logger.info(f"§c[Spawn] Spawn join teleport error for {event.player.name}: {e}")