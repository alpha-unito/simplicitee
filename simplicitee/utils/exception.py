"""Custom exceptions for SimpliciTEE."""

from __future__ import annotations


class SimpliciTEEError(Exception):
    """Base class for all simpliciTEE-specific errors."""


class ConfigurationError(SimpliciTEEError):
    """Raised when the step configuration is missing, invalid, or incomplete."""


class LocalFileError(SimpliciTEEError):
    """Raised when a local file or artifact cannot be accessed or modified."""


class RemoteOperationError(SimpliciTEEError):
    """Raised when an SSH, copy, or other remote operation fails."""


class ValidationError(SimpliciTEEError):
    """Raised when user-supplied arguments or inputs are invalid."""
