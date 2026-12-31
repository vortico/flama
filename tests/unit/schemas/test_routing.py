import typing as t
from unittest.mock import Mock

import marshmallow
import pydantic
import pytest

import flama.types.websockets
from flama import Component, endpoints, exceptions, http, routing, types
from flama.schemas.data_structures import Parameter, ParameterLocation
from flama.schemas.libs._libraries import libraries
from flama.schemas.routing import ParametersDescriptor, _ParametersBuilder


class Custom: ...


class TestCaseParametersDescriptor:
    @pytest.fixture(scope="function")
    def component(self):
        class CustomComponent(Component):
            def resolve(self, ax: int) -> Custom:
                return Custom()

        return CustomComponent()

    @pytest.fixture(scope="function")
    def foo_schema(self, app):

        if libraries.default.name == "pydantic":
            schema = pydantic.create_model("FooSchema", x=(int, ...), y=(str, ...))
        elif libraries.default.name == "marshmallow":
            schema = type(
                "FooSchema",
                (marshmallow.Schema,),
                {"x": marshmallow.fields.Integer(), "y": marshmallow.fields.String()},
            )
        else:
            raise ValueError("Wrong schema lib")

        return schema

    @pytest.fixture(scope="function")
    def route(self, app, request, foo_schema):
        if request.param == "http_function":

            def foo(
                w: int,
                a: Custom,
                z: t.Annotated[types.Schema, types.SchemaMetadata(foo_schema)],
                x: int = 1,
                y: str | None = None,
            ) -> t.Annotated[types.Schema, types.SchemaMetadata(foo_schema)]: ...

            result = routing.Route("/foo/{w:int}/", endpoint=foo, methods=["GET"])

        elif request.param == "http_endpoint":

            class FooEndpoint(endpoints.HTTPEndpoint):
                def get(
                    self,
                    w: int,
                    a: Custom,
                    z: t.Annotated[types.Schema, types.SchemaMetadata(foo_schema)],
                    x: int = 1,
                    y: str | None = None,
                ) -> t.Annotated[types.Schema, types.SchemaMetadata(foo_schema)]: ...

            result = routing.Route("/bar/{w:int}/", endpoint=FooEndpoint, methods=["GET"])

        elif request.param == "websocket_function":

            def bar(
                websocket: http.WebSocket,
                data: flama.types.websockets.Data,
                w: int,
                a: Custom,
                z: t.Annotated[types.Schema, types.SchemaMetadata(foo_schema)],
                x: int = 1,
                y: str | None = None,
            ) -> None: ...

            result = routing.WebSocketRoute("/foo/{w:int}/", endpoint=bar)

        elif request.param == "websocket_endpoint":

            class FooWebsocket(endpoints.WebSocketEndpoint):
                async def on_receive(
                    self,
                    websocket: http.WebSocket,
                    data: flama.types.websockets.Data,
                    w: int,
                    a: Custom,
                    z: t.Annotated[types.Schema, types.SchemaMetadata(foo_schema)],
                    x: int = 1,
                    y: str | None = None,
                ) -> None: ...

            result = routing.WebSocketRoute("/foo/{w:int}/", endpoint=FooWebsocket)
        else:
            raise ValueError("Wrong value")

        result._build(app)
        return result

    @pytest.fixture(scope="function", autouse=True)
    def add_component(self, app, component):
        app.add_component(component)

    @pytest.mark.parametrize(
        ["route", "expected_params"],
        (
            pytest.param(
                "http_function",
                {
                    "GET": {
                        "x": {
                            "name": "x",
                            "location": ParameterLocation.query,
                            "type": int,
                            "required": False,
                            "default": 1,
                        },
                        "y": {
                            "name": "y",
                            "location": ParameterLocation.query,
                            "type": str | None,
                            "required": False,
                            "default": None,
                        },
                        "ax": {"name": "ax", "location": ParameterLocation.query, "type": int, "required": True},
                    },
                    "HEAD": {
                        "x": {
                            "name": "x",
                            "location": ParameterLocation.query,
                            "type": int,
                            "required": False,
                            "default": 1,
                        },
                        "y": {
                            "name": "y",
                            "location": ParameterLocation.query,
                            "type": str | None,
                            "required": False,
                            "default": None,
                        },
                        "ax": {"name": "ax", "location": ParameterLocation.query, "type": int, "required": True},
                    },
                },
                id="http_function",
            ),
            pytest.param(
                "http_endpoint",
                {
                    "GET": {
                        "x": {
                            "name": "x",
                            "location": ParameterLocation.query,
                            "type": int,
                            "required": False,
                            "default": 1,
                        },
                        "y": {
                            "name": "y",
                            "location": ParameterLocation.query,
                            "type": str | None,
                            "required": False,
                            "default": None,
                        },
                        "ax": {"name": "ax", "location": ParameterLocation.query, "type": int, "required": True},
                    },
                    "HEAD": {
                        "x": {
                            "name": "x",
                            "location": ParameterLocation.query,
                            "type": int,
                            "required": False,
                            "default": 1,
                        },
                        "y": {
                            "name": "y",
                            "location": ParameterLocation.query,
                            "type": str | None,
                            "required": False,
                            "default": None,
                        },
                        "ax": {"name": "ax", "location": ParameterLocation.query, "type": int, "required": True},
                    },
                },
                id="http_endpoint",
            ),
            pytest.param(
                "websocket_function",
                {
                    "WEBSOCKET": {
                        "x": {
                            "name": "x",
                            "location": ParameterLocation.query,
                            "type": int,
                            "required": False,
                            "default": 1,
                        },
                        "y": {
                            "name": "y",
                            "location": ParameterLocation.query,
                            "type": str | None,
                            "required": False,
                            "default": None,
                        },
                        "ax": {"name": "ax", "location": ParameterLocation.query, "type": int, "required": True},
                    }
                },
                id="websocket_function",
            ),
            pytest.param(
                "websocket_endpoint",
                {
                    "WEBSOCKET_CONNECT": {},
                    "WEBSOCKET_RECEIVE": {
                        "x": {
                            "name": "x",
                            "location": ParameterLocation.query,
                            "type": int,
                            "required": False,
                            "default": 1,
                        },
                        "y": {
                            "name": "y",
                            "location": ParameterLocation.query,
                            "type": str | None,
                            "required": False,
                            "default": None,
                        },
                        "ax": {"name": "ax", "location": ParameterLocation.query, "type": int, "required": True},
                    },
                    "WEBSOCKET_DISCONNECT": {},
                },
                id="websocket_endpoint",
            ),
        ),
        indirect=["route"],
    )
    def test_query(self, route, expected_params):
        assert route.parameters.query == {
            method: {k: Parameter(**param) for k, param in params.items()} for method, params in expected_params.items()
        }

    @pytest.mark.parametrize(
        ["route", "expected_params"],
        (
            pytest.param(
                "http_function",
                {
                    "GET": {
                        "w": {"name": "w", "location": ParameterLocation.path, "type": int, "required": True},
                    },
                    "HEAD": {
                        "w": {"name": "w", "location": ParameterLocation.path, "type": int, "required": True},
                    },
                },
                id="http_function",
            ),
            pytest.param(
                "http_endpoint",
                {
                    "GET": {
                        "w": {"name": "w", "location": ParameterLocation.path, "type": int, "required": True},
                    },
                    "HEAD": {
                        "w": {"name": "w", "location": ParameterLocation.path, "type": int, "required": True},
                    },
                },
                id="http_endpoint",
            ),
            pytest.param(
                "websocket_function",
                {
                    "WEBSOCKET": {
                        "w": {"name": "w", "location": ParameterLocation.path, "type": int, "required": True},
                    }
                },
                id="websocket_function",
            ),
            pytest.param(
                "websocket_endpoint",
                {
                    "WEBSOCKET_CONNECT": {},
                    "WEBSOCKET_RECEIVE": {
                        "w": {"name": "w", "location": ParameterLocation.path, "type": int, "required": True},
                    },
                    "WEBSOCKET_DISCONNECT": {},
                },
                id="websocket_endpoint",
            ),
        ),
        indirect=["route"],
    )
    def test_path(self, route, expected_params):
        assert route.parameters.path == {
            method: {k: Parameter(**param) for k, param in params.items()} for method, params in expected_params.items()
        }

    @pytest.mark.parametrize(
        ["route", "expected_params"],
        (
            pytest.param(
                "http_function",
                {
                    "GET": {"name": "z", "location": ParameterLocation.body, "type": None},
                    "HEAD": {"name": "z", "location": ParameterLocation.body, "type": None},
                },
                id="http_function",
            ),
            pytest.param(
                "http_endpoint",
                {
                    "GET": {"name": "z", "location": ParameterLocation.body, "type": None},
                    "HEAD": {"name": "z", "location": ParameterLocation.body, "type": None},
                },
                id="http_endpoint",
            ),
            pytest.param(
                "websocket_function",
                {
                    "WEBSOCKET": {"name": "z", "location": ParameterLocation.body, "type": None},
                },
                id="websocket_function",
            ),
            pytest.param(
                "websocket_endpoint",
                {
                    "WEBSOCKET_CONNECT": None,
                    "WEBSOCKET_RECEIVE": {"name": "z", "location": ParameterLocation.body, "type": None},
                    "WEBSOCKET_DISCONNECT": None,
                },
                id="websocket_endpoint",
            ),
        ),
        indirect=["route"],
    )
    def test_body(self, route, expected_params, foo_schema):
        expected_params = {
            k: Parameter(**{**param, "type": t.Annotated[types.Schema, types.SchemaMetadata(foo_schema)]})
            if param
            else None
            for k, param in expected_params.items()
        }
        assert route.parameters.body == expected_params

    @pytest.mark.parametrize(
        ["route", "expected_params"],
        (
            pytest.param(
                "http_function",
                {
                    "GET": {"name": "_return", "location": ParameterLocation.response, "type": True},
                    "HEAD": {"name": "_return", "location": ParameterLocation.response, "type": True},
                },
                id="http_function",
            ),
            pytest.param(
                "http_endpoint",
                {
                    "GET": {"name": "_return", "location": ParameterLocation.response, "type": True},
                    "HEAD": {"name": "_return", "location": ParameterLocation.response, "type": True},
                },
                id="http_endpoint",
            ),
            pytest.param(
                "websocket_function",
                {
                    "WEBSOCKET": {"name": "_return", "location": ParameterLocation.response, "type": None},
                },
                id="websocket_function",
            ),
            pytest.param(
                "websocket_endpoint",
                {
                    "WEBSOCKET_CONNECT": {"name": "_return", "location": ParameterLocation.response, "type": None},
                    "WEBSOCKET_RECEIVE": {"name": "_return", "location": ParameterLocation.response, "type": None},
                    "WEBSOCKET_DISCONNECT": {"name": "_return", "location": ParameterLocation.response, "type": None},
                },
                id="websocket_endpoint",
            ),
        ),
        indirect=["route"],
    )
    def test_response(self, route, expected_params, foo_schema):
        expected_params = {
            k: Parameter(
                **{
                    **param,
                    "type": t.Annotated[types.Schema, types.SchemaMetadata(foo_schema)] if param["type"] else None,
                }
            )
            for k, param in expected_params.items()
        }
        assert route.parameters.response == expected_params

    @pytest.mark.parametrize(
        ["exception"],
        (pytest.param(exceptions.ApplicationError("ParametersResolver not initialised"), id="not_initialised"),),
        indirect=["exception"],
    )
    def test_app_not_initialised(self, exception):
        descriptor = ParametersDescriptor(route=Mock())

        with exception:
            descriptor._app


class TestCaseParametersDescriptorCache:
    """Descriptors are computed once, and again only when what they are computed from changes."""

    @pytest.fixture(scope="function")
    def route(self, app):
        @app.route("/items/{id}/")
        def item(id: int, page: int = 1):
            return {"id": id}

        return next(x for x in app.routes if getattr(x, "path", None) == "/items/{id}/")

    @pytest.mark.parametrize("name", ["query", "path", "body", "response"])
    def test_computed_once(self, route, name):
        assert getattr(route.parameters, name) is getattr(route.parameters, name)

    def test_builder_eq(self, app, route):
        class Other: ...

        class OtherComponent(Component):
            def resolve(self) -> Other:
                return Other()

        builder = _ParametersBuilder(route, app.injector)
        other_route = Mock()

        assert builder == _ParametersBuilder(route, app.injector)
        assert builder != _ParametersBuilder(other_route, app.injector)
        assert builder != object()

        app.add_component(OtherComponent())

        # Built from other components, so it builds other parameters.
        assert builder != _ParametersBuilder(route, app.injector)

    def test_recomputed_when_components_change(self, app, route):
        query = route.parameters.query

        class Other: ...

        class OtherComponent(Component):
            def resolve(self) -> Other:
                return Other()

        app.add_component(OtherComponent())

        assert route.parameters.query is not query
        assert route.parameters.query == query

    def test_recomputed_when_built_for_another_app(self, route):
        query = route.parameters.query

        route.parameters._build(flama.Flama(schema=None, docs=None))

        assert route.parameters.query is not query

    def test_recomputed_when_parent_components_change(self):
        parent, mounted = flama.Flama(schema=None, docs=None), flama.Flama(schema=None, docs=None)

        @mounted.route("/items/")
        def items(page: int = 1):
            return {"page": page}

        parent.mount("/mounted", app=mounted)
        route = next(x for x in mounted.routes if getattr(x, "path", None) == "/items/")
        query = route.parameters.query

        class Other: ...

        class OtherComponent(Component):
            def resolve(self) -> Other:
                return Other()

        # A mounted application resolves with its parents' components too, though its routes are not built again.
        parent.add_component(OtherComponent())

        assert route.parameters.query is not query
        assert route.parameters.query == query
