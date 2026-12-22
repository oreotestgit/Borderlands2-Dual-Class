"""
Class mods of the second class, the way Wonderlands' armor works for both classes: they can be worn and their bonuses count.

The save has them in the backpack, never worn, so a character whose mod was removed is a normal one. They go back on with
the second class.
"""

from __future__ import annotations

from typing import Any

NEEDS = {
    "GD_PlayerClassId.Siren": "maya", "GD_PlayerClassId.Mercenary": "salvador", "GD_PlayerClassId.Assassin": "zero",
    "GD_PlayerClassId.Soldier": "axton", "GD_TulipPackageDef.PlayerClassId.Mechromancer": "gaige",
    "GD_LilacPackageDef.PlayerClassId.Psycho": "krieg",
}


def hunter_for(item: Any) -> str:
    """Whose class mod this is ("" = anyone's, or not a class mod)."""
    if item is None or item.Class.Name != "WillowClassMod" or item.DefinitionData.ItemDefinition is None:
        return ""
    return _whose(item.DefinitionData.ItemDefinition)


def _whose(definition: Any) -> str:
    needs = definition.GetRequiredPlayerClass()
    return NEEDS.get(needs._path_name(), "") if needs is not None else ""


def worn(pc: Any) -> Any:
    inv = pc.Pawn.InvManager.ItemChain if pc.Pawn is not None and pc.Pawn.InvManager is not None else None
    while inv is not None:
        if inv.Class.Name == "WillowClassMod":
            return inv
        inv = inv.Inventory
    return None


def worn_second(pc: Any, key: str) -> int:
    """The number of the worn class mod, if it's one of that hunter's (0 = no)."""
    item = worn(pc)
    return int(item.DefinitionData.UniqueId) if item is not None and hunter_for(item) == key else 0


def put_on(pc: Any, unique: int) -> None:
    if not unique or worn(pc) is not None:
        return
    for item in pc.Pawn.InvManager.Backpack:
        if item is not None and item.Class.Name == "WillowClassMod" and int(item.DefinitionData.UniqueId) == unique:
            pc.Pawn.InvManager.ReadyBackpackInventory(item, 0)
            return


def take_off(pc: Any, key: str) -> None:
    """That hunter's class mod into the backpack."""
    if worn_second(pc, key):
        pc.Pawn.InvManager.InventoryUnreadied(worn(pc), True)


def out_of_save(save: Any, key: str) -> None:
    for i in range(len(save.ItemData)):
        item = save.ItemData[i]
        d = item.DefinitionData.ItemDefinition
        if item.bEquipped and d is not None and d.Class.Name == "ClassModDefinition" and _whose(d) == key:
            item.bEquipped = False
