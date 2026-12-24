"""Minimal pure-Python value-type shim when `unreal` C++ module is absent (host pytest).

IMPORTANT:
- Contains ZERO gameplay logic, ZERO combat math, and ZERO business mocks.
- Provides only UE value structs (`Vector`, `Vector2D`, `Rotator`, `LinearColor`, `Key`),
  no-op asset/log hooks, and identity `@uclass` / `@ufunction` decorators so the real
  `RiftTableRuntime` class in `rift_table_game.py` can be imported and executed directly
  in Python automated tests.
- Inside UE 5.9 (`UnrealEditor.exe` / `UnrealEditor-Cmd.exe`), native `import unreal`
  succeeds and this module is never imported.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class Vector:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0


@dataclass
class Vector2D:
    x: float = 0.0
    y: float = 0.0


@dataclass
class Rotator:
    roll: float = 0.0
    pitch: float = 0.0
    yaw: float = 0.0


@dataclass
class LinearColor:
    r: float = 0.0
    g: float = 0.0
    b: float = 0.0
    a: float = 1.0


class Key:
    def __init__(self) -> None:
        self.name: str = ""

    def import_text(self, name: str) -> None:
        self.name = str(name)


class BlendMode:
    BLEND_TRANSLUCENT = 2


class MouseLockMode:
    DO_NOT_LOCK = 0


class AnimationMode:
    ANIMATION_SINGLE_NODE = 1


class Actor:
    def __init__(self, label: str = "", loc: Vector | None = None) -> None:
        self._label = label
        self._loc = loc or Vector()
        self._rot = Rotator()
        self._scale = Vector(1.0, 1.0, 1.0)

    def get_actor_label(self) -> str:
        return self._label

    def get_actor_location(self) -> Vector:
        return Vector(self._loc.x, self._loc.y, self._loc.z)

    def set_actor_location(self, loc: Vector, sweep: bool = False, teleport: bool = False) -> None:
        self._loc = Vector(loc.x, loc.y, loc.z)

    def set_actor_rotation(self, rot: Rotator, teleport: bool = False) -> None:
        self._rot = Rotator(rot.roll, rot.pitch, rot.yaw)

    def set_actor_scale3d(self, scale: Vector) -> None:
        self._scale = Vector(scale.x, scale.y, scale.z)


class Character(Actor):
    pass


class WorldSettings(Actor):
    pass


class HeadlessWorld:
    def __init__(self, name: str = "L_LanruoCourtyard_VS", actors: list[Actor] | None = None) -> None:
        self._name = name
        self._actors = list(actors or [])

    def get_name(self) -> str:
        return self._name


class PlayerController:
    def __init__(self, world: HeadlessWorld | None = None) -> None:
        self._world = world or HeadlessWorld()
        self._pressed_keys: set[str] = set()
        self._down_keys: set[str] = set()
        self._mouse_pos: tuple[float, float] = (-1.0, -1.0)
        self._viewport_size: tuple[int, int] = (1280, 720)

    def get_world(self) -> HeadlessWorld:
        return self._world

    def set_editor_property(self, name: str, value: Any) -> None:
        setattr(self, name, value)

    def set_view_target_with_blend(self, target: Any, blend_time: float = 0.0) -> None:
        pass

    def was_input_key_just_pressed(self, key: Key) -> bool:
        return getattr(key, "name", "") in self._pressed_keys

    def is_input_key_down(self, key: Key) -> bool:
        return getattr(key, "name", "") in self._down_keys

    def get_mouse_position(self) -> tuple[float, float]:
        return self._mouse_pos

    def get_viewport_size(self) -> tuple[int, int]:
        return self._viewport_size

    def project_world_location_to_screen(self, world_loc: Vector, player_viewport_relative: bool = False) -> Vector2D | None:
        return None


class HUD:
    def draw_text(self, *args: Any, **kwargs: Any) -> None:
        pass

    def draw_rect(self, *args: Any, **kwargs: Any) -> None:
        pass

    def draw_texture(self, *args: Any, **kwargs: Any) -> None:
        pass

    def draw_texture_simple(self, *args: Any, **kwargs: Any) -> None:
        pass


class GameModeBase:
    def set_editor_property(self, name: str, value: Any) -> None:
        setattr(self, name, value)


class AnimSequence:
    pass


class MaterialInterface:
    pass


class SoundBase:
    pass


class Texture:
    pass


class Texture2D(Texture):
    pass


class EditorActorSubsystem:
    pass


class GameplayStatics:
    @staticmethod
    def get_all_actors_of_class(world: Any, cls: Any) -> list[Any]:
        return list(getattr(world, "_actors", []))

    @staticmethod
    def spawn_sound2d(*args: Any, **kwargs: Any) -> None:
        return None


class NiagaraFunctionLibrary:
    @staticmethod
    def spawn_system_at_location(*args: Any, **kwargs: Any) -> None:
        return None


class RenderingLibrary:
    @staticmethod
    def import_file_as_texture2d(*args: Any, **kwargs: Any) -> None:
        return None


class WidgetBlueprintLibrary:
    @staticmethod
    def set_input_mode_game_and_ui_ex(*args: Any, **kwargs: Any) -> None:
        return None


def load_asset(path: str) -> None:
    return None


def log(msg: Any) -> None:
    pass


def log_warning(msg: Any) -> None:
    pass


def log_error(msg: Any) -> None:
    pass


def get_default_object(cls: Any) -> Any:
    return cls()


def get_editor_subsystem(cls: Any) -> Any:
    return cls()


def uclass() -> Callable[[Any], Any]:
    def _wrap(cls: Any) -> Any:
        return cls

    return _wrap


def ufunction(**kwargs: Any) -> Callable[[Any], Any]:
    def _wrap(fn: Any) -> Any:
        return fn

    return _wrap
