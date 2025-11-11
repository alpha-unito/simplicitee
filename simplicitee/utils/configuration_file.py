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
        ConfigManager, RemoteConfig, Attestation, Runtime, VM
    )

    cm = ConfigManager(Path('/path/to/config.toml'))
    # create a new config (writes file)
    cfg = cm.create(
        remote_config=RemoteConfig(ssh_config_path='~/.ssh/config', ssh_hostname='host', remote_home='/home/ubuntu', remote_hypervisor='/usr/bin/qemu-system-x86_64', hardware_type='nocc'),
        attestation=Attestation(kbs_url='https://kbs', kbs_client='client', kbs_admin_key='key'),
        runtime=Runtime(vcpu=2, memory=2048, ip_address='10.0.2.5', mac_address='52:54:00:aa:bb:cc'),
        vm=VM(username='ubuntu'),
        hardware_opts={}
    )

    # load an existing config
    cfg = cm.load()
    # update a dotted path
    cm.update('runtime.vcpu', 4)
    cm.update('remote_config.ssh_hostname', 'newhost')

See the method docstrings below for more details.
"""

from __future__ import annotations
from typing import Optional, Literal, Any, Dict, get_args
from pathlib import Path

from pydantic import BaseModel, ValidationError, model_validator
from tomlkit import parse as toml_parse, dumps as toml_dumps
from tomlkit import document as toml_document


# ---------- Schema ----------

HardwareType = Literal["nocc", "snp", "es", "sev", "tdx", "sgx"]
# Tuple of hardware keys derived from the Literal so we have a single source of truth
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
    type: Literal["plain", "confidential", "integrity"]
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
    cid: Optional[int] = 0

class SGXConfig(BaseModel):
    pass

class Config(BaseModel):
    remote_config: RemoteConfig
    attestation: Attestation
    runtime: Runtime
    vm: VM
    disks: Optional[list[DiskEntry]] = None

    # Optional per-type sections (only the chosen one must be present)
    nocc: Optional[NoCCConfig] = None
    snp: Optional[SNPConfig] = None
    es: Optional[ESConfig] = None
    sev: Optional[SEVConfig] = None
    tdx: Optional[TDXConfig] = None
    sgx: Optional[SGXConfig] = None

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
        remote_config: RemoteConfig,
        attestation: Attestation,
        runtime: Runtime,
        vm: VM,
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
        hw_sections[remote_config.hardware_type] = self._build_hw_section(remote_config.hardware_type, hardware_opts)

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
        if hardware_type == "nocc":
            hw_configs["nocc"] = NoCCConfig()
        elif hardware_type == "snp":
            hw_configs["snp"] = SNPConfig(cpu_family="")
        elif hardware_type == "es":
            hw_configs["es"] = ESConfig()
        elif hardware_type == "sev":
            hw_configs["sev"] = SEVConfig()
        elif hardware_type == "tdx":
            hw_configs["tdx"] = TDXConfig(cid=0)
        elif hardware_type == "sgx":
            hw_configs["sgx"] = SGXConfig()
        
        empty_config = Config(
            remote_config=RemoteConfig(ssh_config_path="", ssh_hostname="", remote_home="", remote_hypervisor="", hardware_type=hardware_type),
            attestation=Attestation(kbs_url="", kbs_client="", kbs_admin_key="", kbs_cert_file=""),
            runtime=Runtime(vcpu=0, memory=0, ip_address="", mac_address="", fde=""),
            vm=VM(username="", luksUUID="", luksUUID_integrity=""),
            disks=[],
            **hw_configs
        )
        self.model = empty_config
        return empty_config

    # ---- Updates ----
    def update(self, dotted_path: str, value: Any) -> Config:
        """
        Update a field by dotted path (e.g., 'remote_config.ssh_config_path', 'runtime.vcpu').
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
        data["remote_config"]["hardware_type"] = hardware_type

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