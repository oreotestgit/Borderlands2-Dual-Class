"""
The second class's three skill trees next to the character's own three, in the player's live skill tree, and the skill
screen's pages for them. Game thread only.

The class's own definitions are only changed for the moment the tree is built: the game itself (loading a save, a map
change) always builds the normal tree, and apply() goes on top.
"""

from __future__ import annotations

import time
from typing import Any, NamedTuple

import unrealsdk
from unrealsdk import logging
from unrealsdk.hooks import Block, Type, add_hook, remove_hook
from unrealsdk.unreal import WeakPointer

KEEP = 0x4000  # RF_Standalone: not garbage collected
TREES = 6
POST_RENDER = "WillowGame.WillowGameViewportClient:PostRender"
PACKAGES = {
    "maya": "GD_Siren_Streaming_SF", "salvador": "GD_Mercenary_Streaming_SF", "zero": "GD_Assassin_Streaming_SF",
    "axton": "GD_Soldier_Streaming_SF", "gaige": "GD_Tulip_Mechro_Streaming_SF", "krieg": "GD_Lilac_Psycho_Streaming_SF",
}


class Hunter(NamedTuple):
    key: str
    name: str
    title: str                  # the class name on the skill screen
    tree: str                   # SkillTreeDefinition, also the player class's SkillTreePath
    root: str                   # its action skill branch
    branches: tuple[str, ...]   # its own three branches, left to right (the normal game's)
    action: str                 # its action skill


def _h(key: str, name: str, title: str, tree: str, pkg: str, root: str, branches: tuple[str, ...], action: str) -> Hunter:
    return Hunter(key, name, title, tree, f"{pkg}.{root}", tuple(f"{pkg}.{b}" for b in branches), action)


HUNTERS: dict[str, Hunter] = {h.key: h for h in (
    _h("maya", "Maya", "Siren", "GD_Siren_Streaming.SkillTree.SkillTree_Siren",
       "GD_Siren_Skills.SkillTree", "Branch_ActionSkill_Phaselock",
       ("Branch_Motion", "Branch_Harmony", "Branch_Cataclysm"), "GD_Siren_Skills.Phaselock.Skill_Phaselock"),
    _h("salvador", "Salvador", "Gunzerker", "GD_Mercenary_Streaming.SkillTree.SkillTree_Mercenary",
       "GD_Mercenary_Skills.SkillTree", "Branch_ActionSkill_DualWield",
       ("Branch_GunLust", "Branch_Rampage", "Branch_Brawn"), "GD_Mercenary_Skills.ActionSkill.Skill_Gunzerking"),
    _h("zero", "Zer0", "Assassin", "GD_Assassin_Streaming.SkillTree.SkillTree_Assassin",
       "GD_Assassin_Skills.SkillTree", "Branch_ActionSkill_Deception",
       ("Branch_Sniping", "Branch_Cunning", "Branch_Bloodshed"), "GD_Assassin_Skills.ActionSkill.Skill_Deception"),
    _h("axton", "Axton", "Commando", "GD_Soldier_Streaming.SkillTree.SkillTree_Soldier",
       "GD_Soldier_Skills.SkillTree", "Branch_ActionSkill_Turret",
       ("Branch_Guerrilla", "Branch_Gunpowder", "Branch_Survival"), "GD_Soldier_Skills.Scorpio.Skill_Scorpio"),
    _h("gaige", "Gaige", "Mechromancer", "GD_Tulip_Mechro_Streaming.SkillTree.SkillTree_Mechromancer",
       "GD_Tulip_Mechromancer_Skills.SkillTrees", "Branch_ActionSkill_SummonDeathTrap",
       ("Branch_BestFriendsForever", "Branch_LittleBigTrouble", "Branch_EmbracingChaos"),
       "GD_Tulip_Mechromancer_Skills.Action.Skill_DeathTrap"),
    _h("krieg", "Krieg", "Psycho", "GD_Lilac_Psycho_Streaming.SkillTree.SkillTree_LilacPlayerClass",
       "GD_Lilac_SkillsBase.SkillTree", "Branch_ActionSkill_Pyromania",
       ("Branch_Bloodlust", "Branch_Mania", "Branch_Hellborn"), "GD_Lilac_SkillsBase.ActionSkill.Skill_Psycho"),
)}


def _find(cls: str, path: str) -> Any:
    try:
        return unrealsdk.find_object(cls, path)
    except ValueError:
        return None


def _branch(path: str) -> Any:
    return _find("SkillTreeBranchDefinition", path)


# ---------------------------------------------------------------- the hunters' packages

def _objects(h: Hunter) -> tuple[Any, ...]:
    return (_find("SkillTreeDefinition", h.tree), _branch(h.root), _find("SkillDefinition", h.action), *(_branch(b) for b in h.branches))


def _loaded(h: Hunter) -> bool:
    return all(o is not None and o.ObjectFlags & KEEP for o in _objects(h))


def load(h: Hunter) -> None:
    """That hunter's skills in memory and safe from garbage collection."""
    if _loaded(h):
        return
    if any(o is None for o in _objects(h)):   # (the game can let go of the tree itself and keep its branches)
        unrealsdk.load_package(PACKAGES[h.key])
    # Only the hunter's own trees and what's in them. Never everything of a class: an equipped relic makes a
    # SkillDefinition inside the map, and that one kept alive holds the old world: a fatal error on the next map change.
    for o in (_find("SkillTreeDefinition", h.tree), _branch(h.root), *(_branch(b) for b in h.branches)):
        if o is None:
            continue
        o.ObjectFlags |= KEEP
        if o.Class.Name != "SkillTreeBranchDefinition":
            continue
        if o.Layout is not None:
            o.Layout.ObjectFlags |= KEEP
        for tier in o.Tiers:
            for s in tier.Skills:
                if s is not None:
                    s.ObjectFlags |= KEEP
    if not _loaded(h):
        raise RuntimeError(f"{h.name}'s skill trees not found")


def hunter_of(pc: Any) -> Hunter | None:
    """The played character's own hunter."""
    path = pc.PlayerClass.SkillTreePath if pc is not None and pc.PlayerClass is not None else None
    return next((h for h in HUNTERS.values() if h.tree == path), None)


_cells: dict[str, list[list[str | None]]] = {}


def cells(branch: Any) -> list[list[str | None]]:
    """A branch as shown: rows of three skill paths (None = empty)."""
    path = branch._path_name()
    if path not in _cells:
        rows: list[list[str | None]] = []
        for tier, layout in zip(branch.Tiers, branch.Layout.Tiers):
            names = iter([s._path_name() for s in tier.Skills if s is not None])   # hidden helpers come after the shown ones
            rows.append([next(names, None) if on else None for on in layout.bCellIsOccupied][:3])
        _cells[path] = rows
    return _cells[path]


def skills(branch: Any) -> tuple[str, ...]:
    return tuple(p for row in cells(branch) for p in row if p)


def pages(pc: Any) -> list[Any]:
    """The six trees on the screen, left to right."""
    return [b.Definition for b in pc.PlayerSkillTree.Branches][1:]


# ---------------------------------------------------------------- the live tree

def second(pc: Any) -> Hunter | None:
    """The second class in the live tree, or None: it's the character's normal one."""
    tree = pc.PlayerSkillTree if pc is not None else None
    if tree is None or len(tree.Branches) != TREES + 1 or tree.Branches[4].Definition is None:
        return None
    path = tree.Branches[4].Definition._path_name()
    return next((h for h in HUNTERS.values() if h.branches[0] == path), None)


def is_applied(pc: Any) -> bool:
    return second(pc) is not None


def _rows(pc: Any) -> dict[str, tuple[Any, int]]:
    return {r.Definition._path_name(): (r.Definition, int(r.Grade)) for r in pc.PlayerSkillTree.Skills if r.Definition is not None}


def theirs(pc: Any) -> dict[str, tuple[Any, int]]:
    """The second class's skills in the live tree, without its action skill: that one is free."""
    h = second(pc)
    if h is None:
        return {}
    paths = {s._path_name() for b in h.branches for tier in _branch(b).Tiers for s in tier.Skills if s is not None}
    return {p: row for p, row in _rows(pc).items() if p in paths}


def grades(pc: Any) -> dict[str, int]:
    """The points in the second class: {skill path: grade}."""
    return {p: g for p, (_, g) in theirs(pc).items() if g > 0}


def cost(wanted: dict[str, int]) -> int:
    """What these grades take in skill points. Hidden helpers (Krieg has some) come free."""
    total = 0
    for path, grade in wanted.items():
        s = _find("SkillDefinition", path)
        if s is not None and not s.DefaultStartingGrade:
            total += int(grade)
    return total


def _own_grades(pc: Any) -> dict[str, int]:
    own, other = hunter_of(pc), theirs(pc)
    lent = {h.action for h in HUNTERS.values() if h != own}   # (another mod can lend any hunter's action skill for a moment)
    return {p: g for p, (_, g) in _rows(pc).items() if g > 0 and p not in other and p not in lent}


# Switching skills off (DeactivateAllSkillTreeSkillsForPlayer) only finishes on the game's next tick, and takes what was
# started since with it. So after a change the invested skills are started a moment later, by a hook of our own: it still
# runs when the mod is turned off right after, and a map change doesn't lose it.
WAKE_S = 0.4       # game time, after the last change
WAKE_AGAIN_S = 1.0   # a second look
WAKE = "oreo_dual_wake"
STARTED_BY_US = (0, 4)   # skill types CheckSkillActivation starts: passive, proficiency (kill skills etc. wait for a trigger)

_waking: dict[str, Any] = {}


def _health(pc: Any) -> float:
    """How full the health bar is. No character yet (loading in): full, as the game spawns you."""
    pawn = pc.Pawn
    top = float(pawn.GetMaxHealth()) if pawn is not None else 0.0
    return min(1.0, float(pawn.GetHealth()) / top) if top > 0 else 1.0


def _refill(pc: Any, part: float) -> None:
    """While the skills were off, max health was lower and cut the health down: back to the same part of the bar."""
    pawn = pc.Pawn
    if pawn is None or pawn.Class.Name != "WillowPlayerPawn" or part <= 0 or pawn.GetHealth() <= 0 or pawn.IsInjured():
        return
    want = part * float(pawn.GetMaxHealth())
    if pawn.GetHealth() < want:
        pawn.SetHealth(want)


def _wake_soon(pc: Any) -> None:
    if "health" not in _waking:   # several changes in a row: how it was before the first
        _waking["health"] = _health(pc)
    _waking.update(pc=WeakPointer(pc), due=pc.WorldInfo.TimeSeconds + WAKE_S, left=2, tries=20, since=time.monotonic())
    remove_hook(POST_RENDER, Type.POST, WAKE)
    add_hook(POST_RENDER, Type.POST, WAKE, _on_wake_frame)


def _on_wake_frame(*_: Any) -> None:
    try:
        pc = _waking["pc"]()
        if pc is None or pc.WorldInfo is None or pc.PlayerSkillTree is None:   # gone, or loading
            done = pc is None or time.monotonic() - _waking["since"] > 60
        else:
            now = pc.WorldInfo.TimeSeconds   # stands still while the game is paused, like the switching off does
            if _waking["due"] - 2 < now < _waking["due"]:
                return
            _waking["left"] -= wake(pc)
            _waking["tries"] -= 1
            _waking["due"] = now + WAKE_AGAIN_S
            done = _waking["left"] <= 0 or _waking["tries"] <= 0
            if done:
                _refill(pc, _waking["health"])
    except Exception as exc:  # noqa: BLE001
        logging.error(f"[Dual Class] skills not started: {exc!r}")
        done = True
    if done:
        _waking.pop("health", None)
        remove_hook(POST_RENDER, Type.POST, WAKE)


def wake(pc: Any) -> bool:
    """
    Starts every invested passive that isn't running, the way the game does. False: some are still being switched off.
    Never call SkillEffectManager.ActivateSkill / DeactivateSkill from Python: a skill that (de)activates another one
    re-enters the function while the SDK has it marked native, and the game hangs for good.
    """
    want = {p: s for p, (s, g) in _rows(pc).items() if g > 0 and int(s.SkillType) in STARTED_BY_US}
    running, ending = set(), set()
    for a in pc.GetSkillManager().ActiveSkills:
        path = a.Definition._path_name() if a.Definition is not None and a.SkillInstigator == pc else None
        if path in want:
            (running if int(a.SkillState) and not a.bWantsToDeactivate else ending).add(path)
    for path, skill in want.items():
        if path not in running and path not in ending:
            pc.CheckSkillActivation(skill)
    return not ending


def _rebuild(pc: Any, h: Hunter, other: Hunter | None, wanted: dict[str, int]) -> None:
    """The live tree made new, with or without a second class, with these grades. The class's own definition is put back."""
    tree = pc.PlayerSkillTree
    root = _branch(h.root)
    own = [_branch(b) for b in h.branches]
    action = _find("SkillDefinition", h.action)
    _close_screen(pc)
    # what's in the old tree has to be switched off while it's still in there, or it keeps running next to the new one
    pc.GetSkillManager().DeactivateAllSkillTreeSkillsForPlayer(pc)
    try:
        if other is not None:
            root.Children = own + [_branch(b) for b in other.branches]
            root.Tiers[0].Skills = [action, _find("SkillDefinition", other.action)]
        # Initialize appends: without this every branch would be in there twice. It also starts Krieg's helpers.
        tree.Branches.clear()
        tree.Tiers.clear()
        tree.Skills.clear()
        tree.bInitialized = False
        tree.Initialize(_find("SkillTreeDefinition", h.tree))
    finally:
        root.Children = own
        root.Tiers[0].Skills = [action]
    for path, (skill, _) in _rows(pc).items():
        if wanted.get(path, 0) > 0:
            tree.SetSkillGrade(skill, min(wanted[path], skill.MaxGrade))
    open_second(pc)
    _wake_soon(pc)


def open_second(pc: Any) -> None:
    """The second class's first rows are open from the start. The game only opens a tree once the own action skill has its
    point, so after a respec nothing could go into the second class before something went into the own one."""
    tree = pc.PlayerSkillTree
    if len(tree.Branches) != TREES + 1:
        return
    for b in range(TREES // 2 + 1, TREES + 1):
        row = tree.Tiers[tree.Branches[b].TierIndices[0]]
        if not row.bUnlocked:
            row.bUnlocked = True


def apply(pc: Any, other: Hunter, wanted: dict[str, int]) -> None:
    """The second class's trees next to the own ones, with these grades in them. The own build stays as it is."""
    h = hunter_of(pc)
    if h is None or pc.PlayerSkillTree is None or other == h:
        raise RuntimeError("no character this works with")
    load(h)
    load(other)
    _rebuild(pc, h, other, {**wanted, **_own_grades(pc)})
    enable()


def restore(pc: Any) -> None:
    """The class's own three trees again, with the points they have."""
    disable()
    h = hunter_of(pc)
    if h is not None and is_applied(pc):
        _rebuild(pc, h, None, _own_grades(pc))


# ---------------------------------------------------------------- the skill screen
# The game's screen has three tree clips (Tree1-3), one in front of the others. Three copies make six; the game's own code
# fills and runs them once its NumBranchesPerTree says 6. What moves them only knows three, so that part is ours:
# both classes next to each other (as in Wonderlands), and a bigger page for each. A button goes through the three views.
# Trees 1-3 are the character's own, 4-6 the second class's.

SKILLS = "_level0.skills"
SCREEN = "WillowGame.SkillTreeGFxObject:"
HOOK = "oreo_dual_tree"
COLORS = (("green", "green"), ("blue", "blue"), ("orange", "red"))   # frames of the border and the fill
BOTH, OWN, SECOND = range(3)   # the views
LEFT, PITCH, GAP, TOP, SCALE = -413.0, 156.0, 56.0, -104.0, 57.0          # both classes
P_LEFT, P_PITCH, P_TOP, P_SCALE, AWAY = 23.0, 210.0, 2.0, 77.0, 700.0    # a class's own page
TITLE_FONT, TITLE_SIZE = "$WillowCompact", 30
TITLE_ON, TITLE_OFF = "FFD23C", "BFE9FF"   # the class whose action skill is chosen, the other one
SLIDE_S = 0.3
SETTLE_S = 0.6   # the screen's own opening animations (0.35 s) end by then
NEXT_KEYS = ("Q", "XboxTypeS_Y")   # the game's own key for its overview: the next view
SIDE_KEYS = {"A": OWN, "D": SECOND, "MouseScrollUp": OWN, "MouseScrollDown": SECOND, "XboxTypeS_LeftTrigger": OWN, "XboxTypeS_RightTrigger": SECOND}
swap: list[Any] = [lambda: "", lambda: ""]   # set from outside: the key that switches action skills, and doing it

_kinds: list[Any] = []
_settle: list[Any] = [0.0, None, 0]   # until when to keep placing things, the screen (WeakPointer), frames so far
_view = [BOTH]        # what's showing, also the next time
_tip = [""]           # the game's own hint for its overview key
_at: dict[int, tuple[float, ...]] = {}     # where each tree is now: x, y, z, scale, alpha
_slide: list[Any] = [0.0, {}]   # when the slide started, where the trees were then


def _val(v: Any) -> Any:
    if not _kinds:
        e = unrealsdk.find_enum("ASType")
        _kinds.extend((e.AS_Number, e.AS_String))
    if isinstance(v, str):
        return unrealsdk.make_struct("ASValue", Type=_kinds[1], S=v)
    return unrealsdk.make_struct("ASValue", Type=_kinds[0], N=float(v))


def _call(movie: Any, path: str, *args: Any) -> None:
    movie.Invoke(f"{SKILLS}.{path}", [_val(a) for a in args])


def _put(movie: Any, clip: str, **values: float) -> None:
    for k, v in values.items():
        movie.SetVariableNumber(f"{SKILLS}.{clip}._{k}", float(v))


def _ours_open(screen: Any) -> Any:
    """The screen's movie, if it shows our tree."""
    movie = screen.Movie
    pc = screen.WPCOwner
    return movie if movie is not None and pc is not None and is_applied(pc) else None


def _close_screen(pc: Any) -> None:
    """An open skill screen still belongs to the old tree: its cells do nothing any more. Opened again it's right."""
    movie = pc.GFxUIManager.GetPlayingMovie() if pc.GFxUIManager is not None else None
    if movie is None or movie.Class.Name != "StatusMenuExGFxMovie" or int(movie.CurrentScreen) != 4 or movie.bClosing:
        return
    movie.bShouldSaveGame = False   # not in the middle of a change: it could put this build into the real save
    movie.Hide()


def _show(movie: Any, clip: str, on: bool) -> None:
    movie.SetVariableBool(f"{SKILLS}.{clip}._visible", on)


def _spots() -> dict[int, tuple[float, ...]]:
    """Where every tree belongs: x, y, z, scale, alpha."""
    if _view[0] == BOTH:
        return {i: (LEFT + PITCH * i + GAP * (i // 3), TOP, 0.0, SCALE, 100.0) for i in range(TREES)}
    # the other class waits, unseen, where it slides in from
    return {i: (P_LEFT + P_PITCH * (i % 3) + AWAY * (1 + i // 3 - _view[0]), P_TOP, 0.0, P_SCALE, 100.0 if 1 + i // 3 == _view[0] else 0.0)
            for i in range(TREES)}


def _titles(movie: Any) -> None:
    """The two class names above their trees, the one whose action skill is chosen in yellow."""
    pc = _screen_pc(movie)
    if pc is None:
        return
    skill = pc.PlayerSkillTree.GetActionSkill()
    now = skill._path_name() if skill is not None else ""
    for side, h in ((OWN, hunter_of(pc)), (SECOND, second(pc))):
        clip = f"{SKILLS}.DualTitle{side}"
        color = TITLE_ON if h.action == now else TITLE_OFF
        movie.SetVariableString(clip + ".htmlText", f'<p align="center"><font face="{TITLE_FONT}" size="{TITLE_SIZE}" color="#{color}">'
                                                    f"{h.title.upper()}</font></p>")
        both = _view[0] == BOTH
        middle = LEFT + PITCH + (PITCH * 3 + GAP) * (side - 1) if both else P_LEFT + P_PITCH
        _put(movie, f"DualTitle{side}", x=middle - 200, y=(TOP - 180 if both else P_TOP - 230))
        _show(movie, f"DualTitle{side}", both or side == _view[0])


def _screen_pc(movie: Any) -> Any:
    screen = movie.SkillTreePanel
    return screen.WPCOwner if screen is not None else None


def _place(screen: Any) -> None:
    """The trees where they belong, or on their way there."""
    movie = _ours_open(screen)
    if movie is None:
        return
    part = min(1.0, max(0.0, (time.monotonic() - _slide[0]) / SLIDE_S))
    part = 1.0 - (1.0 - part) ** 2
    for i, to in _spots().items():
        was = _slide[1].get(i, to)
        x, y, z, scale, alpha = at = tuple(f + (t - f) * part for f, t in zip(was, to))
        if part < 1.0 and at == was == to and _at.get(i) == at:
            continue
        _at[i] = at
        _put(movie, f"Tree{i + 1}", x=x, y=y, z=z, xscale=scale, yscale=scale, alpha=alpha)
        if part >= 1.0:
            _show(movie, f"Tree{i + 1}", alpha > 0)
    if _view[0] == BOTH:   # below the trees: the class and points, the action skill and the description
        _put(movie, "InformationBox", x=-330, y=-14)
        _put(movie, "InformationBox.infoWrapper", x=235, y=56, xscale=70, yscale=70)
        _put(movie, "ActiveAbility", x=-330, y=103)
    else:
        _put(movie, "InformationBox", x=-298.7, y=-28)
        _put(movie, "InformationBox.infoWrapper", x=-114.2, y=-164.5, xscale=100, yscale=100)
        _put(movie, "ActiveAbility", x=-298.7, y=-238.5)
    for clip, size in (("InformationBox", 100), ("ActiveAbility", 82 if _view[0] == BOTH else 100)):
        _put(movie, clip, z=0, xscale=size, yscale=size, alpha=100)


def _arrange(screen: Any, movie: Any) -> None:
    """What a view shows besides where the trees are: cells, names, hints, character."""
    for i, branch in enumerate(pages(screen.WPCOwner)):
        if _view[0] in (BOTH, 1 + i // 3):
            _show(movie, f"Tree{i + 1}", True)
        _show_cells(movie, branch, i)
    _show(movie, "arrowLeft", False)
    _show(movie, "arrowRight", False)
    _titles(movie)
    _character(screen.WPCOwner, False)
    screen.UpdateTooltips()


def _show_cells(movie: Any, branch: Any, i: int) -> None:
    for t, row in enumerate(cells(branch)):
        for c, path in enumerate(row):
            for part in ("Cell", "Highlight", "Rollover"):
                _show(movie, f"Tree{i + 1}.SkillRow{t + 1}.{part}{c + 1}", path is not None)


def _character(pc: Any, shown: bool) -> None:
    """
    The character standing next to the menu. The game takes it away itself when the menu closes, and while the camera has
    no room (a wall behind you), where it would fill the screen.
    """
    pawn = pc.Pawn if pc is not None else None
    if pawn is not None and pawn.Class.Name == "WillowPlayerPawn" and pawn.bViewingThirdPersonMenu:
        pawn.SetMenuMeshVisibility(shown and not pawn.bLastMenuMeshHidden, False)


def _go(screen: Any, view: int) -> None:
    """To that view."""
    movie = _ours_open(screen)
    if movie is None or view == _view[0]:
        return
    _slide[:] = [time.monotonic(), dict(_at)]
    _view[0] = view
    screen.bOverviewMode = view == BOTH   # the game: arrow keys and the gamepad do nothing in there
    if view != BOTH:
        branch = (view - 1) * 3 + 1
        screen.BranchNavPref = branch   # down from the action skill goes into the middle tree
        old = screen.CurrentSkill
        if old is None or _view_of(screen, old) != view:   # something on this page is selected, for the description and the gamepad
            screen.CurrentSkill = _find("SkillDefinition", skills(pages(screen.WPCOwner)[branch])[0])
            screen.PostNav(old, 4)
    movie.PlayUISound("SkillsTreeSlide")
    _arrange(screen, movie)
    _hold(screen, SLIDE_S + 0.1)


def _view_of(screen: Any, skill: Any) -> int:
    path = skill._path_name()
    return next((1 + i // 3 for i, b in enumerate(pages(screen.WPCOwner)) if path in skills(b)), BOTH)


def _move(screen: Any) -> None:
    """The game wants to show another tree: the page it's on (the gamepad went over the edge)."""
    if _ours_open(screen) is None or _view[0] == BOTH or screen.CurrentSkill is None:
        return
    view = _view_of(screen, screen.CurrentSkill)
    if view != BOTH:
        _go(screen, view)


def _hold(screen: Any, secs: float) -> None:
    """Keep placing things every frame for this long."""
    _settle[0] = max(_settle[0], time.monotonic() + secs)
    _settle[1] = WeakPointer(screen)
    remove_hook(POST_RENDER, Type.POST, HOOK)
    add_hook(POST_RENDER, Type.POST, HOOK, _on_render)


def _progress(screen: Any) -> None:
    """How far each copied tree is filled in (the game does its own three)."""
    movie = _ours_open(screen)
    if movie is None:
        return
    spent = grades(screen.WPCOwner)
    for i, branch in enumerate(pages(screen.WPCOwner)):
        if i >= 3:
            points = sum(spent.get(p, 0) for p in skills(branch))
            _call(movie, f"Tree{i + 1}.ProgressBackground.gotoAndStop", max(1, min(999, points * 1000 // 26)))


def _add_trees(movie: Any) -> None:
    """Three more tree clips, and the frames of all six flat (set back as far as the game has them, they'd slide aside)."""
    for side in (OWN, SECOND):
        _call(movie, "createTextField", f"DualTitle{side}", 300 + side, 0, 0, 400, 48)
        for k, v in (("html", True), ("embedFonts", True), ("selectable", False)):
            movie.SetVariableBool(f"{SKILLS}.DualTitle{side}.{k}", v)
    for i in range(TREES):
        clip = f"Tree{i + 1}"
        if i >= 3:
            border, back = COLORS[i % 3]
            _call(movie, "Tree1.duplicateMovieClip", clip, 200 + i)
            _call(movie, clip + ".BorderColor.gotoAndStop", border)
            movie.SetVariableString(f"{SKILLS}.{clip}.BorderColor.ActionName", f"selecttree{i + 1}")
            _call(movie, clip + ".ProgressBackground.gotoAndStop", 1)
            _call(movie, clip + ".ProgressBackground.BackgroundColor.gotoAndStop", back)
            movie.SetVariableNumber(f"{SKILLS}.{clip}.TreeName.textColor",
                                    movie.GetVariableNumber(f"{SKILLS}.Tree{i % 3 + 1}.TreeName.textColor"))
        _put(movie, clip + ".BorderColor", x=-99, z=0, xscale=100, yscale=100)
        _put(movie, clip + ".ProgressBackground", x=-99, z=0, xscale=100, yscale=100)


def _fill_trees(screen: Any, movie: Any) -> None:
    """The copies' cells, a frame after they were made (before that they don't take icons), then names and gaps."""
    tree = screen.WPCOwner.PlayerSkillTree
    for i in range(3, TREES):
        tree.InitializeGFxHelper(screen, i)
        screen.UpdateAllSkillIcons_Branch(i)
    screen.UpdateAllSkillIcons()   # the action skill's too: the game does it while moving the trees, which we don't let it
    for i, branch in enumerate(pages(screen.WPCOwner)):   # (filling a copy writes its name on the third tree)
        movie.SetVariableString(f"{SKILLS}.Tree{i + 1}.TreeName.text", branch.BranchName)
    _arrange(screen, movie)
    _progress(screen)


def _on_open(obj: Any, args: Any, _ret: Any, _func: Any) -> None:
    ours = args.WPC is not None and is_applied(args.WPC)
    args.SkillDef.NumBranchesPerTree = TREES if ours else 3
    if not ours and _tip[0]:
        obj.Tooltips_Overview, _tip[0] = _tip[0], ""


def _on_tree(obj: Any, args: Any, _ret: Any, _func: Any) -> None:
    movie = _ours_open(obj) if args.TreeNum == 2 else None
    if movie is None:
        return
    if not _tip[0]:
        _tip[0] = obj.Tooltips_Overview
    key = _tip[0].split("> ")[0] + ">"   # <StringAliasMap:GFx_Y>: Q, or Y on a gamepad
    obj.Tooltips_Overview = f"{key} Swap Class Page" + (f"    [{swap[0]()}] Switch Action Skill" if swap[0]() else "")
    obj.bOverviewMode = _view[0] == BOTH
    if _view[0] != BOTH:
        obj.BranchNavPref = (_view[0] - 1) * 3 + 1
    _at.clear()
    _slide[:] = [0.0, {}]
    _add_trees(movie)
    _place(obj)
    _settle[:] = [0.0, None, 0]
    _hold(obj, SETTLE_S)


def _on_close(obj: Any, _args: Any, _ret: Any, _func: Any) -> None:
    """Another tab, or the menu closing: the character back."""
    if _ours_open(obj) is not None:
        obj.bOverviewMode = False
        _character(obj.WPCOwner, True)


def _on_render(*_: Any) -> None:
    """Only for the moment the screen opens: fills the copies, and holds everything until the opening animations end."""
    screen = _settle[1]() if _settle[1] is not None else None
    movie = _ours_open(screen) if screen is not None else None
    if movie is None or time.monotonic() > _settle[0]:
        remove_hook(POST_RENDER, Type.POST, HOOK)
        _settle[1] = None
    if movie is None:
        return
    _settle[2] += 1
    if _settle[2] == 3:
        _fill_trees(screen, movie)
    _place(screen)


def _on_move(obj: Any, _args: Any, _ret: Any, _func: Any) -> Any:
    """The game bringing the selected tree to the front, or its overview. It only knows three trees: ours instead."""
    if _ours_open(obj) is None:
        return None
    _move(obj)
    return Block


def _on_depths(obj: Any, _args: Any, _ret: Any, _func: Any) -> Any:
    return Block if _ours_open(obj) is not None else None


def _on_click(obj: Any, args: Any, _ret: Any, _func: Any) -> None:
    """The game's first click on a tree that isn't in front only brings it there. Here nothing is behind: a click buys."""
    if _ours_open(obj) is None or args.CellSkill is None:
        return
    path = args.CellSkill._path_name()
    for i, branch in enumerate(pages(obj.WPCOwner)):
        if path in skills(branch):
            obj.HACK_PrevBranchForClick = i


def _on_button(obj: Any, args: Any, _ret: Any, _func: Any) -> Any:
    """A click on a tree's frame: that class's page."""
    name = str(args.ActionName).lower()
    if not name.startswith("selecttree") or not name[-1].isdigit() or obj.SkillTreePanel is None or _ours_open(obj.SkillTreePanel) is None:
        return None
    _go(obj.SkillTreePanel, 1 + (int(name[-1]) - 1) // 3)
    return Block


def refresh_action(screen: Any) -> None:
    """The other action skill was chosen: its icon and the names' colors."""
    movie = _ours_open(screen)
    if movie is None:
        return
    screen.WPCOwner.PlayerSkillTree.InitializeGFxHelper_ActionAbility(screen)
    screen.UpdateAllSkillIcons()
    _titles(movie)


def _on_key(obj: Any, args: Any, _ret: Any, _func: Any) -> Any:
    """Q (Y on a gamepad) goes through the views, A / D, the wheel and the triggers go to one class."""
    key, screen = str(args.ukey), obj.SkillTreePanel
    if screen is None or _ours_open(screen) is None:
        return None
    pressed = int(args.uevent) == 0
    if key in NEXT_KEYS:
        if pressed:
            _go(screen, (_view[0] + 1) % 3)
    elif key in SIDE_KEYS:
        if pressed:
            _go(screen, SIDE_KEYS[key])
    elif key == swap[0]():
        if pressed:
            swap[1]()
            refresh_action(screen)
    else:
        return None
    return Block, True


def _on_progress(_obj: Any, args: Any, _ret: Any, _func: Any) -> None:
    if args.GFxHelper is not None:
        _progress(args.GFxHelper)


_HOOKS = (
    (SCREEN + "HandleOpen", Type.PRE, _on_open),
    (SCREEN + "extInitTree", Type.POST, _on_tree),
    (SCREEN + "OnCellClicked", Type.PRE, _on_click),
    (SCREEN + "UpdateBranchLocations", Type.PRE, _on_move),
    (SCREEN + "UpdateBranchDepths", Type.PRE, _on_depths),
    (SCREEN + "HandleClose", Type.PRE, _on_close),
    ("WillowGame.StatusMenuExGFxMovie:extGenericButtonClicked", Type.PRE, _on_button),
    ("WillowGame.StatusMenuExGFxMovie:HandleSkillsInputKey", Type.PRE, _on_key),
    ("WillowGame.PlayerSkillTree:UpdateBranchProgression", Type.POST, _on_progress),
)


def enable() -> None:
    """The skill screen's hooks on."""
    for func, kind, cb in _HOOKS:
        remove_hook(func, kind, HOOK)
        add_hook(func, kind, HOOK, cb)


def disable() -> None:
    """The skill screen's hooks off."""
    for func, kind, _ in _HOOKS:
        remove_hook(func, kind, HOOK)
    remove_hook(POST_RENDER, Type.POST, HOOK)
    d = _find("SkillTreeGFxDefinition", "UI_SkillTree.Definitions.Gfx_SkillTree")
    if d is not None:
        d.NumBranchesPerTree = 3
