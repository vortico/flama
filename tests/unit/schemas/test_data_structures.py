import functools
import typing as t
from copy import deepcopy
from unittest.mock import Mock, PropertyMock, call, patch

import pytest

from flama import types
from flama.http import JSONResponse, ServerSentEventResponse
from flama.injection import Parameter as InjectionParameter
from flama.schemas.data_structures import Field, Parameter, ParameterLocation, Parameters, Schema
from flama.schemas.exceptions import SchemaValidationError
from flama.schemas.libs._libraries import Libraries, libraries
from flama.schemas.primitives import Integer, Optional
from tests._utils import assert_recursive_contains

Unknown = t.NewType("Unknown", None)


class TestCaseField:
    @pytest.mark.parametrize(
        ["params", "result"],
        (
            pytest.param(
                {"name": "foo", "type": int},
                {
                    "name": "foo",
                    "type": int,
                    "nullable": False,
                    "multiple": False,
                    "required": True,
                    "default": InjectionParameter.empty,
                },
                id="default",
            ),
            pytest.param(
                {"name": "foo", "type": int | None},
                {
                    "name": "foo",
                    "type": int | None,
                    "nullable": True,
                    "multiple": False,
                    "required": True,
                    "default": InjectionParameter.empty,
                },
                id="nullable",
            ),
            pytest.param(
                {"name": "foo", "type": list[int]},
                {
                    "name": "foo",
                    "type": list[int],
                    "nullable": False,
                    "multiple": True,
                    "required": True,
                    "default": InjectionParameter.empty,
                },
                id="multiple",
            ),
            # Optionality says whether a value is required, never what it is, so it must not hide the list.
            pytest.param(
                {"name": "foo", "type": list[int] | None},
                {
                    "name": "foo",
                    "type": list[int] | None,
                    "nullable": True,
                    "multiple": True,
                    "required": True,
                    "default": InjectionParameter.empty,
                },
                id="nullable_multiple",
            ),
        ),
    )
    def test_init(self, params, result):
        field = Field(**params)

        for k, v in result.items():
            assert getattr(field, k) == v

    def test_from_parameter(self):
        assert Field.from_parameter(InjectionParameter(name="foo", annotation=int, default=0)) == Field(
            "foo", int, required=False, default=0
        )

    @pytest.mark.parametrize(
        ["library", "result"],
        (
            pytest.param("pydantic", True, id="pydantic"),
            pytest.param("marshmallow", True, id="marshmallow"),
            pytest.param(None, False, id="not_a_field"),
        ),
    )
    def test_is_field(self, library, result):
        assert Field.is_field(Field("foo", int, library=libraries[library]).field if library else Mock()) is result

    @pytest.mark.parametrize(
        ["library"],
        (
            pytest.param(None, id="default"),
            pytest.param("pydantic", id="pydantic"),
            pytest.param("marshmallow", id="marshmallow"),
        ),
    )
    def test_library(self, schema_library, library):
        field = Field("foo", int, library=libraries[library] if library else None)

        assert field.library is libraries[library or schema_library]
        assert field.library.adapter.is_field(field.field)

    def test_json_schema(self):
        field = Field("foo", int)
        with patch.object(Field, "adapter", new_callable=PropertyMock) as adapter:
            field.json_schema

        assert adapter.return_value.to_json_schema.call_args_list == [call(field.field)]


class TestCaseSchema:
    @pytest.fixture(scope="function")
    def schema_type(  # noqa: C901
        self,
        app,
        request,
        foo_schema,
        bar_schema,
        bar_optional_schema,
        bar_multiple_schema,
        bar_list_schema,
        bar_dict_schema,
    ):
        if request.param is None:
            return None
        elif request.param == "bare_schema":
            return foo_schema.schema
        elif request.param == "schema":
            return t.Annotated[types.Schema, types.SchemaMetadata(foo_schema.schema)]
        elif request.param == "list_of_schema":
            return t.Annotated[types.SchemaList, types.SchemaMetadata(foo_schema.schema)]
        elif request.param == "list_of_bare_schema":
            return list[foo_schema.schema]
        elif request.param == "schema_partial":
            return t.Annotated[types.Schema, types.SchemaMetadata(foo_schema.schema, partial=True)]
        elif request.param == "schema_nested":
            return t.Annotated[types.Schema, types.SchemaMetadata(bar_schema.schema)]
        elif request.param == "schema_nested_multiple":
            return t.Annotated[types.Schema, types.SchemaMetadata(bar_multiple_schema.schema)]
        elif request.param == "schema_nested_optional":
            if libraries.default.name == "marshmallow":
                pytest.skip("Library does not support optional nested schemas")
            return t.Annotated[types.Schema, types.SchemaMetadata(bar_optional_schema.schema)]
        elif request.param == "schema_nested_list":
            return t.Annotated[types.Schema, types.SchemaMetadata(bar_list_schema.schema)]
        elif request.param == "schema_nested_dict":
            return t.Annotated[types.Schema, types.SchemaMetadata(bar_dict_schema.schema)]

        else:
            raise ValueError("Wrong schema type")

    @pytest.mark.parametrize(
        ["schema_type", "exception"],
        (
            pytest.param("bare_schema", None, id="bare_schema"),
            pytest.param("schema", None, id="schema"),
            pytest.param("schema_partial", None, id="schema_partial"),
            pytest.param("list_of_schema", None, id="list_of_schema"),
            pytest.param("list_of_bare_schema", None, id="list_of_bare_schema"),
            pytest.param("schema_nested", None, id="schema_nested"),
            pytest.param("schema_nested_optional", None, id="schema_nested_optional"),
            pytest.param("schema_nested_list", None, id="schema_nested_list"),
            pytest.param("schema_nested_dict", None, id="schema_nested_dict"),
            pytest.param(None, ValueError("Wrong schema type"), id="wrong"),
        ),
        indirect=["schema_type", "exception"],
    )
    def test_from_type(self, schema_type, exception):
        with exception:
            Schema.from_type(schema_type)

    @pytest.mark.parametrize(
        ["schema", "library"],
        (
            pytest.param("foo", "default", id="default"),
            pytest.param("pydantic", "pydantic", id="pydantic"),
            pytest.param("marshmallow", "marshmallow", id="marshmallow"),
            pytest.param(None, None, id="none"),
        ),
    )
    def test_init(self, schema_library, foo_schema, schema, library):
        """A schema belongs to the library it is written with, here the default one or a built-in of each library."""
        if schema == "foo":
            schema = foo_schema.schema
        elif schema is not None:
            schema = libraries[schema].schemas.core.ErrorDetail

        result = Schema(schema)

        assert result.library is (libraries[schema_library if library == "default" else library] if library else None)

    @pytest.mark.parametrize(
        ["library", "base", "expected"],
        (
            pytest.param(None, None, "default", id="default"),
            pytest.param("other", None, "other", id="given"),
            pytest.param(None, "other", "other", id="extended"),
        ),
    )
    def test_build(self, schema_library, library, base, expected):
        other = next(x for x in Libraries.ORDER if x != schema_library)
        names = {None: None, "default": schema_library, "other": other}
        chosen = libraries[names[library]] if library else None
        extended = libraries[names[base]] if base else None

        schema = Schema.build(
            "Built",
            "tests",
            schema=extended.schemas.pagination.PageNumberMeta if extended else None,
            fields=[Field("extra", int, library=chosen or extended)],
            library=chosen,
        )

        assert schema.library is libraries[names[expected]]
        assert "extra" in schema.fields
        assert ("page" in schema.fields) is (base is not None)

    @pytest.mark.parametrize(
        ["schema", "result"],
        (
            pytest.param("foo", True, id="schema"),
            pytest.param(Mock(), False, id="not_a_schema"),
        ),
    )
    def test_is_schema(self, foo_schema, schema, result):
        assert Schema.is_schema(foo_schema.schema if schema == "foo" else schema) is result

    @pytest.mark.parametrize(
        ["schema", "result"],
        [
            pytest.param(
                lambda: libraries["pydantic"].schemas.core.APIError,
                "flama.pydantic.core.APIError",
                id="pydantic_builtin",
            ),
            pytest.param(
                lambda: libraries["marshmallow"].schemas.pagination.PageNumberMeta,
                "flama.marshmallow.pagination.PageNumberMeta",
                id="marshmallow_builtin",
            ),
            pytest.param(
                lambda: libraries["marshmallow"].schemas.core.APIError(),
                "flama.marshmallow.core.APIError",
                id="marshmallow_builtin_instance",
            ),
            pytest.param(None, None, id="not_builtin"),
        ],
    )
    def test_name_builtin(self, foo_schema, schema, result):
        schema = schema() if schema else foo_schema.schema

        assert Schema(schema).name == (result or Schema(schema).adapter.name(schema))

    def test_name(self):
        mock = Mock()
        with patch.object(Schema, "adapter", new_callable=PropertyMock) as adapter:
            Schema(mock).name

        assert adapter.return_value.name.call_args_list == [call(mock)]

    @pytest.mark.parametrize(
        ["schema_type", "json_schema", "key_to_replace"],
        (
            pytest.param(
                "schema",
                {"properties": {"name": {"type": "string"}}, "type": "object"},
                None,
                id="plain",
            ),
            pytest.param(
                "schema_partial",
                {"properties": {"name": {"anyOf": [{"type": "string"}, {"type": "null"}]}}, "type": "object"},
                None,
                id="partial",
            ),
            pytest.param(
                "list_of_schema",
                {"properties": {"name": {"type": "string"}}, "type": "object"},
                None,
                id="list",
            ),
            pytest.param(
                "list_of_bare_schema",
                {"properties": {"name": {"type": "string"}}, "type": "object"},
                None,
                id="list_bare",
            ),
            pytest.param(
                "schema_nested",
                {"properties": {"foo": {"$ref": "#/components/schemas/Foo"}}, "type": "object"},
                "properties.foo",
                id="nested",
            ),
            pytest.param(
                "schema_nested_optional",
                {
                    "properties": {"foo": {"anyOf": [{"$ref": "#/components/schemas/Foo"}, {"type": "null"}]}},
                    "type": "object",
                },
                "properties.foo.anyOf.0",
                id="nested_optional",
            ),
            pytest.param(
                "schema_nested_list",
                {
                    "properties": {"foo": {"items": {"$ref": "#/components/schemas/Foo"}, "type": "array"}},
                    "type": "object",
                },
                "properties.foo.items",
                id="nested_list",
            ),
            pytest.param(
                "schema_nested_dict",
                {
                    "properties": {
                        "foo": {"additionalProperties": {"$ref": "#/components/schemas/Foo"}, "type": "object"}
                    },
                    "type": "object",
                },
                "properties.foo.additionalProperties",
                id="nested_dict",
            ),
        ),
        indirect=["schema_type"],
    )
    def test_json_schema(self, schemas, schema_type, json_schema, key_to_replace):
        result = Schema.from_type(schema_type).json_schema({id(schemas["Foo"].schema): schemas["Foo"].name})

        expected_result = deepcopy(json_schema)

        if key_to_replace:
            subdict = functools.reduce(
                lambda x, k: x[int(k) if k.isnumeric() else k], key_to_replace.split("."), expected_result
            )
            subdict["$ref"] = subdict["$ref"].replace("Foo", schemas["Foo"].name)

        assert_recursive_contains(expected_result, result)

    def test_json_schema_keeps_unknown_references(self, schemas):
        """A reference to a schema it does not know of is left as the library wrote it."""
        schema = Schema(schemas["Bar"].schema)

        with patch.object(Schema, "nested_schemas", return_value=[]):
            result = schema.json_schema({})

        assert result == schema.adapter.to_json_schema(schema.schema)

    def test_unique_schema(self):
        mock = Mock()
        with patch.object(Schema, "adapter", new_callable=PropertyMock) as adapter:
            Schema(mock).unique_schema

        assert adapter.return_value.unique_schema.call_args_list == [call(mock)]

    def test_fields(self):
        mock = Mock()
        with patch.object(Schema, "adapter", new_callable=PropertyMock) as adapter:
            adapter.return_value.unique_schema.return_value = mock

            Schema(mock).fields

        assert adapter.return_value.unique_schema.call_args_list == [call(mock)]
        assert adapter.return_value.schema_fields.call_args_list == [call(mock)]

    @pytest.mark.parametrize(
        ["schema", "nested_schemas"],
        (
            pytest.param("Foo", [], id="no_nested"),
            pytest.param("Bar", ["Foo"], id="attribute_nested"),
            pytest.param("BarList", ["Foo"], id="list_nested"),
            pytest.param("BarDict", ["Foo"], id="dict_nested"),
        ),
    )
    def test_nested_schemas(self, schemas, schema, nested_schemas):
        result = Schema(schemas[schema].schema).nested_schemas()

        assert result == [schemas[x].schema for x in nested_schemas]

    @pytest.mark.parametrize(
        ["container"],
        (
            pytest.param(list, id="list"),
            pytest.param(tuple, id="tuple"),
            pytest.param(lambda x: dict(enumerate(x)), id="dict"),
        ),
    )
    def test_nested_schemas_recursion(self, schemas, container):
        nested = container([schemas["Foo"].schema, schemas["Bar"].schema])

        result = Schema(schemas["Foo"].schema).nested_schemas(nested)

        assert result == [schemas["Foo"].schema, schemas["Bar"].schema]

    @pytest.mark.parametrize(
        ["annotation"],
        (
            pytest.param(lambda x: list[x], id="list"),
            pytest.param(lambda x: list[x] | None, id="optional_list"),
            pytest.param(lambda x: dict[str, x], id="dict"),
            pytest.param(lambda x: tuple[x, ...], id="tuple"),
        ),
    )
    def test_nested_schemas_generic(self, schemas, annotation):
        result = Schema(schemas["Foo"].schema).nested_schemas(annotation(schemas["Bar"].schema))

        assert result == [schemas["Bar"].schema]

    @pytest.mark.parametrize(
        ["values", "expected_result"],
        (
            pytest.param(Mock(partial=False), True, id="single"),
            pytest.param([Mock(), Mock()], [True, True], id="multiple"),
        ),
    )
    def test_validate(self, values, expected_result):
        schema_mock = Mock()
        with patch.object(Schema, "adapter", new_callable=PropertyMock) as adapter:
            adapter.return_value.validate.return_value = True

            result = Schema(schema_mock).validate(values)

            assert result == expected_result
            assert adapter.return_value.validate.call_args_list == [
                call(schema_mock, x, partial=False) for x in (values if isinstance(values, list) else [values])
            ]

    @pytest.mark.parametrize(
        ["values", "expected_result"],
        (
            pytest.param(Mock(), True, id="single"),
            pytest.param([Mock(), Mock()], [True, True], id="multiple"),
        ),
    )
    def test_load(self, values, expected_result):
        schema_mock = Mock()
        with patch.object(Schema, "adapter", new_callable=PropertyMock) as adapter:
            adapter.return_value.load.return_value = True

            result = Schema(schema_mock).load(values)

            assert result == expected_result
            assert adapter.return_value.load.call_args_list == [
                call(schema_mock, x) for x in (values if isinstance(values, list) else [values])
            ]

    @pytest.mark.parametrize(
        ["values", "expected_result"],
        (
            pytest.param(Mock(), True, id="single"),
            pytest.param([Mock(), Mock()], [True, True], id="multiple"),
        ),
    )
    def test_dump(self, values, expected_result):
        schema_mock = Mock()
        with patch.object(Schema, "adapter", new_callable=PropertyMock) as adapter:
            adapter.return_value.dump.return_value = True

            result = Schema(schema_mock).dump(values)

            assert result == expected_result
            assert adapter.return_value.dump.call_args_list == [
                call(schema_mock, x) for x in (values if isinstance(values, list) else [values])
            ]


class TestCaseParameter:
    @pytest.mark.parametrize(
        ["type_", "parameter", "result"],
        (
            pytest.param(
                "path",
                InjectionParameter("foo", str),
                Parameter(name="foo", location=ParameterLocation.path, type=str),
                id="path",
            ),
            pytest.param(
                "query",
                InjectionParameter("foo", int),
                Parameter(name="foo", location=ParameterLocation.query, type=int),
                id="query",
            ),
            pytest.param(
                "body",
                InjectionParameter("foo", Unknown),
                Parameter(name="foo", location=ParameterLocation.body, type=Unknown),
                id="body",
            ),
            pytest.param(
                "response",
                InjectionParameter("foo", Unknown),
                Parameter(name="foo", location=ParameterLocation.response, type=Unknown),
                id="response",
            ),
        ),
    )
    def test_build(self, foo_schema, type_, parameter, result):
        if parameter.annotation == Unknown:
            parameter = InjectionParameter(
                parameter.name,
                t.Annotated[types.Schema, types.SchemaMetadata(foo_schema.schema)],
                parameter.default,
            )
            result = Parameter(
                name=result.name,
                location=result.location,
                type=t.Annotated[types.Schema, types.SchemaMetadata(foo_schema.schema)],
                required=result.required,
                default=result.default,
            )

        assert Parameter.build(type_, parameter) == result

    @pytest.mark.parametrize(
        ["location", "annotation", "schema", "field", "primitive"],
        (
            pytest.param(
                ParameterLocation.response,
                lambda s: types.Schema[s],
                lambda s: Schema(schema=s),
                False,
                None,
                id="schema",
            ),
            pytest.param(
                ParameterLocation.response,
                lambda s: JSONResponse,
                lambda s: Schema(schema=None),
                False,
                None,
                id="response",
            ),
            pytest.param(
                ParameterLocation.response, lambda s: None, lambda s: Schema(schema=None), False, None, id="none"
            ),
            pytest.param(
                ParameterLocation.response, lambda s: t.Any, lambda s: Schema(schema=None), False, None, id="any"
            ),
            pytest.param(
                ParameterLocation.response,
                lambda s: JSONResponse | ServerSentEventResponse,
                lambda s: Schema(schema=None),
                False,
                None,
                id="union_of_responses",
            ),
            # A route returns nothing a schema does not describe, so such a response is described by neither.
            pytest.param(ParameterLocation.response, lambda s: int, lambda s: None, False, None, id="primitive"),
            pytest.param(
                ParameterLocation.response,
                lambda s: JSONResponse | None,
                lambda s: None,
                False,
                None,
                id="optional_response",
            ),
            # A path or query parameter is described by its type, needing no schema library.
            pytest.param(ParameterLocation.query, lambda s: int, lambda s: None, False, Integer(), id="query"),
            pytest.param(
                ParameterLocation.path, lambda s: int | None, lambda s: None, False, Optional(Integer()), id="path"
            ),
            pytest.param(ParameterLocation.query, lambda s: dict, lambda s: None, False, None, id="query_unsupported"),
            pytest.param(ParameterLocation.body, lambda s: int, lambda s: None, True, None, id="body_primitive"),
        ),
    )
    def test_init(self, foo_schema, location, annotation, schema, field, primitive):
        parameter = Parameter(name="foo", location=location, type=annotation(foo_schema.schema))

        assert parameter.schema == schema(foo_schema.schema)
        assert (parameter.field is not None) is field
        assert parameter.primitive == primitive

    @pytest.mark.parametrize(
        ["annotation", "multiple"],
        (
            pytest.param(lambda s: t.Annotated[types.Schema, types.SchemaMetadata(s)], False, id="annotated"),
            pytest.param(lambda s: t.Annotated[types.SchemaList, types.SchemaMetadata(s)], True, id="annotated_list"),
            pytest.param(lambda s: JSONResponse[s], False, id="response"),
            pytest.param(lambda s: JSONResponse[list[s]], True, id="response_list"),
            pytest.param(lambda s: types.Schema[s], False, id="schema_alias"),
            pytest.param(lambda s: types.SchemaList[s], True, id="schema_list_alias"),
            pytest.param(lambda s: types.Output[s], False, id="output_alias"),
            pytest.param(lambda s: types.OutputList[s], True, id="output_list_alias"),
            pytest.param(lambda s: t.Annotated[types.OutputList, s], True, id="annotated_output_list"),
        ),
    )
    def test_multiple(self, foo_schema, annotation, multiple):
        parameter = Parameter(name="foo", location=ParameterLocation.response, type=annotation(foo_schema.schema))

        assert parameter.multiple is multiple


class TestCaseParameters:
    @pytest.fixture(scope="function")
    def parameters(self):
        return Parameters(
            {
                name: Parameter(
                    name=name,
                    location=ParameterLocation.query,
                    type=type_,
                    required=default is InjectionParameter.empty,
                    default=default,
                )
                for name, type_, default in (
                    ("limit", int, 10),
                    ("ids", list[int], InjectionParameter.empty),
                    ("raw", dict, None),
                    ("a/b", int, None),
                    ("msg", int, None),
                    ("type", int, None),
                )
            }
        )

    @pytest.mark.parametrize(
        ["values", "expected", "errors"],
        (
            pytest.param(
                {"limit": "5", "ids": ["1", "2"], "other": "x"}, {"limit": 5, "ids": [1, 2]}, None, id="parsed"
            ),
            pytest.param({"ids": ["1"]}, {"ids": [1]}, None, id="optional_missing"),
            # A type no request can carry is not read, so the value is kept as the request holds it.
            pytest.param({"ids": ["1"], "raw": "foo"}, {"ids": [1], "raw": "foo"}, None, id="unsupported_type"),
            pytest.param(
                {"limit": "x", "ids": ["1", "y"]},
                None,
                [
                    types.ErrorDetail(detail="Not a valid integer.", pointer="#/limit"),
                    types.ErrorDetail(detail="Not a valid integer.", pointer="#/ids/1"),
                ],
                id="invalid",
            ),
            pytest.param(
                {}, None, [types.ErrorDetail(detail="Missing required parameter.", pointer="#/ids")], id="missing"
            ),
            pytest.param(
                {"ids": ["1"], "a/b": "x"},
                None,
                [types.ErrorDetail(detail="Not a valid integer.", pointer="#/a~1b")],
                id="escaped_pointer",
            ),
            # Parameters named like the members of a pydantic error are still reported as parameters.
            pytest.param(
                {"ids": ["1"], "msg": "x", "type": "y"},
                None,
                [
                    types.ErrorDetail(detail="Not a valid integer.", pointer="#/msg"),
                    types.ErrorDetail(detail="Not a valid integer.", pointer="#/type"),
                ],
                id="named_like_pydantic_error",
            ),
        ),
    )
    def test_parse(self, parameters, values, expected, errors):
        if errors is None:
            assert parameters.parse(values) == expected
        else:
            with pytest.raises(SchemaValidationError) as excinfo:
                parameters.parse(values)

            assert excinfo.value.errors == errors
