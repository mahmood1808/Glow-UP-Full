"""Installed modules, in navigation order. To add a module: create its package (with MODULE = ModuleSpec)
and add its name here. The core needs nothing else."""
import importlib

from ..core.registry import registry

INSTALLED = ["nutrition", "health", "skincare", "finance", "lifestyle"]   # health: own section since v1.1


def load_modules():
    if registry.modules:
        return registry
    for name in INSTALLED:
        module = importlib.import_module(f"{__name__}.{name}")
        registry.add(module.MODULE)
    return registry
