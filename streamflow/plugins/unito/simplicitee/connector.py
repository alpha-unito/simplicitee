from __future__ import annotations

import asyncio
import io
import logging
from collections.abc import MutableMapping, MutableSequence
from importlib.resources import files
from typing import AsyncContextManager, cast

from streamflow.core import utils
from streamflow.core.data import StreamWrapper
from streamflow.core.deployment import ExecutionLocation
from streamflow.core.scheduling import AvailableLocation, Hardware, Storage
from streamflow.deployment.connector.base import BaseConnector
from streamflow.deployment.stream import (
    SubprocessStreamReaderWrapperContextManager,
    SubprocessStreamWriterWrapperContextManager,
)
from streamflow.log_handler import logger

from simplicitee.commands.runtime.inspect import inspect_vm
from simplicitee.commands.runtime.start import deploy_vm
from simplicitee.commands.runtime.stop import teardown_vm
from simplicitee.commands.runtime.exec import create_process, execute_on_vm

# async def wrap_execute_on_vm(step_name: str, command: str, test: bool = False, stdin: bool = False):
#     return (await execute_on_vm(step_name=step_name, command=command, test=test, stdin=stdin))[0]

class SimpliciTEEConnector(BaseConnector):
    def __init__(
        self,
        deployment_name: str,
        config_dir: str,
        ipAddress: str,
        macAddress: str,
        memory: int,
        stepName: str,
        vcpu: int,
        checkExisting: bool = True,
        fde: bool = True,
        transferBufferSize: int = 2**16,
    ):
        super().__init__(
            deployment_name=deployment_name,
            config_dir=config_dir,
            transferBufferSize=transferBufferSize,
        )
        self.check_existing: bool = checkExisting
        self.fde: bool = fde
        self.ip_address: str = ipAddress
        self.mac_address: str = macAddress
        self.memory: int = memory
        self.vcpu: int = vcpu
        self.step_name: str = stepName
        self.location: AvailableLocation | None = None

    async def deploy(self, external: bool) -> None:
        if not external:
            await deploy_vm(
                check_existing=self.check_existing,
                fde=self.fde,
                ip_address=self.ip_address,
                mac_address=self.mac_address,
                memory=self.memory,
                vcpu=self.vcpu,
                step_name=self.step_name,
            )

    @classmethod
    def get_schema(cls) -> str:
        return (
            files(__package__)
            .joinpath("schemas")
            .joinpath("simplicitee.json")
            .read_text("utf-8")
        )

    async def get_available_locations(
        self, service: str | None = None
    ) -> MutableMapping[str, AvailableLocation]:
        if self.location is None:
            # vm_info = await inspect_vm(self.step_name)
            vm_info = {
                "hostname": f"{self.step_name}-vm",
                "nproc": self.vcpu,
                "memory_mb": self.memory,
                "disks": {
                    "/": 1024 * 1024 * 1024,  # Placeholder value; replace with actual disk size retrieval if needed
                },
            }
            self.location = {
                self.step_name: AvailableLocation(
                    name=self.step_name,
                    deployment=self.deployment_name,
                    service=service,
                    hostname=vm_info["hostname"],
                    hardware=Hardware(
                        cores=vm_info["nproc"],
                        memory=vm_info["memory_mb"],
                        storage={
                            mount: Storage(
                                mount_point=mount,
                                size=size,
                            )
                            for mount, size in vm_info["disks"].items()
                        },
                    ),
                )
            }
        return self.location

    async def get_stream_reader(
        self, command: MutableSequence[str], location: ExecutionLocation
    ) -> AsyncContextManager[StreamWrapper]:
        return SubprocessStreamReaderWrapperContextManager(
            coro=create_process(
                step_name=self.step_name, command=command, test=True, stdin=False
            )
            # coro=wrap_execute_on_vm(
            #     step_name=self.step_name, command=[utils.encode_command(" ".join(command), "sh")], test=True, stdin=False
            # )
        )

    async def get_stream_writer(
        self, command: MutableSequence[str], location: ExecutionLocation
    ) -> AsyncContextManager[StreamWrapper]:
        return SubprocessStreamWriterWrapperContextManager(
            coro=create_process(
                step_name=self.step_name, command=command, test=True, stdin=True
            )
            # coro=wrap_execute_on_vm(
            #     step_name=self.step_name, command=[utils.encode_command(" ".join(command), "sh")], test=True, stdin=True
            # )
        )

    async def run(
        self,
        location: ExecutionLocation,
        command: MutableSequence[str],
        environment: MutableMapping[str, str] | None = None,
        workdir: str | None = None,
        stdin: int | str | None = None,
        stdout: int | str = asyncio.subprocess.STDOUT,
        stderr: int | str = asyncio.subprocess.STDOUT,
        capture_output: bool = False,
        timeout: int | None = None,
        job_name: str | None = None,
    ) -> tuple[str, int] | None:
        command = utils.create_command(
            self.__class__.__name__,
            command,
            environment,
            workdir,
            stdin,
            stdout,
            stderr,
        )
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug(
                "EXECUTING command {command} on {location} {job}".format(
                    command=command,
                    location=location,
                    job=f"for job {job_name}" if job_name else "",
                )
            )
        command = utils.encode_command(command, "sh")
        decoded, return_code = await execute_on_vm(
            step_name=self.step_name,
            command=["sh", "-c", f"'{command}'"],
            test=True,
            quiet=False,
            stdin=False,
        )
        return (cast(io.StringIO, decoded), return_code) if capture_output else None

    async def undeploy(self, external: bool) -> None:
        if not external:
            await teardown_vm(step_name=self.step_name,force=True)
