"""Read explicit file-mounted secrets without copying them into the process environment."""
import os
from pathlib import Path

from key_vault import Locked


def read_secret(name):
    path = os.environ.get(name + "_FILE")
    if path is None:
        return os.environ.get(name)
    if name in os.environ:
        raise Locked(f"{name} 和对应的文件配置只能选择一个。")
    try:
        with Path(path).open("rb") as file:
            data = file.read(4097)
        if len(data) > 4096:
            raise ValueError
        return data.decode("ascii").strip()
    except (OSError, ValueError):
        raise Locked(f"无法读取 {name} 对应的密钥文件。") from None
