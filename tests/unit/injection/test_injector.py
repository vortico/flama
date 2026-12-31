import functools
from unittest.mock import MagicMock, call, patch

import pytest

from flama.injection.components import Component, Components
from flama.injection.context import Context as BaseContext
from flama.injection.context import Field
from flama.injection.exceptions import ComponentError, ComponentNotFound
from flama.injection.injector import Injector
from flama.injection.resolver import Parameter, ResolutionTree, Resolver


class Foo(str): ...


class Bar(str): ...


class CustomStr(str): ...


class Unknown(str): ...


class LiteralFooComponent(Component):
    def resolve(self) -> Foo:
        return Foo("foo")


class LiteralBarComponent(Component):
    def resolve(self) -> Bar:
        return Bar("bar")


class ContextComponent(Component):
    def resolve(self, x: CustomStr) -> Foo:
        return Foo(x)


class NestedComponent(Component):
    def resolve(self, x: Bar) -> Foo:
        return Foo(x)


class UnhandledComponent(Component):
    def resolve(self):
        pass


def function(foo: Foo, bar: Bar):
    return foo, bar


class Handlers:
    """Holder of bound-method handlers with different signatures, mirroring class-based endpoints."""

    def handler_a(self, foo: Foo):
        return foo

    def handler_b(self, foo: Foo, bar: Bar):
        return foo, bar


class XContext(BaseContext):
    x = Field(CustomStr)


def _component_handler(x: CustomStr, foo: Foo):
    return x, foo


def _context_handler(x: CustomStr):
    return x


class FooBarContext(BaseContext):
    foo = Field(Foo)
    bar = Field(Bar)


class TestCaseInjector:
    @pytest.fixture(scope="function")
    def injector(self):
        return Injector(XContext)

    def test_injection_cache_is_held_smaller(self, injector):
        # A context is built per request, so entries turn over quickly and each holds a resolved value.
        assert injector.cache.max_size == 2**8
        assert injector._function_cache.max_size == 2**10

    def test_components_property(self, injector):
        value = Components([LiteralFooComponent()])

        assert injector._resolver is None
        injector.resolver
        assert injector._resolver is not None

        # Set a value
        injector.components = value
        assert injector._resolver is None
        injector.resolver
        assert injector._resolver is not None

        # Delete the value
        assert injector.components == value
        del injector.components
        assert injector._resolver is None
        injector.resolver
        assert injector._resolver is not None

    @pytest.mark.parametrize(
        ["equal", "kept"],
        (
            pytest.param(True, True, id="equal_components"),
            pytest.param(False, False, id="different_components"),
        ),
    )
    def test_components_setter(self, equal, kept):
        component = LiteralFooComponent()
        injector = Injector(XContext, Components([component]))
        resolver = injector.resolver

        injector.components = Components([component] if equal else [LiteralBarComponent()])

        # Equal components resolve the same, so what was resolved with them is kept.
        assert (injector._resolver is resolver) is kept

    def test_resolve(self):
        resolver_mock = MagicMock(spec=Resolver)
        resolution_mock = MagicMock(spec=ResolutionTree)
        resolver_mock.resolve.return_value = resolution_mock

        injector = Injector(XContext)
        with patch.object(injector, "_resolver", resolver_mock):
            resolution = injector.resolve(Foo, name="foo", default=Foo("foo"))

        assert resolver_mock.resolve.call_args_list == [call(Parameter("foo", Foo, Foo("foo")))]
        assert resolution == resolution_mock

    def test_resolve_function(self):
        resolver_mock = MagicMock(spec=Resolver)
        resolution_mock = MagicMock(spec=ResolutionTree)
        resolver_mock.resolve.return_value = resolution_mock

        injector = Injector(XContext)
        with patch.object(injector, "_resolver", resolver_mock):
            resolution = injector.resolve_function(function)

        assert resolver_mock.resolve.call_args_list == [
            call(Parameter("foo", Foo, Parameter.empty)),
            call(Parameter("bar", Bar, Parameter.empty)),
        ]
        assert resolution == {
            "foo": resolution_mock,
            "bar": resolution_mock,
        }

        # Regression: class-based endpoints (HTTP, WebSocket, JSON-RPC) dispatch through ``getattr(self, handler)``,
        # which builds a fresh, short-lived bound method on every access. Caching by ``id(bound method)`` is unsafe
        # (a collected bound method's address can be recycled by an unrelated handler, leaking the wrong kwargs), so
        # the cache keys on the underlying function: distinct bound methods of one handler share a single entry, and
        # different handlers never contaminate each other.
        injector = Injector(XContext, Components([LiteralFooComponent(), LiteralBarComponent()]))
        obj = Handlers()
        bound_first, bound_second = obj.handler_a, obj.handler_a
        assert bound_first is not bound_second
        first = injector.resolve_function(bound_first)
        second = injector.resolve_function(bound_second)
        assert first is second
        assert set(first) == {"foo"}
        assert set(injector.resolve_function(obj.handler_b)) == {"foo", "bar"}
        assert len(injector._function_cache) == 2

    @pytest.mark.parametrize(
        ["annotation", "context", "components", "result", "exception"],
        (
            pytest.param(
                Foo,
                FooBarContext(foo=Foo("foo"), bar=Bar("bar")),
                Components(),
                Foo("foo"),
                None,
                id="context",
            ),
            pytest.param(
                Foo,
                XContext(),
                Components([LiteralFooComponent()]),
                Foo("foo"),
                None,
                id="component",
            ),
            pytest.param(
                CustomStr,
                XContext(x=CustomStr("bar")),
                Components([ContextComponent()]),
                CustomStr("bar"),
                None,
                id="component_context",
            ),
            pytest.param(
                Foo,
                XContext(),
                Components([NestedComponent(), LiteralBarComponent()]),
                Foo("bar"),
                None,
                id="component_nested",
            ),
            pytest.param(
                Foo,
                XContext(),
                Components(),
                None,
                ComponentNotFound(Parameter("_root")),
                id="unknown_parameter",
            ),
            pytest.param(
                Foo,
                XContext(),
                Components([NestedComponent()]),
                None,
                ComponentNotFound(Parameter("x"), component=NestedComponent()),
                id="unknown_parameter_in_component",
            ),
            pytest.param(
                Foo | None, XContext(), Components([LiteralFooComponent()]), Foo("foo"), None, id="optional_provided"
            ),
            pytest.param(
                Foo | None,
                XContext(),
                Components(),
                None,
                ComponentNotFound(Parameter("_root")),
                id="optional_not_handled",
            ),
        ),
        indirect=["exception"],
    )
    async def test_value(self, annotation, context, components, result, exception):
        with exception:
            injector = Injector(context.__class__, components)
            assert await injector.value(annotation, context) == result

    @pytest.mark.parametrize(
        ["context", "components", "result", "exception"],
        (
            pytest.param(
                FooBarContext(foo=Foo("foo"), bar=Bar("bar")),
                Components(),
                (Foo("foo"), Bar("bar")),
                None,
                id="context",
            ),
            pytest.param(
                XContext(),
                Components([LiteralFooComponent(), LiteralBarComponent()]),
                (Foo("foo"), Bar("bar")),
                None,
                id="component",
            ),
            pytest.param(
                XContext(x=CustomStr("bar")),
                Components([ContextComponent(), LiteralBarComponent()]),
                (CustomStr("bar"), Bar("bar")),
                None,
                id="component_context",
            ),
            pytest.param(
                XContext(),
                Components([NestedComponent(), LiteralBarComponent()]),
                (Foo("bar"), Bar("bar")),
                None,
                id="component_nested",
            ),
            pytest.param(
                XContext(),
                Components([UnhandledComponent()]),
                None,
                ComponentError(
                    "Component 'UnhandledComponent' must include a return annotation on the 'resolve' method, or "
                    "override 'can_handle_parameter'"
                ),
                id="unhandled",
            ),
            pytest.param(
                XContext(),
                Components(),
                None,
                ComponentNotFound(Parameter("foo"), function=function),
                id="unknown_parameter",
            ),
            pytest.param(
                XContext(),
                Components([NestedComponent()]),
                None,
                (
                    ComponentNotFound,
                    "No component able to handle parameter 'x' in component 'NestedComponent' for function 'function'",
                ),
                id="unknown_parameter_in_component",
            ),
        ),
        indirect=["exception"],
    )
    async def test_inject(self, context, components, result, exception):
        with exception:
            injector = Injector(context.__class__, components)
            injected_func = await injector.inject(function, context)

            assert isinstance(injected_func, functools.partial)
            assert injected_func.func == function
            assert "foo" in injected_func.keywords
            assert injected_func() == result

    @pytest.mark.parametrize(
        ["components", "result", "exception"],
        (
            pytest.param(Components([LiteralFooComponent()]), Foo("foo"), None, id="resolved"),
            # The component is found but what it needs is not, so the parameter falls back on its default.
            pytest.param(Components([NestedComponent()]), Foo("default"), None, id="left_to_its_default"),
            pytest.param(Components(), None, ComponentNotFound(Parameter("foo")), id="own_type_not_handled"),
        ),
        indirect=["exception"],
    )
    async def test_default(self, components, result, exception):
        def handler(foo: Foo = Foo("default")):
            return foo

        injector = Injector(XContext, components)

        with exception:
            assert (await injector.inject(handler, XContext()))() == result
            assert await injector.value(Foo, XContext(), default=Foo("default")) == result

    @pytest.mark.parametrize(
        ["handler", "annotation", "cached"],
        (
            pytest.param(_component_handler, Foo, 1, id="components"),
            # Nothing a component resolves is held, so the context is not hashed to look its values up.
            pytest.param(_context_handler, CustomStr, 0, id="context_only"),
        ),
    )
    async def test_values_held_for_components(self, handler, annotation, cached):
        injector = Injector(XContext, Components([LiteralFooComponent()]))
        context = XContext(x=CustomStr("x"))

        await injector.inject(handler, context)
        await injector.value(annotation, context)

        assert len(injector.cache) == cached

    def test_resolved_values(self, injector):
        context = XContext(x=CustomStr("x"))

        assert injector._resolved_values(context) is injector._resolved_values(context)
        # Contexts holding the same values share what was resolved for them.
        assert injector._resolved_values(XContext(x=CustomStr("x"))) is injector._resolved_values(context)
        assert injector._resolved_values(XContext(x=CustomStr("y"))) is not injector._resolved_values(context)

    def test_resolved_values_after_change(self, injector):
        context = XContext(x=CustomStr("x"))
        injector._resolved_values(context)["key"] = "value"

        context.x = CustomStr("y")

        assert injector._resolved_values(context) == {}

    def test_resolved_values_hashes_once(self, injector):
        context = XContext(x=CustomStr("x"))
        hashed = []

        with patch.object(XContext, "__hash__", lambda self: hashed.append(self) or 1):
            injector._resolved_values(context)

        assert hashed == [context]

    def test_resolved_values_hash_collision(self, injector):
        context, other = XContext(x=CustomStr("x")), XContext(x=CustomStr("y"))

        # Another context hashing the same takes the entry over, so neither ever reads the other's values.
        with patch.object(XContext, "__hash__", lambda self: 1):
            injector._resolved_values(context)["key"] = "value"
            assert injector._resolved_values(other) == {}
            assert injector._resolved_values(context) == {}

    def test_resolved_values_bounded(self):
        injector = Injector(XContext)
        injector.cache.max_size = 2
        contexts = [XContext(x=CustomStr(str(i))) for i in range(3)]
        first = injector._resolved_values(contexts[0])

        for context in contexts[1:]:
            injector._resolved_values(context)

        assert len(injector.cache) == 2
        assert injector._resolved_values(contexts[0]) is not first
