import inspect
import uuid
from unittest.mock import MagicMock, call

import pytest

from flama.cache import LRUCache
from flama.injection.components import Component, Components
from flama.injection.context import Context as BaseContext
from flama.injection.context import Field
from flama.injection.exceptions import ComponentError, ComponentNotFound, ContextError, InjectionError, ValueNotFound
from flama.injection.injector import Injector
from flama.injection.resolver import (
    ComponentNode,
    ComponentStep,
    ContextNode,
    ContextStep,
    Empty,
    Parameter,
    ParameterNode,
    ParameterStep,
    ResolutionTree,
    Resolver,
    Return,
    Step,
)


class CustomInt(int): ...


class Foo(float): ...


class Bar(float): ...


class Wrong(float): ...


class Cacheable(uuid.UUID): ...


class NonCacheable(uuid.UUID): ...


class Unhandled(float): ...


class FooComponent(Component):
    def resolve(self, x: int) -> Foo:
        return Foo(x)


foo_component = FooComponent()


class BarComponent(Component):
    def resolve(self, parameter: Parameter, data: dict) -> Bar:
        return Bar(data[parameter.name])


bar_component = BarComponent()


class OptionalBarComponent(Component):
    def can_handle_parameter(self, parameter: Parameter) -> bool:
        return parameter.annotation == Bar | None

    def resolve(self) -> Bar:
        return Bar(0)  # pragma: no cover


optional_bar_component = OptionalBarComponent()


class Absent(float): ...


class Dependent(float): ...


class Defaulting(float): ...


class Refusing(float): ...


class AbsentComponent(Component):
    def resolve(self) -> Absent:
        raise ValueNotFound(ValueError("Absent value"))


class DependentComponent(Component):
    def resolve(self, absent: Absent) -> Dependent:
        return Dependent(absent)  # pragma: no cover


class DefaultingComponent(Component):
    def resolve(self, wrong: Wrong = Wrong(1)) -> Defaulting:
        return Defaulting(wrong)  # pragma: no cover


class RefusingComponent(Component):
    def resolve(self, unhandled: Unhandled = Unhandled(1)) -> Refusing:
        return Refusing(unhandled)  # pragma: no cover


defaulting_component = DefaultingComponent()
refusing_component = RefusingComponent()


class WrongComponent(Component):
    def resolve(self, x: Unhandled) -> Wrong:
        return Wrong(0)


wrong_component = WrongComponent()


class CacheableComponent(Component):
    def __init__(self, generator, /) -> None:
        self.uuid = generator

    def resolve(self) -> Cacheable:
        return Cacheable(str(self.uuid.uuid4()))


class NonCacheableComponent(Component):
    cacheable = False

    def __init__(self, generator, /) -> None:
        self.uuid = generator

    def resolve(self) -> NonCacheable:
        return NonCacheable(str(self.uuid.uuid4()))


class Ping(float): ...


class Pong(float): ...


class PingComponent(Component):
    def resolve(self, pong: Pong) -> Ping:
        return Ping(pong)  # pragma: no cover


class PongComponent(Component):
    def resolve(self, ping: Ping) -> Pong:
        return Pong(ping)  # pragma: no cover


class Context(BaseContext):
    x = Field(int)
    data = Field(dict)
    y = Field(CustomInt)


class ResolverContext(BaseContext):
    y = Field(CustomInt)


class TestCaseComponentStepKey:
    @pytest.mark.parametrize(
        ["component", "parameter", "expected_parameter"],
        [
            pytest.param(bar_component, Parameter("bar", Bar), Parameter("bar", Bar), id="using_its_parameter"),
            # The parameter cannot change the value of a component that never receives it.
            pytest.param(foo_component, Parameter("foo", Foo), None, id="not_using_its_parameter"),
        ],
    )
    def test_key(self, component, parameter, expected_parameter):
        node = ComponentNode(name=parameter.name, parameter=parameter, nodes=[], component=component)
        (step,) = Step.build(node, [])

        assert step.key == (component, expected_parameter)


class TestCaseResolutionTree:
    @pytest.fixture(scope="function")
    def uuid_mock(self):
        return MagicMock(uuid4=MagicMock(side_effect=lambda: uuid.UUID(int=0)))

    @pytest.fixture(scope="function")
    def context_cls(self):
        return Context

    @pytest.fixture(scope="function")
    def components(self, uuid_mock):
        return Components(
            [
                foo_component,
                bar_component,
                optional_bar_component,
                wrong_component,
                AbsentComponent(),
                DependentComponent(),
                defaulting_component,
                refusing_component,
                CacheableComponent(uuid_mock),
                NonCacheableComponent(uuid_mock),
                PingComponent(),
                PongComponent(),
            ]
        )

    @pytest.mark.parametrize(
        ["parameter", "expected_tree", "expected_context", "expected_parameters", "expected_components", "exception"],
        (
            pytest.param(
                Parameter("x", int, Empty),
                ResolutionTree(root=ContextNode(name="x", parameter=Parameter(name="x", annotation=int), nodes=[])),
                [("x", Parameter(name="x", annotation=int, default=Empty))],
                [],
                [],
                None,
                id="context_builtin_type",
            ),
            pytest.param(
                Parameter("y", CustomInt, Empty),
                ResolutionTree(
                    root=ContextNode(name="y", parameter=Parameter(name="y", annotation=CustomInt), nodes=[])
                ),
                [("y", Parameter(name="y", annotation=CustomInt, default=Empty))],
                [],
                [],
                None,
                id="context_custom_type",
            ),
            pytest.param(
                Parameter("foo", Foo, Empty),
                ResolutionTree(
                    root=ComponentNode(
                        name="foo",
                        parameter=Parameter(name="foo", annotation=Foo),
                        nodes=[ContextNode(name="x", parameter=Parameter(name="x", annotation=int), nodes=[])],
                        component=foo_component,
                    )
                ),
                [("x", Parameter(name="x", annotation=int, default=Empty))],
                [],
                [("foo", foo_component)],
                None,
                id="component",
            ),
            pytest.param(
                Parameter("bar", Bar, Empty),
                ResolutionTree(
                    root=ComponentNode(
                        name="bar",
                        parameter=Parameter(name="bar", annotation=Bar),
                        nodes=[
                            ParameterNode(name="parameter", parameter=Parameter(name="bar", annotation=Bar), nodes=[]),
                            ContextNode(name="data", parameter=Parameter(name="data", annotation=dict), nodes=[]),
                        ],
                        component=bar_component,
                    )
                ),
                [("data", Parameter(name="data", annotation=dict))],
                [Parameter(name="bar", annotation=Bar)],
                [("bar", bar_component)],
                None,
                id="component_using_its_parameter",
            ),
            pytest.param(
                Parameter("foo", Foo | None, Empty),
                ResolutionTree(
                    root=ComponentNode(
                        name="foo",
                        parameter=Parameter(name="foo", annotation=Foo),
                        nodes=[ContextNode(name="x", parameter=Parameter(name="x", annotation=int), nodes=[])],
                        component=foo_component,
                    )
                ),
                [("x", Parameter(name="x", annotation=int, default=Empty))],
                [],
                [("foo", foo_component)],
                None,
                id="optional_provided",
            ),
            # A component handling the optional parameter as annotated is preferred to the one for its type.
            pytest.param(
                Parameter("bar", Bar | None, Empty),
                ResolutionTree(
                    root=ComponentNode(
                        name="bar",
                        parameter=Parameter(name="bar", annotation=Bar | None),
                        nodes=[],
                        component=optional_bar_component,
                    )
                ),
                [],
                [],
                [("bar", optional_bar_component)],
                None,
                id="optional_handled_as_annotated",
            ),
            # A default never covers a type no component handles, which is likely a mistake.
            pytest.param(
                Parameter("wrong", Unhandled | None, None),
                None,
                None,
                None,
                None,
                ComponentNotFound(parameter=Parameter(name="wrong", annotation=Unhandled | None, default=None)),
                id="own_type_not_handled_with_default",
            ),
            # A dependency whose component cannot be built is left to its default.
            pytest.param(
                Parameter("defaulting", Defaulting, Empty),
                ResolutionTree(
                    root=ComponentNode(
                        name="defaulting",
                        parameter=Parameter(name="defaulting", annotation=Defaulting),
                        nodes=[],
                        component=defaulting_component,
                    )
                ),
                [],
                [],
                [("defaulting", defaulting_component)],
                None,
                id="dependency_left_to_its_default",
            ),
            pytest.param(
                Parameter("refusing", Refusing, Empty),
                None,
                None,
                None,
                None,
                ComponentNotFound(
                    parameter=Parameter(name="unhandled", annotation=Unhandled, default=Unhandled(1)),
                    component=refusing_component,
                ),
                id="dependency_type_not_handled_with_default",
            ),
            pytest.param(
                Parameter("wrong", Unhandled, Empty),
                None,
                None,
                None,
                None,
                ComponentNotFound(parameter=Parameter(name="wrong", annotation=Unhandled)),
                id="not_found",
            ),
            pytest.param(
                Parameter("wrong", Unhandled | Foo | None, Empty),
                None,
                None,
                None,
                None,
                ComponentNotFound(parameter=Parameter(name="wrong", annotation=Unhandled | Foo | None)),
                id="union_is_not_optional",
            ),
            pytest.param(
                Parameter("wrong", Wrong, Empty),
                None,
                None,
                None,
                None,
                ComponentNotFound(parameter=Parameter(name="x", annotation=Unhandled), component=wrong_component),
                id="not_found_in_component",
            ),
            # A component provides the type, so what it depends on is still required.
            pytest.param(
                Parameter("wrong", Wrong | None, Empty),
                None,
                None,
                None,
                None,
                ComponentNotFound(parameter=Parameter(name="x", annotation=Unhandled), component=wrong_component),
                id="dependency_not_built_without_default",
            ),
            pytest.param(
                Parameter("ping", Ping, Empty),
                None,
                None,
                None,
                None,
                ComponentError("Components form a cycle: Ping -> Pong -> Ping"),
                id="cycle",
            ),
        ),
        indirect=["exception"],
    )
    def test_build(
        self,
        parameter,
        expected_tree,
        expected_context,
        expected_parameters,
        expected_components,
        exception,
        context_cls,
        components,
    ):
        with exception:
            tree = ResolutionTree.build(parameter, context_cls, components)

            assert tree == expected_tree

            assert tree.context == expected_context
            assert tree.parameters == expected_parameters
            assert tree.components == expected_components

    @pytest.mark.parametrize(
        ["parameter", "calls", "uuid_calls"],
        (
            pytest.param(
                Parameter("x", int, Empty),
                [
                    (Context(x=1), 1),
                ],
                [],
                id="context_builtin_type",
            ),
            pytest.param(
                Parameter("y", CustomInt, Empty),
                [
                    (Context(y=1), 1),
                ],
                [],
                id="context_custom_type",
            ),
            pytest.param(
                Parameter("foo", Cacheable, Empty),
                [
                    (Context(), Cacheable(str(uuid.UUID(int=0)))),
                    (Context(), Cacheable(str(uuid.UUID(int=0)))),
                ],
                [call()],
                id="cacheable_component",
            ),
            pytest.param(
                Parameter("foo", NonCacheable, Empty),
                [
                    (Context(), Cacheable(str(uuid.UUID(int=0)))),
                    (Context(), Cacheable(str(uuid.UUID(int=0)))),
                ],
                [call(), call()],
                id="non_cacheable_component",
            ),
            pytest.param(
                Parameter("bar", Bar, Empty),
                [
                    (Context(data={"bar": 2}), Bar(2)),
                    (Context(data={"bar": 3}), Bar(3)),
                ],
                [],
                id="component_using_its_parameter",
            ),
        ),
    )
    async def test_value(self, context_cls, components, uuid_mock, parameter, calls, uuid_calls):
        injector = Injector(context_cls, components)
        tree = ResolutionTree.build(parameter, context_cls, components)

        for context, value in calls:
            assert await tree.value(context, resolved=injector._resolved_values(context)) == value

        assert uuid_mock.uuid4.call_args_list == uuid_calls

    @pytest.mark.parametrize(
        ["parameter", "result", "exception"],
        (
            pytest.param(Parameter("absent", Absent, Empty), None, ValueError("Absent value"), id="required"),
            pytest.param(Parameter("absent", Absent | None, None), None, None, id="default_none"),
            pytest.param(Parameter("absent", Absent, Absent(2)), Absent(2), None, id="default_value"),
            # A component missing what it depends on has no value either, until a parameter falls back on its default.
            pytest.param(Parameter("dependent", Dependent | None, None), None, None, id="dependent_default"),
            pytest.param(
                Parameter("dependent", Dependent, Empty), None, ValueError("Absent value"), id="dependent_required"
            ),
        ),
        indirect=["exception"],
    )
    async def test_value_not_found(self, context_cls, components, parameter, result, exception):
        tree = ResolutionTree.build(parameter, context_cls, components)

        with exception:
            assert await tree.value(Context(), resolved={}) == result

    @pytest.mark.parametrize(
        ["annotation", "context", "values", "uuid_calls"],
        (
            # A component that never sees the parameter is resolved once per context, whatever it is named.
            pytest.param(
                Cacheable, Context(), [Cacheable(str(uuid.UUID(int=0)))] * 2, [call()], id="not_using_its_parameter"
            ),
            pytest.param(Bar, Context(data={"foo": 2, "other": 3}), [Bar(2), Bar(3)], [], id="using_its_parameter"),
        ),
    )
    async def test_value_per_name(self, context_cls, components, uuid_mock, annotation, context, values, uuid_calls):
        trees = [
            ResolutionTree.build(Parameter(name, annotation, Empty), context_cls, components)
            for name in ("foo", "other")
        ]

        resolved: dict = {}
        assert [await tree.value(context, resolved=resolved) for tree in trees] == values
        assert uuid_mock.uuid4.call_args_list == uuid_calls

    async def test_value_after_context_changes(self, context_cls, components, uuid_mock):
        injector = Injector(context_cls, components)
        tree = ResolutionTree.build(Parameter("foo", Cacheable, Empty), context_cls, components)
        context = Context(x=0)

        await tree.value(context, resolved=injector._resolved_values(context))
        await tree.value(context, resolved=injector._resolved_values(context))
        # A context holding other values is another context, whose values are resolved again.
        context.x = 1
        await tree.value(context, resolved=injector._resolved_values(context))

        assert uuid_mock.uuid4.call_args_list == [call(), call()]


class TestCaseResolver:
    @pytest.fixture(scope="function")
    def resolver(self):
        return Resolver(ResolverContext, Components([foo_component, bar_component, wrong_component]))

    @pytest.mark.parametrize(
        ["parameter", "expected_tree", "cached", "exception"],
        (
            pytest.param(
                Parameter("_root", int),
                ResolutionTree(
                    root=ContextNode(name="_root", parameter=Parameter(name="_root", annotation=int), nodes=[])
                ),
                False,
                None,
                id="context_builtin_type",
            ),
            pytest.param(
                Parameter("_root", CustomInt),
                ResolutionTree(
                    root=ContextNode(name="_root", parameter=Parameter(name="y", annotation=CustomInt), nodes=[])
                ),
                False,
                None,
                id="context_custom_type",
            ),
            pytest.param(
                Parameter("_root", Foo),
                ResolutionTree(
                    root=ComponentNode(
                        name="_root",
                        parameter=Parameter(name="_root", annotation=Foo),
                        nodes=[
                            ContextNode(name="x", parameter=Parameter(name="x", annotation=int), nodes=[]),
                        ],
                        component=foo_component,
                    )
                ),
                True,
                None,
                id="component",
            ),
            pytest.param(
                Parameter("_root", Bar),
                ResolutionTree(
                    root=ComponentNode(
                        name="_root",
                        parameter=Parameter(name="_root", annotation=Bar),
                        nodes=[
                            ParameterNode(
                                name="parameter", parameter=Parameter(name="_root", annotation=Bar), nodes=[]
                            ),
                            ContextNode(name="data", parameter=Parameter(name="data", annotation=dict), nodes=[]),
                        ],
                        component=bar_component,
                    )
                ),
                False,
                None,
                id="component_using_its_parameter",
            ),
            pytest.param(
                Parameter("_root", Unhandled),
                None,
                None,
                (ComponentNotFound, "No component able to handle parameter '_root'"),
                id="not_found",
            ),
            pytest.param(
                Parameter("_root", Wrong),
                None,
                None,
                (ComponentNotFound, "No component able to handle parameter 'x' in component 'WrongComponent'"),
                id="not_found_in_component",
            ),
        ),
        indirect=["exception"],
    )
    def test_resolve(self, parameter, expected_tree, cached, exception, resolver):
        with exception:
            assert resolver._cache == {}
            assert resolver.resolve(parameter) == expected_tree

            if cached:
                assert parameter.annotation in resolver._cache
                assert resolver.resolve(parameter) == expected_tree


class TestCaseReturn:
    def test_from_return_annotation(self):
        ret = Return.from_return_annotation(int)
        assert ret.name == "_return"
        assert ret.annotation is int
        assert ret.default is Empty

    def test_from_return_annotation_empty(self):
        ret = Return.from_return_annotation(inspect.Signature.empty)
        assert ret.annotation is Empty


class TestCaseStep:
    """Tests for Step.build() and polymorphic execute()."""

    @pytest.fixture(scope="function")
    def context(self):
        return Context(x=42, data={"bar": 7})

    def test_build_context_step(self):
        node = ContextNode(name="x", parameter=Parameter("x", int), nodes=[])
        steps = Step.build(node, [])
        assert len(steps) == 1
        assert isinstance(steps[0], ContextStep)
        assert steps[0].context_key == "x"

    def test_build_parameter_step(self):
        param = Parameter("bar", Bar)
        node = ParameterNode(name="parameter", parameter=param, nodes=[])
        steps = Step.build(node, [])
        assert len(steps) == 1
        assert isinstance(steps[0], ParameterStep)
        assert steps[0].parameter is param

    def test_build_component_step(self):
        node = ComponentNode(
            name="foo",
            parameter=Parameter("foo", Foo),
            nodes=[ContextNode(name="x", parameter=Parameter("x", int), nodes=[])],
            component=foo_component,
        )
        steps = Step.build(node, [])
        assert len(steps) == 2
        assert isinstance(steps[0], ContextStep)
        assert isinstance(steps[1], ComponentStep)
        assert steps[1].deps == (("x", 0),)
        assert steps[1].component is foo_component

    async def test_value_context_step(self, context):
        step = ContextStep(context_key="x")
        assert await step.value([], context, None) == 42

    async def test_value_parameter_step(self, context):
        param = Parameter("bar", Bar)
        step = ParameterStep(parameter=param)
        assert await step.value([], context, None) is param

    async def test_value_component_step(self, context):
        node = ComponentNode(
            name="foo",
            parameter=Parameter("foo", Foo),
            nodes=[ContextNode(name="x", parameter=Parameter("x", int), nodes=[])],
            component=foo_component,
        )
        steps = Step.build(node, [])
        results = []
        for step in steps:
            results.append(await step.value(results, context, None))
        assert results[-1] == Foo(42)

    async def test_value_component_step_with_cache(self, context):
        cache = LRUCache()
        node = ComponentNode(
            name="foo",
            parameter=Parameter("foo", Foo),
            nodes=[ContextNode(name="x", parameter=Parameter("x", int), nodes=[])],
            component=foo_component,
        )
        steps = Step.build(node, [])

        results = []
        for step in steps:
            results.append(await step.value(results, context, cache))
        first = results[-1]

        results = []
        for step in steps:
            results.append(await step.value(results, context, cache))
        second = results[-1]

        assert first == second == Foo(42)


class TestCaseResolutionTreeBuildNode:
    def test_root_parameter_annotation_raises(self):
        components = Components([foo_component])
        with pytest.raises(InjectionError, match="root function cannot define an argument with Parameter type"):
            ResolutionTree.build(Parameter("p", Parameter), Context, components)

    @pytest.mark.parametrize("name", ["self", "cls"])
    def test_bound_parameter_raises(self, name):
        with pytest.raises(InjectionError, match=f"Parameter '{name}' is bound by its method, not injected"):
            ResolutionTree.build(Parameter(name, Foo), Context, Components([foo_component]))

    def test_context_node_without_field_raises(self):
        with pytest.raises(ContextError, match="No context field holds"):
            ContextNode._build(Parameter("foo", Foo), Context, Components([]))

    def test_step_for_unknown_node_raises(self):
        with pytest.raises(InjectionError, match="No step is built for a node of type 'MagicMock'"):
            Step.build(MagicMock(spec=[]), [])
