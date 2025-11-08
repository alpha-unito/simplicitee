# SPDX-License-Identifier: Apache-2.0
# File-based Rego v1 policy manager + minimal cpu0 token

from __future__ import annotations
from typing import Optional, List
from pathlib import Path
import re
import os
import tempfile

from pydantic import BaseModel, Field, ConfigDict


# ---------------------------
# Minimal token model: input["submods"]["cpu0"]
# ---------------------------

class TrustVector(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    instance_identity: Optional[int] = Field(default=None, alias="instance-identity")
    configuration: Optional[int] = None
    executables: Optional[int] = None
    file_system: Optional[int] = Field(default=None, alias="file-system")
    hardware: Optional[int] = None
    runtime_opaque: Optional[int] = Field(default=None, alias="runtime-opaque")
    storage_opaque: Optional[int] = Field(default=None, alias="storage-opaque")
    sourced_data: Optional[int] = Field(default=None, alias="sourced-data")


class SnpClaims(BaseModel):
    model_config = ConfigDict(extra="allow")
    measurement: Optional[str] = None  # commonly matched in policies


class TdxClaims(BaseModel):
    model_config = ConfigDict(extra="allow")
    mr_td: Optional[str] = None
    # mr_config_id: Optional[str] = None
    # mr_owner: Optional[str] = None
    # mr_owner_config: Optional[str] = None
    rt_mr0: Optional[str] = None
    rt_mr1: Optional[str] = None
    rt_mr2: Optional[str] = None
    # rt_mr3: Optional[str] = None


class AnnotatedEvidence(BaseModel):
    model_config = ConfigDict(extra="allow")
    snp: Optional[SnpClaims] = None
    tdx: Optional[TdxClaims] = None


class Cpu0Token(BaseModel):
    """Represents: input['submods']['cpu0']"""
    model_config = ConfigDict(populate_by_name=True, extra="allow")

    ear_status: str = Field(alias="ear.status")  # "affirming" | "contraindicated" | "indeterminate"
    ear_trustworthiness_vector: Optional[TrustVector] = Field(
        alias="ear.trustworthiness-vector", default=None
    )
    ear_appraisal_policy_id: Optional[str] = Field(alias="ear.appraisal-policy-id", default=None)
    ear_veraison_annotated_evidence: Optional[AnnotatedEvidence] = Field(
        alias="ear.veraison.annotated-evidence", default=None
    )


# ---------------------------
# File-based Rego policy manager
# ---------------------------

class RegoResourcePolicyFile:
    """
    Manage 'allow if { ... }' blocks in an existing Rego v1 file.

    - add_allow_for_resource(resource: str, cpu0: Cpu0Token) -> None
    - remove_allow_for_resource(resource: str) -> bool
    - list_allow_resources() -> List[str]
    """

    # match a whole:  allow [:= <expr>] if { ... }
    _ALLOW_BLOCK_RE = re.compile(r'(?ms)^\s*allow\s*(?::=\s*[^\n{]+)?\s*if\s*\{.*?\}\s*')

        # find: contains(data["resource-path"], "…")
    _RES_LINE_RE = re.compile(
            r'(?m)^\s*contains\(\s*data\["resource-path"\]\s*,\s*"(?P<res>[^"]+)"\s*\)\s*$'
    )

    def __init__(self, path: str | Path, package: str = "policy") -> None:
        self.path = Path(path)
        self.package = package
        if not self.path.exists():
            raise FileNotFoundError(f"Policy file not found: {self.path}")
        # Ensure scaffold (idempotent)
        self._ensure_scaffold()

    # ---------- public API ----------

    def add_allow_for_resource(self, resource: str, cpu0: Optional[Cpu0Token] = None) -> None:
        """
        Add an allow block for `resource`.

        If `cpu0` is provided, a constrained allow block is rendered using
        `_render_allow_block`. If `cpu0` is None, append a minimal unconstrained
        allow block which only matches the resource path (useful for no-CC /
        non-attested VMs).
        """
        # Remove existing allow block for this resource if it exists
        self.remove_allow_for_resource(resource)

        text = self._read()
        if cpu0 is None:
            # Minimal unconstrained allow block
            block = (
                f'allow if {{\n'
                f'  contains(data["resource-path"], "{self._rego_str(resource)}")\n'
                f'}}'
            )
        else:
            block = self._render_allow_block(resource, cpu0)

        if not text.endswith("\n"):
            text += "\n"
        text += "\n" + block + "\n"
        self._write_atomic(text)

    def remove_allow_for_resource(self, resource: str) -> bool:
        text = self._read()
        changed = False
        for m in list(self._ALLOW_BLOCK_RE.finditer(text)):
            block = m.group(0)
            r = self._RES_LINE_RE.search(block)
            if r and r.group("res") == resource:
                text = text[:m.start()] + text[m.end():]
                changed = True
        if changed:
            self._write_atomic(text)
        return changed

    def list_allow_resources(self) -> List[str]:
        text = self._read()
        resources: List[str] = []
        for m in self._ALLOW_BLOCK_RE.finditer(text):
            block = m.group(0)
            r = self._RES_LINE_RE.search(block)
            if r:
                resources.append(r.group("res"))
        return resources

    # ---------- internals ----------

    def _ensure_scaffold(self) -> None:
        text = self._read()
        changed = False

        if not re.search(r'(?m)^\s*package\s+([A-Za-z0-9_.]+)\s*$', text):
            text = f"package {self.package}\n\nimport rego.v1\n\ndefault allow = false\n"
            changed = True

        if not re.search(r'(?m)^\s*import\s+rego\.v1\s*$', text):
            # insert after package line
            pkg = re.search(r'(?m)^\s*package\s+[A-Za-z0-9_.]+\s*$', text)
            if pkg:
                idx = pkg.end()
                text = text[:idx] + "\n\nimport rego.v1\n" + text[idx:]
                changed = True

        if not re.search(r'(?m)^\s*default\s+allow\s*[:=]\s*false\s*$', text):
            if not text.endswith("\n"):
                text += "\n"
            text += "default allow = false\n"
            changed = True

        if changed:
            self._write_atomic(text)

    @staticmethod
    def _rego_str(s: str) -> str:
        return s.replace("\\", "\\\\").replace('"', '\\"')

    def _render_allow_block(self, resource: str, cpu0: Cpu0Token) -> str:
        lines: List[str] = []
        lines.append(f'contains(data["resource-path"], "{self._rego_str(resource)}")')
        lines.append('ear := input["submods"]["cpu0"]')

        # Status
        lines.append(f'ear["ear.status"] == "{self._rego_str(cpu0.ear_status)}"')

        # Trust vector (only include if present so you can choose what to constrain)
        tv = cpu0.ear_trustworthiness_vector
        if tv and tv.hardware is not None:
            lines.append(f'ear["ear.trustworthiness-vector"]["hardware"] == {tv.hardware}')
        if tv and tv.configuration is not None:
            lines.append(f'ear["ear.trustworthiness-vector"]["configuration"] == {tv.configuration}')

        # Evidence: SNP or TDX (include what’s present on the token)
        ev = cpu0.ear_veraison_annotated_evidence
        if ev and ev.snp:
            lines.append('snp := ear["ear.veraison.annotated-evidence"]["snp"]')
            if ev.snp.measurement:
                lines.append(f'snp["measurement"] == "{self._rego_str(ev.snp.measurement)}"')
        elif ev and ev.tdx:
            # TDX evidence may be represented in a number of shapes:
            # - top-level fields on the tdx object (tdx["mr_td"])  <-- preferred
            # - nested under a `quote` key: tdx["quote"]["mr_td"]
            # - nested under `quote.body`: tdx["quote"]["body"]["mr_td"]
            # - OR as a literal key with a dot in it (the code in start.py produces
            #   tdx{"quote.body": {...}}), which must be referenced as
            #   tdx["quote.body"]["mr_td"].
            lines.append('tdx := ear["ear.veraison.annotated-evidence"]["tdx"]')
            tdx_fields = ["mr_td", "mr_config_id", "mr_owner", "mr_owner_config",
                          "rtmr_0", "rtmr_1", "rtmr_2", "rtmr_3"]

            # Prefer working with a plain dict to inspect extra keys (pydantic
            # models may carry extras that are easier to access via model_dump).
            tdx_obj = ev.tdx
            if isinstance(tdx_obj, BaseModel):
                try:
                    tdx_dict = tdx_obj.model_dump()  # type: ignore[attr-defined]
                except Exception:
                    tdx_dict = {}
            elif isinstance(tdx_obj, dict):
                tdx_dict = tdx_obj
            else:
                tdx_dict = {}

            # Determine if there's a quote.body object we can bind to `quote`.
            quote_binding = None
            quote_dict = None

            # literal 'quote.body' key
            if "quote.body" in tdx_dict and isinstance(tdx_dict.get("quote.body"), dict):
                quote_binding = 'tdx["quote.body"]'
                quote_dict = tdx_dict.get("quote.body")
            else:
                # nested quote.body
                if "quote" in tdx_dict:
                    q = tdx_dict.get("quote")
                    if isinstance(q, BaseModel):
                        try:
                            q = q.model_dump()  # type: ignore[attr-defined]
                        except Exception:
                            q = None
                    if isinstance(q, dict) and isinstance(q.get("body"), dict):
                        quote_binding = 'tdx["quote"]["body"]'
                        quote_dict = q.get("body")

            # If we can bind quote, emit the binding so subsequent checks use quote[...] form.
            if quote_binding:
                lines.append(f'quote := {quote_binding}')

            # Always ensure we assert that the replayed RTMR equals the quoted RTMR.
            # Choose the most appropriate RHS reference based on what parts of the
            # tdx/quote structure are available. This emits a conservative equality
            # check such as: tdx["replayed_rtmr_0"] == quote["rtmr_0"] when
            # `quote` has been bound, otherwise it falls back to available
            # tdx["quote..."]["rtmr_0"] forms.
            if quote_binding:
                rhs_ref = 'quote["rtmr_0"]'
            elif "quote.body" in tdx_dict and isinstance(tdx_dict.get("quote.body"), dict):
                rhs_ref = 'tdx["quote.body"]["rtmr_0"]'
            elif "quote" in tdx_dict and isinstance(tdx_dict.get("quote"), dict):
                rhs_ref = 'tdx["quote"]["rtmr_0"]'
            elif "rtmr_0" in tdx_dict:
                rhs_ref = 'tdx["rtmr_0"]'
            else:
                # Fallback to a nested quote reference; if it doesn't exist the
                # check will simply fail and the allow won't match, which is
                # acceptable behavior for a restrictive policy.
                rhs_ref = 'tdx["quote"]["rtmr_0"]'

            lines.append(f'tdx["replayed_rtmr_0"] == {rhs_ref}')

            for fname in tdx_fields:
                # First, prefer values inside quote if present
                val = None
                if quote_dict is not None and isinstance(quote_dict, dict) and fname in quote_dict:
                    val = quote_dict.get(fname)

                # Next, top-level tdx fields
                if val is None and fname in tdx_dict:
                    val = tdx_dict.get(fname)

                # Fallback: nested quote (non-body) values
                if val is None and "quote" in tdx_dict:
                    q = tdx_dict.get("quote")
                    if isinstance(q, BaseModel):
                        try:
                            q = q.model_dump()  # type: ignore[attr-defined]
                        except Exception:
                            q = None
                    if isinstance(q, dict) and fname in q:
                        val = q.get(fname)

                if val is None:
                    continue

                # Emit check using bound `quote` if we have it and the value came from quote,
                # otherwise emit the most accurate tdx-based reference.
                if quote_binding and quote_dict is not None and fname in quote_dict:
                    lines.append(f'quote["{fname}"] == "{self._rego_str(val)}"')
                elif fname in tdx_dict:
                    lines.append(f'tdx["{fname}"] == "{self._rego_str(val)}"')
                elif "quote.body" in tdx_dict and isinstance(tdx_dict.get("quote.body"), dict) and fname in tdx_dict.get("quote.body"):
                    # If literal quote.body key existed but we didn't bind it (shouldn't happen), reference it directly
                    lines.append(f'tdx["quote.body"]["{fname}"] == "{self._rego_str(val)}"')
                else:
                    # fallback to nested quote.<field>
                    lines.append(f'tdx["quote"]["{fname}"] == "{self._rego_str(val)}"')

        body = self._indent("\n".join(lines))
        return f"allow if {{\n{body}\n}}"

    @staticmethod
    def _indent(s: str, n: int = 2) -> str:
        pad = " " * n
        return "\n".join(pad + line if line.strip() else line for line in s.splitlines())

    def _read(self) -> str:
        return self.path.read_text(encoding="utf-8")

    def _write_atomic(self, text: str) -> None:
        # Write atomically to avoid partial writes
        d = self.path.parent
        with tempfile.NamedTemporaryFile("w", delete=False, dir=d, encoding="utf-8") as tmp:
            tmp.write(text)
            tmp_path = Path(tmp.name)
        os.replace(tmp_path, self.path)


# ---------------------------
# Example usage
# ---------------------------
# if __name__ == "__main__":
#     # File must already exist (will be normalized to have package/import/default).
#     policy_path = "policy_resources.rego"

#     # Example cpu0 token -> only fields you want to constrain need to be set
#     tok = Cpu0Token.model_validate({
#         "ear.status": "affirming",
#         "ear.trustworthiness-vector": {"hardware": 2, "configuration": 2},
#         "ear.veraison.annotated-evidence": {
#             "snp": {"measurement": "eTXndtxZVwSvLTxaxAhXJbevFPWkxjSOrXqSUjLCM5mxLPHd4yJ5GGp0CBBpeb1M"}
#         }
#     })

#     mgr = RegoResourcePolicyFile(policy_path)

#     # Add an allow rule for a specific resource using values from the token
#     mgr.add_allow_for_resource("/test/keys/test2", tok)

#     # List what resources currently have allow-blocks
#     # print(mgr.list_allow_resources())

#     # Remove the allow rule by resource later on
#     # removed = mgr.remove_allow_for_resource("/test/keys/test2")
#     # print("removed:", removed)
