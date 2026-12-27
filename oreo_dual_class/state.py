"""
Which second class each character has, the points in it, and whose action skill is chosen.

The save file never sees any of it: every save the game writes has only the class's own skills, with the points spent in the
second class counted as not spent (_on_generate). The rest is in settings/oreo_dual_class_builds.json, keyed by the save's
own guid. So without the mod the character is simply its normal self with those points to spend.

The second class brings BONUS points, as in Wonderlands. The save never has those either. Only when nearly everything was
spent on the class's own skills the save is short of them: "debt" is how many, and that's taken off the next time.
"""

from __future__ import annotations

import json
import sys
import time
from typing import Any

from mods_base import SETTINGS_DIR, hook
from unrealsdk.hooks import Block, Type

from . import actions, downed, engine, gear, links, tree, visuals

FILE = SETTINGS_DIR / "oreo_dual_class_builds.json"
PC = "WillowGame.WillowPlayerController:"
LOOK_S = 1.0      # how often to look whether something is to be done
SETTLE_S = 0.4    # after a character was loaded

# when a character may pick its second class
LEVEL, HALFWAY, TVHM, UVHM = range(4)
unlock = [HALFWAY]
unlock_level = [13]
each_playthrough = [False]   # single class again at the start of every playthrough, until it's unlocked there too
locked_in = [True]           # the picked class stays until the story is beaten, as in Wonderlands
at_station = [True]          # after that it only changes with a respec at a Quick-Change station, as in Wonderlands
BONUS = 2                    # skill points for having a second class, as in Wonderlands
STORY_HALF = 10              # of the 19 story missions: Sanctuary has just taken off
changed: list[Any] = []     # called when the class or the action skill changes
told: list[Any] = []        # called once per character when the second class is unlocked (True: it happened just now)
respecced: list[Any] = []   # called after a respec at a station that lets the class be changed

_data: dict[str, dict[str, Any]] = {}
_loaded = [False]
_active = [""]              # key of the character the second class is on right now
_look = [0.0]               # when to look again
_busy = [False]             # our own calls: don't react to them
_waiting = [""]             # key of the character that was seen without the unlock
_paid = [""]                # key of the character that bought a respec and may change its class
_buying = [False]


def _load() -> None:
    if _loaded[0]:
        return
    _loaded[0] = True
    try:
        _data.update(json.loads(FILE.read_text(encoding="utf-8")))
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as exc:
        engine.error(f"builds couldn't be read, kept as .bad: {exc!r}")
        try:
            FILE.replace(FILE.with_suffix(".bad"))
        except OSError:
            pass


def _store() -> None:
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_data, indent=1), encoding="utf-8")
        tmp.replace(FILE)
    except OSError as exc:
        engine.error(f"build not written: {exc!r}")


_whose: list[tuple[int, str]] = [(0, "")]   # the world, and the guid of the character in it


def _guid(pc: Any) -> str:
    """The save's own id. Remembered: the game takes 70 ms to hand out its save."""
    world = pc.WorldInfo._get_address()
    if _whose[0][0] != world or not _whose[0][1]:
        save = pc.GetCachedSaveGame()
        g = save.SaveGuid if save is not None else None
        _whose[0] = (world, "-".join(f"{int(v) & 0xFFFFFFFF:08x}" for v in (g.A, g.B, g.C, g.D)) if g is not None else "")
    return _whose[0][1]


def _key(pc: Any) -> str:
    """Which build is this character's. Saves people download or copy can share one id (a whole set of level 80s does), so
    the hunter counts too: each of them has its own second class."""
    guid, own = _guid(pc), tree.hunter_of(pc)
    if not guid or own is None:
        return guid
    _load()
    key = f"{guid}:{own.key}"
    old = _data.get(guid)
    if old is not None and key not in _data and old.get("class") != own.key:   # written before 1.0.2: the first one gets it
        _data[key] = _data.pop(guid)
    return key


def entry(pc: Any) -> dict[str, Any]:
    _load()
    return _data.get(_key(pc), {})


def is_on() -> bool:
    return bool(_active[0])


# ---------------------------------------------------------------- may it be on

_plot: dict[int, tuple[int, list[int]]] = {}   # playthrough -> how many missions it lists, which of them are the story's


def _story(pc: Any, playthrough: int) -> int:
    """How many of the 19 story missions are done in that playthrough."""
    if playthrough >= len(pc.MissionPlaythroughs):
        return 0
    missions = pc.MissionPlaythroughs[playthrough].MissionList
    n = len(missions)
    if _plot.get(playthrough, (-1,))[0] != n:
        _plot[playthrough] = (n, [i for i in range(n) if (d := missions[i].MissionDef) is not None and d.bPlotCritical and d.DlcExpansion is None])
    return sum(1 for i in _plot[playthrough][1] if int(missions[i].Status) == 4)


def _beaten(pc: Any) -> int:
    """How many playthroughs this character has finished."""
    return int(pc.PlayerReplicationInfo.HighestCompletedPlayThrough)


_open: list[Any] = [None]   # the character, playthrough and options the unlock was last seen with: it stays


def locked(pc: Any) -> str:
    """Why this character has no second class yet ("" = it can have one)."""
    key = (_key(pc), int(pc.GetCurrentPlaythrough()), unlock[0], unlock_level[0], each_playthrough[0])
    if key == _open[0]:
        return ""
    reason = _locked(pc)
    if not reason:
        _open[0] = key
    return reason


def _locked(pc: Any) -> str:
    now = int(pc.GetCurrentPlaythrough())
    far = now if each_playthrough[0] else max(now, _beaten(pc))
    if unlock[0] == LEVEL:
        return "" if engine.player_level() >= unlock_level[0] else f"Your second class unlocks at level {unlock_level[0]}."
    if unlock[0] == HALFWAY:
        if (not each_playthrough[0] and _beaten(pc)) or _story(pc, now) >= STORY_HALF:
            return ""
        return "Your second class unlocks halfway through the story, after Rising Action."
    if unlock[0] == TVHM:
        return "" if far >= 1 else "Your second class unlocks in True Vault Hunter Mode."
    return "" if far >= 2 else "Your second class unlocks in Ultimate Vault Hunter Mode."


def stuck(pc: Any) -> bool:
    """The picked class can't be changed yet."""
    return locked_in[0] and bool(entry(pc).get("class")) and final(pc)


def final(pc: Any) -> bool:
    """The story the second class is unlocked in isn't beaten."""
    n = int(pc.GetCurrentPlaythrough()) if each_playthrough[0] else {TVHM: 1, UVHM: 2}.get(unlock[0], 0)
    return _beaten(pc) <= n and _story(pc, n) < 19


def fixed(pc: Any) -> str:
    """Why the class can't be changed now ("" = it can)."""
    if stuck(pc):
        return "You're locked in with your second class until you beat the story."
    if at_station[0] and entry(pc).get("class") and _paid[0] != _key(pc):
        return "To change your second class, respec at a Quick-Change station."
    return ""


def _other_mode(pc: Any) -> bool:
    """Oreo Interactive's Randomized Vault Hunter and Hunter Shift make a skill tree of their own: theirs goes first."""
    for name in ("oreo_interactive.vault", "oreo_interactive.shift", "randomized_vault_hunter", "hunter_shift"):
        mode = sys.modules.get(name + ".state")
        if mode is None:
            continue
        alone = getattr(sys.modules.get(name), "mod", None)   # the separate mods can be turned off, and remember who had them on
        if alone is not None and not alone.is_enabled:
            continue
        mode._load()   # (its own entry() asks the game for the save every time)
        if mode.is_on() or (mode._data.get(_guid(pc)) or {}).get("on"):
            return True
    return False


def why_not(pc: Any) -> str:
    """Why there's no second class for this character now ("" = there can be)."""
    if pc is None or pc.WorldInfo is None or str(pc.WorldInfo.GetMapName(False)).lower() == "menumap" or pc.PlayerSkillTree is None \
            or not engine.is_a(pc.Pawn, "WillowPlayerPawn") or not _guid(pc):
        return "Load a character first (and get out of the car)."
    if tree.hunter_of(pc) is None:
        return "This character isn't one of the six Vault Hunters."
    if int(pc.WorldInfo.NetMode) == 3:
        return "In co-op this only works for the host."
    if reason := locked(pc):
        return reason
    if _other_mode(pc):
        return "Turn off Randomized Vault Hunter or Hunter Shift first."
    return ""


# ---------------------------------------------------------------- on / off

def _points(pc: Any, change: int) -> None:
    info = pc.PlayerReplicationInfo
    info.GeneralSkillPoints = max(0, int(info.GeneralSkillPoints) + change)


def _put_on(pc: Any, e: dict[str, Any]) -> None:
    h, own = tree.HUNTERS[e["class"]], tree.hunter_of(pc)
    _busy[0] = True
    try:
        tree.load(h)   # (cost asks the skills themselves)
        wanted = {p: int(g) for p, g in e["skills"].items()}
        price = tree.cost(wanted)
        extra = BONUS - int(e.get("debt", 0))
        if price > int(pc.PlayerReplicationInfo.GeneralSkillPoints) + extra:   # the points went elsewhere while the mod was off
            wanted, price = {}, 0
        tree.apply(pc, h, wanted)
        _points(pc, extra - price)
        _active[0] = _key(pc)
        for part, args in ((visuals, (h.key,)), (links, (own.action, h.action)), (downed, ())):
            try:
                part.enable(*args)
            except Exception as exc:  # noqa: BLE001 - one part failing must not take the others with it
                engine.error(f"{part.__name__}: {exc!r}")
        actions.select(pc, _chosen(pc))
        gear.put_on(pc, int(e.get("com", 0)))
    finally:
        _busy[0] = False


def _normal(pc: Any, e: dict[str, Any], free: int) -> int:
    """The free points the character has without the second class, when it has that many with it."""
    left = free + tree.cost(tree.grades(pc)) - BONUS
    e["debt"] = max(0, -left)
    return max(0, left)


def _keep(pc: Any) -> None:
    """The points as they are now into our own record."""
    e = _data.get(_active[0])
    if e is not None and tree.is_applied(pc):   # else a map is loading: the record is right
        e["skills"] = tree.grades(pc)
        e["com"] = gear.worn_second(pc, e["class"])


def take_off(pc: Any) -> None:
    """The normal character again, with the points of the second class to spend. The record stays."""
    if not is_on():
        return
    _keep(pc)
    _busy[0] = True
    try:
        for part in (downed, links, visuals):
            try:
                part.disable()
            except Exception as exc:  # noqa: BLE001 - the normal character comes back whatever happens
                engine.error(f"{part.__name__}: {exc!r}")
        if tree.is_applied(pc):
            gear.take_off(pc, tree.second(pc).key)
            info = pc.PlayerReplicationInfo
            left = _normal(pc, _data[_active[0]], int(info.GeneralSkillPoints))
            actions.select(pc, tree.hunter_of(pc).key)
            actions.restore(pc)
            tree.restore(pc)
            info.GeneralSkillPoints = left
    finally:
        _busy[0] = False
        _active[0] = ""
    _store()


def choose(pc: Any, key: str) -> str:
    """This hunter as the second class ("" = none). A different one than before: all its points come back. Why not, or ""."""
    if reason := why_not(pc):
        return reason
    if key and key == tree.hunter_of(pc).key:
        return "That's the one you're playing as. Pick another."
    e = entry(pc)
    if key != e.get("class", "") and (reason := fixed(pc)):
        return reason
    if actions.running(pc) or pc.Pawn.IsInjured():
        return "Not while your action skill is running or you're down."
    if key != e.get("class", ""):
        take_off(pc)
        _data[_key(pc)] = {"class": key, "skills": {}, "use": e.get("use", "own") if key else "own", "told": True,
                            "debt": entry(pc).get("debt", 0)}
        _paid[0] = ""
        if key:
            _put_on(pc, _data[_key(pc)])
        _store()
    _tell()
    return ""


def use(pc: Any, which: str) -> str:
    """The action skill: "own" or "second". Why not, or ""."""
    if reason := why_not(pc):
        return reason
    if not is_on():
        return "Pick a second class first."
    if actions.running(pc):
        return "Not while your action skill is running."
    if pc.Pawn.IsInjured():
        return "Not while you're down."
    e = _data[_active[0]]
    e["use"] = which
    actions.select(pc, _chosen(pc))
    _store()
    _tell()
    return ""


def _chosen(pc: Any) -> str:
    """The hunter whose action skill was picked."""
    e = _data[_active[0]]
    return e["class"] if e["use"] == "second" else tree.hunter_of(pc).key


def _tell() -> None:
    for fn in changed:
        fn()


# ---------------------------------------------------------------- following the game

@hook(PC + "ApplySkillSaveGameData", Type.POST)
def _on_apply(obj: Any, _args: Any, _ret: Any, _func: Any) -> None:
    """A character's skills were just read from its save (loading in, every map change): ours go back on a moment later."""
    if not _busy[0] and obj == engine.pc():
        _active[0], _open[0], _whose[0] = "", None, (0, "")
        _plot.clear()
        _look[0] = time.monotonic() + SETTLE_S


@hook(PC + "GeneratePlayerSaveGame", Type.PRE)
def _before_save(obj: Any, _args: Any, _ret: Any, _func: Any) -> None:
    if is_on() and obj == engine.pc():
        actions.lend(obj, False)


@hook(PC + "GeneratePlayerSaveGame", Type.POST)
def _on_generate(obj: Any, _args: Any, ret: Any, _func: Any) -> None:
    """The game made a save: the second class's skills come out of it, their points go back in."""
    if not is_on() or obj != engine.pc():
        return
    actions.lend(obj, True)
    if ret is None or not tree.is_applied(obj):
        return
    out = {*tree.theirs(obj), tree.second(obj).action}
    data = ret.SkillData
    for i in range(len(data) - 1, -1, -1):   # in place: a filtered list assigned back holds references into the same array
        d = data[i].SkillDefinition
        if d is not None and d._path_name() in out:
            del data[i]
    _keep(obj)
    # (the save's own number is no use: the game cuts it down to what the level allows with everything in the tree)
    ret.GeneralSkillPoints = _normal(obj, _data[_active[0]], int(obj.PlayerReplicationInfo.GeneralSkillPoints))
    gear.out_of_save(ret, tree.second(obj).key)
    _store()


@hook(PC + "ResetSkillTree", Type.PRE)
def _before_reset(obj: Any, _args: Any, _ret: Any, _func: Any) -> None:
    """Points handed back: the free one in the second action skill isn't one."""
    if is_on() and not _busy[0] and obj == engine.pc():
        actions.lend(obj, False)


def _sync(*_: Any) -> None:
    """The action skill's own point came or went: the chosen one fits it again."""
    pc = engine.pc()
    if is_on() and tree.is_applied(pc):
        actions.select(pc, _chosen(pc))


@hook(PC + "ResetSkillTree", Type.POST)
def _on_reset(obj: Any, _args: Any, _ret: Any, _func: Any) -> None:
    if is_on() and not _busy[0] and obj == engine.pc():
        engine.later(0.0, _sync)
        if _buying[0] and at_station[0] and not stuck(obj):
            _paid[0] = _key(obj)
            for fn in respecced:
                engine.later(0.5, fn, playing=True)   # once the station is closed


@hook("WillowGame.CustomizationGFxMovie:CacheSkillBranchDescriptions", Type.POST)
def _on_station(obj: Any, _args: Any, _ret: Any, _func: Any) -> None:
    """The Quick-Change station only sells a respec to a character with points in its own trees. The second class counts too,
    and with no points at all a respec is still how the class is changed."""
    if is_on():
        obj.bHasSpentSkillPoints = True


@hook(PC + "ServerPurchaseSkillTreeReset", Type.PRE)
def _before_buy(obj: Any, _args: Any, _ret: Any, _func: Any) -> None:
    _buying[0] = obj == engine.pc()


@hook(PC + "ServerPurchaseSkillTreeReset", Type.POST)
def _after_buy(_obj: Any, _args: Any, _ret: Any, _func: Any) -> None:
    _buying[0] = False


@hook("WillowGame.WillowItem:IsPlayerRestricted", Type.PRE)
def _on_restricted(obj: Any, _args: Any, _ret: Any, _func: Any) -> Any:
    """May this class mod be worn: the second class's too."""
    if not is_on() or obj.Class.Name != "WillowClassMod" or gear.hunter_for(obj) != _data[_active[0]].get("class"):
        return None
    return Block, False


@hook(PC + "ServerUpgradeSkill", Type.POST)
def _on_upgrade(obj: Any, args: Any, _ret: Any, _func: Any) -> None:
    own = tree.hunter_of(obj) if is_on() and not _busy[0] and obj == engine.pc() else None
    if own is not None and args.Skill is not None and args.Skill._path_name() == own.action:
        engine.later(0.0, _sync)


@hook(PC + "StartActionSkill", Type.PRE)
def _on_key(obj: Any, _args: Any, _ret: Any, _func: Any) -> Any:
    if not is_on() or obj != engine.pc():
        return None
    try:
        return actions.on_key(obj)
    except Exception as exc:  # noqa: BLE001 - the key must keep working
        engine.error(f"action skill: {exc!r}")
        return None


HOOKS = (_on_apply, _before_save, _on_generate, _before_reset, _on_reset, _on_station, _before_buy, _after_buy, _on_restricted, _on_upgrade, _on_key)


def _check() -> None:
    now = time.monotonic()
    if now < _look[0]:
        return
    _look[0] = now + LOOK_S
    pc = engine.pc()
    if pc is None or pc.WorldInfo is None or pc.WorldInfo.Pauser is not None:
        return
    if is_on():
        if _other_mode(pc) or (locked(pc) and not actions.running(pc)):   # turned on just now, or a setting was changed
            take_off(pc)
            _tell()
            return
        if not tree.is_applied(pc) or not engine.is_a(pc.Pawn, "WillowPlayerPawn"):   # loading, or driving
            return
        tree.open_second(pc)
        downed.look(pc)
        if not actions.running(pc) and not pc.Pawn.IsInjured() and actions.current(pc) != _chosen(pc):
            _sync()   # the character had borrowed another hunter's action skill
        return
    if why_not(pc):
        if locked_now(pc):
            _waiting[0] = _key(pc)
        return
    e = entry(pc)
    if e.get("class") and not actions.running(pc) and not pc.Pawn.IsInjured():
        _look[0] = now + 5.0   # if it fails, not again every second
        _put_on(pc, e)
        _tell()
    elif not e.get("told"):
        _data[_key(pc)] = {"class": "", "skills": {}, "use": "own", "told": True}
        _store()
        for fn in told:
            fn(_waiting[0] == _key(pc))


def locked_now(pc: Any) -> bool:
    """A character is being played, and it just hasn't unlocked its second class."""
    return pc.PlayerSkillTree is not None and tree.hunter_of(pc) is not None and engine.is_a(pc.Pawn, "WillowPlayerPawn") \
        and bool(_guid(pc)) and bool(locked(pc))


def frame() -> None:
    try:
        _check()
    except Exception as exc:  # noqa: BLE001
        engine.error(repr(exc))


def step_aside() -> None:
    """Another mode is about to make its own skill tree from the normal character: called by those modes."""
    pc = engine.pc()
    if pc is not None:
        take_off(pc)


def shutdown() -> None:
    step_aside()
