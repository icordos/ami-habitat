"""Local HASP deployment profiles. AmI-Habitat owns the simulator and listener."""
import os
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .affordances import VARIANTS
from .semantics import load_ranges


ClassName = Annotated[str, StringConstraints(pattern=r"^(homeont|saref):\w+$")]
Identifier = Annotated[str, StringConstraints(pattern=r"^[\w-]+$")]


class Property(BaseModel):
    cls: ClassName = Field(alias="class")
    description: str | None = None


class Effect(BaseModel):
    model_config = ConfigDict(extra="allow")
    __pydantic_extra__: dict[str, Literal["increase", "decrease"]]
    cls: ClassName = Field(alias="class")
    services: list[str] | str | None = None
    direction: Literal["none"] | None = None


class Device(BaseModel):
    device_class: ClassName | list[ClassName] | None = None
    properties: dict[str, ClassName | Property] = {}
    commands: dict[str, ClassName] = {}
    zone: Identifier | None = None
    environment: Identifier = "room"
    effects: list[Effect] = []


class Area(BaseModel):
    group_class: ClassName | None = None
    location_class: ClassName | None = None


class Semantics(BaseModel):
    location_class: ClassName | None = None
    areas: dict[str, Area] = {}
    devices: dict[str, Device] = {}
    environments: dict[str, dict] = {}
    ranges: dict[str, dict] = {}


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    areas: list[str] | str = []
    clock_entity: str | None = None
    semantic_config: str | None = None
    # Recognize HA-only settings, but never use them to connect to another system.
    ha_url: str | None = None
    ha_base_url: str | None = None
    ha_token: str | None = Field(default=None, repr=False)
    base_ws_uri: str | None = None
    host: str | None = None
    port: int | None = None


def load_profile(variant=None, profile=None):
    variant = variant or os.getenv("HASP_VARIANT", "latest")
    if variant not in VARIANTS:
        raise ValueError(f"Unknown HASP variant {variant!r}, expected one of {VARIANTS}")
    filename = profile or os.getenv("HASP_PROFILE")
    data = {}
    def read(path):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict):
            raise ValueError("HASP profile must be a mapping")
        return data
    if filename:
        path = Path(filename).expanduser()
        if not path.is_file() and not path.suffix:
            path = path.with_suffix(".yaml")
        data = read(path)
    config = Profile.model_validate(data.get("hasp") or {})
    if filename and config.semantic_config:
        data = read(path.parent / config.semantic_config)
    elif not filename and os.getenv("SEMANTIC_CONFIG"):
        data = read(Path(os.environ["SEMANTIC_CONFIG"]).expanduser())
    semantic = Semantics.model_validate(data.get("semantic") or {}).model_dump(
        by_alias=True, exclude_none=True, exclude_unset=True)

    areas = config.areas if "areas" in config.model_fields_set else os.getenv("AREAS", "")
    if isinstance(areas, str):
        areas = areas.split(",")
    clock = config.clock_entity if config.clock_entity is not None else os.getenv("CLOCK_ENTITY")
    return variant, semantic, {a.strip() for a in areas if a.strip()}, clock, load_ranges(semantic.get("ranges", {}))
