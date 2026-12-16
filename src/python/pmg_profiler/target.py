"""Resolve a script or module and prepare its persistent __main__ namespace."""
from __future__ import annotations

from importlib.machinery import ModuleSpec, SourceFileLoader
import importlib.util
import os
import sys
import tokenize
import types
from typing import NamedTuple


def module_spec(name: str):
    """The spec of the code that `python -m name` runs: the module, or a package's __main__.
    Finding it imports the parent packages, as runpy does."""
    spec = importlib.util.find_spec(name)
    if spec is None:
        raise ImportError(f'No module named {name!r}')
    if spec.submodule_search_locations is not None:
        spec = importlib.util.find_spec(name + '.__main__')
        if spec is None:
            raise ImportError(f'{name!r} is a package and cannot be directly executed')
    if spec.loader is None or spec.origin is None or not hasattr(spec.loader, 'get_code'):
        raise ImportError(f'{name!r} has no Python code to run')
    return spec


class Target(NamedTuple):
    script: str
    roots: list[str]
    spec: ModuleSpec | None

    def install_arguments(self, argv: list[str]) -> None:
        sys.argv = [self.script, *argv]
        if self.spec is None:
            sys.path.insert(0, os.path.dirname(self.script))

    def load_main(self):
        """Keep the module installed so late workers can still resolve their classes for pickle."""
        module = types.ModuleType('__main__')
        module.__file__ = self.script
        module.__cached__ = None
        if self.spec is not None:
            module.__spec__ = self.spec
            module.__package__ = self.spec.parent
            module.__loader__ = self.spec.loader
            code = self.spec.loader.get_code(self.spec.name)
        else:
            module.__loader__ = SourceFileLoader('__main__', self.script)
            with tokenize.open(self.script) as source:
                code = compile(source.read(), self.script, 'exec')
        sys.modules['__main__'] = module
        return code, module.__dict__


def resolve_target(script: str, module: str | None, roots: list[str] | None) -> Target:
    """For -m use the current folder for imports and as the default root, as python -m does."""
    spec = None
    if module:
        sys.path.insert(0, os.getcwd())
        spec = module_spec(module)
        script = os.path.abspath(spec.origin)
    paths = [os.path.abspath(r) for r in roots] if roots else [os.getcwd() if module else os.path.dirname(script)]
    return Target(script, paths, spec)
