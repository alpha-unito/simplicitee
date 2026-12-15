"""Utilities for reading, validating, and managing Simplicitee TOML configs.

This module defines Pydantic models that describe the expected configuration
schema (top-level sections: ``remote_config``, ``attestation``, ``runtime``,
``vm``, ``disks`` and hardware-specific subsections). It also provides
``ConfigManager``, a small helper class that can create, load, validate,
update, and persist configuration files.

Key behaviors:
- Enforces that exactly one hardware-specific section is present and that it
    matches ``remote_config.hardware_type``.
- Supports dotted-path updates (for example, ``'runtime.vcpu'``).
- Serializes/deserializes via Pydantic + ``tomlkit`` to preserve TOML
    structure while validating types.

See the classes and method docstrings below for examples and usage details.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, get_args

import tomlkit
from pydantic import BaseModel, ValidationError, model_validator

from simplicitee.utils import paths

HardwareType = Literal["nocc", "snp", "es", "sev", "tdx", "sgx"]
HARDWARE_KEYS = tuple(get_args(HardwareType))


class RemoteConfig(BaseModel):
    ssh_config_path: str
    ssh_hostname: str
    remote_home: str
    remote_hypervisor: str
    hardware_type: HardwareType


class Attestation(BaseModel):
    kbs_url: str
    kbs_client: str
    kbs_admin_key: str
    kbs_cert_file: str


class VM(BaseModel):
    username: str
    luksUUID: str
    luksUUID_integrity: str


class DiskEntry(BaseModel):
    """Represents a single disk configuration."""

    name: str
    mount_point: str
    type: Literal["plain", "enc", "integ"]
    key: str  # Path to the key
    UUID: str


class Runtime(BaseModel):
    vcpu: int
    memory: int
    ip_address: str
    mac_address: str
    fde: str


# Hardware-specific sections (add fields as you need)
class NoCCConfig(BaseModel):
    pass


class SNPConfig(BaseModel):
    cpu_family: str


class ESConfig(BaseModel):
    pass


class SEVConfig(BaseModel):
    pass


class TDXConfig(BaseModel):
    cid: int | None = 0


class SGXConfig(BaseModel):
    pass


class Config(BaseModel):
    remote_config: RemoteConfig
    attestation: Attestation
    runtime: Runtime
    vm: VM
    disks: list[DiskEntry] | None = None

    # Optional per-type sections (only the chosen one must be present)
    nocc: NoCCConfig | None = None
    snp: SNPConfig | None = None
    es: ESConfig | None = None
    sev: SEVConfig | None = None
    tdx: TDXConfig | None = None
    sgx: SGXConfig | None = None

    @model_validator(mode="after")
    def validate_hardware_singleton(self):
        hw = self.remote_config.hardware_type
        sections = {k: getattr(self, k) for k in HARDWARE_KEYS}
        present = [k for k, v in sections.items() if v is not None]
        if len(present) != 1 or present[0] != hw:
            raise ValueError(
                "Exactly one hardware-specific section must be defined and it must match remote_config.hardware_type."
            )
        return self

    def to_dict(self) -> dict:
        return self.model_dump(exclude_none=True)


# ---------- Manager ----------
class ConfigManager:
    """
    Manages a TOML config file with validation and easy updates.
    - Enforces exactly one hardware_type section.
    - Allows dot-path updates (e.g., 'remote_config.ssh_config_path').
    - Easy to extend: add fields to models above.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.model: Config | None = None

    # ---- Lifecycle ----
    def load(self) -> Config:
        if not self.path.exists():
            raise FileNotFoundError(f"Config file not found: {self.path}")

        text = self.path.read_text(encoding="utf-8")
        data = tomlkit.parse(text)  # TOML document -> tomlkit table
        try:
            self.model = Config.model_validate(dict(data))
        except ValidationError as e:
            raise ValueError(f"Invalid configuration:\n{e}") from e
        return self.model

    def save(self) -> None:
        if self.model is None:
            raise RuntimeError("No configuration loaded to save.")
        # serialize via pydantic then dump with tomlkit
        data = self.model.model_dump(exclude_none=True)
        doc = tomlkit.document()
        for key, value in data.items():
            doc.add(key, value)
        self.path.write_text(tomlkit.dumps(doc), encoding="utf-8")

    def create(
        self,
        *,
        remote_config: RemoteConfig,
        attestation: Attestation,
        runtime: Runtime,
        vm: VM,
        hardware_opts: dict[str, Any] | None = None,
        overwrite: bool = False,
    ) -> Config:
        if self.path.exists() and not overwrite:
            raise FileExistsError(
                f"{self.path} already exists. Use overwrite=True to replace it."
            )

        # Build the per-hw section dict with only one key populated
        hw_sections: dict[str, Any] = {k: None for k in HARDWARE_KEYS}
        hardware_opts = hardware_opts or {}
        hw_sections[remote_config.hardware_type] = self._build_hw_section(
            remote_config.hardware_type, hardware_opts
        )

        cfg = Config(
            remote_config=remote_config,
            attestation=attestation,
            runtime=runtime,
            vm=vm,
            **hw_sections,
        )
        self.model = cfg
        self.save()
        return cfg

    def populate_empty(self, hardware_type: HardwareType) -> Config:
        """
        Populate the Config model with empty/default values for all properties.
        Creates the appropriate hardware config based on hardware_type.
        """
        # Initialize all hardware configs as None
        hw_configs = {
            "nocc": None,
            "snp": None,
            "es": None,
            "sev": None,
            "tdx": None,
            "sgx": None,
        }

        # Create the appropriate hardware config based on type
        match hardware_type:
            case "nocc":
                hw_configs["nocc"] = NoCCConfig()
            case "snp":
                hw_configs["snp"] = SNPConfig(cpu_family="")
            case "es":
                hw_configs["es"] = ESConfig()
            case "sev":
                hw_configs["sev"] = SEVConfig()
            case "tdx":
                hw_configs["tdx"] = TDXConfig(cid=0)
            case "sgx":
                hw_configs["sgx"] = SGXConfig()

        empty_config = Config(
            remote_config=RemoteConfig(
                ssh_config_path="",
                ssh_hostname="",
                remote_home="",
                remote_hypervisor="",
                hardware_type=hardware_type,
            ),
            attestation=Attestation(
                kbs_url="", kbs_client="", kbs_admin_key="", kbs_cert_file=""
            ),
            runtime=Runtime(vcpu=0, memory=0, ip_address="", mac_address="", fde=""),
            vm=VM(username="", luksUUID="", luksUUID_integrity=""),
            disks=[],
            **hw_configs,
        )
        self.model = empty_config
        return empty_config

    # ---- Updates ----
    def update(self, dotted_path: str, value: Any) -> Config:
        """
        Update a field by dotted path (e.g., 'remote_config.ssh_config_path', 'runtime.vcpu').
        Re-validates the whole config and persists to disk.
        """
        return self.update_many({dotted_path: value})

    def update_many(self, mapping: dict[str, Any]) -> Config:
        """Update several fields at once by dotted path (e.g., 'runtime.vcpu').

        All keys are applied to a single in-memory copy of the config, which is
        validated once and persisted once. This avoids the repeated read/validate/
        write cycle of calling :meth:`update` in sequence.

        Raises:
            KeyError: If a section or field in ``mapping`` does not exist.
            ValueError: If the combined change fails validation.
        """
        if self.model is None:
            self.load()

        # Copy to a mutable dict
        data = self.model.to_dict()

        # Apply every dotted path on the same copy
        for dotted_path, value in mapping.items():
            parts = dotted_path.split(".")
            target = data
            for p in parts[:-1]:
                if p not in target or not isinstance(target[p], dict):
                    raise KeyError(f"Path not found or not a section: {p}")
                target = target[p]

            leaf = parts[-1]
            if leaf not in target:
                raise KeyError(f"Field not found: {dotted_path}")
            target[leaf] = value

        # Re-validate once
        try:
            self.model = Config.model_validate(data)
        except ValidationError as e:
            raise ValueError(f"Invalid update for {mapping!r}:\n{e}") from e

        self.save()
        return self.model

    def set_hardware_type(self, hardware_type: HardwareType, **hardware_opts) -> Config:
        """
        Switch the hardware_type, clearing other sections and setting the chosen one.
        """
        if self.model is None:
            self.load()

        data = self.model.to_dict()
        data["remote_config"]["hardware_type"] = hardware_type

        # Reset all sections, set only the chosen one
        for key in HARDWARE_KEYS:
            data[key] = None
        data[hardware_type] = self._build_hw_section(hardware_type, hardware_opts)

        try:
            self.model = Config.model_validate(data)
        except ValidationError as e:
            raise ValueError(
                f"Invalid hardware switch to '{hardware_type}':\n{e}"
            ) from e

        self.save()
        return self.model

    # ---- Helpers ----
    @staticmethod
    def _build_hw_section(hw: HardwareType, opts: dict[str, Any]) -> dict[str, Any]:
        """
        Convert kwargs to the right model (so you get validation errors if wrong).
        """
        # Build the mapping from the single HARDWARE_KEYS source to the corresponding classes
        model_classes = (
            NoCCConfig,
            SNPConfig,
            ESConfig,
            SEVConfig,
            TDXConfig,
            SGXConfig,
        )
        model_map = dict(zip(HARDWARE_KEYS, model_classes))
        model_cls = model_map[hw]
        # Allow empty for types that currently have no fields
        obj = model_cls(**opts) if opts else model_cls()
        return obj.model_dump(exclude_none=True)


def reset_runtime_config(manager: ConfigManager, hardware_type: str) -> Config:
    """Clear the runtime state (and TDX CID, when applicable) via ``manager``."""
    config: dict[str, int | str] = {
        "runtime.vcpu": 0,
        "runtime.memory": 0,
        "runtime.ip_address": "",
        "runtime.mac_address": "",
        "runtime.fde": "",
    }
    if hardware_type == "tdx":
        config["tdx.cid"] = 0
    return manager.update_many(config)


def load_step_config(step_name: str) -> Config:
    """Load the configuration for a step."""
    return ConfigManager(paths.get_step_config_file(step_name)).load()
