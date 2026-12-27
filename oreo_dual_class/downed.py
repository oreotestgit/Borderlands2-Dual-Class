"""
Skills that replace Fight For Your Life (Krieg's Light the Fuse, Wilhelm's Termination Protocols), with the other class's
body or action skill.

Being down by those rules takes six things that only that hunter's class has: the rules themselves (its
CharacterInjuredDefinitionOverride), a set of controls and its buttons (fire throws the dynamite), the body's own script (it puts the
dynamite in the hands), the arms that hold it, and the body's animations. The bleeding out only starts when the one of
falling down ends, so one that isn't there or gets cut off means being down forever: arms and animations have to be in
place before it starts. All six are lent while the skill has a point / while down.
"""

from __future__ import annotations

import time
from typing import Any

import unrealsdk
from unrealsdk.hooks import Type, add_hook, remove_hook
from unrealsdk.unreal import BoundFunction, WeakPointer

from . import actions, engine, tree, visuals

KEEP = 0x4000  # RF_Standalone: not garbage collected
NAME = "oreo_dual_downed"
STATE = "WillowGame.WillowPlayerPawn:SetInjuredState"
FALL = "WillowGame.WillowPlayerPawn:injured.BeginState"
FALLEN = "WillowGame.WillowPlayerPawn:injured.SwitchToSidearm"
FALLING, BLEEDING = 1, 2   # InjuredState
STUCK_S = 5.0              # falling takes less than this
SKILLS = {
    "krieg": "GD_Lilac_Skills_Mania.Skills.LightTheFuse",
    "wilhelm": "GD_Enforcer_Skills.Dreadnought.TerminationProtocols",
}

RULES = {
    "krieg": "GD_Lilac_Psycho_Streaming.Character.PsychoInjuredDefinitionOverride",
    "wilhelm": "GD_Enforcer_Streaming.Character.EnforcerInjuredDefinitionOverride",
}

_who = [""]                      # whose rules the played class has now
_class: list[Any] = [None]       # weak: the played class they were put in
_script: list[Any] = [0, None]   # the pawn that has the other body's script, and that script (weak)
_devices: list[Any] = [None, ()]   # weak: the button map that has the other hunter's too, and how long its lists were
_moves: list[Any] = []           # weak: the other body's animations that being down takes
_down = [False]                  # down by those rules: controls and arms are theirs
_since = [0.0]                   # when that started


def _wanted(pc: Any) -> str:
    """The hunter whose skill for being down has a point. The second class's first: the own one needs less help."""
    for h in (tree.second(pc), tree.hunter_of(pc)):
        skill = engine.find("SkillDefinition", SKILLS[h.key]) if h is not None and h.key in SKILLS else None
        if skill is not None and pc.GetSkillGrade(skill) > 0:
            return h.key
    return ""


def _rules(pc: Any, hunter: str) -> None:
    """That hunter's rules in the played class ("": as it was)."""
    old = _class[0]() if _class[0] is not None else None
    if old is not None:
        old.CharacterInjuredDefinitionOverride = None
    _class[0] = None
    _moves.clear()
    if not hunter or hunter == tree.hunter_of(pc).key:
        return
    theirs = actions.class_of(hunter)
    visuals.body(hunter)   # its package is loaded with it
    # The class only names its rules until somebody has been down as that hunter: then the game puts them in and clears the name.
    path = ".".join(n for n in map(str, theirs.InjuredDefOverridePath.PathComponentNames) if n != "None")
    rules = theirs.CharacterInjuredDefinitionOverride or (path and engine.find("InjuredDefinition", path)) or engine.find("InjuredDefinition", RULES[hunter])
    if rules is None:
        engine.error(f"downed: no rules found for {hunter}")
        return
    rules.ObjectFlags |= KEEP
    pc.PlayerClass.CharacterInjuredDefinitionOverride = rules
    _class[0] = WeakPointer(pc.PlayerClass)
    needed = {str(a.AnimName) for a in (rules.InjuredSpecialMoveOverride, rules.InjuredPreDeathAnim) if a is not None}
    base = list(visuals.archetype(hunter).Mesh.AnimSets)
    packages = {a._path_name().split(".")[0] for a in base if a is not None}
    for a in unrealsdk.find_all("AnimSet"):
        if a in base or a._path_name().split(".")[0] in packages and any(str(q.SequenceName) in needed for q in a.Sequences if q is not None):
            a.ObjectFlags |= KEEP
            _moves.append(WeakPointer(a))


def _lend_moves(pawn: Any) -> None:
    """Before the own sets: those count more, so only what's missing comes from the other body."""
    mine = list(pawn.Mesh.AnimSets)
    more = [a for a in (m() for m in _moves) if a is not None and a not in mine]
    if more:
        pawn.Mesh.AnimSets = [*more, *mine]
        pawn.Mesh.UpdateAnimations()


def _take_moves(pawn: Any) -> None:
    lent = [m() for m in _moves]
    mine = list(pawn.Mesh.AnimSets)
    left = [a for a in mine if a not in lent]
    if len(left) != len(mine):
        pawn.Mesh.AnimSets = left
        pawn.Mesh.UpdateAnimations()


LISTS = ("PCInputDevices", "XboxInputDevices", "PS3InputDevices")


def _buttons(pc: Any, hunter: str) -> None:
    """That hunter's buttons work too (only his mouse has the left button for throwing). "": the class's own again."""
    old = _devices[0]() if _devices[0] is not None else None
    if old is not None:
        for name, n in zip(LISTS, _devices[1]):
            setattr(old, name, list(getattr(old, name))[:n])
    changed = old is not None
    _devices[:] = [None, ()]
    if hunter and hunter != tree.hunter_of(pc).key:
        mine, theirs = pc.PlayerClass.InputDeviceCollection, actions.class_of(hunter).InputDeviceCollection
        _devices[:] = [WeakPointer(mine), tuple(len(getattr(mine, name)) for name in LISTS)]
        for name in LISTS:
            have = list(getattr(mine, name))
            setattr(mine, name, [*have, *(d for d in getattr(theirs, name) if d not in have)])
        changed = True
    own = tree.hunter_of(pc)
    if changed and own is not None:   # (none: the character is gone already, the main menu)
        pc.SetupInputDevices()   # the game's own: reads the lists again and puts the player's key bindings on top
        actions.controls(pc, actions.current(pc) or own.key)   # that also dropped the ones in use


def _kernel() -> Any:
    return engine.cls("BehaviorKernel").ClassDefaultObject


def _run_script(pc: Any, hunter: str) -> None:
    """The other body's script runs on this pawn too (once per pawn). It only waits for its skills to call it."""
    pawn = pc.Pawn
    if not hunter or hunter == visuals.hunter_of(pawn) or _script[0] == pawn._get_address():
        return
    events = visuals.body(hunter).PlayerEventDef
    script = events.GetBehaviorProviderDefinition() if events is not None else None
    if script is None:
        return
    _kernel().IntializeBehaviorProviderForConsumer(pawn.GetBehaviorConsumerHandle(), script)
    _script[:] = [pawn._get_address(), WeakPointer(script)]


def _stop_script(pc: Any) -> None:
    pawn, script = pc.Pawn, _script[1]() if _script[1] is not None else None
    if script is not None and pawn is not None and pawn._get_address() == _script[0]:
        _kernel().RemoveBehaviorProviderFromConsumer(pawn.GetBehaviorConsumerHandle(), script)
    _script[:] = [0, None]


def look(pc: Any) -> None:
    """Now and then: is everything in place for the next time down."""
    pawn = pc.Pawn
    if not engine.is_a(pawn, "WillowPlayerPawn"):
        return
    if _down[0] != _by_rules(pawn):
        _changed()
    if _down[0] and int(pawn.InjuredState) == FALLING and time.monotonic() - _since[0] > STUCK_S \
            and pc.WorldInfo.Pauser is None:   # whatever went wrong with the animation: the game goes on
        BoundFunction(unrealsdk.find_object("Function", FALLEN), pawn)()
    if pawn.IsInjured():
        return
    who = _wanted(pc)
    if who != _who[0] or _lost(pc):
        _stop_script(pc)
        _rules(pc, who)
        _buttons(pc, who)
        _who[0] = who
    _run_script(pc, who)


def _lost(pc: Any) -> bool:
    """A character was loaded: the class can be a new object, without what was lent to the old one."""
    if not _who[0] or _who[0] == tree.hunter_of(pc).key:
        return False
    mine = _class[0]() if _class[0] is not None else None
    return mine is None or mine != pc.PlayerClass or mine.CharacterInjuredDefinitionOverride is None


def _by_rules(pawn: Any) -> bool:
    return bool(_who[0]) and bool(pawn.IsInjured()) and pawn.UseInjuredDefinitionOverride > 0


def _changed() -> None:
    """Went down, or is up again (or dead)."""
    pc = engine.pc()
    pawn = pc.Pawn if pc is not None else None
    if not engine.is_a(pawn, "WillowPlayerPawn"):
        return
    down = _by_rules(pawn)
    if down == _down[0]:
        return
    _down[0] = down
    if down:
        _since[0] = time.monotonic()
        actions.controls(pc, _who[0])
        if not visuals.held():
            _arms(pc)
        engine.drop_shield(pawn)
    else:
        actions.controls(pc, actions.current(pc) or tree.hunter_of(pc).key)
        visuals.hold(pc, "")
        _take_moves(pawn)


def _arms(pc: Any) -> None:
    visuals.hold(pc, _who[0])
    _lend_moves(pc.Pawn)
    pc.Pawn.UpdateInjuredOverrideAnimNode()   # (looked for in the arms' own animation tree)


def _on_fall(obj: Any, _args: Any, _ret: Any, _func: Any) -> None:
    try:
        if _who[0] and engine.same(obj, engine.pawn()) and obj.UseInjuredDefinitionOverride > 0:
            _arms(engine.pc())
    except Exception as exc:  # noqa: BLE001
        engine.error(f"downed: {exc!r}")


def _on_state(obj: Any, _args: Any, _ret: Any, _func: Any) -> None:
    if _who[0] and engine.same(obj, engine.pawn()):
        engine.later(0.0, _changed)


def _new_world() -> None:
    _script[:] = [0, None]
    _down[0] = False


def enable() -> None:
    remove_hook(STATE, Type.POST, NAME)
    add_hook(STATE, Type.POST, NAME, _on_state)
    remove_hook(FALL, Type.PRE, NAME)
    add_hook(FALL, Type.PRE, NAME, _on_fall)
    engine.world_changed[NAME] = _new_world


def disable() -> None:
    remove_hook(STATE, Type.POST, NAME)
    remove_hook(FALL, Type.PRE, NAME)
    engine.world_changed.pop(NAME, None)
    pc = engine.pc()
    if _down[0] and pc is not None and pc.bWeaponsRestricted:   # Krieg's skill put the guns away, and won't be there to give them back
        pc.SetWeaponsRestricted(False, True, False, True)
    _down[0] = False
    _who[0] = ""
    visuals.hold(pc, "")
    if pc is not None:
        if engine.is_a(pc.Pawn, "WillowPlayerPawn"):
            _take_moves(pc.Pawn)
        _stop_script(pc)
        _rules(pc, "")
        _buttons(pc, "")
