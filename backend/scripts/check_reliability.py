"""Reliability checks that need real server processes. Free: fake model only.

    processes  two servers on the same databases get the same requests at once,
               share their limits, and one takes over when another is killed
    load       many players at once, then more than the servers can take
    hang       a database that accepts connections but stops answering

Every check uses databases of its own (pitchfight_check_<name> and a Redis index
of its own), creates them, and drops them at the end. Development data is never
opened. The containers keep running: "hang" freezes a proxy in front of them.

Usage (from backend/, docker compose must be up):
    python -m scripts.check_reliability processes   (GROUNDED_AI=true works for all)
    python -m scripts.check_reliability load [--users 40] [--flood 240]
    python -m scripts.check_reliability hang [--real-timeouts]

"load" must run alone, because it measures time.
"""

import argparse
import asyncio
import itertools
import os
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx

BACKEND = Path(__file__).resolve().parents[1]
REDIS_INDEX = {"processes": 12, "load": 11, "hang": 10}  # app 0, e2e 13, live 14, tests 15
METRICS_TOKEN = "check"
PASSWORD = "check-password-1"
ANSWER = "112 of 300 students came back in week four, and 40 pay $6 a month."
PITCH = {
    "startup_name": "Check", "problem": "Students plan badly.", "target_users": "Students",
    "solution": "A planner.", "why_ai": "Schedules change.", "traction": "300 signups",
    "competitors": "Notion", "ask": "$25k for 4%",
}  # fmt: skip
START = {"persona_type": "skeptical_vc", "difficulty": "INVESTOR"}

failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {what}", flush=True)
    if not ok:
        failures.append(what)


# ---------------------------------------------------------------------------
# Servers and databases
# ---------------------------------------------------------------------------


def serve(port: int) -> None:
    """Runs in the child process. Its settings came in through the environment."""
    import uvicorn

    from app.ai.providers import FakeModelClient
    from app.api.deps import get_model_router
    from app.main import app

    latency = float(os.environ["CHECK_MODEL_SECONDS"])
    get_model_router().register(
        "fake", FakeModelClient(simulated_latency_seconds=latency), replace=True
    )
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning", proxy_headers=False)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, env: dict[str, str], model_seconds: float) -> None:
        self.port = _free_port()
        self.log = tempfile.TemporaryFile()
        self.process = subprocess.Popen(
            [sys.executable, "-m", "scripts.check_reliability", "--serve", str(self.port)],
            cwd=BACKEND,
            env=env | {"CHECK_MODEL_SECONDS": str(model_seconds)},
            stdout=self.log,
            stderr=self.log,
        )
        # Each player has a connection of their own, like a browser.
        self.http = httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{self.port}/api/v1",
            timeout=120,
            limits=httpx.Limits(max_connections=1000),
        )
        self.pid = 0

    async def ready(self) -> "Server":
        for _ in range(120):
            try:
                if (await self.http.get("/health")).status_code == 200:
                    self.pid = self._listening_pid()
                    return self
            except httpx.TransportError:
                pass
            if self.process.poll() is not None:
                break
            await asyncio.sleep(0.25)
        self.log.seek(0)
        raise SystemExit(self.log.read().decode(errors="replace")[-3000:])

    def _listening_pid(self) -> int:
        """In a Windows venv, python.exe is a launcher and the server its child."""
        if os.name != "nt":
            return self.process.pid
        table = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True)
        for line in table.stdout.splitlines():
            parts = line.split()
            if len(parts) == 5 and parts[1] == f"127.0.0.1:{self.port}" and parts[2].endswith(":0"):
                return int(parts[4])
        raise SystemExit("server not found")

    def kill(self) -> None:
        """At once, like a crash: nothing is cleaned up."""
        if self.pid and self.process.poll() is None:
            os.kill(self.pid, signal.SIGTERM if os.name == "nt" else signal.SIGKILL)
        self.process.wait(10)

    async def model_calls(self) -> Counter[str]:
        text = (
            await self.http.get("/metrics", headers={"Authorization": f"Bearer {METRICS_TOKEN}"})
        ).text
        calls: Counter[str] = Counter()
        for line in text.splitlines():
            if line.startswith("ai_calls_total{"):
                calls[line.split('task="')[1].split('"')[0]] += int(float(line.split()[-1]))
        return calls


def _with_path(url: str, path: object) -> str:
    return urlunsplit(urlsplit(url)._replace(path=f"/{path}"))


def _with_port(url: str, port: int) -> str:
    parts = urlsplit(url)
    login = parts.netloc.rpartition("@")
    return urlunsplit(parts._replace(netloc=f"{login[0]}{login[1]}127.0.0.1:{port}"))


@asynccontextmanager
async def environment(name: str, **overrides: str):
    """Databases for one check, and the settings of its servers."""
    import redis.asyncio as redis
    from pymongo import AsyncMongoClient
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.core.config import settings

    database = f"pitchfight_check_{name}"
    admin = create_async_engine(settings.DATABASE_URL, isolation_level="AUTOCOMMIT")
    mongo: AsyncMongoClient = AsyncMongoClient(settings.MONGO_URL)
    cache = redis.from_url(_with_path(settings.REDIS_URL, REDIS_INDEX[name]))

    async def drop() -> None:
        async with admin.connect() as connection:
            await connection.execute(text(f"DROP DATABASE IF EXISTS {database} WITH (FORCE)"))
        await mongo.drop_database(database)
        await cache.flushdb()

    env = os.environ | {
        "DATABASE_URL": _with_path(settings.DATABASE_URL, database),
        "MONGO_URL": settings.MONGO_URL,
        "MONGO_DB": database,
        "REDIS_URL": _with_path(settings.REDIS_URL, REDIS_INDEX[name]),
        "MODEL_DEFAULT_ALIAS": "fake",
        # No real provider can be reached from these servers.
        "NVIDIA_API_KEY": "",
        "MODEL_NEMOTRON_BASE_URL": "",
        "METRICS_TOKEN": METRICS_TOKEN,
        "LOG_LEVEL": "ERROR",
        "RATE_LIMIT_ENABLED": "false",
        "PYTHONUNBUFFERED": "1",
    }
    await drop()
    async with admin.connect() as connection:
        await connection.execute(text(f"CREATE DATABASE {database}"))
    for module in (["alembic", "upgrade", "head"], ["app.database.seed_judge_personas"]):
        subprocess.run(
            [sys.executable, "-m", *module], cwd=BACKEND, env=env, check=True, capture_output=True
        )
    engine = create_async_engine(env["DATABASE_URL"])
    try:
        yield env | overrides, engine, mongo[database]["simulation_conversations"]
    finally:
        await engine.dispose()
        await drop()
        await admin.dispose()
        await mongo.close()
        await cache.aclose()


# ---------------------------------------------------------------------------
# A player
# ---------------------------------------------------------------------------


_players = itertools.count()


class Player:
    """Sends the same request again after a failure, like the app does."""

    def __init__(self, servers: list[Server], log: list[tuple[str, int, float]]) -> None:
        self.servers, self.log = servers, log
        # Otherwise everybody's first request would reach the same server.
        self.turn = next(_players)
        self.headers: dict[str, str] = {}
        self.simulation_id = ""

    async def post(self, path: str, body: dict, action: str, *, server: Server | None = None):
        if server is None:  # every request may reach another process
            self.turn += 1
            server = self.servers[self.turn % len(self.servers)]
        started = time.perf_counter()
        try:
            reply = await server.http.post(path, json=body, headers=self.headers)
        except httpx.TransportError as exc:
            self.log.append((action, 0, time.perf_counter() - started))
            return httpx.Response(599, text=type(exc).__name__)
        self.log.append((action, reply.status_code, time.perf_counter() - started))
        return reply

    async def insist(self, path: str, body: dict, action: str, tries: int = 30):
        for _ in range(tries):
            reply = await self.post(path, body, action)
            if reply.status_code < 400:
                return reply.json()
            code = reply.json().get("code") if reply.status_code != 599 else "connection"
            if reply.status_code not in (502, 503, 504, 599) and code != "operation_in_progress":
                raise AssertionError(f"{action}: {reply.status_code} {reply.text[:200]}")
            await asyncio.sleep(min(float(reply.headers.get("Retry-After", 1)), 2))
        raise AssertionError(f"{action}: still failing after {tries} tries")

    async def sign_up(self) -> "Player":
        login = {"email": f"{uuid.uuid4()}@example.com", "password": PASSWORD}
        await self.insist("/auth/register", login, "register")
        token = (await self.insist("/auth/login", login, "login"))["access_token"]
        self.headers["Authorization"] = f"Bearer {token}"
        self.pitch_id = (await self.insist("/pitches", PITCH, "pitch"))["id"]
        return self

    async def start(self) -> "Player":
        self.headers["Idempotency-Key"] = uuid.uuid4().hex
        body = START | {"pitch_id": self.pitch_id}
        self.simulation_id = (await self.insist("/simulations", body, "start"))["simulation"]["id"]
        del self.headers["Idempotency-Key"]
        return self

    def url(self, action: str) -> str:
        return f"/simulations/{self.simulation_id}/{action}"

    async def rounds(self) -> int:
        reply = await self.servers[0].http.get(
            f"/simulations/{self.simulation_id}", headers=self.headers
        )
        return reply.json()["battle_round_count"]

    async def answer(self, times: int = 1) -> None:
        for _ in range(times):
            body = {"answer": ANSWER, "round": await self.rounds()}
            await self.insist(self.url("answer"), body, "answer")

    async def finish(self) -> None:
        await self.insist(self.url("deal"), {"message": "$25k for 4%", "round": 1}, "deal")
        body = {"message": "$25k for 5%", "round": 2, "finalize": True}
        await self.insist(self.url("deal"), body, "finalize")


async def consistent(engine, conversations, *, complete: bool) -> None:
    """What the databases must say, whatever happened on the way."""
    from sqlalchemy import text

    async with engine.connect() as connection:
        rows = (
            await connection.execute(
                text(
                    "SELECT s.id, s.status, s.battle_round_count, s.operation_token, "
                    "(SELECT array_agg(c.scorecard_type::text ORDER BY c.scorecard_type::text) "
                    " FROM scorecards c WHERE c.simulation_session_id = s.id) FROM simulation_sessions s"
                )
            )
        ).all()
    wrong: Counter[str] = Counter()
    for simulation_id, status, rounds, token, cards in rows:
        conversation = await conversations.find_one({"simulation_id": str(simulation_id)})
        kinds = Counter(e["event_type"] for e in (conversation or {"events": []})["events"])
        questions = kinds["judge_question"] + kinds["judge_followup"]
        wrong["claim never released"] += token is not None
        if complete:
            wrong["not completed"] += status != "COMPLETED"
            wrong["scorecards"] += cards != ["DEAL", "FINAL", "PITCH"]
            wrong["answers or questions"] += (kinds["founder_answer"], questions) != (6, 6)
            wrong["deal messages"] += kinds["founder_deal_message"] != 2
        else:
            wrong["answers or questions"] += kinds["founder_answer"] + 1 != questions
    check(not +wrong, f"{len(rows)} simulations consistent in both databases {dict(+wrong) or ''}")


def latencies(log: list[tuple[str, int, float]]) -> None:
    by_action = defaultdict(list)
    for action, status, seconds in log:
        by_action[action].append((status, seconds))
    for action, results in by_action.items():
        good = sorted(s for status, s in results if 200 <= status < 400) or [0.0]
        other = Counter(status for status, _ in results if not 200 <= status < 400)
        print(
            f"    {action:<9} n={len(results):<4} median {statistics.median(good):5.2f}s  "
            f"95% {good[int(len(good) * 0.95)]:5.2f}s  max {good[-1]:5.2f}s  "
            f"refused {dict(other) or 'none'}"
        )


# ---------------------------------------------------------------------------
# The checks
# ---------------------------------------------------------------------------


async def processes() -> None:
    limits = {
        "RATE_LIMIT_ENABLED": "true",
        "REGISTER_LIMIT_PER_SOURCE": "1000",
        "LOGIN_LIMIT_PER_SOURCE": "1000",
        "LOGIN_LIMIT_PER_ACCOUNT_AND_SOURCE": "6",
        # Short, so that a dead server's claim expires after 33 s and not 80.
        "MODEL_REQUEST_TIMEOUT": "2",
        "MODEL_QUEUE_SECONDS": "0.5",
    }
    async with environment("processes", **limits) as (env, engine, conversations):
        a, b = Server(env, 0.4), Server(env, 0.4)
        doomed = Server(env, 60)
        servers = [a, b, doomed]
        try:
            await asyncio.gather(*(s.ready() for s in servers))
            check(len({s.pid for s in servers}) == 3, f"separate processes: {[s.pid for s in servers]}")
            log: list[tuple[str, int, float]] = []
            players = [await (await Player([a, b], log).sign_up()).start() for _ in range(6)]

            async def both(player: Player, path: str, first: dict, second: dict | None = None):
                return await asyncio.gather(
                    player.post(path, first, "x", server=a),
                    player.post(path, second or first, "x", server=b),
                )

            async def rounds() -> list[tuple[Player, int]]:
                return [(p, await p.rounds()) for p in players]

            async def calls(*tasks: str) -> int:
                found = await a.model_calls() + await b.model_calls()
                return sum(found[task] for task in tasks) if tasks else found.total()

            before = await calls()
            replies = await asyncio.gather(
                *(both(p, p.url("answer"), {"answer": ANSWER, "round": n}) for p, n in await rounds())
            )
            check(
                all(x.status_code == y.status_code == 200 for x, y in replies)
                and all(
                    x.json()["judge_question"]["question"] == y.json()["judge_question"]["question"]
                    for x, y in replies
                ),
                "same answer to both servers: both get the same question",
            )
            check(await calls() - before == 6, "... and the model was asked once per round")

            before = await calls()
            replies = await asyncio.gather(
                *(
                    both(
                        p,
                        p.url("answer"),
                        {"answer": ANSWER, "round": n},
                        {"answer": "We signed 3 pilots worth $1,500 a month.", "round": n},
                    )
                    for p, n in await rounds()
                )
            )
            check(
                all(sorted((x.status_code, y.status_code)) == [200, 409] for x, y in replies),
                "different answers to both servers: one accepted, one refused",
            )
            check(await calls() - before == 6, "... and the model was asked once per round")

            p = players[0]
            p.headers["Idempotency-Key"] = uuid.uuid4().hex
            before = await calls()
            x, y = await both(p, "/simulations", START | {"pitch_id": p.pitch_id})
            del p.headers["Idempotency-Key"]
            same = x.json().get("simulation", {}).get("id") == y.json().get("simulation", {}).get("id")
            check(same and await calls() - before == 1, "same start to both servers: one simulation")

            await asyncio.gather(*(p.answer(3) for p in players))
            replies = await asyncio.gather(
                *(both(p, p.url("answer"), {"answer": ANSWER, "round": n}) for p, n in await rounds())
            )
            check(
                all(x.status_code == y.status_code == 200 for x, y in replies)
                and await calls("PITCH_SCORING", "PITCH_CHECKLIST") == 6,
                "last answer to both servers: one scorecard each, scored once",
            )
            final = {"message": "$25k for 5%", "round": 1, "finalize": True}
            replies = await asyncio.gather(*(both(p, p.url("deal"), final) for p in players))
            check(
                all(x.status_code == y.status_code == 200 for x, y in replies)
                and await calls("DEAL_SCORING", "DEAL_CHECKLIST") == 6,
                "end of the deal to both servers: scored once",
            )

            wrong = {"email": f"{uuid.uuid4()}@example.com", "password": "wrong-password"}
            statuses = Counter(
                [
                    (await s.http.post("/auth/login", json=wrong)).status_code
                    for _ in range(6)
                    for s in (a, b)
                ]
            )
            check(statuses == {401: 6, 429: 6}, f"login limit is shared: {dict(statuses)}")

            p = await (await Player([a, b], log).sign_up()).start()
            body = {"answer": ANSWER, "round": await p.rounds()}
            lost = asyncio.create_task(p.post(p.url("answer"), body, "x", server=doomed))
            await asyncio.sleep(1)
            doomed.kill()
            await lost
            started = time.perf_counter()
            reply = await p.post(p.url("answer"), body, "x", server=b)
            waited = time.perf_counter() - started
            check(
                reply.status_code == 200,
                f"server killed during a model call: another one finished after {waited:.0f} s",
            )
            conversation = await conversations.find_one({"simulation_id": p.simulation_id})
            said = Counter(e["event_type"] for e in conversation["events"])
            check(said["founder_answer"] == 1, "... and the answer is saved once")
        finally:
            for server in servers:
                server.kill()
                await server.http.aclose()


async def load(users: int, flood: int) -> None:
    async with environment("load") as (env, engine, conversations):
        servers = [Server(env, 1.0), Server(env, 1.0)]
        try:
            await asyncio.gather(*(s.ready() for s in servers))
            log: list[tuple[str, int, float]] = []

            async def play() -> None:
                player = await Player(servers, log).sign_up()
                await player.start()
                await player.answer(6)
                await player.finish()

            print(f"  {users} players at once, a whole simulation each, model takes 1 s, 2 x 8 places")
            started = time.perf_counter()
            results = await asyncio.gather(*(play() for _ in range(users)), return_exceptions=True)
            took = time.perf_counter() - started
            problems = [str(r)[:150] for r in results if isinstance(r, BaseException)]
            check(not problems, f"all finished in {took:.0f} s {problems[:3] or ''}")
            calls = sum([(await s.model_calls()).total() for s in servers])
            print(f"    {len(log)} requests, {len(log) / took:.0f} per second, {calls} model calls")
            latencies(log)
            await consistent(engine, conversations, complete=True)

            log.clear()
            print(f"  {flood} players ask for a first question at the same moment")
            crowd = []
            for _ in range(0, flood, 24):
                crowd += await asyncio.gather(*(Player(servers, []).sign_up() for _ in range(24)))
            for player in crowd:
                player.log = log
            started = time.perf_counter()
            results = await asyncio.gather(*(p.start() for p in crowd), return_exceptions=True)
            problems = [str(r)[:150] for r in results if isinstance(r, BaseException)]
            check(
                not problems,
                f"all started in {time.perf_counter() - started:.0f} s by asking again "
                f"{problems[:3] or ''}",
            )
            latencies(log)
            check(not any(status in (0, 500) for _, status, _ in log), "no crash, no lost connection")
            from sqlalchemy import text

            async with engine.connect() as connection:
                count = await connection.scalar(
                    text("SELECT count(*) FROM simulation_sessions WHERE status = 'ACTIVE'")
                )
            check(count == len(crowd), f"{count} simulations for {len(crowd)} players")
        finally:
            for server in servers:
                server.kill()
                await server.http.aclose()


class Gate:
    """A TCP proxy. Closed, it still accepts connections but passes nothing on,
    like a database whose machine is stuck."""

    def __init__(self, url: str) -> None:
        parts = urlsplit(url)
        self.target = (parts.hostname or "localhost", parts.port)
        self.open = asyncio.Event()
        self.open.set()
        self.tasks: set[asyncio.Task] = set()

    async def listen(self) -> int:
        self.server = await asyncio.start_server(self._accept, "127.0.0.1", 0)
        return self.server.sockets[0].getsockname()[1]

    async def _accept(self, reader, writer) -> None:
        task = asyncio.current_task()
        self.tasks.add(task)
        try:
            await self.open.wait()
            up_reader, up_writer = await asyncio.open_connection(*self.target)
            try:
                async with asyncio.TaskGroup() as group:
                    group.create_task(self._pipe(reader, up_writer))
                    group.create_task(self._pipe(up_reader, writer))
            finally:
                up_writer.close()
        except (OSError, ExceptionGroup, asyncio.CancelledError):
            pass
        finally:
            writer.close()
            self.tasks.discard(task)

    async def _pipe(self, reader, writer) -> None:
        while data := await reader.read(65536):
            await self.open.wait()
            writer.write(data)
            await writer.drain()
        raise ConnectionResetError

    def close(self) -> None:
        self.server.close()
        for task in list(self.tasks):
            task.cancel()


async def hang(real_timeouts: bool) -> None:
    timeouts = {} if real_timeouts else {
        "DATABASE_CONNECT_TIMEOUT_SECONDS": "2",
        "DATABASE_COMMAND_TIMEOUT_SECONDS": "4",
    }  # fmt: skip
    connect, command = (5, 15) if real_timeouts else (2, 4)
    print(f"  {connect} s to connect, {command} s for a reply")
    # A claim can't be given back to a frozen PostgreSQL, so a retry waits until it
    # expires: 33 s with these limits, 15 + MODEL_REQUEST_TIMEOUT + 2 x
    # MODEL_QUEUE_SECONDS + 15 in general.
    timeouts |= {"MODEL_REQUEST_TIMEOUT": "2", "MODEL_QUEUE_SECONDS": "0.5"}
    async with environment("hang") as (env, _engine, conversations):
        gates = {
            "postgres": Gate(env["DATABASE_URL"]),
            "mongodb": Gate(env["MONGO_URL"]),
            "redis": Gate(env["REDIS_URL"]),
        }
        ports = {name: await gate.listen() for name, gate in gates.items()}
        mongo_url = _with_port(env["MONGO_URL"], ports["mongodb"])
        env |= timeouts | {
            "DATABASE_URL": _with_port(env["DATABASE_URL"], ports["postgres"]),
            "MONGO_URL": mongo_url + ("&" if "?" in mongo_url else "?") + "directConnection=true",
            "REDIS_URL": _with_port(env["REDIS_URL"], ports["redis"]),
        }
        server = Server(env, 1.0)
        try:
            await server.ready()
            log: list[tuple[str, int, float]] = []
            player = await (await Player([server], log).sign_up()).start()
            answers = 0
            for name, gate in gates.items():
                for moment in ("before the request", "during the model call"):
                    body = {"answer": ANSWER, "round": await player.rounds()}
                    if moment == "before the request":
                        gate.open.clear()
                    request = asyncio.create_task(player.post(player.url("answer"), body, name))
                    await asyncio.sleep(0.5)
                    gate.open.clear()
                    ping = time.perf_counter()
                    alive = (await server.http.get("/health")).status_code
                    ping = time.perf_counter() - ping
                    probe = time.perf_counter()
                    ready = (await server.http.get("/health/ready")).status_code
                    probe = time.perf_counter() - probe
                    reply = await request
                    seconds = log[-1][2]
                    expected = (200,) if name == "redis" else (503,)
                    check(
                        reply.status_code in expected and "127.0.0.1" not in reply.text,
                        f"{name} hangs {moment}: {reply.status_code} "
                        f"{reply.text[:90]!r} after {seconds:.1f} s",
                    )
                    check(
                        alive == 200 and ping < 1 and probe < 4
                        and ready == (200 if name == "redis" else 503),
                        f"... /health {ping:.2f} s, /health/ready {ready} in {probe:.1f} s",
                    )
                    gate.open.set()
                    started = time.perf_counter()
                    if reply.status_code != 200:
                        await player.insist(player.url("answer"), body, "again")
                    answers += 1
                    events = (await conversations.find_one({"simulation_id": player.simulation_id}))["events"]
                    kinds = Counter(e["event_type"] for e in events)
                    check(
                        kinds["founder_answer"] == answers
                        and kinds["judge_question"] + kinds["judge_followup"] in (answers, answers + 1),
                        f"... works again {time.perf_counter() - started:.1f} s after it is back, "
                        "answer saved once",
                    )
        finally:
            server.kill()
            await server.http.aclose()
            for gate in gates.values():
                gate.open.set()
                gate.close()


async def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("check", choices=["processes", "load", "hang"])
    parser.add_argument("--users", type=int, default=40)
    parser.add_argument("--flood", type=int, default=240)
    parser.add_argument("--real-timeouts", action="store_true", help="the default limits, slower")
    args = parser.parse_args()
    started = time.perf_counter()
    print(args.check)
    if args.check == "processes":
        await processes()
    elif args.check == "load":
        await load(args.users, args.flood)
    else:
        await hang(args.real_timeouts)
    print(f"{args.check}: {len(failures)} failed, {time.perf_counter() - started:.0f} s")
    return bool(failures)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--serve"]:
        serve(int(sys.argv[2]))
    else:
        raise SystemExit(asyncio.run(main()))
