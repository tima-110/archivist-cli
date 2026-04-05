import logging
import os
from pathlib import Path
from typing import Iterator

from archivist.sources.local import LocalSource
from archivist.sources.base import FileHandle

logger = logging.getLogger(__name__)

class ICloudSource(LocalSource):
    """
    Source implementation for iCloud Drive on macOS.
    
    Extends LocalSource with detection for 'evicted' (stub) files. 
    iCloud Drive on macOS syncs to a local directory but may remove 
    local content to save space. These 'evicted' files appear as 
    stubs in the filesystem.
    """

    def scan(self) -> Iterator[FileHandle]:
        """
        Recursively scan the iCloud directory, skipping evicted stub files.
        """
        for handle in super().scan():
            # Check if this file is an iCloud stub
            if self._is_stub(handle):
                logger.warning(
                    f"Skipping iCloud stub file: {handle.source_path}. "
                    "This file is not downloaded to this machine. "
                    "Please download the file before archiving."
                )
                continue
            
            yield handle

    def _is_stub(self, handle: FileHandle) -> bool:
        """
        Detect if a file is an iCloud stub (evicted).
        
        A stub is identified by being zero-bytes and matching one of these:
        1. Filename starts with a dot and contains '.icloud'.
        2. Has 'com.apple.icloud' extended attributes.
        """
        # Requirements specify zero-byte check for these conditions
        if handle.size != 0:
            return False

        path = Path(handle.source_path)

        # 1. Detect zero-byte files with .icloud indicators
        # iCloud stubs are typically named .filename.ext.icloud
        if path.name.startswith(".") and ".icloud" in path.name:
            return True
            
        # 2. Detect files with com.apple.icloud extended attributes
        try:
            # os.listxattr is available on macOS and Linux
            if hasattr(os, "listxattr"):
                # Returns a list of attribute names
                attrs = os.listxattr(path)
                if any("com.apple.icloud" in attr for attr in attrs):
                    return True
        except (OSError, PermissionError):
            # Fail silently if attributes cannot be read
            pass

        return False
