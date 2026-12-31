"""Benchmark: Path and query parameters performance.

Measures how request latency grows with the parameters a route declares (none, five typed ones, a repeated one)
through a full Flama application.
"""

import datetime
import enum
import uuid

import pytest

from flama import Flama
from flama.client import Client

pytestmark = pytest.mark.benchmark(group="parameters")


class Colour(enum.Enum):
    red = "red"
    blue = "blue"


def _build_app() -> Flama:
    app = Flama(schema=None, docs=None)

    @app.route("/none/")
    def none():
        return {"ok": True}

    @app.route("/typed/{page}/")
    def typed(page: int, active: bool, since: datetime.date, owner: uuid.UUID, colour: Colour):
        return {"ok": True}

    @app.route("/repeated/")
    def repeated(ids: list[int]):
        return {"ok": True}

    return app


class TestCaseParameters:
    @pytest.fixture(scope="class")
    @classmethod
    def client(cls, loop):
        app = _build_app()
        client = Client(app=app)
        loop.run_until_complete(client.__aenter__())
        yield client
        loop.run_until_complete(client.__aexit__(None, None, None))

    def _bench_get(self, benchmark, loop, client, path):
        def run():
            loop.run_until_complete(client.get(path))

        benchmark(run)

    def test_none(self, benchmark, client, loop):
        self._bench_get(benchmark, loop, client, "/none/")

    def test_typed(self, benchmark, client, loop):
        self._bench_get(
            benchmark,
            loop,
            client,
            "/typed/3/?active=true&since=2026-11-26&owner=12345678-1234-5678-1234-567812345678&colour=red",
        )

    def test_repeated(self, benchmark, client, loop):
        self._bench_get(benchmark, loop, client, "/repeated/?" + "&".join(f"ids={i}" for i in range(20)))
