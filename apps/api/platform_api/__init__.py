"""Platform API contracts and adapter types.

Service factories are imported directly from ``.adapter``.
"""

from .adapter import LocalPlatformAPIAdapter
from .base import ArtifactDownload, PlatformAPI

__all__ = [
    "ArtifactDownload",
    "LocalPlatformAPIAdapter",
    "PlatformAPI",
]
