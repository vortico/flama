import dataclasses
import typing as t

from flama.url import URL, Path

__all__ = [
    "ALL_METHODS",
    "Method",
    "Scheme",
    "Server",
    "Path",
    "QueryString",
    "QueryParam",
    "Header",
    "Body",
    "PathParams",
    "PathParam",
    "RequestData",
    "URL",
    "Cookies",
]


Method = t.Literal["GET", "HEAD", "POST", "PUT", "DELETE", "CONNECT", "OPTIONS", "TRACE", "PATCH", "QUERY"]
ALL_METHODS: tuple[Method, ...] = t.get_args(Method)


class Scheme(str): ...


@dataclasses.dataclass(frozen=True)
class Server:
    host: str
    port: int | None


class QueryString(str): ...


class QueryParam(str): ...


class Header(str): ...


class Body(bytes): ...


class PathParams(dict[str, t.Any]): ...


class PathParam(str): ...


@dataclasses.dataclass(frozen=True)
class RequestData:
    data: dict[str, t.Any] | None


class Cookies(dict[str, dict[str, str]]): ...
