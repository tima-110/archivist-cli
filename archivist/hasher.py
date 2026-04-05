import hashlib
from pathlib import Path

def compute_sha256(file_path: Path, chunk_size: int = 65536) -> str:
    """
    Compute the SHA-256 hash of a file in a streaming fashion using chunks.
    
    Args:
        file_path: The path to the file to hash.
        chunk_size: The size of each chunk to read in bytes. Defaults to 64KB (65536 bytes).
        
    Returns:
        The hexadecimal string of the SHA-256 hash.
    """
    sha256_hash = hashlib.sha256()
    
    with open(file_path, "rb") as f:
        # Read the file in chunks to avoid large memory allocations
        for byte_block in iter(lambda: f.read(chunk_size), b""):
            sha256_hash.update(byte_block)
            
    return sha256_hash.hexdigest()
