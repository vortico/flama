import collections
from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest

from flama import exceptions, types, url
from flama.applications import Flama
from flama.client import Client
from flama.endpoints import HTTPEndpoint, WebSocketEndpoint
from flama.injection import Component, Components
from flama.lifespan import Lifespan
from flama.routing.router import Router
from flama.routing.routes.http import Route
from flama.routing.routes.mount import Mount
from flama.routing.routes.websocket import WebSocketRoute


class TestCaseRouter:
    @pytest.fixture(scope="function")
    def app(self):
        return Flama(schema=None, docs=None)

    @pytest.fixture(scope="function")
    def router(self, app):
        return Router(app=app)

    @pytest.fixture(scope="function")
    def app_mock(self):
        return MagicMock(spec=Flama, router=MagicMock(spec=Router, components=Components([])), middleware=MagicMock())

    @pytest.fixture(scope="function")
    def component_mock(self):
        return MagicMock(spec=Component)

    @pytest.fixture(scope="function")
    def tags(self):
        return {"tag": "foo", "list_tag": ["foo", "bar"], "dict_tag": {"foo": "bar"}}

    @pytest.fixture(scope="function")
    def endpoint(self, request, router):  # noqa: C901
        if request.param == "function":

            async def foo():
                return "foo"

            def mount(app):
                app.add_route("/foo/", foo)

            endpoint = foo
        elif request.param == "endpoint":

            class FooHTTPEndpoint(HTTPEndpoint):
                async def get(self):
                    return "foo"

            def mount(app):
                app.add_route("/foo/", FooHTTPEndpoint)

            endpoint = FooHTTPEndpoint
        elif request.param == "websocket_function":

            async def foo():
                return "foo"

            def mount(app):
                app.add_websocket_route("/foo/", foo)

            endpoint = foo
        elif request.param == "websocket_endpoint":

            class FooWebSocketEndpoint(WebSocketEndpoint): ...

            def mount(app):
                app.add_websocket_route("/foo/", FooWebSocketEndpoint)

            endpoint = FooWebSocketEndpoint
        elif request.param == "nested_app":

            async def foo():
                return "foo"

            nested = Flama()
            nested.add_route("/foo/", foo)

            def mount(app):
                app.mount("/nested", app=nested)

            endpoint = foo
        elif request.param == "nested_router":

            async def foo():
                return "foo"

            router.add_route("/foo/", foo)

            def mount(app):
                app.mount("/router", app=router)

            endpoint = foo
        elif request.param == "nested_app_nested_router":

            async def foo():
                return "foo"

            nested = Flama()
            router.add_route("/foo/", foo)
            nested.mount("/router", app=router)

            def mount(app):
                app.mount("/nested", app=nested)

            endpoint = foo
        elif request.param == "wrong":

            class Foo: ...

            def mount(app):
                app.add_route("/wrong/", Foo)

            endpoint = Foo
        else:
            raise ValueError(f"Wrong value: {request.param}")

        return collections.namedtuple("Endpoint", ("endpoint", "mount"))(endpoint, mount)

    def test_init(self, app_mock):
        Router([], app=app_mock)

    def test_eq(self, app_mock):
        route = MagicMock(Route)
        assert Router(routes=[route], app=app_mock) == Router(routes=[route], app=app_mock)

    def test_hash(self, app_mock):
        route = MagicMock(Route)
        assert hash(Router(routes=[route], app=app_mock)) == hash(Router(routes=[route], app=app_mock))

    @pytest.mark.parametrize(
        ["request_type"],
        (
            pytest.param("http", id="http"),
            pytest.param("websocket", id="websocket"),
        ),
    )
    async def test_call_route(self, request_type, router, asgi_scope, asgi_receive, asgi_send):
        asgi_scope["type"] = request_type

        route = AsyncMock()
        route_scope = types.Scope({})
        with patch.object(router, "resolve_route", return_value=(route, route_scope)):
            await router(asgi_scope, asgi_receive, asgi_send)

        assert route.call_args_list == [call(route_scope, asgi_receive, asgi_send)]

    async def test_call_lifespan(self, router, asgi_scope, asgi_receive, asgi_send):
        asgi_scope["type"] = "lifespan"

        lifespan_mock = AsyncMock(Lifespan)
        with patch.object(router, "lifespan", lifespan_mock):
            await router(asgi_scope, asgi_receive, asgi_send)

        assert lifespan_mock.await_args_list == [call(asgi_scope, asgi_receive, asgi_send)]

    async def test_call_wrong_scope(self, router, asgi_scope, asgi_receive, asgi_send):
        asgi_scope["type"] = "ftp"

        with pytest.raises(ValueError, match="Wrong scope type"):
            await router(asgi_scope, asgi_receive, asgi_send)

    async def test_call_router_already_in_scope(self, router, asgi_scope, asgi_receive, asgi_send):
        asgi_scope["type"] = "http"
        existing_router = MagicMock()
        asgi_scope["router"] = existing_router

        route = AsyncMock()
        route_scope = types.Scope({})
        with patch.object(router, "resolve_route", return_value=(route, route_scope)):
            await router(asgi_scope, asgi_receive, asgi_send)

        assert asgi_scope["router"] is existing_router

    def test_components(self, router):
        assert router.components == []

    def test_add_component(self, router, component_mock):
        assert router.components == []

        router.add_component(component_mock)

        assert router.components == [component_mock]

    @pytest.mark.parametrize(
        ["endpoint", "path", "exception"],
        [
            pytest.param(
                "function",
                "/",
                None,
                id="function",
            ),
            pytest.param(
                "endpoint",
                "/",
                None,
                id="endpoint",
            ),
            pytest.param(
                "function",
                None,
                exceptions.ApplicationError("Either 'path' and 'endpoint', or 'route' variables are needed"),
                id="no_path",
            ),
            pytest.param(
                "wrong",
                "/",
                exceptions.ApplicationError("Endpoint must be a callable or an HTTPEndpoint subclass"),
                id="wrong_endpoint",
            ),
        ],
        indirect=["endpoint", "exception"],
    )
    def test_add_route(self, router, tags, endpoint, path, exception):
        with exception:
            router.add_route(path, endpoint.endpoint, tags=tags)

            assert len(router.routes) == 1
            assert isinstance(router.routes[0], Route)
            assert router.routes[0].path == path
            assert router.routes[0].endpoint == endpoint.endpoint
            assert router.routes[0].tags == tags

    @pytest.mark.parametrize(
        ["endpoint", "path", "exception"],
        [
            pytest.param(
                "function",
                "/",
                None,
                id="function",
            ),
            pytest.param(
                "endpoint",
                "/",
                None,
                id="endpoint",
            ),
            pytest.param(
                "function",
                None,
                exceptions.ApplicationError("Either 'path' and 'endpoint', or 'route' variables are needed"),
                id="no_path",
            ),
            pytest.param(
                "wrong",
                "/",
                exceptions.ApplicationError("Endpoint must be a callable or an HTTPEndpoint subclass"),
                id="wrong_endpoint",
            ),
        ],
        indirect=["endpoint", "exception"],
    )
    def test_route(self, router, tags, endpoint, path, exception):
        with exception:
            router.route(path, tags=tags)(endpoint.endpoint)

            assert len(router.routes) == 1
            assert isinstance(router.routes[0], Route)
            assert router.routes[0].path == path
            assert router.routes[0].endpoint == endpoint.endpoint
            assert router.routes[0].tags == tags

    @pytest.mark.parametrize(
        ["endpoint", "path", "exception"],
        [
            pytest.param(
                "websocket_function",
                "/",
                None,
                id="function",
            ),
            pytest.param(
                "websocket_endpoint",
                "/",
                None,
                id="endpoint",
            ),
            pytest.param(
                "function",
                None,
                exceptions.ApplicationError("Either 'path' and 'endpoint', or 'route' variables are needed"),
                id="no_path",
            ),
            pytest.param(
                "wrong",
                "/",
                exceptions.ApplicationError("Endpoint must be a callable or a WebSocketEndpoint subclass"),
                id="wrong_endpoint",
            ),
        ],
        indirect=["endpoint", "exception"],
    )
    def test_add_websocket(self, router, tags, endpoint, path, exception):
        with exception:
            router.add_websocket_route(path, endpoint.endpoint, tags=tags)

            assert len(router.routes) == 1
            assert isinstance(router.routes[0], WebSocketRoute)
            assert router.routes[0].path == path
            assert router.routes[0].endpoint == endpoint.endpoint
            assert router.routes[0].tags == tags

    @pytest.mark.parametrize(
        ["endpoint", "path", "exception"],
        [
            pytest.param(
                "websocket_function",
                "/",
                None,
                id="function",
            ),
            pytest.param(
                "websocket_endpoint",
                "/",
                None,
                id="endpoint",
            ),
            pytest.param(
                "function",
                None,
                exceptions.ApplicationError("Either 'path' and 'endpoint', or 'route' variables are needed"),
                id="no_path",
            ),
            pytest.param(
                "wrong",
                "/",
                exceptions.ApplicationError("Endpoint must be a callable or a WebSocketEndpoint subclass"),
                id="wrong_endpoint",
            ),
        ],
        indirect=["endpoint", "exception"],
    )
    def test_websocket_route_function(self, router, tags, endpoint, path, exception):
        with exception:
            router.websocket_route(path, tags=tags)(endpoint.endpoint)

            assert len(router.routes) == 1
            assert isinstance(router.routes[0], WebSocketRoute)
            assert router.routes[0].path == path
            assert router.routes[0].endpoint == endpoint.endpoint
            assert router.routes[0].tags == tags

    def test_mount_no_args(self, app):
        with pytest.raises(
            exceptions.ApplicationError, match="Either 'path' and 'app', or 'mount' variables are needed"
        ):
            app.mount()

    def test_mount_app(self, app, app_mock, tags):
        app.mount("/app/", app=app_mock, tags=tags)

        assert len(app.routes) == 1
        assert isinstance(app.routes[0], Mount)
        assert app.routes[0].path == "/app/"
        assert app.routes[0].app == app_mock
        assert app.routes[0].tags == tags

    def test_mount_declarative(self, component_mock, tags):
        def root(): ...

        def foo(): ...

        def foo_view(): ...

        sub_app = Flama(
            routes=[Route("/", foo, methods=["GET"]), Route("/view", foo_view, methods=["GET"])],
            components=[component_mock],
            docs=None,
            schema=None,
        )
        sub_app_components = sub_app.components
        routes = [
            Route("/", root, tags=tags),
            Mount("/foo", app=sub_app, tags=tags),
        ]

        app = Flama(routes=routes, schema=None, docs=None)

        assert len(app.router.routes) == 2

        # Check first-level route is initialized
        assert isinstance(app.router.routes[0], Route)
        root_route = app.router.routes[0]
        assert root_route.path == "/"
        assert root_route.tags == tags

        # Check mount with routes is initialized
        assert isinstance(app.router.routes[1], Mount)
        mount_with_routes_route = app.router.routes[1]
        assert mount_with_routes_route.path == "/foo"
        assert mount_with_routes_route.tags == tags
        # Check router is created and initialized, also components are passed down
        assert isinstance(mount_with_routes_route.app, Flama)
        mount_with_routes_router = mount_with_routes_route.app
        assert mount_with_routes_router.components == sub_app_components + app.components
        # Check second-level routes are created an initialized
        assert len(mount_with_routes_route.routes) == 2
        assert mount_with_routes_route.routes[0].path == "/"
        assert mount_with_routes_route.routes[1].path == "/view"

    @pytest.mark.parametrize(
        ["endpoint", "path", "root_path", "endpoint_path", "method", "exception"],
        [
            pytest.param("function", "/foo/", "", "/foo/", "GET", None, id="function"),
            pytest.param("endpoint", "/foo/", "", "/foo/", "GET", None, id="endpoint"),
            pytest.param("nested_app", "/nested/foo/", "", "/foo/", "GET", None, id="nested_app"),
            pytest.param("nested_router", "/router/foo/", "/router", "/foo/", "GET", None, id="nested_router"),
            pytest.param(
                "nested_app_nested_router",
                "/nested/router/foo/",
                "/router",
                "/foo/",
                "GET",
                None,
                id="nested_app_nested_router",
            ),
            pytest.param("function", "/foo/", "", "/foo/", "POST", exceptions.MethodNotAllowedException, id="partial"),
            pytest.param("function", "/bar/", "", "/foo/", "GET", exceptions.NotFoundException, id="not_found"),
        ],
        indirect=["endpoint", "exception"],
    )
    def test_resolve_route(self, app, endpoint, path, root_path, endpoint_path, method, asgi_scope, exception):
        endpoint.mount(app)

        asgi_scope["path"] = path
        asgi_scope["method"] = method

        with exception:
            route, route_scope = app.router.resolve_route(scope=asgi_scope)

            assert route.endpoint == endpoint.endpoint
            assert route.path == "/foo/"
            assert route_scope["root_path"] == root_path
            assert route_scope["path"] == endpoint_path

    def test_resolve_route_mount_no_path_in_scope(self, app):
        from flama.routing.routes._base import ResolveResult, ResolveType

        async def plain_asgi_app(scope, receive, send): ...

        app.mount("/mounted", app=plain_asgi_app)

        scope = types.Scope({"type": "http", "method": "GET", "app": app})
        resolve_result = ResolveResult(type=ResolveType.mount, index=0, matched="/mounted", unmatched="/sub")

        mock_table = MagicMock()
        mock_table.resolve.return_value = None

        with (
            patch.object(app.router, "_route_table", mock_table),
            patch("flama.routing.router.ResolveResult.from_raw", return_value=resolve_result),
        ):
            route, route_scope = app.router.resolve_route(scope=scope)

        assert route.app is plain_asgi_app
        assert "path" not in route_scope
        assert "root_path" not in route_scope

    def test_resolve_route_mount_plain_asgi(self, app, asgi_scope):
        async def plain_asgi_app(scope, receive, send): ...

        app.mount("/mounted", app=plain_asgi_app)

        asgi_scope["path"] = "/mounted/sub"
        asgi_scope["method"] = "GET"

        route, route_scope = app.router.resolve_route(scope=asgi_scope)

        assert route.app is plain_asgi_app
        assert route_scope["path"] == "/sub"

    def test_resolve_route_mount_not_recursive(self, app, asgi_scope):
        sub_app = Flama(schema=None, docs=None)
        sub_app.add_route("/sub", lambda: {})
        app.mount("/mounted", app=sub_app)

        asgi_scope["path"] = "/mounted/sub"
        asgi_scope["method"] = "GET"

        # A request is handed to the mount, which runs the mounted application with its own middleware.
        route, route_scope = app.router.resolve_route(scope=asgi_scope, recursive=False)

        assert isinstance(route, Mount)
        assert route.app is sub_app
        assert route_scope == asgi_scope

    @pytest.mark.parametrize(
        ["routes", "result", "exception"],
        (
            pytest.param(
                [
                    MagicMock(spec=Route, resolve_url=MagicMock(return_value=url.URL("/foo"))),
                    MagicMock(spec=Route, resolve_url=MagicMock(side_effect=exceptions.NotFoundException)),
                ],
                url.URL("/foo"),
                None,
                id="first",
            ),
            pytest.param(
                [
                    MagicMock(spec=Route, resolve_url=MagicMock(side_effect=exceptions.NotFoundException)),
                    MagicMock(spec=Route, resolve_url=MagicMock(return_value=url.URL("/foo"))),
                ],
                url.URL("/foo"),
                None,
                id="other",
            ),
            pytest.param(
                [
                    MagicMock(spec=Route, resolve_url=MagicMock(side_effect=exceptions.NotFoundException)),
                    MagicMock(spec=Route, resolve_url=MagicMock(side_effect=exceptions.NotFoundException)),
                ],
                None,
                exceptions.NotFoundException,
                id="not_found",
            ),
        ),
        indirect=["exception"],
    )
    def test_resolve_url(self, router, routes, result, exception):
        for route in routes:
            router.add_route(route=route)

        with exception:
            assert router.resolve_url("foo") == result

    async def test_request_nested_app(self, app):
        sub_app = Flama(docs=None, schema=None)
        sub_app.add_route("/bar/", lambda: {"foo": "bar"}, ["GET"])

        app.mount("/foo", sub_app)

        async with Client(app=app) as client:
            response = await client.get("/foo/bar/")
            assert response.status_code == 200
            assert response.json() == {"foo": "bar"}
