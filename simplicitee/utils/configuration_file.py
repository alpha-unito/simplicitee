"""
Configuration manager utilities.

This module provides `ConfigManager` and the Pydantic `Config` model used by
Simplicitee to manage TOML configuration files for steps. Features:

- Strong validation via Pydantic models for the top-level config and
  hardware-specific sections.
- Enforces exactly one hardware-specific section that matches `hardware_type`.
- Convenient create/load/update/save helpers and dotted-path updates.

Quick usage:

    from pathlib import Path
    from simplicitee.utils.configuration_file import (
        ConfigManager, SSHConfig, Attestation, Runtime
    )

    cm = ConfigManager(Path('/path/to/config.toml'))
    # create a new config (writes file)
    cfg = cm.create(
        ssh_config=SSHConfig(path='~/.ssh/config', host='host', remote_home='/home/ubuntu'),
        attestation=Attestation(kbs_url='https://kbs', kbs_client='client', kbs_admin_key='key'),
        data_protection_conf='/etc/dataprot',
        runtime=Runtime(vcpu=2, memory=2048, hypervisor='qemu', ip_address='10.0.2.5', mac_address='52:54:00:aa:bb:cc'),
        hardware_type='nocc',
        hardware_opts={}
    )

    # load an existing config
    cfg = cm.load()
    # update a dotted path
    cm.update('runtime.vcpu', 4)

See the method docstrings below for more details.
"""

from __future__ import annotations
from typing import Optional, Literal, Any, Dict, get_args
from pathlib import Path

from pydantic import BaseModel, ValidationError, model_validator
from tomlkit import parse as toml_parse, dumps as toml_dumps
from tomlkit import document as toml_document


# ---------- Schema ----------
class SSHConfig(BaseModel):
    path: str
    host: str
    remote_home: str

class Attestation(BaseModel):
    kbs_url: str
    kbs_client: str
    kbs_admin_key: str

class Runtime(BaseModel):
    vcpu: int
    memory: int
    hypervisor: str
    ip_address: str
    mac_address: str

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
    pass

class SGXConfig(BaseModel):
    pass

HardwareType = Literal["nocc", "snp", "es", "sev", "tdx", "sgx"]
# Tuple of hardware keys derived from the Literal so we have a single source of truth
HARDWARE_KEYS = tuple(get_args(HardwareType))

class Config(BaseModel):
    ssh_config: SSHConfig
    attestation: Attestation
    data_protection_conf: str
    runtime: Runtime

    # Chosen type
    hardware_type: HardwareType

    # Optional per-type sections (only the chosen one must be present)
    nocc: Optional[NoCCConfig] = None
    snp: Optional[SNPConfig] = None
    es: Optional[ESConfig] = None
    sev: Optional[SEVConfig] = None
    tdx: Optional[TDXConfig] = None
    sgx: Optional[SGXConfig] = None

    @model_validator(mode="after")
    def validate_hardware_singleton(self):
        hw = self.hardware_type
        sections = {k: getattr(self, k) for k in HARDWARE_KEYS}
        present = [k for k, v in sections.items() if v is not None]
        if len(present) != 1 or present[0] != hw:
            raise ValueError(
                "Exactly one hardware-specific section must be defined and it must match hardware_type."
            )
        return self

    def to_dict(self) -> dict:
        return self.model_dump(exclude_none=True)

# ---------- Manager ----------
class ConfigManager:
    """
    Manages a TOML config file with validation and easy updates.
    - Enforces exactly one hardware_type section.
    - Allows dot-path updates (e.g., 'ssh_config.path').
    - Easy to extend: add fields to models above.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.model: Optional[Config] = None

    # ---- Lifecycle ----
    def load(self) -> Config:
        if not self.path.exists():
            raise FileNotFoundError(f"Config file not found: {self.path}")

        text = self.path.read_text(encoding="utf-8")
        data = toml_parse(text)  # TOML document -> tomlkit table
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
        doc = toml_document()
        for key, value in data.items():
            doc.add(key, value)
        self.path.write_text(toml_dumps(doc), encoding="utf-8")

    def create(
        self,
        *,
        ssh_config: SSHConfig,
        attestation: Attestation,
        data_protection_conf: str,
        runtime: Runtime,
        hardware_type: HardwareType,
        hardware_opts: Dict[str, Any] | None = None,
        overwrite: bool = False,
    ) -> Config:
        if self.path.exists() and not overwrite:
            raise FileExistsError(
                f"{self.path} already exists. Use overwrite=True to replace it."
            )

        # Build the per-hw section dict with only one key populated
        hw_sections: Dict[str, Any] = {k: None for k in HARDWARE_KEYS}
        hardware_opts = hardware_opts or {}
        hw_sections[hardware_type] = self._build_hw_section(hardware_type, hardware_opts)

        cfg = Config(
            ssh_config=ssh_config,
            attestation=attestation,
            data_protection_conf=data_protection_conf,
            runtime=runtime,
            hardware_type=hardware_type,
            **hw_sections,
        )
        self.model = cfg
        self.save()
        return cfg

    def populate_empty(self) -> Config:
        """
        Populate the Config model with empty/default values for all properties.
        """
        empty_config = Config(
            ssh_config=SSHConfig(path="", host="", remote_home=""),
            attestation=Attestation(kbs_url="", kbs_client="", kbs_admin_key=""),
            data_protection_conf="",
            runtime=Runtime(vcpu=0, memory=0, hypervisor="", ip_address="", mac_address=""),
            hardware_type=HARDWARE_KEYS[0],
            nocc=NoCCConfig(),
            snp=None,
            es=None,
            sev=None,
            tdx=None,
            sgx=None,
        )
        self.model = empty_config
        return empty_config

    # ---- Updates ----
    def update(self, dotted_path: str, value: Any) -> Config:
        """
        Update a field by dotted path (e.g., 'ssh_config.path', 'runtime.vcpu').
        Re-validates the whole config and persists to disk.
        """
        if self.model is None:
            self.load()

        # Copy to a mutable dict
        data = self.model.to_dict()

        # Walk the dotted path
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

        # Re-validate
        try:
            self.model = Config.parse_obj(data)
        except ValidationError as e:
            raise ValueError(f"Invalid update for {dotted_path}:\n{e}") from e

        self.save()
        return self.model

    def set_hardware_type(self, hardware_type: HardwareType, **hardware_opts) -> Config:
        """
        Switch the hardware_type, clearing other sections and setting the chosen one.
        """
        if self.model is None:
            self.load()

        data = self.model.to_dict()
        data["hardware_type"] = hardware_type

        # Reset all sections, set only the chosen one
        for key in HARDWARE_KEYS:
            data[key] = None
        data[hardware_type] = self._build_hw_section(hardware_type, hardware_opts)

        try:
            self.model = Config.parse_obj(data)
        except ValidationError as e:
            raise ValueError(f"Invalid hardware switch to '{hardware_type}':\n{e}") from e

        self.save()
        return self.model

    # ---- Helpers ----
    @staticmethod
    def _build_hw_section(hw: HardwareType, opts: Dict[str, Any]) -> Dict[str, Any]:
        """
        Convert kwargs to the right model (so you get validation errors if wrong).
        """
        # Build the mapping from the single HARDWARE_KEYS source to the corresponding classes
        model_classes = (NoCCConfig, SNPConfig, ESConfig, SEVConfig, TDXConfig, SGXConfig)
        model_map = dict(zip(HARDWARE_KEYS, model_classes))
        model_cls = model_map[hw]
        # Allow empty for types that currently have no fields
        obj = model_cls(**opts) if opts else model_cls()
        return obj.dict(exclude_none=True)