"""Shared ObiDev visual identity for Endstone plugins.

Colors, symbols and helpers (action bar, progress bars, sounds) so every
plugin answers with the same visual language.
"""

DARK = "§8"
GRAY = "§7"
WHITE = "§f"
AQUA = "§b"
GREEN = "§a"
YELLOW = "§e"
GOLD = "§6"
RED = "§c"
BOLD = "§l"
RESET = "§r"

BULLET = "•"
DIAMOND = "◆"
CHECK = "✔"
CROSS = "✖"

BAR_CHAR = "|"


def ok(text: str) -> str:
    return f"{GREEN}{CHECK} {text}"


def err(text: str) -> str:
    return f"{RED}{CROSS} {text}"


def info(text: str) -> str:
    return f"{GRAY}{BULLET} {text}"


def bar(value, total, length: int = 20) -> str:
    """Thin progress bar that empties over time."""
    if total <= 0:
        total = 1
    ratio = max(0.0, min(1.0, value / total))
    filled = int(round(ratio * length))
    color = GREEN if ratio > 0.5 else (YELLOW if ratio > 0.2 else RED)
    return f"{color}{BAR_CHAR * filled}{DARK}{BAR_CHAR * (length - filled)}"


def actionbar(player, text: str) -> None:
    try:
        player.send_tip(text)
    except Exception:
        pass


def sound(server, player_name: str, sound_name: str = "random.orb", volume: float = 1.0, pitch: float = 1.0) -> None:
    """Play a sound at the player's position."""
    try:
        player = server.get_player(player_name)
        if player is None:
            return
        loc = player.location
        sender = getattr(server, "command_sender", None)
        if sender is None:
            return
        server.dispatch_command(
            sender,
            f'playsound {sound_name} "{player_name}" '
            f"{loc.x:.2f} {loc.y:.2f} {loc.z:.2f} {volume} {pitch}",
        )
    except Exception:
        pass
