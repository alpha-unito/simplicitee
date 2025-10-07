"""Utility subpackage for simplicitee.

Expose commonly used utilities from this package so callers can import
`from simplicitee.utils import get_logger`.
"""

from .logger import get_logger, set_log_level

__all__ = ["get_logger", "set_log_level"]
