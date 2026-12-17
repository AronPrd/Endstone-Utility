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

# (identifiant utilisé par la commande /effect, libellé affiché dans le menu)
EFFECTS: list[tuple[str, str]] = [
    ("levitation", "Lévitation"),
    ("jump_boost", "Saut amélioré"),
    ("speed", "Vitesse"),
    ("slow_falling", "Chute ralentie"),
    ("resistance", "Résistance"),
    ("strength", "Force"),
    ("invisibility", "Invisibilité"),
    ("night_vision", "Vision nocturne"),
    ("regeneration", "Régénération"),
    ("fire_resistance", "Résistance au feu"),
    ("water_breathing", "Respiration aquatique"),
    ("weakness", "Faiblesse"),
    ("slowness", "Lenteur"),
    ("nausea", "Nausée"),
    ("haste", "Hâte"),
    ("mining_fatigue", "Fatigue minière"),
]
EFFECT_IDS = [e[0] for e in EFFECTS]
EFFECT_LABELS = [e[1] for e in EFFECTS]


def _pad_key(dimension_name: str, x: int, y: int, z: int) -> str:
    return f"{dimension_name}|{x}|{y}|{z}"


class PadLeviPlugin(Plugin):
    api_version = "0.11"  # ajuste selon ta version installée (pip show endstone)

    def on_enable(self) -> None:
        self.data_folder.mkdir(parents=True, exist_ok=True)
        self._config_path: Path = self.data_folder / CONFIG_FILE_NAME
        self.pads: dict[str, dict] = {}

        # Empêche les rebonds/déclenchements multiples pour un même joueur
        # (PlayerMoveEvent peut se déclencher plusieurs fois pour un seul atterrissage)
        self._on_cooldown: set[str] = set()

        # Empêche l'ouverture de plusieurs formulaires de config empilés
        # (PlayerInteractEvent peut se déclencher plusieurs fois pour un seul clic droit)
        self._open_forms: set[str] = set()

        # Sender "silencieux" : exécute les commandes /effect sans rien
        # afficher dans la console (le retour de commande est intercepté
        # et simplement ignoré au lieu d'être loggé).
        self._quiet_sender = CommandSenderWrapper(
            sender=self.server.command_sender,
            on_message=lambda message: None,
            on_error=lambda message: None,
        )

        self._load_pads()
        self.register_events(self)
        self.logger.info("PadLevi activé.")

    def on_disable(self) -> None:
        self._save_pads()

    # ------------------------------------------------------------------
    # Persistance (un fichier JSON dans le dossier de données du plugin)
    # ------------------------------------------------------------------
    def _load_pads(self) -> None:
        if self._config_path.exists():
            try:
                with self._config_path.open("r", encoding="utf-8") as f:
                    self.pads = json.load(f)
            except (json.JSONDecodeError, OSError) as exc:
                self.logger.warning(f"Impossible de lire {CONFIG_FILE_NAME}: {exc}")
                self.pads = {}

    def _save_pads(self) -> None:
        try:
            with self._config_path.open("w", encoding="utf-8") as f:
                json.dump(self.pads, f, indent=2, ensure_ascii=False)
        except OSError as exc:
            self.logger.warning(f"Impossible d'écrire {CONFIG_FILE_NAME}: {exc}")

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
    # Détection : le joueur marche sur un pad
    # ------------------------------------------------------------------
    @event_handler
    def on_player_move(self, event: PlayerMoveEvent) -> None:
        player = event.player
        name = player.name
        to = event.to_location
        below = to.dimension.get_block_at(to.block_x, to.block_y - 1, to.block_z)

        if below.type != PAD_IDENTIFIER:
            return  # le joueur n'est pas sur un pad, rien à faire

        if name in self._on_cooldown:
            return  # déclenchement récent encore actif, on ignore les rebonds

        key = _pad_key(to.dimension.name, below.x, below.y, below.z)
        self._trigger_pad(player, key)

    def _trigger_pad(self, player, key: str) -> None:
        cfg = self._get_pad_config(key)
        effect = cfg["effect"]
        duration_ticks = max(1, int(cfg["duration"]))
        power = max(1, int(cfg["power"]))
        amplifier = power - 1  # "puissance 1" affichée = amplificateur 0

        name = player.name

        # Empêche tout re-déclenchement (rebond) tant que l'effet est actif
        self._on_cooldown.add(name)

        # Durée large en arrière-plan (en secondes), particules cachées (true).
        # On retire l'effet nous-mêmes exactement au bon tick juste après.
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
    # Clic droit : ouvre le menu de configuration (réservé aux opérateurs)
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
            return  # un formulaire est déjà ouvert pour ce joueur, on ignore ce clic supplémentaire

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
                p.send_message("§cValeurs invalides, configuration inchangée.")
                return

            self.pads[key] = {"effect": effect, "duration": duration, "power": power}
            self._save_pads()
            p.send_message(
                f"§aPad configuré : §f{effect} §7(puissance {power}, {duration} ticks avant nettoyage)"
            )

        def on_close(p) -> None:
            self._open_forms.discard(name)

        form = ModalForm(
            title="Configuration du pad de lévitation",
            controls=[
                Dropdown(
                    label="Effet",
                    options=EFFECT_LABELS,
                    default_index=default_index,
                ),
                TextInput(
                    label="Durée avant nettoyage (en ticks, 20 = 1 seconde)",
                    default_value=str(cfg["duration"]),
                ),
                TextInput(
                    label="Puissance de l'effet (niveau, 1 = le plus faible)",
                    default_value=str(cfg["power"]),
                ),
            ],
            submit_button="Enregistrer",
            on_submit=on_submit,
            on_close=on_close,
        )
        player.send_form(form)