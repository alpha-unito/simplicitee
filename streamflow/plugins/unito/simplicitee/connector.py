from __future__ import annotations

import asyncio
import io
import logging
import shlex
from collections.abc import MutableMapping, MutableSequence
from contextlib import redirect_stdout
from importlib.resources import files
from typing import Any, cast

from simplicitee.commands.deploy_vm import deploy_vm
from simplicitee.commands.benchmark.boot import deploy_non_confidential_vm_test
from simplicitee.commands.teardown_vm import create_process, execute_on_vm, teardown_vm
from simplicitee.commands.inspect_vm import inspect_vm
from streamflow.core import utils
from streamflow.core.data import StreamWrapperContextManager
from streamflow.core.deployment import ExecutionLocation
from streamflow.core.scheduling import AvailableLocation, Hardware, Storage
from streamflow.deployment.connector.base import BaseConnector
from streamflow.deployment.stream import (
    SubprocessStreamReaderWrapperContextManager,
    SubprocessStreamWriterWrapperContextManager,
)
from streamflow.log_handler import logger


class SimpliciTEEConnector(BaseConnector):

    def __init__(
            self,
            deployment_name: str,
            config_dir: str,
            luksPassword: str,
            stepName: str,
            transferBufferSize: int = 2 ** 16,
    ):
        super().__init__(
            deployment_name=deployment_name,
            config_dir=config_dir,
            transferBufferSize=transferBufferSize,
        )
        self.luksPassword: str = luksPassword
        self.stepName: str = stepName
        self.location : AvailableLocation | None = None
        self.confidential : bool = True

    async def deploy(self, external: bool) -> None:
        if not external:
            if self.confidential:
                await deploy_vm(step_name=self.stepName, password=self.luksPassword)
            else:
                await deploy_non_confidential_vm_test(step_name=self.stepName)

    @classmethod
    def get_schema(cls):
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
            vm_info = await inspect_vm(self.stepName)
            # logger.debug(f"VM Info: {vm_info}")
            self.location = {
                self.stepName: AvailableLocation(
                    name=self.stepName,
                    deployment=self.deployment_name,
                    service=service,
                    hostname=vm_info["hostname"],
                    hardware=Hardware(
                        cores=vm_info["nproc"],
                        memory=vm_info["memory_mb"],
                        storage={
                            "/": Storage(
                                mount_point="/",
                                size=vm_info["disk_size"],
                            )
                        }
                    ),
                )
            }
        return self.location

    async def get_stream_reader(
            self,
            command: MutableSequence[str],
            location: ExecutionLocation,
    ) -> StreamWrapperContextManager:
        return SubprocessStreamReaderWrapperContextManager(
            coro=create_process(step_name=self.stepName, command=command, test=True, stdin=False)
        )

    async def get_stream_writer(
            self, command: MutableSequence[str], location: ExecutionLocation
    ) -> StreamWrapperContextManager:
        return SubprocessStreamWriterWrapperContextManager(
            coro=create_process(step_name=self.stepName, command=command, test=True, stdin=True)
        )

    async def run(
            self,
            location: ExecutionLocation,
            command: MutableSequence[str],
            environment: MutableMapping[str, str] = None,
            workdir: str | None = None,
            stdin: int | str | None = None,
            stdout: int | str = asyncio.subprocess.STDOUT,
            stderr: int | str = asyncio.subprocess.STDOUT,
            capture_output: bool = False,
            timeout: int | None = None,
            job_name: str | None = None,
    ) -> tuple[Any | None, int] | None:
        command = utils.create_command(
            self.__class__.__name__,
            command,
            environment,
            workdir,
            stdin,
            stdout,
            stderr,
        )
        # if logger.isEnabledFor(logging.DEBUG):
        #     logger.debug(
        #         f"Executing command: {command}"
        #     )
        command = utils.encode_command(command, 'sh')
        if capture_output:
            if isinstance(command, list):
                command = " ".join(shlex.quote(arg) for arg in command)
            decoded, return_code = await execute_on_vm(
                step_name=self.stepName,
                command=["sh", "-c", f"'{command}'"],
                test=True,
                quiet=False,
                stdin=False)
            return cast(io.StringIO, decoded), return_code
        else:
            # logger.debug(f"COMMAND SF2: {command}")
            await execute_on_vm(
                step_name=self.stepName,
                command=["sh", "-c", f"'{command}'"],
                test=True,
                quiet=False,
                stdin=False)
            return None

    async def undeploy(self, external: bool) -> None:
        if not external:
            await teardown_vm(step_name=self.stepName)
