"""Backend modules. Each exposes ``OPERATIONS``: a list of :class:`Operation`.

To add a backend, create a module here and list it in ``MODULES``."""

from __future__ import annotations

from importlib import import_module

from ..core.registry import Registry

MODULES = ("image", "media", "pdf", "document", "ebook", "archive", "tools")


def load_registry(extra: tuple[str, ...] = ()) -> Registry:
    registry = Registry()
    for name in MODULES + extra:
        module = import_module(f"{__name__}.{name}") if "." not in name else import_module(name)
        registry.add(*module.OPERATIONS)
    return registry
