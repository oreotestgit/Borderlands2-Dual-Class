"""
Dual Class for Borderlands 2: a second Vault Hunter, the way Wonderlands has a second class.

Halfway through the story (or at a level or in a playthrough: an option) you pick any hunter but your own. Their three skill
trees come next to yours, both sides' skills work together out of the same skill points (and two more), their class mods fit
you, and a key switches between the two action skills. The class is final until the story is beaten; after that a respec at a
Quick-Change station lets you pick another.

  state.py    who has which second class, points, saves
  tree.py     the six trees and the skill screen's pages
  actions.py  the two action skills
  visuals.py  Gunzerking's second gun and the Buzz Axe Rampage on every hunter
  gear.py     the second class's class mods
  links.py    skills tied to one action skill, made to work with both
  engine.py   shared plumbing
"""

from typing import Any

from mods_base import BoolOption, SliderOption, SpinnerOption, build_mod, hook, keybind
from ui_utils import OptionBox, OptionBoxButton, show_hud_message
from unrealsdk.hooks import Type

from . import engine, state, tree

NONE = "None"
NAMES = {h.name: h.key for h in tree.HUNTERS.values()}
CLASSES = {
    "maya": "Phaselock", "salvador": "Gunzerking", "zero": "Decepti0n",
    "axton": "Sabre Turret", "gaige": "Deathtrap", "krieg": "Buzz Axe Rampage",
}
_ours = [False]   # we are setting an option ourselves


def _say(text: str, title: str = "DUAL CLASS") -> None:
    show_hud_message(title, text, 4.0)


# ---------------------------------------------------------------- choosing

def _choose(key: str) -> None:
    reason = state.choose(engine.pc(), key)
    _show()
    if reason:
        _say(reason)
    elif key:
        h = tree.HUNTERS[key]
        _say(f"{h.name}'s skill trees are next to yours, with {state.BONUS} extra points. Switch action skills with {swap_key.key or 'the key you set'}.")
    else:
        _say("No second class. Its points are yours to spend again.")


def _picked(_box: OptionBox, button: OptionBoxButton) -> None:
    engine.later(0.2, lambda: _choose(NAMES.get(button.name, "")), playing=True)   # once the box is gone


@keybind("Pick second class", "F6", description="Choose the Vault Hunter whose skill trees come next to yours.")
def pick_key() -> None:
    pc = engine.pc()
    if reason := state.why_not(pc):
        _say(reason)
        return
    if reason := state.fixed(pc):
        _say(reason)
        return
    _picker(pc)


def _picker(pc: Any) -> None:
    own, now = tree.hunter_of(pc).key, state.entry(pc).get("class", "")
    buttons = [OptionBoxButton(h.name, f"{h.title}: {CLASSES[h.key]}" + (" (your second class now)" if h.key == now else ""))
               for h in tree.HUNTERS.values() if h.key != own]
    buttons.append(OptionBoxButton(NONE, "Just your own class."))
    OptionBox(title="Second class", message=_warning(pc),
              buttons=buttons, on_select=_picked).show()


def _warning(pc: Any) -> str:
    if state.entry(pc).get("class"):
        return "Changing it gives back the points you put in the old one."
    if state.locked_in[0] and state.final(pc):
        return "Choose well: you can't change it until you beat the story."
    if state.at_station[0]:
        return "To change it later, respec at a Quick-Change station."
    return "You can change it whenever you like."


def _respecced() -> None:
    """Bought a respec: the second class can be another one now."""
    pc = engine.pc()
    if not state.why_not(pc) and not state.fixed(pc):
        _picker(pc)


def _swap() -> str:
    """The other action skill. Why not, or ""."""
    pc = engine.pc()
    return state.why_not(pc) or state.use(pc, "own" if state.entry(pc).get("use") == "second" else "second")


@keybind("Switch action skill", "B", description="Switch between your own action skill and your second class's.")
def swap_key() -> None:
    pc = engine.pc()
    if reason := _swap():
        _say(reason)
        return
    e = state.entry(pc)
    _say(CLASSES[e["class"] if e["use"] == "second" else tree.hunter_of(pc).key], "ACTION SKILL")


# ---------------------------------------------------------------- the options page

def _on_unlock(_opt: SpinnerOption, value: str) -> None:
    state.unlock[0] = UNLOCKS.index(value)


def _on_each(_opt: BoolOption, value: bool) -> None:
    state.each_playthrough[0] = bool(value)


def _on_locked(_opt: BoolOption, value: bool) -> None:
    state.locked_in[0] = bool(value)


def _on_station(_opt: BoolOption, value: bool) -> None:
    state.at_station[0] = bool(value)


def _on_level(_opt: SliderOption, value: float) -> None:
    state.unlock_level[0] = int(value)


def _on_class(_opt: SpinnerOption, value: str) -> None:
    if not _ours[0] and value != _shown()[0]:
        engine.later(0.2, lambda: _choose(NAMES.get(value, "")), playing=True)   # once the menu is closed


def _on_use(_opt: SpinnerOption, value: str) -> None:
    def do() -> None:
        reason = state.use(engine.pc(), "second" if value == USE[1] else "own")
        _show()
        if reason:
            _say(reason)

    if not _ours[0] and value != _shown()[1]:
        engine.later(0.2, do, playing=True)


USE = ["My own", "Second class"]
UNLOCKS = ["At a level", "Halfway through story", "True Vault Hunter", "Ultimate Vault Hunter"]   # as in state.py
class_option = SpinnerOption(
    "second_class", NONE, [NONE, *NAMES], wrap_enabled=True, display_name="Second class",
    description="For the character you're playing. Any Vault Hunter but your own. Changing it gives back the points you put in the old one.",
    on_change_anytime=_on_class,
)
use_option = SpinnerOption(
    "action_skill", USE[0], USE, wrap_enabled=True, display_name="Action skill",
    description="Whose action skill you use. There's a key for it too.", on_change_anytime=_on_use,
)
unlock_option = SpinnerOption(
    "unlock", UNLOCKS[1], UNLOCKS, wrap_enabled=True, display_name="Unlock second class",
    description="When a character can pick a second class: at the level below, halfway through the story like Wonderlands (after "
                "Rising Action, whatever your level), or once you're in True or Ultimate Vault Hunter Mode.",
    on_change_anytime=_on_unlock,
)
each_option = BoolOption(
    "each_playthrough", False, display_name="Unlock again each playthrough",
    description="On: every playthrough starts with just your own class until you unlock the second one there too. "
                "Its points come back until then. Doesn't change unlocking at a level.",
    on_change_anytime=_on_each,
)
locked_option = BoolOption(
    "locked_in", True, display_name="Locked in until story is beaten",
    description="On: like Wonderlands, the second class you pick is final until you beat the story.",
    on_change_anytime=_on_locked,
)
station_option = BoolOption(
    "at_station", True, display_name="Change class at Quick-Change",
    description="On: like Wonderlands, changing your second class takes a skill respec at a Quick-Change station. Off: change it "
                "any time with the key or the option above.",
    on_change_anytime=_on_station,
)
level_option = SliderOption(
    "unlock_level", 13, min_value=5, max_value=80, step=1, is_integer=True, display_name="Unlock level",
    description="Only when it unlocks at a level. From this level on a character can have a second class.", on_change_anytime=_on_level,
)


def _shown() -> tuple[str, str]:
    pc = engine.pc()
    e = state.entry(pc) if pc is not None else {}
    h = tree.HUNTERS.get(e.get("class", ""))
    return (h.name if h else NONE, USE[e.get("use") == "second"])


def _show() -> None:
    """The options say what this character has."""
    _ours[0] = True
    try:
        class_option.value, use_option.value = _shown()
    finally:
        _ours[0] = False


def _unlocked(just_now: bool) -> None:
    if just_now:
        engine.later(1.0, _respecced, playing=True)
    _say(f"Second class unlocked! Press {pick_key.key or 'your key for it'} to pick one.")


@hook("WillowGame.WillowGameViewportClient:PostRender", Type.POST)
def _post_render(_obj: Any, _args: Any, _ret: Any, _func: Any) -> None:
    engine.frame()
    state.frame()


def _on_enable() -> None:
    state.unlock_level[0] = int(level_option.value)
    state.unlock[0] = UNLOCKS.index(unlock_option.value)
    state.each_playthrough[0], state.locked_in[0] = bool(each_option.value), bool(locked_option.value)
    state.changed[:] = [_show]
    state.told[:] = [_unlocked]
    state.respecced[:] = [_respecced]
    state.at_station[0] = bool(station_option.value)
    tree.swap[:] = [lambda: swap_key.key or "", _swap]


mod = build_mod(
    options=[class_option, use_option, unlock_option, level_option, each_option, locked_option, station_option],
    keybinds=[pick_key, swap_key],
    hooks=[_post_render, *state.HOOKS],
    on_enable=_on_enable,
    on_disable=state.shutdown,
)
