import json
from pathlib import Path

from endstone.command import CommandSenderWrapper
from endstone.event import (
    PlayerInteractEvent,
    PlayerMoveEvent,
    event_handler,
)
from endstone.form import Dropdown, ModalForm, TextInput
from endstone.plugin import Plugin

PAD_IDENTIFIER = "omniworlds:pad_levi"
CONFIG_FILE_NAME = "pads.json"

DEFAULT_EFFECT = "levitation"
DEFAULT_DURATION_TICKS = 10
DEFAULT_POWER = 1

# (identifier used by /effect, label shown in the menu)
EFFECTS: list[tuple[str, str]] = [
    ("levitation", "Levitation"),
    ("jump_boost", "Jump Boost"),
    ("speed", "Speed"),
    ("slow_falling", "Slow Falling"),
    ("resistance", "Resistance"),
    ("strength", "Strength"),
    ("invisibility", "Invisibility"),
    ("night_vision", "Night Vision"),
    ("regeneration", "Regeneration"),
    ("fire_resistance", "Fire Resistance"),
    ("water_breathing", "Water Breathing"),
    ("weakness", "Weakness"),
    ("slowness", "Slowness"),
    ("nausea", "Nausea"),
    ("haste", "Haste"),
    ("mining_fatigue", "Mining Fatigue"),
]
EFFECT_IDS = [e[0] for e in EFFECTS]
EFFECT_LABELS = [e[1] for e in EFFECTS]


def _pad_key(dimension_name: str, x: int, y: int, z: int) -> str:
    return f"{dimension_name}|{x}|{y}|{z}"


class PadLeviPlugin(Plugin):
    api_version = "0.11"  # adjust to your installed version (pip show endstone)

    def on_enable(self) -> None:
        self.data_folder.mkdir(parents=True, exist_ok=True)
        self._config_path: Path = self.data_folder / CONFIG_FILE_NAME
        self.pads: dict[str, dict] = {}

        # Prevents repeated triggers for the same player
        # (PlayerMoveEvent can fire several times for a single landing)
        self._on_cooldown: set[str] = set()

        # Prevents stacking several config forms for one player
        # (PlayerInteractEvent can fire several times for a single right-click)
        self._open_forms: set[str] = set()

        # "Quiet" sender: runs /effect commands without printing anything
        # to the console (the command output is intercepted and ignored).
        self._quiet_sender = CommandSenderWrapper(
            sender=self.server.command_sender,
            on_message=lambda message: None,
            on_error=lambda message: None,
        )

        self._load_pads()
        self.register_events(self)
        self.logger.info("PadLevi enabled.")

    def on_disable(self) -> None:
        self._save_pads()

    # ------------------------------------------------------------------
    # Persistence (one JSON file in the plugin data folder)
    # ------------------------------------------------------------------
    def _load_pads(self) -> None:
        if self._config_path.exists():
            try:
                with self._config_path.open("r", encoding="utf-8") as f:
                    self.pads = json.load(f)
            except (json.JSONDecodeError, OSError) as exc:
                self.logger.warning(f"Could not read {CONFIG_FILE_NAME}: {exc}")
                self.pads = {}

    def _save_pads(self) -> None:
        try:
            with self._config_path.open("w", encoding="utf-8") as f:
                json.dump(self.pads, f, indent=2, ensure_ascii=False)
        except OSError as exc:
            self.logger.warning(f"Could not write {CONFIG_FILE_NAME}: {exc}")

    def _get_pad_config(self, key: str) -> dict:
        return self.pads.get(
            key,
            {
                "effect": DEFAULT_EFFECT,
                "duration": DEFAULT_DURATION_TICKS,
                "power": DEFAULT_POWER,
            },
        )

    # ------------------------------------------------------------------
    # Detection: the player walks on a pad
    # ------------------------------------------------------------------
    @event_handler
    def on_player_move(self, event: PlayerMoveEvent) -> None:
        player = event.player
        name = player.name
        to = event.to_location
        below = to.dimension.get_block_at(to.block_x, to.block_y - 1, to.block_z)

        if below.type != PAD_IDENTIFIER:
            return  # the player is not on a pad, nothing to do

        if name in self._on_cooldown:
            return  # a recent trigger is still active, ignore bounces

        key = _pad_key(to.dimension.name, below.x, below.y, below.z)
        self._trigger_pad(player, key)

    def _trigger_pad(self, player, key: str) -> None:
        cfg = self._get_pad_config(key)
        effect = cfg["effect"]
        duration_ticks = max(1, int(cfg["duration"]))
        power = max(1, int(cfg["power"]))
        amplifier = power - 1  # displayed "power 1" means amplifier 0

        name = player.name

        # Prevent any re-trigger (bounce) while the effect is active
        self._on_cooldown.add(name)

        # Long duration in the background (seconds), hidden particles (true).
        # The effect is removed manually at the exact tick right after.
        base_seconds = max(30, (duration_ticks // 20) + 2)
        self.server.dispatch_command(
            self._quiet_sender,
            f'effect "{name}" {effect} {base_seconds} {amplifier} true',
        )

        def _clear() -> None:
            self._on_cooldown.discard(name)
            if self.server.get_player(name) is None:
                return
            self.server.dispatch_command(
                self._quiet_sender, f'effect "{name}" clear {effect}'
            )

        self.server.scheduler.run_task(self, _clear, delay=duration_ticks)

    # ------------------------------------------------------------------
    # Right-click: open the configuration menu (operators only)
    # ------------------------------------------------------------------
    @event_handler
    def on_player_interact(self, event: PlayerInteractEvent) -> None:
        if event.action != PlayerInteractEvent.RIGHT_CLICK_BLOCK:
            return
        if not event.has_block:
            return

        block = event.block
        if block.type != PAD_IDENTIFIER:
            return

        player = event.player
        if not player.is_op:
            return

        event.cancel()

        if player.name in self._open_forms:
            return  # a form is already open for this player, ignore the extra click

        key = _pad_key(block.dimension.name, block.x, block.y, block.z)
        self._open_config_form(player, key)

    def _open_config_form(self, player, key: str) -> None:
        cfg = self._get_pad_config(key)
        try:
            default_index = EFFECT_IDS.index(cfg["effect"])
        except ValueError:
            default_index = 0

        name = player.name
        self._open_forms.add(name)

        def on_submit(p, raw: str) -> None:
            self._open_forms.discard(name)
            try:
                data = json.loads(raw)
                effect = EFFECT_IDS[int(data[0])]
                duration = max(1, int(str(data[1]).strip()))
                power = max(1, int(str(data[2]).strip()))
            except (ValueError, IndexError, TypeError, KeyError):
                p.send_message("§cInvalid values, configuration unchanged.")
                return

            self.pads[key] = {"effect": effect, "duration": duration, "power": power}
            self._save_pads()
            p.send_message(
                f"§aPad configured: §f{effect} §7(power {power}, {duration} ticks before cleanup)"
            )

        def on_close(p) -> None:
            self._open_forms.discard(name)

        form = ModalForm(
            title="Levitation pad configuration",
            controls=[
                Dropdown(
                    label="Effect",
                    options=EFFECT_LABELS,
                    default_index=default_index,
                ),
                TextInput(
                    label="Duration before cleanup (ticks, 20 = 1 second)",
                    default_value=str(cfg["duration"]),
                ),
                TextInput(
                    label="Effect power (level, 1 = weakest)",
                    default_value=str(cfg["power"]),
                ),
            ],
            submit_button="Save",
            on_submit=on_submit,
            on_close=on_close,
        )
        player.send_form(form)