import inspect
import typing as t

from flama import exceptions, types
from flama.http.data_structures import UploadFile
from flama.injection.resolver import Return
from flama.schemas.data_structures import Parameter, Parameters
from flama.schemas.primitives import Primitive

if t.TYPE_CHECKING:
    from flama.injection.resolver import Parameter as InjectionParameter
    from flama.routing import BaseRoute

__all__ = ["ParametersDescriptor"]


class ParametersDescriptor:
    def __init__(self, route: "BaseRoute") -> None:
        self._route = route
        self._parent_app: types.App | None = None

    @property
    def _app(self) -> types.App:
        if self._parent_app is None:
            raise exceptions.ApplicationError("ParametersResolver not initialised")

        return self._parent_app

    @_app.setter
    def _app(self, app: types.App):
        self._parent_app = app

    @property
    def _parameters(self) -> dict[str, list["InjectionParameter"]]:
        return {
            method: sorted(
                [
                    parameter
                    for resolution in self._app.injector.resolve_function(handler).values()
                    for parameter in resolution.parameters
                ],
                key=lambda x: x.name,
            )
            for method, handler in self._route.endpoint_handlers().items()
        }

    @property
    def _return_values(self) -> dict[str, "InjectionParameter"]:
        return {
            method: Return.from_return_annotation(inspect.signature(handler).return_annotation)
            for method, handler in self._route.endpoint_handlers().items()
        }

    @property
    def query(self) -> dict[str, Parameters]:
        return {
            method: Parameters(
                {
                    p.name: Parameter.build("query", p)
                    for p in parameters
                    if Primitive.from_type(p.annotation) is not None and p.name not in self._route.path.parameters
                }
            )
            for method, parameters in self._parameters.items()
        }

    @property
    def path(self) -> dict[str, Parameters]:
        return {
            method: Parameters(
                {p.name: Parameter.build("path", p) for p in parameters if p.name in self._route.path.parameters}
            )
            for method, parameters in self._parameters.items()
        }

    @property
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
            for method, parameters in self._parameters.items()
        }

    @property
    def response(self) -> dict[str, Parameter]:
        return {
            method: Parameter.build("response", return_value) for method, return_value in self._return_values.items()
        }

    def _build(self, app: types.App) -> "ParametersDescriptor":
        self._app = app
        return self
