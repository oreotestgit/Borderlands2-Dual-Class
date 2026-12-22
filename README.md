# Dual Class for Borderlands 2

Pick a second Vault Hunter, the way Tiny Tina's Wonderlands lets you pick a second class. Their three skill trees sit next to yours, both sides work together, and you choose whose action skill you use.

![Both classes' skill trees side by side](images/skills.jpg)

## How it works

- **Unlocks halfway through the story**, after Rising Action. Press **F6** to pick any Vault Hunter but your own.
- **Six skill trees, one pool of points.** You get your normal skill points plus 2 extra, and spend them on either side.
- **Press B to switch action skills.** You have one at a time, from either class.
- **Your second class's class mods fit you.** They boost skills you've put at least one point in.
- **The pick is final until you beat the story.** After that, respec at a Quick-Change station to pick another class.
- On the skill screen, **Q** swaps between both classes side by side, just yours, and just theirs.

## Options

| Option | Default | What it does |
|---|---|---|
| Second class | None | Pick your second class from the menu instead of with F6. |
| Action skill | My own | Whose action skill you use. |
| Unlock second class | Halfway through story | Or at a level, or once you're in True or Ultimate Vault Hunter Mode. |
| Unlock level | 13 | Only for "At a level". |
| Unlock again each playthrough | Off | Start every playthrough with one class and earn the second again. |
| Locked in until story is beaten | On | Turn it off to change your class before the end. |
| Change class at Quick-Change | On | Turn it off to change your class any time. |

To change classes freely, turn off the last two. Both keys can be changed in the game's key bindings.

## Requirements

- Borderlands 2 on PC, with the Vault Hunters you want to play as (their DLC)
- The Python SDK mod manager: [willow2-mod-manager](https://github.com/bl-sdk/willow2-mod-manager/releases/latest)

## Installation

### 1. Install the mod manager (skip this if you already have it)

1. Install the Microsoft Visual C++ Redistributable: [vc_redist.x86.exe](https://aka.ms/vs/17/release/vc_redist.x86.exe).
2. Download `willow2-sdk.zip` from the [willow2-mod-manager releases page](https://github.com/bl-sdk/willow2-mod-manager/releases/latest). Don't download the "Source code" files.
3. Open your game folder. In Steam: right-click the game, then **Manage → Browse local files**. The default is `C:\Program Files (x86)\Steam\steamapps\common\Borderlands 2`.
4. Extract everything in the zip straight into the game folder so the folders merge. If it asks to overwrite files, say yes.
5. Start the game. You should see a new **MODS** option on the main menu.

The official guide with pictures and a video is on the [SDK mod database](https://bl-sdk.github.io/).

### 2. Install Dual Class

1. Download **`oreo_dual_class.sdkmod`** from the [latest release](../../releases/latest).
2. Put it in the **`sdk_mods`** folder inside your game folder. Don't unzip it.
3. Start the game, open **MODS**, select **Dual Class** and enable it.
4. Load your character and press **F6** once your second class is unlocked.

## Uninstall

Disable it in the MODS menu, or delete `oreo_dual_class.sdkmod` from the `sdk_mods` folder. You get your normal character back with all its points.

## Your save is safe

The save file only ever holds your normal character: its own class, skills and points. The second class is kept in the `sdk_mods/settings` folder. Back up your saves anyway, like with any mod.

## Notes

- In co-op it only works for the host, and co-op hasn't been tested.
- It can't run at the same time as [Hunter Shift](https://github.com/oreotestgit/Borderlands2-Hunter-Shift) or [Randomized Vault Hunter](https://github.com/oreotestgit/Borderlands2-Randomized-Vault-Hunter).
- Class feats from Wonderlands aren't in it.
- Found a problem? [Open an issue](../../issues).

A fan-made mod, not affiliated with or endorsed by Gearbox Software or 2K.
