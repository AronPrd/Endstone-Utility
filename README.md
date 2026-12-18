# Endstone-Utility

Utility plugin for Endstone servers.

## Installation

Drop `endstone_utility-X.Y.Z-py3-none-any.whl` into the server's `plugins/` folder, then restart.

## Auto-update

The plugin checks the latest stable GitHub release:

- on startup;
- on server shutdown.

When a newer version is available, the wheel is downloaded to `plugins/`, the previous installation is removed and the new version is installed. Restart the server to apply it. Pre-releases and beta versions are ignored.

## Commands

### Spawn

| Command | Description |
|---|---|
| `/spawn` | Teleport to spawn |
| `/setspawn` | Set spawn to your current position (OP) |
| `/spawnon` | Enable spawn (OP) |
| `/spawnoff` | Disable spawn (OP) |

Players are teleported to spawn on join and their respawn point is updated. Permission: `spawn.admin`.

### Warps

| Command | Description |
|---|---|
| `/warp` or `/warps` | Open the warp menu |
| `/warp add <name> [x y z] [true\|false]` | Create a warp at your position or at the given coordinates |
| `/warp delete <name>` | Delete a warp (aliases: `del`, `remove`) |
| `/warp list` | List visible warps |
| `/warp tp <name>` | Teleport to a warp (alias: `goto`) |

The menu lets you teleport, create, rename, move, change visibility or delete a warp. Allowed names: letters, digits, `_` and `-`, 32 characters max.

Permissions: `warps.command.warp`, `warps.command.add`, `warps.command.delete`, `warps.command.edit`, `warps.bypass_visibility`.

### Aliases

| Command | Description |
|---|---|
| `/sa list` | List aliases |
| `/sa create <name> <command>` | Create an alias; prefix `*` to make it public |
| `/sa delete <name>` | Delete an alias |
| `/sa rename <old> <new>` | Rename an alias |
| `/sa info <name>` | Show the configuration |
| `/sa setting <name> <setting> <value>` | Change a setting |

Settings: `price`, `setbank`, `priceitems`, `permission`, `grant`, `revoke`, `errormsg`, `customerrormsg`, `globalcooldown`, `cooldown`, `setpricexp`, `executor`.

Aliases can run multiple commands and charge money, items or XP.

### SVS panels

| Command | Description |
|---|---|
| `/svs add <cmd>` | Add a command to the clicked panel |
| `/svs delete <line>` | Delete a line |
| `/svs edit <line> <cmd>` | Edit a line |
| `/svs remove` | Delete the panel configuration |
| `/svs setprice <price>` | Cost in currency |
| `/svs setbank <bank>` | Scoreboard used |
| `/svs setpriceitems [item:amount]` | Cost in items |
| `/svs setpriceexp <xp>` | Cost in XP |
| `/svs setcooldown <sec>` | Personal cooldown |
| `/svs setglobalcooldown <sec>` | Global cooldown |
| `/svs setpermission <perm>` | Permission restriction |
| `/svs copy` | Copy a configuration to another panel |
| `/svs info` | Show a panel's commands |
| `/svs list` | List SVS panels |

An OP holding the `omniworlds:outil_admin` tool opens the admin menu. While sneaking, they can break a panel to reset its configuration.

### Messages

| Command | Description |
|---|---|
| `/js <message>` | General message |
| `/jp <player> <message>` | Direct message |
| `/jg <tag> <message>` | Message to players with a tag |

### Regions

| Command | Description |
|---|---|
| `/rg set 1` / `/rg set 2` | Set selection positions |
| `/rg set <name>` | Create a region from the selection |
| `/rg set <name> <x1> <y1> <z1> <x2> <y2> <z2>` | Create a region with coordinates (`~` accepted) |
| `/rg list` | Regions overlapping the selection |
| `/rg l` | Regions at your current position |
| `/rg delete <name>` | Delete a region |
| `/rg config <name>` | Show the configuration |
| `/rg config <name> add <flags...>` | Enable flags |
| `/rg config <name> delete <flags...>` | Disable flags |
| `/rg config <name> copy` / `paste` | Copy or paste the configuration |
| `/rg priority <name> <value>` | Set the priority |
| `/rg menu` | Open the interactive menu |

Available flags:

- Anti-grief: `block-break`, `block-place`, `tnt-explosion`, `fire-spread`, `liquid-flow`
- Combat: `pvp`, `pve`, `damage-entities`, `fall-damage`, `environmental-damage`, `invincibility`, `no-hunger`
- Interactions: `use-doors`, `use-containers`, `use-redstone`, `use-items`, `interact-entities`, `use-commands`
- Inventory: `item-drop`, `death-drops`
- Mobility: `mob-spawning`, `entry`, `exit`, `use-enderpearl`

Permission: `regions.command`.

### Levitation pads

No command: the pad uses the `omniworlds:pad_levi` block.

- Walking on the pad applies an effect.
- An OP right-clicks the pad to open the configuration.
- Effects: levitation, jump boost, speed, slow falling, resistance, strength, invisibility, night vision, regeneration, fire resistance, water breathing, weakness, slowness, nausea, haste, mining fatigue.
- Duration in ticks and power are configurable.

## Release

Pushing to `main` triggers the build and publishes the wheel through GitHub Actions.
