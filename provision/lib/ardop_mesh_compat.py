"""Use per-instance dataclass defaults with the pinned upstream ARDOP Mesh release."""
from pathlib import Path
import sys


def prepare(path):
    text = path.read_text()
    for name in ("TcpMeshServerConfig", "MeshRoutingConfig", "MeshSecurityConfig"):
        old = f": {name} = {name}()"
        new = f": {name} = field(default_factory={name})"
        if old in text:
            text = text.replace(old, new)
        elif new not in text:
            raise ValueError("Unrecognized ARDOP Mesh configuration version.")
    path.write_text(text)


if __name__ == "__main__":
    prepare(Path(sys.argv[1]) / "mesh_config.py")
