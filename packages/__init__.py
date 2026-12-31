"""Shared packages for the next-generation Pyclaw platform."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("pyclaw")
except PackageNotFoundError:
    __version__ = "0+unknown"
