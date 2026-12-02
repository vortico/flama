import abc
import dataclasses
import datetime
import decimal
import enum
import inspect
import math
import re
import typing as t
import uuid

from flama import types
from flama.schemas.exceptions import PrimitiveError

__all__ = [
    "Primitive",
    "Scalar",
    "String",
    "Integer",
    "Float",
    "Decimal",
    "Boolean",
    "UUID",
    "Date",
    "Time",
    "DateTime",
    "Choice",
    "Enum",
    "Literal",
    "Optional",
    "Repeated",
]


class Primitive(abc.ABC):
    """What a path or query parameter holds, read from the text a request carries it as."""

    @classmethod
    def from_type(cls, annotation: t.Any) -> "Primitive | None":
        """The primitive of a parameter annotated so, when a path or a query string can carry it.

        An optional or repeated parameter is the primitive it wraps, which must be a single value, a primitive type,
        an enum or a literal type.

        :param annotation: Annotation of the parameter.
        :return: The primitive of the parameter, or ``None`` if a request cannot carry it.
        """
        view = types.Annotation(annotation)
        element = view.element
        result: Primitive | None

        if t.get_origin(element) is t.Literal:
            result = Literal(t.get_args(element))
        # Anything else still generic once a collection is unwrapped names no single value.
        elif t.get_origin(element) is not None or not inspect.isclass(element):
            return None
        elif (result := _SCALARS.get(element)) is None:
            if not issubclass(element, enum.Enum):
                return None

            result = Enum(element)

        if view.is_multiple:
            result = Repeated(result, view.origin)

        return Optional(result) if view.optional else result

    @abc.abstractmethod
    def parse(self, value: t.Any) -> t.Any:
        """Read the value of a parameter.

        :param value: Text the parameter is carried as, or each text of a repeated parameter.
        :return: Value the parameter holds.
        :raises PrimitiveError: If the parameter cannot hold it.
        """
        ...

    @abc.abstractmethod
    def json_schema(self) -> types.JSONSchema:
        """JSON Schema describing the parameter.

        :return: The JSON Schema.
        """
        ...

    def dump(self, value: t.Any) -> types.JSONField:
        """Write a value the parameter holds as JSON, as a default is documented.

        :param value: Value the parameter holds.
        :return: The value as JSON.
        """
        return value


class Scalar(Primitive):
    """A single value, read from text written as its pattern describes."""

    # Text the value can be written as, any text when not given.
    pattern: t.ClassVar[re.Pattern[str] | None] = None
    message: t.ClassVar[str]

    def parse(self, value: str) -> t.Any:
        if self.pattern is not None and self.pattern.fullmatch(value) is None:
            raise PrimitiveError(self.message)

        try:
            return self._read(value)
        except ValueError:
            raise PrimitiveError(self.message) from None

    @abc.abstractmethod
    def _read(self, value: str) -> t.Any:
        """Read the value from text written as the pattern describes.

        :param value: Text the value is written as.
        :return: The value.
        :raises ValueError: If the text does not hold a value.
        """
        ...


@dataclasses.dataclass(frozen=True)
class String(Scalar):
    def _read(self, value: str) -> str:
        return value

    def json_schema(self) -> types.JSONSchema:
        return {"type": "string"}


@dataclasses.dataclass(frozen=True)
class Integer(Scalar):
    pattern = re.compile(r"[+-]?[0-9]+")
    message = "Not a valid integer."

    def _read(self, value: str) -> int:
        return int(value)

    def json_schema(self) -> types.JSONSchema:
        return {"type": "integer"}


@dataclasses.dataclass(frozen=True)
class Float(Scalar):
    pattern = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
    message = "Not a valid number."

    def _read(self, value: str) -> float:
        # Too large a number is read as infinity, which is not a number a request can mean.
        if not math.isfinite(result := float(value)):
            raise ValueError(value)

        return result

    def json_schema(self) -> types.JSONSchema:
        return {"type": "number"}


@dataclasses.dataclass(frozen=True)
class Decimal(Scalar):
    pattern = Float.pattern
    message = Float.message

    def _read(self, value: str) -> decimal.Decimal:
        return decimal.Decimal(value)

    def json_schema(self) -> types.JSONSchema:
        return {"type": "number"}

    def dump(self, value: decimal.Decimal) -> float:
        return float(value)


@dataclasses.dataclass(frozen=True)
class Boolean(Scalar):
    true: t.ClassVar[re.Pattern[str]] = re.compile(r"true|1|yes|on", re.IGNORECASE)
    false: t.ClassVar[re.Pattern[str]] = re.compile(r"false|0|no|off", re.IGNORECASE)
    pattern = re.compile(f"{true.pattern}|{false.pattern}", re.IGNORECASE)
    message = "Not a valid boolean."

    def _read(self, value: str) -> bool:
        return self.true.fullmatch(value) is not None

    def json_schema(self) -> types.JSONSchema:
        return {"type": "boolean"}


@dataclasses.dataclass(frozen=True)
class UUID(Scalar):
    pattern = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[0-9a-fA-F]{32}")
    message = "Not a valid UUID."

    def _read(self, value: str) -> uuid.UUID:
        return uuid.UUID(value)

    def json_schema(self) -> types.JSONSchema:
        return {"type": "string", "format": "uuid"}

    def dump(self, value: uuid.UUID) -> str:
        return str(value)


@dataclasses.dataclass(frozen=True)
class Date(Scalar):
    message = "Not a valid date, expected ISO 8601."

    def _read(self, value: str) -> datetime.date:
        return datetime.date.fromisoformat(value)

    def json_schema(self) -> types.JSONSchema:
        return {"type": "string", "format": "date"}

    def dump(self, value: datetime.date) -> str:
        return value.isoformat()


@dataclasses.dataclass(frozen=True)
class Time(Scalar):
    message = "Not a valid time, expected ISO 8601."

    def _read(self, value: str) -> datetime.time:
        return datetime.time.fromisoformat(value)

    def json_schema(self) -> types.JSONSchema:
        return {"type": "string", "format": "time"}

    def dump(self, value: datetime.time) -> str:
        return value.isoformat()


@dataclasses.dataclass(frozen=True)
class DateTime(Scalar):
    message = "Not a valid datetime, expected ISO 8601."

    def _read(self, value: str) -> datetime.datetime:
        return datetime.datetime.fromisoformat(value)

    def json_schema(self) -> types.JSONSchema:
        return {"type": "string", "format": "date-time"}

    def dump(self, value: datetime.datetime) -> str:
        return value.isoformat()


class Choice(Primitive):
    """One of a set of values, named by its text."""

    @property
    @abc.abstractmethod
    def choices(self) -> dict[str, t.Any]:
        """The values to choose from, by the text naming each.

        :return: The values, by their text.
        """
        ...

    def parse(self, value: str) -> t.Any:
        try:
            return self.choices[value]
        except KeyError:
            expected = ", ".join(f"'{x}'" for x in self.choices)
            raise PrimitiveError(f"Not a valid choice, expected one of: {expected}.") from None

    def json_schema(self) -> types.JSONSchema:
        values = [self.dump(x) for x in self.choices.values()]

        if all(isinstance(x, str) for x in values):
            return {"type": "string", "enum": values}

        if all(isinstance(x, int) and not isinstance(x, bool) for x in values):
            return {"type": "integer", "enum": values}

        return {"enum": values}


@dataclasses.dataclass(frozen=True)
class Enum(Choice):
    """A member of an enum, named by the text of its value.

    :param enum: Enum the member belongs to.
    """

    enum: type[enum.Enum]

    @property
    def choices(self) -> dict[str, enum.Enum]:
        return {str(x.value): x for x in self.enum}

    def dump(self, value: enum.Enum) -> types.JSONField:
        return value.value


@dataclasses.dataclass(frozen=True)
class Literal(Choice):
    """One of the values of a literal type, named by its text.

    :param values: Values the literal type admits.
    """

    values: tuple[t.Any, ...]

    @property
    def choices(self) -> dict[str, t.Any]:
        return {str(x): x for x in self.values}


@dataclasses.dataclass(frozen=True)
class Optional(Primitive):
    """A parameter that may hold nothing, which only a default can give it, since a request carries text.

    :param inner: Primitive of the value it holds otherwise.
    """

    inner: Primitive

    def parse(self, value: t.Any) -> t.Any:
        return self.inner.parse(value)

    def json_schema(self) -> types.JSONSchema:
        return {"anyOf": [self.inner.json_schema(), {"type": "null"}]}

    def dump(self, value: t.Any) -> types.JSONField:
        return None if value is None else self.inner.dump(value)


@dataclasses.dataclass(frozen=True)
class Repeated(Primitive):
    """A collection of values, carried by repeating the parameter.

    :param item: Primitive of each value.
    :param container: Collection holding them, a list, set, frozenset or tuple.
    """

    item: Primitive
    container: t.Callable[[list[t.Any]], t.Collection[t.Any]] = list

    def parse(self, value: str | t.Sequence[str]) -> t.Collection[t.Any]:
        result, errors = [], {}
        # A parameter carried once is a collection of a single value.
        for i, x in enumerate([value] if isinstance(value, str) else value):
            try:
                result.append(self.item.parse(x))
            except PrimitiveError as e:
                errors[str(i)] = e.errors

        if errors:
            raise PrimitiveError(errors)

        return result if self.container is list else self.container(result)

    def json_schema(self) -> types.JSONSchema:
        schema: types.JSONSchema = {"type": "array", "items": self.item.json_schema()}

        if self.container in (set, frozenset):
            schema["uniqueItems"] = True

        return schema

    def dump(self, value: t.Collection[t.Any]) -> types.JSONField:
        return [self.item.dump(x) for x in value]


_SCALARS: dict[type, Primitive] = {
    str: String(),
    types.QueryParam: String(),
    types.PathParam: String(),
    int: Integer(),
    float: Float(),
    decimal.Decimal: Decimal(),
    bool: Boolean(),
    uuid.UUID: UUID(),
    datetime.date: Date(),
    datetime.time: Time(),
    datetime.datetime: DateTime(),
}
