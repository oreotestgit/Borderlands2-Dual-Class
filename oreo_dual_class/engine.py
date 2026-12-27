"""The bits of plumbing the other files share: the player, timers, map changes, small helpers. Game thread only."""

from __future__ import annotations

import math
import time
from typing import Any, Callable

import unrealsdk
from mods_base import get_pc
from unrealsdk import logging

always: dict[str, Callable[[], None]] = {}          # every frame
world_changed: dict[str, Callable[[], None]] = {}   # a new map: old pawns are gone
_later: list[tuple[float, Callable[[], None], bool]] = []
_world = [0]


def warn(text: str) -> None:
    logging.warning(f"[Dual Class] {text}")


def error(text: str) -> None:
    logging.error(f"[Dual Class] {text}")


# ---------------------------------------------------------------- the player

def local_pc() -> Any:
    return get_pc(possibly_loading=True)


pc = local_pc


def cls(name: str) -> Any:
    return unrealsdk.find_class(name)


def is_a(obj: Any, name: str) -> bool:
    return obj is not None and obj.Class._inherits(cls(name))


def _driver(pawn: Any) -> Any:
    """The own pawn, also while driving."""
    if pawn is None or is_a(pawn, "WillowPlayerPawn"):
        return pawn
    return getattr(pawn, "Driver", None)


def pawn() -> Any:
    me = local_pc()
    return _driver(me.Pawn) if me is not None else None


def same(a: Any, b: Any) -> bool:
    return a is not None and b is not None and a._get_address() == b._get_address()


def drop_shield(pawn: Any) -> None:
    """Athena's Aspis (The Pre-Sequel) comes off at the end of its own animation. Other arms cut that short, and it would stay up."""
    if any(is_a(a.Component, "SkeletalMeshComponent") and a.Component.SkeletalMesh is not None
           and a.Component.SkeletalMesh.Name == "Skel_AthenaShield" for a in pawn.Mesh.Attachments):
        cls("GladiatorActionSkill").ClassDefaultObject.StaticDetachShield(pawn)


def find(kind: str, path: str) -> Any:
    try:
        return unrealsdk.find_object(kind, path)
    except ValueError:
        return None


# ---------------------------------------------------------------- frames

def later(delay: float, fn: Callable[[], None], playing: bool = False) -> None:
    """fn after that many seconds, from a frame of its own. Dropped when the map changes. playing: not while paused."""
    _later.append((time.monotonic() + delay, fn, playing))


def _run(name: str, fn: Callable[[], None]) -> None:
    try:
        fn()
    except Exception as exc:  # noqa: BLE001 - one job failing must not stop the others
        warn(f"{name}: {exc!r}")


def frame() -> None:
    me = local_pc()
    world = me.WorldInfo if me is not None else None
    key = world._get_address() if world is not None else 0
    if key != _world[0]:
        _world[0] = key
        _later.clear()
        for name, fn in list(world_changed.items()):
            _run(name, fn)
    for name, fn in list(always.items()):
        _run(name, fn)
    if _later:
        now, paused = time.monotonic(), world is None or world.Pauser is not None
        due = [job for job in _later if job[0] <= now and not (paused and job[2])]
        if due:
            _later[:] = [job for job in _later if job not in due]
            for _, fn, _ in due:
                _run("later", fn)


# ---------------------------------------------------------------- places and enemies

def vec(x: float, y: float, z: float) -> Any:
    return unrealsdk.make_struct("Vector", X=x, Y=y, Z=z)


def loc(actor: Any) -> tuple[float, float, float]:
    v = actor.Location
    return (v.X, v.Y, v.Z)


dist = math.dist


def player_forward() -> tuple[float, float, float]:
    yaw = local_pc().Rotation.Yaw * math.pi / 32768
    return (math.cos(yaw), math.sin(yaw), 0.0)


def player_level() -> int:
    return max(1, int(local_pc().PlayerReplicationInfo.ExpLevel))


def enemies(radius: float) -> list[Any]:
    me = pawn()
    if me is None:
        return []
    here, out, seen = loc(me), [], set()
    p = me.WorldInfo.PawnList
    while p is not None and p._get_address() not in seen:
        seen.add(p._get_address())
        if is_a(p, "WillowAIPawn") and p.IsAliveAndWell() and dist(here, loc(p)) <= radius and me.IsEnemy(p):
            out.append(p)
        p = p.NextPawn
    return out


def bosslike(enemy: Any) -> bool:
    return bool(enemy.IsBoss())


def enemy_health_at(level: int) -> float:
    """Roughly what a regular bandit has at this level."""
    return 100.0 * 1.13 ** max(0, level - 1)


def emitter(path: str, at: tuple[float, float, float]) -> None:
    template, me = find("ParticleSystem", path), local_pc()
    if template is not None and me.WorldInfo.MyEmitterPool is not None:
        me.WorldInfo.MyEmitterPool.SpawnEmitter(template, vec(*at), unrealsdk.make_struct("Rotator"), None, None, 0, False, True)


SLAG = "GD_Amp.StatusEffect.Status_Amp"  # slag is "Amp" inside BL2
DOTS = ("GD_Shock.StatusEffect.Status_Shock", "GD_Incendiary.StatusEffect.Status_Incendiary", "GD_Corrosive.StatusEffect.Status_Corrosive")


def apply_status(target: Any, path: str, dps: float | None = None, duration: float | None = None) -> bool:
    kind, parts = find("StatusEffectDefinition", path), target.GetStatusEffectsComponent()
    if kind is None or parts is None:
        return False
    parts.ApplyStatusEffect(local_pc(), cls("WillowDmgSource_StatusEffect"), kind, None, None, False)
    if len(parts.ActiveStatusEffects):
        entry = parts.ActiveStatusEffects[len(parts.ActiveStatusEffects) - 1]
        if dps is not None:
            entry.DamagePerSecond = float(dps)
        if duration is not None:
            entry.Duration = float(duration)
    return True


def damage(target: Any, amount: float) -> None:
    """About this much over the next second, as a status effect: TakeDamage called from Python can hang BL2."""
    any(apply_status(target, status, dps=amount / 1.27, duration=1.0) for status in DOTS)
