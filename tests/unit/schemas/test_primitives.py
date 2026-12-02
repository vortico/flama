import datetime
import decimal
import enum
import typing as t
import uuid
from unittest.mock import Mock

import pytest

from flama import types
from flama.schemas.exceptions import PrimitiveError
from flama.schemas.primitives import (
    UUID,
    Boolean,
    Date,
    DateTime,
    Decimal,
    Enum,
    Float,
    Integer,
    Literal,
    Optional,
    Primitive,
    Repeated,
    String,
    Time,
)


class _Colour(enum.Enum):
    red = "red"
    blue = "blue"


class _Level(enum.IntEnum):
    low = 1
    high = 2


class _Mixed(enum.Enum):
    text = "a"
    number = 1


class TestCasePrimitive:
    @pytest.mark.parametrize(
        ["primitive", "value", "expected"],
        [
            pytest.param(String(), "foo", "foo", id="string"),
            pytest.param(String(), "", "", id="string_empty"),
            pytest.param(Integer(), "42", 42, id="integer"),
            pytest.param(Integer(), "-42", -42, id="integer_negative"),
            pytest.param(Integer(), "+42", 42, id="integer_positive"),
            pytest.param(Float(), "1.5", 1.5, id="float"),
            pytest.param(Float(), "-.5", -0.5, id="float_no_integer_part"),
            pytest.param(Float(), "1e3", 1000.0, id="float_exponent"),
            pytest.param(Float(), "7", 7.0, id="float_integer"),
            pytest.param(Decimal(), "123.45", decimal.Decimal("123.45"), id="decimal"),
            pytest.param(Boolean(), "true", True, id="boolean_true"),
            pytest.param(Boolean(), "Yes", True, id="boolean_yes"),
            pytest.param(Boolean(), "ON", True, id="boolean_on"),
            pytest.param(Boolean(), "1", True, id="boolean_one"),
            pytest.param(Boolean(), "False", False, id="boolean_false"),
            pytest.param(Boolean(), "no", False, id="boolean_no"),
            pytest.param(Boolean(), "off", False, id="boolean_off"),
            pytest.param(Boolean(), "0", False, id="boolean_zero"),
            pytest.param(
                UUID(),
                "12345678-1234-5678-1234-567812345678",
                uuid.UUID("12345678-1234-5678-1234-567812345678"),
                id="uuid",
            ),
            pytest.param(
                UUID(),
                "12345678123456781234567812345678",
                uuid.UUID("12345678-1234-5678-1234-567812345678"),
                id="uuid_without_hyphens",
            ),
            pytest.param(Date(), "2026-11-26", datetime.date(2026, 11, 26), id="date"),
            pytest.param(Time(), "10:30:00", datetime.time(10, 30), id="time"),
            pytest.param(
                DateTime(),
                "2026-11-26T10:30:00+00:00",
                datetime.datetime(2026, 11, 26, 10, 30, tzinfo=datetime.UTC),
                id="datetime",
            ),
            pytest.param(Enum(_Colour), "red", _Colour.red, id="enum"),
            pytest.param(Enum(_Level), "2", _Level.high, id="enum_of_integers"),
            pytest.param(Literal(("a", "b")), "b", "b", id="literal"),
            pytest.param(Literal((1, 2)), "2", 2, id="literal_of_integers"),
            # A literal value is named by its text, whatever its type.
            pytest.param(Literal((True, None)), "True", True, id="literal_of_boolean"),
            pytest.param(Optional(Integer()), "1", 1, id="optional"),
            pytest.param(Repeated(Integer()), ["1", "2", "1"], [1, 2, 1], id="list"),
            pytest.param(Repeated(Integer(), set), ["1", "2", "1"], {1, 2}, id="set"),
            pytest.param(Repeated(Integer(), frozenset), ["1", "2"], frozenset({1, 2}), id="frozenset"),
            pytest.param(Repeated(Integer(), tuple), ["1", "2"], (1, 2), id="tuple"),
            pytest.param(Repeated(Integer()), "7", [7], id="list_carried_once"),
        ],
    )
    def test_parse(self, primitive, value, expected):
        result = primitive.parse(value)

        assert result == expected
        assert type(result) is type(expected)

    @pytest.mark.parametrize(
        ["primitive", "value", "errors"],
        [
            pytest.param(Integer(), "foo", ["Not a valid integer."], id="integer"),
            pytest.param(Integer(), "1.0", ["Not a valid integer."], id="integer_float"),
            pytest.param(Integer(), "1_000", ["Not a valid integer."], id="integer_underscores"),
            pytest.param(Integer(), " 1", ["Not a valid integer."], id="integer_whitespace"),
            pytest.param(Integer(), "١", ["Not a valid integer."], id="integer_non_ascii_digit"),
            pytest.param(Integer(), "", ["Not a valid integer."], id="integer_empty"),
            pytest.param(Float(), "nan", ["Not a valid number."], id="float_nan"),
            pytest.param(Float(), "inf", ["Not a valid number."], id="float_infinity"),
            pytest.param(Float(), "1e999", ["Not a valid number."], id="float_overflow"),
            pytest.param(Float(), "1,5", ["Not a valid number."], id="float_comma"),
            pytest.param(Decimal(), "NaN", ["Not a valid number."], id="decimal_nan"),
            pytest.param(Boolean(), "maybe", ["Not a valid boolean."], id="boolean"),
            pytest.param(Boolean(), "", ["Not a valid boolean."], id="boolean_empty"),
            pytest.param(Boolean(), "onion", ["Not a valid boolean."], id="boolean_prefixed"),
            pytest.param(Boolean(), "yes!", ["Not a valid boolean."], id="boolean_suffixed"),
            pytest.param(UUID(), "1234", ["Not a valid UUID."], id="uuid"),
            pytest.param(UUID(), "{12345678-1234-5678-1234-567812345678}", ["Not a valid UUID."], id="uuid_braces"),
            pytest.param(Date(), "26/11/2026", ["Not a valid date, expected ISO 8601."], id="date"),
            pytest.param(Time(), "10h30", ["Not a valid time, expected ISO 8601."], id="time"),
            pytest.param(DateTime(), "yesterday", ["Not a valid datetime, expected ISO 8601."], id="datetime"),
            # A member is named by its value, so its name is not a second way to name it.
            pytest.param(Enum(_Colour), "RED", ["Not a valid choice, expected one of: 'red', 'blue'."], id="enum_name"),
            pytest.param(Literal(("a", "b")), "c", ["Not a valid choice, expected one of: 'a', 'b'."], id="literal"),
            pytest.param(Literal((1, 2)), "02", ["Not a valid choice, expected one of: '1', '2'."], id="literal_text"),
            pytest.param(
                Repeated(Integer()),
                ["1", "x", "3", "y"],
                {"1": ["Not a valid integer."], "3": ["Not a valid integer."]},
                id="list",
            ),
        ],
    )
    def test_parse_invalid(self, primitive, value, errors):
        with pytest.raises(PrimitiveError) as excinfo:
            primitive.parse(value)

        assert excinfo.value.errors == errors

    @pytest.mark.parametrize(
        ["primitive", "schema"],
        [
            pytest.param(String(), {"type": "string"}, id="string"),
            pytest.param(Integer(), {"type": "integer"}, id="integer"),
            pytest.param(Float(), {"type": "number"}, id="float"),
            pytest.param(Decimal(), {"type": "number"}, id="decimal"),
            pytest.param(Boolean(), {"type": "boolean"}, id="boolean"),
            pytest.param(UUID(), {"type": "string", "format": "uuid"}, id="uuid"),
            pytest.param(Date(), {"type": "string", "format": "date"}, id="date"),
            pytest.param(Time(), {"type": "string", "format": "time"}, id="time"),
            pytest.param(DateTime(), {"type": "string", "format": "date-time"}, id="datetime"),
            pytest.param(Enum(_Colour), {"type": "string", "enum": ["red", "blue"]}, id="enum"),
            pytest.param(Enum(_Level), {"type": "integer", "enum": [1, 2]}, id="enum_of_integers"),
            pytest.param(Enum(_Mixed), {"enum": ["a", 1]}, id="enum_of_mixed_values"),
            pytest.param(Literal(("a", "b")), {"type": "string", "enum": ["a", "b"]}, id="literal"),
            pytest.param(Literal((1, 2)), {"type": "integer", "enum": [1, 2]}, id="literal_of_integers"),
            pytest.param(Literal(("a",)), {"type": "string", "enum": ["a"]}, id="literal_of_one_value"),
            pytest.param(Literal((True, False)), {"enum": [True, False]}, id="literal_of_booleans"),
            pytest.param(Optional(Integer()), {"anyOf": [{"type": "integer"}, {"type": "null"}]}, id="optional"),
            pytest.param(Repeated(Integer()), {"type": "array", "items": {"type": "integer"}}, id="list"),
            pytest.param(Repeated(Integer(), tuple), {"type": "array", "items": {"type": "integer"}}, id="tuple"),
            pytest.param(
                Repeated(String(), set),
                {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
                id="set",
            ),
        ],
    )
    def test_json_schema(self, primitive, schema):
        assert primitive.json_schema() == schema

    @pytest.mark.parametrize(
        ["primitive", "value", "expected"],
        [
            pytest.param(Integer(), 1, 1, id="integer"),
            pytest.param(Decimal(), decimal.Decimal("1.5"), 1.5, id="decimal"),
            pytest.param(
                UUID(),
                uuid.UUID("12345678-1234-5678-1234-567812345678"),
                "12345678-1234-5678-1234-567812345678",
                id="uuid",
            ),
            pytest.param(Date(), datetime.date(2026, 11, 26), "2026-11-26", id="date"),
            pytest.param(Time(), datetime.time(10, 30), "10:30:00", id="time"),
            pytest.param(DateTime(), datetime.datetime(2026, 11, 26, 10, 30), "2026-11-26T10:30:00", id="datetime"),
            pytest.param(Enum(_Colour), _Colour.red, "red", id="enum"),
            pytest.param(Literal(("a", "b")), "a", "a", id="literal"),
            pytest.param(Optional(Enum(_Colour)), _Colour.red, "red", id="optional"),
            pytest.param(Optional(Integer()), None, None, id="optional_none"),
            pytest.param(Repeated(Enum(_Colour), tuple), (_Colour.red, _Colour.blue), ["red", "blue"], id="tuple"),
        ],
    )
    def test_dump(self, primitive, value, expected):
        assert primitive.dump(value) == expected

    @pytest.mark.parametrize(
        ["annotation", "expected"],
        [
            pytest.param(str, String(), id="str"),
            pytest.param(int, Integer(), id="int"),
            pytest.param(float, Float(), id="float"),
            pytest.param(decimal.Decimal, Decimal(), id="decimal"),
            pytest.param(bool, Boolean(), id="bool"),
            pytest.param(uuid.UUID, UUID(), id="uuid"),
            pytest.param(datetime.date, Date(), id="date"),
            pytest.param(datetime.time, Time(), id="time"),
            pytest.param(datetime.datetime, DateTime(), id="datetime"),
            pytest.param(types.QueryParam, String(), id="query_param"),
            pytest.param(types.PathParam, String(), id="path_param"),
            pytest.param(_Colour, Enum(_Colour), id="enum"),
            pytest.param(int | None, Optional(Integer()), id="optional"),
            # The same type however it is spelled, so where `None` sits in the union cannot matter.
            pytest.param(None | int, Optional(Integer()), id="optional_reversed"),
            pytest.param(list[int], Repeated(Integer(), list), id="list"),
            pytest.param(set[int], Repeated(Integer(), set), id="set"),
            pytest.param(frozenset[str], Repeated(String(), frozenset), id="frozenset"),
            pytest.param(tuple[int, ...], Repeated(Integer(), tuple), id="tuple_of_any_length"),
            pytest.param(list[_Colour], Repeated(Enum(_Colour)), id="list_of_enum"),
            pytest.param(t.Literal["a", "b"], Literal(("a", "b")), id="literal"),
            pytest.param(t.Literal["a", "b"] | None, Optional(Literal(("a", "b"))), id="optional_literal"),
            pytest.param(list[t.Literal[1, 2]], Repeated(Literal((1, 2))), id="list_of_literal"),
            # Optionality says whether a value is required, never what it is, so it must not hide the list.
            pytest.param(list[int] | None, Optional(Repeated(Integer())), id="optional_list"),
            # Each item of a fixed-length tuple has its own type, which a repeated value cannot carry.
            pytest.param(tuple[int, str], None, id="tuple_of_fixed_length"),
            # A union still naming several types once `None` is out describes no single value.
            pytest.param(int | str, None, id="union"),
            pytest.param(int | str | None, None, id="optional_union"),
            pytest.param(list[int | None], None, id="list_of_optional"),
            pytest.param(list[list[int]], None, id="list_of_lists"),
            pytest.param(dict[str, int], None, id="mapping"),
            pytest.param(Mock, None, id="unsupported_class"),
            pytest.param(Mock(), None, id="not_a_type"),
        ],
    )
    def test_from_type(self, annotation, expected):
        assert Primitive.from_type(annotation) == expected
