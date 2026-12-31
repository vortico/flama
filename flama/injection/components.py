import abc
import dataclasses
import functools
import inspect
import typing as t

from flama.injection.exceptions import ComponentError, ComponentNotFound
from flama.injection.resolver import Parameter

__all__ = ["Component", "Components"]


@dataclasses.dataclass(frozen=True)
class _ComponentSignature:
    """What a component's resolve method declares, read once since inspecting it is costly.

    :param resolve: The component's resolve method.
    """

    resolve: dataclasses.InitVar[t.Callable[..., t.Any]]
    parameters: dict[str, Parameter] = dataclasses.field(init=False)
    return_annotation: t.Any = dataclasses.field(init=False)
    is_async: bool = dataclasses.field(init=False)
    # Whether it receives the parameter it resolves, which then tells its values apart.
    use_parameter: bool = dataclasses.field(init=False)

    def __post_init__(self, resolve: t.Callable[..., t.Any]) -> None:
        signature = inspect.signature(resolve)
        parameters = {k: Parameter.from_parameter(v) for k, v in signature.parameters.items()}
        object.__setattr__(self, "parameters", parameters)
        object.__setattr__(self, "return_annotation", signature.return_annotation)
        object.__setattr__(self, "is_async", inspect.iscoroutinefunction(resolve))
        object.__setattr__(self, "use_parameter", any(x.annotation is Parameter for x in parameters.values()))


class Component(metaclass=abc.ABCMeta):
    cacheable: t.ClassVar[bool] = True

    @abc.abstractmethod
    def resolve(self, *args, **kwargs) -> t.Any: ...

    def identity(self, parameter: Parameter) -> str:
        """Each component needs a unique identifier string that we use for lookups from the `state` dictionary when we
        run the dependency injection.

        :param parameter: The parameter to check if that component can handle it.
        :return: Unique identifier.
        """
        parameter_type = getattr(parameter.annotation, "__name__", parameter.annotation.__class__.__name__)
        component_id = f"{id(parameter.annotation)}:{parameter_type}"

        if self.use_parameter:
            component_id += f":{parameter.name.lower()}"

        return component_id

    def can_handle_parameter(self, parameter: Parameter) -> bool:
        """The default behavior is for components to handle whatever class is used as the return annotation by the
        `resolve` method.

        You can override this for more customized styles, for example if you wanted name-based parameter resolution, or
        if you want to provide a value for a range of different types.

        :param parameter: The parameter to check if that component can handle it.
        :return: True if this component can handle the given parameter.
        """
        if (return_annotation := self._signature.return_annotation) is inspect.Signature.empty:
            raise ComponentError(
                f"Component '{self.__class__.__name__}' must include a return annotation on the 'resolve' method, or "
                f"override 'can_handle_parameter'"
            )

        return parameter.annotation is return_annotation

    @functools.cached_property
    def _signature(self) -> _ComponentSignature:
        return _ComponentSignature(self.resolve)

    def signature(self) -> dict[str, Parameter]:
        """Component resolver signature.

        :return: Component resolver signature.
        """
        return self._signature.parameters

    @property
    def use_parameter(self) -> bool:
        return self._signature.use_parameter

    async def __call__(self, *args, **kwargs):
        """Performs a resolution by calling this component's resolve method.

        :param args: Resolve positional arguments.
        :param kwargs: Resolve keyword arguments.
        :return: Resolve result.
        """
        if self._signature.is_async:
            return await self.resolve(*args, **kwargs)

        return self.resolve(*args, **kwargs)

    def __str__(self) -> str:
        return str(self.__class__.__name__)


class Components(tuple[Component, ...]):
    _type_map: dict[int, int]
    _custom_indices: list[int]

    def __new__(cls, components: t.Sequence[Component] | set[Component] | None = None):
        instance = super().__new__(cls, components or [])
        instance._type_map, instance._custom_indices = cls._build_index(instance)
        return instance

    @staticmethod
    def _build_index(components: "Components") -> tuple[dict[int, int], list[int]]:
        type_map: dict[int, int] = {}
        custom_indices: list[int] = []
        for i, component in enumerate(components):
            try:
                is_default = type(component).can_handle_parameter is Component.can_handle_parameter
            except AttributeError:
                custom_indices.append(i)
                continue

            if is_default:
                try:
                    return_annotation = component._signature.return_annotation
                except (AttributeError, TypeError, ValueError):
                    custom_indices.append(i)
                    continue
                if return_annotation is not inspect.Signature.empty:
                    # First registration wins, as it already does when scanning `_custom_indices`.
                    type_map.setdefault(id(return_annotation), i)
                else:
                    custom_indices.append(i)
            else:
                custom_indices.append(i)
        return type_map, custom_indices

    def __eq__(self, other: t.Any) -> bool:
        try:
            return super().__eq__(tuple(other))  # type: ignore[arg-type]
        except TypeError:
            return False

    def find_handler(self, parameter: Parameter) -> Component:
        """Look for a component that can handles given parameter.

        :param parameter: a parameter.
        :return: the component that handles the parameter.
        """
        hit = self._type_map.get(id(parameter.annotation))
        if hit is not None:
            return self[hit]

        for i in self._custom_indices:
            if self[i].can_handle_parameter(parameter):
                return self[i]

        raise ComponentNotFound(parameter)
