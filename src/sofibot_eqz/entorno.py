"""What a report's code can use on this Sofibot, read from the server itself: the AI's guide shows it and
check_draft enforces it, so a preview does not fail on a library that is not installed or on a function
Sofibot does not have. Install a library for the reports: add it to REPORT_LIBRARIES and to pyproject.toml.
Change the API (html.py, excel.py, db.py, dynamic.py): the guide shows the new signatures by itself."""
from __future__ import annotations

import ast
import importlib.metadata
import importlib.util
import inspect
import sys

# Third-party libraries the reports may import: import name -> distribution name
REPORT_LIBRARIES = {"pandas": "pandas", "numpy": "numpy"}
# Installed but never for reports: the portal's own (sign-in, web server, database driver, MCP)
NOT_FOR_REPORTS = {"pyodbc": "read the data with sofibot_eqz.Gold", "xlsxwriter": "write Excel with sofibot_eqz.Workbook",
                   "openpyxl": "write Excel with sofibot_eqz.Workbook", "matplotlib": "draw charts with sofibot_eqz.Chart",
                   "plotly": "draw charts with sofibot_eqz.Chart", "seaborn": "draw charts with sofibot_eqz.Chart",
                   "sqlalchemy": "read the data with sofibot_eqz.Gold", "requests": "a report never calls other services",
                   "fastapi": "", "uvicorn": "", "msal": "", "mcp": "", "cryptography": "", "itsdangerous": "",
                   "dotenv": "", "markdown": "", "segno": ""}
# Standard-library modules a report has no reason for (network, processes, the system)
STDLIB_REFUSED = {"socket", "subprocess", "urllib", "http", "ftplib", "smtplib", "ctypes", "multiprocessing",
                  "webbrowser", "shutil", "sqlite3"}


def _version(distribution: str) -> str | None:
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return None


def libraries() -> dict[str, str]:
    """The third-party libraries a report may import that are installed here, with their versions."""
    return {name: version for name, distribution in REPORT_LIBRARIES.items() if (version := _version(distribution))}


def _public(cls) -> list[str]:
    lines = []
    for name, member in inspect.getmembers(cls):
        if name.startswith("_") and name != "__init__":
            continue
        function = member.__func__ if isinstance(member, (classmethod, staticmethod)) else member
        if not callable(function):
            continue
        try:
            signature = str(inspect.signature(member))
        except (TypeError, ValueError):
            continue
        shown = cls.__name__ if name == "__init__" else f"{cls.__name__}.{name}"
        lines.append(f"- `{shown}{signature.replace('(self, ', '(').replace('(self)', '()')}`")
    return lines


def api() -> dict[str, list[str]]:
    """The public classes of sofibot_eqz and their methods with the parameters of this version."""
    import sofibot_eqz

    return {name: _public(getattr(sofibot_eqz, name)) for name in sofibot_eqz.__all__
            if inspect.isclass(getattr(sofibot_eqz, name)) and name != "Settings"}


def describe() -> str:
    """The section of the AI's guide: generated from this server every time the guide is read."""
    import sofibot_eqz

    lines = ["## What this Sofibot has installed (generated from the server)",
             "",
             f"Sofibot {sofibot_eqz.__version__}, Python {sys.version_info.major}.{sys.version_info.minor}. "
             "A report may import only these; check_draft refuses any other and the preview would fail:",
             "",
             "- The Python standard library (not network, processes or the system: "
             + ", ".join(sorted(STDLIB_REFUSED)) + ").",
             "- `sofibot_eqz`: " + ", ".join(f"`{name}`" for name in sofibot_eqz.__all__ if name != "Settings") + "."]
    lines += [f"- `{name}` {version}." for name, version in libraries().items()]
    lines += ["", "Not available to reports: charts are `Chart` (no matplotlib, plotly or seaborn), Excel is "
              "`Workbook` (no openpyxl or xlsxwriter), data is `Gold` (no pyodbc or SQLAlchemy).",
              "", "The API of this version (use only these names and parameters):", ""]
    for name, members in api().items():
        lines.append(f"`{name}`:")
        lines += members
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def problems(tree: ast.AST, file_name: str) -> list[str]:
    """Imports this server cannot satisfy and sofibot_eqz names it does not have, with their lines."""
    import sofibot_eqz

    found = []
    allowed = set(REPORT_LIBRARIES)
    exported = set(sofibot_eqz.__all__)
    imported_classes: dict[str, str] = {}
    for node in ast.walk(tree):
        modules = []
        if isinstance(node, ast.Import):
            modules = [(alias.name, node.lineno) for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            modules = [(node.module, node.lineno)]
            if node.module == "sofibot_eqz":
                for alias in node.names:
                    if alias.name == "*" or alias.name not in exported:
                        found.append(f"{file_name}, line {node.lineno}: sofibot_eqz has no {alias.name!r} "
                                     f"(it has {', '.join(sorted(exported))})")
                    else:
                        imported_classes[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.level:
            found.append(f"{file_name}, line {node.lineno}: relative imports are not allowed in a report")
        for module, line in modules:
            top = module.split(".")[0]
            if top == "sofibot_eqz":
                if module != "sofibot_eqz":
                    found.append(f"{file_name}, line {line}: import from sofibot_eqz, not from {module}")
            elif top in sys.stdlib_module_names:
                if top in STDLIB_REFUSED:
                    found.append(f"{file_name}, line {line}: a report cannot use {top}")
            elif top not in allowed:
                hint = NOT_FOR_REPORTS.get(top)
                found.append(f"{file_name}, line {line}: {top} is not available to reports"
                             + (f": {hint}" if hint else "") + f" (available: {', '.join(sorted(libraries()))})")
            elif importlib.util.find_spec(top) is None:
                found.append(f"{file_name}, line {line}: {top} is not installed on this Sofibot")
    # Chart.pie(...) and report.add_pie(...): methods the class does not have in this version
    instances: dict[str, str] = {}
    def made_by(value) -> str | None:
        if isinstance(value, ast.Call):
            function = value.func
            if isinstance(function, ast.Name):
                return imported_classes.get(function.id)
            if isinstance(function, ast.Attribute) and isinstance(function.value, ast.Name):
                return imported_classes.get(function.value.id)  # Chart.bar(...) makes a Chart
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if made := made_by(node.value):
                instances[node.targets[0].id] = made
        elif isinstance(node, ast.withitem) and isinstance(node.optional_vars, ast.Name):
            if made := made_by(node.context_expr):
                instances[node.optional_vars.id] = made
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name) and not node.func.attr.startswith("_")):
            continue
        name = node.func.value.id
        cls_name = imported_classes.get(name) or instances.get(name)
        if cls_name and not hasattr(getattr(sofibot_eqz, cls_name), node.func.attr):
            found.append(f"{file_name}, line {node.lineno}: {cls_name} has no method {node.func.attr!r} "
                         "(see the API in the guide)")
    return found
