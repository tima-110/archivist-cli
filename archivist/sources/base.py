from abc import ABC, abstractmethod
from typing import Iterator, BinaryIO, Any, Dict

class FileHandle(ABC):
    """
    Interface for a file identified by a Source.
    Provides metadata and a way to read file content.
    """
    def __init__(self, name: str, size: int, mtime: float, source_path: str, relative_path: str = ""):
        self.name = name
        self.size = size
        self.mtime = mtime
        self.source_path = source_path
        self.relative_path = relative_path

    @abstractmethod
    def read(self, chunk_size: int = -1) -> bytes:
        """
        Read data from the file.
        Note: Implementation should manage opening/closing or the state of the file.
        """
        pass

    @abstractmethod
    def open(self) -> BinaryIO:
        """
        Open the file for binary reading.
        Returns a file-like object that must be closed by the caller.
        """
        pass

class Source(ABC):
    """
    Abstract base class for all data sources (local filesystem, cloud, etc.).
    """
    def __init__(self, name: str, config: Dict[str, Any]):
        """
        Initialize the source with a name and configuration.
        """
        self.name = name
        self.config = config

    @abstractmethod
    def scan(self) -> Iterator[FileHandle]:
        """
        Recursively scan the source for files.
        Yields FileHandle objects for each file found.
        """
        pass

    def delete(self, file_handle: FileHandle) -> None:
        """
        Delete the file at the source.
        Used by the cleanup pass.
        """
        raise NotImplementedError(f"Delete not implemented for source type: {self.__class__.__name__}")

    @abstractmethod
    def test_connection(self) -> bool:
        """
        Test if the source is accessible.
        Used by the 'sources list' command.
        """
        pass
