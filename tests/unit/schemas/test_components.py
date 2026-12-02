import typing as t
from unittest.mock import MagicMock

import pytest

from flama import exceptions, types
from flama.http import QueryParams, ValidationError
from flama.injection.resolver import Parameter
from flama.schemas import data_structures as ds
from flama.schemas.components import (
    CompositeParamComponent,
    PrimitiveParamComponent,
    ValidatedPathParams,
    ValidatedQueryParams,
    ValidatedRequestData,
    ValidatePathParamsComponent,
    ValidateQueryParamsComponent,
    ValidateRequestDataComponent,
    WebSocketMessageDataComponent,
)


def _route(location: str, parameters: dict[str, t.Any]) -> MagicMock:
    route = MagicMock()
    getattr(route.parameters, location).__getitem__ = MagicMock(
        return_value=ds.Parameters(
            {
                name: ds.Parameter(
                    name=name,
                    location=ds.ParameterLocation[location],
                    type=annotation,
                    required=default is Parameter.empty,
                    default=default,
                )
                for name, (annotation, default) in parameters.items()
            }
        )
    )
    return route


class TestCaseValidatePathParamsComponent:
    @pytest.mark.parametrize(
        ["path_params", "expected", "exception"],
        [
            pytest.param(types.PathParams({"id": "1"}), ValidatedPathParams({"id": 1}), None, id="text"),
            # A path converter may have read the value already, as its own type.
            pytest.param(types.PathParams({"id": 1}), ValidatedPathParams({"id": 1}), None, id="converted"),
            pytest.param(
                types.PathParams({"id": "bad"}),
                None,
                ValidationError(errors=[types.ErrorDetail(detail="Not a valid integer.", pointer="#/id")]),
                id="invalid",
            ),
        ],
        indirect=["exception"],
    )
    async def test_resolve(self, path_params, expected, exception):
        request = MagicMock()
        request.method = "GET"

        with exception:
            result = await ValidatePathParamsComponent().resolve(
                request, _route("path", {"id": (int, Parameter.empty)}), path_params
            )

            assert result == expected


class TestCaseValidateQueryParamsComponent:
    @pytest.mark.parametrize(
        ["query", "expected", "exception"],
        [
            # A repeated parameter takes every value, any other the last, and undeclared ones are left out.
            pytest.param(
                "limit=1&limit=5&ids=1&ids=2&other=x",
                ValidatedQueryParams({"limit": 5, "ids": [1, 2]}),
                None,
                id="parsed",
            ),
            pytest.param(
                "limit=x&ids=1&ids=y",
                None,
                ValidationError(
                    errors=[
                        types.ErrorDetail(detail="Not a valid integer.", pointer="#/limit"),
                        types.ErrorDetail(detail="Not a valid integer.", pointer="#/ids/1"),
                    ]
                ),
                id="invalid",
            ),
        ],
        indirect=["exception"],
    )
    def test_resolve(self, query, expected, exception):
        request = MagicMock()
        request.method = "GET"
        route = _route("query", {"limit": (int, 10), "ids": (list[int], Parameter.empty)})

        with exception:
            result = ValidateQueryParamsComponent().resolve(request, route, QueryParams(query))

            assert result == expected


class TestCaseValidateRequestDataComponent:
    @pytest.mark.parametrize(
        ["body_param", "data", "expected", "exception"],
        [
            pytest.param(
                None,
                types.RequestData({}),
                None,
                exceptions.ApplicationError("Body schema parameter not defined"),
                id="body_param_none",
            ),
            pytest.param(
                MagicMock(schema=MagicMock(validate=MagicMock(return_value={"key": "value"}))),
                types.RequestData({"key": "value"}),
                ValidatedRequestData({"key": "value"}),
                None,
                id="success",
            ),
        ],
        indirect=["exception"],
    )
    def test_resolve(self, body_param, data, expected, exception):
        component = ValidateRequestDataComponent()
        request = MagicMock()
        request.method = "POST"
        route = MagicMock()
        route.parameters.body.__getitem__ = MagicMock(return_value=body_param)

        with exception:
            result = component.resolve(request, route, data)

            assert isinstance(result, ValidatedRequestData)
            assert result == expected


class TestCasePrimitiveParamComponent:
    @pytest.mark.parametrize(
        ["annotation", "result"],
        [
            pytest.param(int, True, id="primitive"),
            pytest.param(list[int] | None, True, id="optional_list"),
            pytest.param(dict[str, int], False, id="mapping"),
        ],
    )
    def test_can_handle_parameter(self, annotation, result):
        assert PrimitiveParamComponent().can_handle_parameter(Parameter(name="foo", annotation=annotation)) is result

    @pytest.mark.parametrize(
        ["parameter", "path_params", "query_params", "expected"],
        [
            pytest.param(Parameter(name="id", annotation=int), {"id": 42}, {}, 42, id="path"),
            pytest.param(
                Parameter(name="q", annotation=str, default="default"), {}, {"q": "search"}, "search", id="query"
            ),
            pytest.param(Parameter(name="q", annotation=str, default="fallback"), {}, {}, "fallback", id="default"),
        ],
    )
    def test_resolve(self, parameter, path_params, query_params, expected):
        result = PrimitiveParamComponent().resolve(
            parameter, ValidatedPathParams(path_params), ValidatedQueryParams(query_params)
        )

        assert result == expected


class TestCaseCompositeParamComponent:
    def test_resolve_body_param_none(self):
        component = CompositeParamComponent()
        parameter = MagicMock()
        parameter.annotation = str
        request = MagicMock()
        request.method = "POST"
        route = MagicMock()
        route.parameters.body.__getitem__ = MagicMock(return_value=None)
        data = types.RequestData({})

        with pytest.raises(exceptions.ApplicationError, match="Body schema parameter not defined"):
            component.resolve(parameter, request, route, data)


class TestCaseWebSocketMessageDataComponent:
    @pytest.mark.parametrize(
        ["message", "encoding", "exception"],
        [
            pytest.param(types.Message({"bytes": b"hello"}), "bytes", None, id="success"),
            pytest.param(types.Message({}), "unknown", exceptions.WebSocketException(1003), id="unsupported_encoding"),
            pytest.param(types.Message({}), "bytes", exceptions.WebSocketException(1003), id="decode_error"),
        ],
        indirect=["exception"],
    )
    async def test_resolve(self, message, encoding, exception):
        component = WebSocketMessageDataComponent()

        with exception:
            result = await component.resolve(message, encoding)

            assert result.data == b"hello"
