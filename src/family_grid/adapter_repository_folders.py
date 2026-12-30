"""Where an adapter lives: a whole repository, or one folder of a repository that holds many adapters.

A model name is ``maker/repository`` or ``maker/repository/folder/of/the/adapter``.
"""

from __future__ import annotations

__all__ = ["folder_in_repository", "local_folder_name", "repository_of"]


def _parts(name: str) -> list[str]:
    parts = name.split("/")
    if len(parts) < 2 or any(part in {"", ".", ".."} for part in parts):
        raise ValueError(f"{name!r} is not maker/repository, with or without a folder")
    return parts


def repository_of(name: str) -> str:
    """The repository that holds the model."""
    return "/".join(_parts(name)[:2])


def folder_in_repository(name: str) -> str:
    """The model's folder inside its repository, empty when the model is the whole repository."""
    return "/".join(_parts(name)[2:])


def local_folder_name(name: str) -> str:
    """The one folder that holds the model's files on this machine and on a box.

    Two adapters of one repository get two folders.
    """
    return "__".join(_parts(name)[1:])
