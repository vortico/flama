import functools
import inspect
import typing as t

from flama import exceptions, types
from flama.http.data_structures import UploadFile
from flama.injection.resolver import Return
from flama.schemas.data_structures import Parameter, Parameters
from flama.schemas.primitives import Primitive

if t.TYPE_CHECKING:
    from flama.injection import Injector
    from flama.injection.resolver import Parameter as InjectionParameter
    from flama.injection.resolver import Resolver
    from flama.routing import BaseRoute

__all__ = ["ParametersDescriptor"]


class _ParametersBuilder:
    """Builds the parameters of a route, each the first time it is read, for the components of an injector.

    :param route: Route the parameters belong to.
    :param injector: Injector resolving the route's handlers.
    """

    def __init__(self, route: "BaseRoute", injector: "Injector") -> None:
        self._route = route
        self._injector = injector
        # The resolver of the injector's components when built, which it replaces once they change.
        self._resolver: Resolver = injector.resolver

    def __eq__(self, other: object) -> bool:
        """Builders are equal when they build the same route's parameters from the same components."""
        if not isinstance(other, _ParametersBuilder):
            return NotImplemented

        return self._route is other._route and self._resolver is other._resolver

    @functools.cached_property
    def parameters(self) -> dict[str, list["InjectionParameter"]]:
        return {
            method: sorted(
                [
                    parameter
                    for resolution in self._injector.resolve_function(handler).values()
                    for parameter in resolution.parameters
                ],
                key=lambda x: x.name,
            )
            for method, handler in self._route.endpoint_handlers().items()
        }

    @functools.cached_property
    def query(self) -> dict[str, Parameters]:
        return {
            method: Parameters(
                {
                    p.name: Parameter.build("query", p)
                    for p in parameters
                    if Primitive.from_type(p.annotation) is not None and p.name not in self._route.path.parameters
                }
            )
            for method, parameters in self.parameters.items()
        }

    @functools.cached_property
    def path(self) -> dict[str, Parameters]:
        return {
            method: Parameters(
                {p.name: Parameter.build("path", p) for p in parameters if p.name in self._route.path.parameters}
            )
            for method, parameters in self.parameters.items()
        }

    @functools.cached_property
    def body(self) -> dict[str, Parameter | None]:
        return {
            method: next(
                (
                    Parameter.build("body", p)
                    for p in parameters
                    if (
                        types.is_schema(p.annotation)
                        # A list a query string can carry is a query parameter.
                        or (t.get_origin(p.annotation) == list and Primitive.from_type(p.annotation) is None)
                        or p.annotation is UploadFile
                    )
                    and p.name not in self._route.path.parameters
                ),
                None,
            )
            for method, parameters in self.parameters.items()
        }

    @functools.cached_property
    def response(self) -> dict[str, Parameter]:
        return {
            method: Parameter.build(
                "response", Return.from_return_annotation(inspect.signature(handler).return_annotation)
            )
            for method, handler in self._route.endpoint_handlers().items()
        }


class ParametersDescriptor:
    def __init__(self, route: "BaseRoute") -> None:
        self._route = route
        self._parent_app: types.App | None = None
        self._builder: _ParametersBuilder | None = None

    @property
    def _app(self) -> types.App:
        if self._parent_app is None:
            raise exceptions.ApplicationError("ParametersResolver not initialised")

        return self._parent_app

    @_app.setter
    def _app(self, app: types.App):
        self._parent_app = app

    @property
    def _parameters(self) -> _ParametersBuilder:
        """The route's parameters for the components the app has now.

        A builder is replaced as a whole once the components change, so parameters built from different components
        are never read together.
        """
        builder = _ParametersBuilder(self._route, self._app.injector)
        if self._builder is None or self._builder != builder:
            self._builder = builder

        return self._builder

    @property
    def query(self) -> dict[str, Parameters]:
        return self._parameters.query

    @property
    def path(self) -> dict[str, Parameters]:
        return self._parameters.path

    @property
    def body(self) -> dict[str, Parameter | None]:
        return self._parameters.body

    @property
    def response(self) -> dict[str, Parameter]:
        return self._parameters.response

    def _build(self, app: types.App) -> "ParametersDescriptor":
        self._app = app
        self._builder = None
        return self
