"""
Whose action skill the character uses: the own one or the second class's.

The engine asks PlayerSkillTree.GetActionSkill() for "the" action skill everywhere (start, end, HUD, dying), and that is
the skill row FirstSkillTypeIndex[ACTION] points at. Both action skills have a row in the live tree (tree.py), so choosing
is moving that number. What the engine takes from the played class instead (the HUD clip, the cooldown pool, the controls)
is switched along with it. Nothing changes while an action skill is running.
"""

from __future__ import annotations

from typing import Any

import unrealsdk
from unrealsdk.hooks import Block
from unrealsdk.unreal import UObject

from . import engine as c
from . import tree

KEEP = 0x4000  # RF_Standalone: not garbage collected
TYPE = 1       # ESkillType.SKILL_TYPE_Action

# the cooldown pool, HUD name id, player class and input context selector of each hunter
_SETUP: dict[str, tuple[str, str, str, str]] = {
    "maya": ("D_Resourcepools.PlayerPools.ActiveSkillCooldownPool_Siren", "GD_PlayerNameId.Siren",
             "GD_Siren.Character.CharClass_Siren", "SirenInputContextSelector"),
    "salvador": ("D_Resourcepools.PlayerPools.ActiveSkillCooldownPool_Mercenary", "GD_PlayerNameId.Mercenary",
                 "GD_Mercenary.Character.CharClass_Mercenary", "MercenaryInputContextSelector"),
    "zero": ("D_Resourcepools.PlayerPools.ActiveSkillCooldownPool_Assassin", "GD_PlayerNameId.Assassin",
             "GD_Assassin.Character.CharClass_Assassin", "AssassinInputContextSelector"),
    "axton": ("D_Resourcepools.PlayerPools.ActiveSkillCooldownPool_Soldier", "GD_PlayerNameId.Soldier",
              "GD_Soldier.Character.CharClass_Soldier", "DefaultInputContextSelector"),
    # not Gaige's own selector: her context has no action skill key while Deathtrap is out, so he couldn't be sent away
    "gaige": ("GD_Tulip_Mechromancer_Skills.Action.Pool_DeathTrapCoolDown", "GD_TulipPackageDef.PlayerNameId.Mechromancer",
              "GD_Tulip_Mechromancer.Character.CharClass_Mechromancer", "DefaultInputContextSelector"),
    "krieg": ("GD_Lilac_SkillsBase.ActionSkill.ActiveSkillCooldownPool_Psycho", "GD_LilacPackageDef.PlayerNameId.LilacPlayerClass",
              "GD_Lilac_PlayerClass.Character.CharClass_LilacPlayerClass", "PsychoInputContextSelector"),
}

_hud: dict[str, dict[str, Any]] = {}       # name id path -> its own HUD values
_contexts: dict[str, int] = {}             # player class path -> how many input contexts it has itself

_find = c.find


def current(pc: Any) -> str | None:
    """The hunter whose action skill the engine uses now."""
    t = pc.PlayerSkillTree if pc is not None else None
    skill = t.GetActionSkill() if t is not None else None
    path = skill._path_name() if skill is not None else None
    return next((k for k, h in tree.HUNTERS.items() if h.action == path), None)


def running(pc: Any) -> bool:
    """An action skill is active right now."""
    skill = pc.PlayerSkillTree.GetActionSkill() if pc.PlayerSkillTree is not None else None
    return skill is not None and bool(pc.GetSkillManager().IsSkillActive(pc, skill))


def _rows(pc: Any) -> dict[str, int]:
    """Where the action skills are in the live tree: in the root branch, so the first rows."""
    paths = {h.action: k for k, h in tree.HUNTERS.items()}
    out: dict[str, int] = {}
    for i in range(min(len(paths), len(pc.PlayerSkillTree.Skills))):
        d = pc.PlayerSkillTree.Skills[i].Definition
        k = paths.get(d._path_name()) if d is not None else None
        if k is not None:
            out[k] = i
    return out


def lend(pc: Any, on: bool) -> None:
    """The second class's action skill has a point while it's the chosen one (the HUD hides it without). Nobody paid for it."""
    h, own = tree.second(pc), tree.hunter_of(pc)
    if h is None or own is None:
        return
    rows = _rows(pc)
    skills = pc.PlayerSkillTree.Skills
    if h.key in rows and own.key in rows:
        skills[rows[h.key]].Grade = int(on and current(pc) == h.key and skills[rows[own.key]].Grade > 0)


def select(pc: Any, hunter: str) -> bool:
    """Make this hunter's action skill the character's. Not while one is running."""
    row = _rows(pc).get(hunter)
    if row is None or running(pc):
        return False
    t = pc.PlayerSkillTree
    first = list(t.FirstSkillTypeIndex)
    first[TYPE] = row
    t.FirstSkillTypeIndex = tuple(first)
    lend(pc, True)
    _set_pool(pc, hunter)
    _set_hud(pc, hunter)
    controls(pc, hunter)
    return True


# ---------------------------------------------------------------- what comes from the class: cooldown, HUD, controls

def class_of(hunter: str) -> Any:
    """That hunter's player class."""
    return _find("PlayerClassDefinition", _SETUP[hunter][2])


def _pin(obj: Any) -> Any:
    if obj is not None:
        obj.ObjectFlags |= KEEP
    return obj


def _set_pool(pc: Any, hunter: str) -> None:
    """The hunter's own cooldown time (Krieg's pool even drains by itself in a different way)."""
    pool = pc.SkillCooldownPool.Data
    want = _pin(_find("ResourcePoolDefinition", _SETUP[hunter][0]))
    if pool is None or want is None or pool.Definition == want:
        return
    left = pool.GetCurrentValue()
    pool.Definition = want
    pool.CalculateBaseValues(False)
    pool.SetCurrentValue(min(left, pool.MaxValue))


def _hud_fields(name_id: Any) -> dict[str, Any]:
    out = {f.Name: getattr(name_id, f.Name) for f in name_id.Class._properties() if f.Name.startswith("GFxActionSkill")}
    for value in out.values():
        if isinstance(value, UObject):
            _pin(value)  # the clips, once their own name id points at another hunter's
    return out


def _set_hud(pc: Any, hunter: str) -> None:
    """Icon, bar and the clip on the HUD (Zer0's whole AssassinView) come from the character's name id."""
    mine = pc.PlayerReplicationInfo.CharacterNameIdDef
    theirs = _pin(_find("PlayerNameIdentifierDefinition", _SETUP[hunter][1]))
    if mine is None or theirs is None:
        return
    for d in (mine, theirs):  # the values as shipped, before anything of ours is written into them
        _hud.setdefault(d._path_name(), _hud_fields(d))
    for name, value in _hud[theirs._path_name()].items():
        setattr(mine, name, value)
    movie = _movie(pc)
    if movie is not None:
        movie.UpdateActionSkillPortrait()


def _movie(pc: Any) -> Any:
    return pc.myHUD.GetHUDMovie() if pc.myHUD is not None else None


def controls(pc: Any, hunter: str) -> None:
    """Zer0's Execute and Krieg's axe have key sets of their own."""
    mine = pc.PlayerClass
    theirs = class_of(hunter)
    if theirs is not None and theirs != mine:
        _contexts.setdefault(mine._path_name(), len(mine.InputContexts))
        have = {str(x.ContextName) for x in mine.InputContexts}
        for x in theirs.InputContexts:
            if str(x.ContextName) not in have:
                mine.InputContexts.append(x)
    name = _SETUP[hunter][3]
    if pc.InputContextSelector is None or pc.InputContextSelector.Class.Name != name:
        pc.InputContextSelector = unrealsdk.construct_object(name, pc)
        pc.UpdateInputContext()


def restore(pc: Any) -> None:
    """The class's own controls and HUD again (its action skill has to be selected already)."""
    mine = pc.PlayerClass
    keep = _contexts.pop(mine._path_name(), None)
    if keep is None:
        return
    while len(mine.InputContexts) > keep:
        mine.InputContexts.pop()
    pc.InputContextSelector = None  # the engine makes the class's own again
    pc.UpdateInputContext()


def on_key(pc: Any) -> Any:
    """The action skill key, before the game sees it. Block: not now."""
    own = tree.hunter_of(pc)
    if own is None or current(pc) == own.key:
        return None
    if not c.is_a(pc.Pawn, "WillowPlayerPawn"):
        return Block   # in a vehicle: only the class's own knows what to do there
    if not running(pc) and pc.IsActionSkillOnCooldown() and pc.SkillCooldownPool.Data.ConsumptionRate <= 0:
        pc.ResetSkillCooldown()   # neither running nor counting down: it would never be ready again
    return None
