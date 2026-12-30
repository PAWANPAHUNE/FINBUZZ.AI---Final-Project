"""Actions a model may call. Each has a typed input and only reads or calculates."""

from __future__ import annotations

import ast
import json
import operator
import re
from collections.abc import Callable
from datetime import datetime
from decimal import ROUND_CEILING, ROUND_FLOOR, Context, Decimal, DecimalException, localcontext

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from finbuzz.capabilities import catalogue
from finbuzz.harness.book_tools import BOOK_TOOLS
from finbuzz.models.contracts import Tool

PLACES = 10
MOST_ITEMS = 8
LARGEST_POWER = 1000
CONTEXT = Context(prec=34, Emax=999, Emin=-999)


def _power(base: Decimal, exponent: Decimal) -> Decimal:
    if abs(exponent) > LARGEST_POWER:
        raise ValueError("the power is too large")
    return base**exponent


def _floor(a: Decimal, b: Decimal) -> Decimal:
    return (a / b).to_integral_value(ROUND_FLOOR)


_BINARY: dict[type, Callable[[Decimal, Decimal], Decimal]] = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: _floor, ast.Pow: _power,
}  # fmt: skip
_FUNCTIONS: dict[str, Callable[..., Decimal]] = {
    "round": lambda x, n=Decimal(0): round(x, int(n)) + Decimal(0),
    "sqrt": lambda x: x.sqrt(), "ln": lambda x: x.ln(), "exp": lambda x: x.exp(),
    "floor": lambda x: x.to_integral_value(ROUND_FLOOR),
    "ceil": lambda x: x.to_integral_value(ROUND_CEILING),
    "abs": abs, "min": min, "max": max,
}  # fmt: skip


class CalculateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expression: str = Field(
        max_length=300,
        description="A sum such as 84200 * 17.5% or (1 + 0.12) ** 10. Allowed: + - * / // ** ( ) % "
        "round(x, n) floor ceil sqrt ln exp abs min max. Put all steps in one sum where you can",
    )


def value_of(node: ast.expr) -> Decimal:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Decimal(ast.unparse(node))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = value_of(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        return _BINARY[type(node.op)](value_of(node.left), value_of(node.right))
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _FUNCTIONS
        and not node.keywords
    ):
        return _FUNCTIONS[node.func.id](*map(value_of, node.args))
    raise ValueError("only numbers, + - * / // ** ( ) and the listed functions are allowed")


def parsed(expression: str) -> ast.expr:
    # Indian and western commas inside numbers go; the comma between two arguments has a space.
    text = re.sub(r"(?<=\d),(?=\d{2,3}(\D|$))", "", expression)
    text = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", text)
    return ast.parse(text.strip(), mode="eval").body


def calculate(given: CalculateInput) -> dict:
    try:
        tree = parsed(given.expression)
        with localcontext(CONTEXT):
            value = value_of(tree)
            shown = format(round(value, PLACES).normalize(), "f")
    except (SyntaxError, ValueError, TypeError, RecursionError) as error:
        return {"error": f"not a sum I can do: {error}"}
    except DecimalException:
        return {"error": "not a sum I can do: division by zero, or a result out of range"}
    return {"expression": given.expression, "result": "0" if shown == "-0" else shown}


class FindInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    words: str = Field(max_length=100, description="One to three words, such as: tax harvesting")


def find(given: FindInput) -> dict:
    found = catalogue.search(given.words)
    shown = [
        {"name": i.name, "does": i.does, "service": i.service, "status": i.status, "part": i.part}
        for i in found[:MOST_ITEMS]
    ]
    return {"items": shown, "found": len(found)}


TOOLS = (
    Tool(
        name="calculate",
        does="Exact arithmetic. Use it for every sum, however small. "
        "Never work a number out yourself.",
        takes=CalculateInput, run=calculate,
    ),
    Tool(
        name="find_in_finbuzz",
        does="Looks up what Finbuzz can do and whether that is built yet.",
        takes=FindInput, run=find,
    ),
    *BOOK_TOOLS,
)  # fmt: skip


def again(tools: tuple[Tool, ...], name: str, arguments: str, before: dict) -> dict:
    """The same call as of the moment it was first made, to compare what it gives."""
    if not (moment := before.get("asked_at")):
        return run(tools, name, arguments)
    from finbuzz.services import saving

    with saving.at_evening(datetime.fromisoformat(moment)):
        return run(tools, name, arguments)


def run(tools: tuple[Tool, ...], name: str, arguments: str) -> dict:
    """A wrong call returns a reason the model can act on. It never raises."""
    held = next((t for t in tools if t.name == name), None)
    if held is None:
        return {"error": f"there is no tool called {name}"}
    try:
        return held.run(held.takes.model_validate(json.loads(arguments or "{}")))
    except json.JSONDecodeError:
        return {"error": "the values were not valid JSON"}
    except ValidationError as error:
        problems = [f"{e['loc'][-1] if e['loc'] else 'input'}: {e['msg']}" for e in error.errors()]
        return {"error": "; ".join(problems)}
