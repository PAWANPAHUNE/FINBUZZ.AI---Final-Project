"""Strategy Designer: from an idea to exact rules. Every module beside this file is loaded."""

import importlib
import pkgutil

for _module in pkgutil.iter_modules(__path__):
    importlib.import_module(f"{__name__}.{_module.name}")
