"""Command line for runs and the golden suite over the HTTP API (ARCH §18.3, §19; F-14.09).

The CLI is a client of the same API as the UI and holds no state of its own: every command is a
request to ``/api/v1``, and the server decides. It starts runs, follows their live stream,
pauses, resumes and stops them, proposes proofs (F-07.16), imports problems (F-07.18), imports
papers, datasets and simulation models as sources and problems from the sections of a paper
(F-14.28), shows the result and downloads artifacts, exports counterexamples, and runs the golden
suite. ``counterexamples reproduce`` is the one command without a request: it evaluates an exported
file on this machine (F-21.10). ``runs start`` can
ask the run for parameter studies and calculations with ``--study`` (F-07.25) and names its
research project with ``--project`` (ADR-0014). ``--json`` prints
the server's answers unchanged for scripts. Titles, origins and headings come from imported
documents; the server reduces each to one plain line, and the CLI prints them as text only.

The server address comes from ``--url``, else ``MATHLAB_API_URL``, else ``http://127.0.0.1:8000``.
``runs stop`` ends a run for good and therefore needs ``--yes`` (UI §10.3).

Exit codes: 0 success, 1 the server refused or failed the request or a counterexample was not
reproduced, 2 usage error or the server
cannot be reached, 3 the server took the request but did not answer in time (F-14.25). After 3 the
request may still take effect.
"""

import argparse
import base64
import json
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, TextIO
from uuid import uuid4

from pydantic import ValidationError

from mathlab.core import settings

API_URL_ENV = settings.API_URL_ENV
DEFAULT_URL = settings.DEFAULT_API_URL
PREFIX = "/api/v1"
REQUESTED_BY = "cli"
TIMEOUT_SECONDS = 30.0
SUITE_TIMEOUT_SECONDS = 24 * 3600.0
"""The golden suite answers only after the whole suite ran."""
PROPOSAL_TIMEOUT_SECONDS = 360.0
"""The server answers a proposal after the check, which may take
``mathlab.api.runs.PROPOSAL_TIMEOUT_SECONDS``; the rest is for archiving and storing the verdict."""


class ApiError(Exception):
    """The server answered with an error body."""

    def __init__(self, status: int, body: Mapping[str, Any]) -> None:
        # A validation error names field and reason only here, e.g. the limit it exceeds (F-14.35).
        details = _validation_details(body.get("details"))
        super().__init__(
            f"{body.get('error', status)}: {body.get('message', '')}"
            + (f" ({details})" if details else "")
        )
        self.status, self.body = status, body


def _validation_details(details: object) -> str:
    """Field and reason of each entry; an entry of another shape is left out."""
    texts = []
    for detail in details if isinstance(details, list) else ():
        if not isinstance(detail, dict) or "msg" not in detail:
            continue
        loc = detail.get("loc")
        # The first part names the source, e.g. ``body``; a rule of the whole body has no field.
        field = ".".join(str(part) for part in loc[1:]) if isinstance(loc, list) else ""
        texts.append(f"{field}: {detail['msg']}" if field else str(detail["msg"]))
    return "; ".join(texts)


class UnreachableError(Exception):
    """No connection to the server, or it broke off."""


class NoAnswerError(Exception):
    """The server took the request but did not answer in time; it may still work on it."""

    def __init__(self, url: str, timeout: float) -> None:
        super().__init__(
            f"no answer within {timeout:g} s: {url}. The request may still take effect; "
            "check the state on the server before repeating it"
        )


class Client:
    """Minimal JSON client of the MathLab API on ``urllib``; no third-party dependency."""

    def __init__(self, base_url: str) -> None:
        self._base = base_url.rstrip("/") + PREFIX

    def _open(self, method: str, path: str, body: object | None, timeout: float | None) -> Any:
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(self._base + path, data=data, method=method)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            return urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                parsed = json.loads(raw)
            except ValueError:
                parsed = {"message": raw.decode("utf-8", "replace")}
            raise ApiError(exc.code, parsed) from None
        except (urllib.error.URLError, OSError) as exc:
            # urllib wraps a timeout while connecting in URLError; a bare one came afterwards.
            if timeout is not None and isinstance(exc, TimeoutError):
                raise NoAnswerError(self._base + path, timeout) from None
            raise UnreachableError(f"{self._base}: {getattr(exc, 'reason', exc)}") from None

    def _request(self, method: str, path: str, body: object | None, timeout: float) -> bytes:
        with self._open(method, path, body, timeout) as response:
            try:
                data: bytes = response.read()
            except TimeoutError:
                raise NoAnswerError(self._base + path, timeout) from None
            return data

    def get(self, path: str) -> Any:
        return json.loads(self._request("GET", path, None, TIMEOUT_SECONDS))

    def post(self, path: str, body: object, timeout: float = TIMEOUT_SECONDS) -> Any:
        return json.loads(self._request("POST", path, body, timeout))

    def propose(self, run_id: str, proof: str) -> Any:
        """Propose ``proof`` for the run's target and wait for the checker's verdict."""
        return self.post(
            f"/runs/{run_id}/proposals", {"proof": proof}, timeout=PROPOSAL_TIMEOUT_SECONDS
        )

    def download(self, path: str) -> bytes:
        return self._request("GET", path, None, TIMEOUT_SECONDS)

    def stream(self, path: str) -> Iterator[dict[str, Any]]:
        """Events of an SSE stream as envelopes; keep-alive comments are skipped."""
        with self._open("GET", path, None, None) as response:
            data: list[str] = []
            for raw in response:
                line = raw.decode("utf-8").rstrip("\r\n")
                if line.startswith("data:"):
                    data.append(line[5:].lstrip())
                elif not line and data:
                    yield json.loads("\n".join(data))
                    data = []


def _summary_line(run: Mapping[str, Any]) -> str:
    return f"{run['run_id']}  {run['status']:<9}  seq {run['last_sequence']}"


def _command(client: Client, run_id: str, type_: str, parameters: dict[str, Any]) -> Any:
    detail = client.get(f"/runs/{run_id}")
    return client.post(
        f"/runs/{run_id}/commands",
        {
            "command_id": str(uuid4()),
            "type": type_,
            "run_id": run_id,
            "requested_by": REQUESTED_BY,
            "expected_state_version": detail["state_version"],
            "parameters": parameters,
        },
    )


def watch(client: Client, run_id: str, out: TextIO, *, as_json: bool, after: int = 0) -> str:
    """Print the run's events until ``run.completed``; returns the final status."""
    for event in client.stream(f"/runs/{run_id}/stream?after={after}"):
        if as_json:
            out.write(json.dumps(event) + "\n")
        else:
            out.write(f"{event['sequence']:>5}  {event['type']}\n")
        out.flush()
        if event["type"] == "run.completed":
            status: str = event["payload"]["final_status"]
            return status
    raise UnreachableError("the stream ended before run.completed")  # pragma: no cover


def result(client: Client, run_id: str) -> dict[str, Any]:
    """Status, stop reason and the verified steps with their tactics and archives."""
    detail = client.get(f"/runs/{run_id}")
    events: list[dict[str, Any]] = []
    while True:
        page = client.get(f"/runs/{run_id}/events?after={len(events)}")
        if not page:
            break
        events.extend(page)
    proposed = {
        e["payload"]["step_id"]: e["payload"]["tactic"]
        for e in events
        if e["type"] == "proof.step.proposed"
    }
    completed = [e["payload"] for e in events if e["type"] == "run.completed"]
    verified = [
        {
            "step_id": e["payload"]["step_id"],
            "tactic": proposed.get(e["payload"]["step_id"]),
            "artifact": e["payload"].get("artifact"),
        }
        for e in events
        if e["type"] == "proof.step.verified"
    ]
    return {
        "run_id": run_id,
        "status": detail["status"],
        "stop_reason": completed[-1].get("stop_reason") if completed else None,
        "title": (detail.get("created") or detail.get("intake") or {}).get("title"),
        "verified_steps": verified,
    }


def _print_result(res: Mapping[str, Any], out: TextIO) -> None:
    out.write(f"run {res['run_id']}  {res['status']}")
    if res["stop_reason"]:
        out.write(f"  ({res['stop_reason']})")
    out.write("\n")
    if not res["verified_steps"]:
        out.write("no verified step\n")
    for step in res["verified_steps"]:
        out.write(f"verified: {step['tactic']}\n  archive: {step['artifact']}\n")


def _source_text(source: Mapping[str, Any]) -> str:
    lines = [f"{source['kind']} {source['source_id']}: {source['title']}"]
    lines.append(f"  media type: {source['media_type']}")
    if source["origin"]:
        lines.append(f"  origin: {source['origin']}")
    for section in source["sections"] or ():
        lines.append(
            f"  [{section['index']}] {'  ' * section['level']}{section['heading']}"
            f" (characters {section['start']}-{section['end']})"
        )
    return "\n".join(lines)


def _document_content(raw: bytes) -> dict[str, str]:
    """``raw`` as text, or as base64 if it is no UTF-8 or JSON would escape it to a larger size.

    A text of control characters grows sixfold in JSON and would exceed the size limit of the
    request, although the document itself is within its limit (F-14.29).
    """
    encoded = base64.b64encode(raw).decode("ascii")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is None or len(json.dumps(text)) > len(encoded) + len('""'):
        return {"content": encoded, "content_encoding": "base64"}
    return {"content": text, "content_encoding": "utf-8"}


def _sources(args: argparse.Namespace, client: Client, emit: Callable[[Any, str], None]) -> int:
    """The ``sources`` commands: import a document, show it, make a section a problem."""
    if args.action == "import":
        # Imported here: only this command needs the limit.
        from mathlab.problems.source_import import MAX_DOCUMENT_BYTES

        # Bytes, not read_text: the document must reach the server unchanged.
        with sys.stdin.buffer if str(args.file) == "-" else args.file.open("rb") as file:
            raw = file.read(MAX_DOCUMENT_BYTES + 1)
        # Checked before sending, so that no more than the limit is read into memory. The server
        # would also close before a very large document is sent completely (F-14.33).
        if len(raw) > MAX_DOCUMENT_BYTES:
            sys.stderr.write(
                f"error: document too large: {args.file} has more than {MAX_DOCUMENT_BYTES} bytes"
                f" ({MAX_DOCUMENT_BYTES // 1024**2} MiB)\n"
            )
            return 2
        document: dict[str, Any] = {
            "kind": args.kind,
            "title": args.title,
            "media_type": args.media_type,
        }
        document.update(_document_content(raw))
        if args.origin:
            document["origin"] = args.origin
        imported = client.post("/sources", document)
        emit(imported, f"imported source {imported['source_id']}")
    elif args.action == "show":
        source = client.get(f"/sources/{args.source_id}")
        emit(source, _source_text(source))
    else:
        made = client.post(f"/sources/{args.source_id}/problems", {"section": args.section})
        emit(made, f"imported problem {made['problem_id']} from {made['source']}")
    return 0


def _study(text: str) -> dict[str, Any]:
    """A study given as JSON text, or as ``@file`` holding it; the server checks its content."""
    try:
        study = json.loads(Path(text[1:]).read_text(encoding="utf-8") if text[:1] == "@" else text)
    except (OSError, ValueError) as exc:
        raise argparse.ArgumentTypeError(f"not a readable JSON study: {exc}") from None
    if not isinstance(study, dict):
        raise argparse.ArgumentTypeError("a study is a JSON object")
    return study


def _reproduce(args: argparse.Namespace, emit: Callable[[Any, str], None]) -> int:
    """Evaluate an exported counterexample on this machine; it stays a computation, no proof."""
    # Imported here: only this command needs the engines behind it.
    from mathlab.counterexample_export import (
        MAX_FILE_BYTES,
        CounterexampleExport,
        NotReproducibleError,
        reproduce,
    )

    try:
        with sys.stdin.buffer if str(args.file) == "-" else args.file.open("rb") as file:
            raw = file.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            raise NotReproducibleError(f"the file has more than {MAX_FILE_BYTES} bytes")
        export = CounterexampleExport.model_validate_json(raw)
        found = reproduce(export)
    except (OSError, ValidationError, NotReproducibleError) as error:
        sys.stderr.write(f"error: no reproducible counterexample: {error}\n")
        return 2
    verdict = {True: "holds", False: "violated", None: "undefined, divides by zero"}
    # ASCII only, unlike ``found.statement``: a Windows console may not print the quantifiers.
    lines = [
        f"{v.symbol} = {found.assignment[v.symbol]} ({v.domain})"
        for v in export.conditions.variables
    ]
    for label, row in (*(("hypothesis", h) for h in found.hypotheses), ("claim", found.claim)):
        sides = f"left {row.left}, right {row.right}"
        lines.append(f"{label} {row.relation}: {verdict[row.holds]} ({sides})")
    lines.append(
        "reproduced: the assignment meets every hypothesis and violates the claim"
        if found.reproduced
        else "not reproduced: the assignment does not violate the statement"
    )
    lines.append(
        f"formal check recorded in the file: {export.check.status.value}; not repeated here"
    )
    emit(found.model_dump(mode="json"), "\n".join(lines))
    return 0 if found.reproduced else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mathlab", description=__doc__.split("\n")[0])
    parser.add_argument("--url", help=f"API base URL (default: ${API_URL_ENV} or {DEFAULT_URL})")
    parser.add_argument("--json", action="store_true", help="print the server's JSON answers")
    groups = parser.add_subparsers(dest="group", required=True)

    runs = groups.add_parser("runs", help="start, observe and control runs")
    sub = runs.add_subparsers(dest="action", required=True)
    listing = sub.add_parser("list", help="list runs")
    listing.add_argument(
        "--status", choices=["RUNNING", "PAUSED", "COMPLETED", "FAILED", "CANCELLED"]
    )
    start = sub.add_parser("start", help="start a run on a golden task or problem")
    subject = start.add_mutually_exclusive_group(required=True)
    subject.add_argument("task", nargs="?", help="task id of the golden list, e.g. g08")
    subject.add_argument("--problem", help="id of an imported problem with a confirmed statement")
    start.add_argument(
        "--proposals-only",
        action="store_true",
        help="ask no model, only check proofs given with 'runs propose'",
    )
    start.add_argument("--project", help="name of the research project the run belongs to")
    start.add_argument("--model-calls", type=int, default=4)
    start.add_argument("--runtime-seconds", type=int, default=300)
    start.add_argument(
        "--study",
        action="append",
        type=_study,
        dest="studies",
        metavar="JSON|@FILE",
        help="parameter study or calculation the run carries out, as a JSON object or '@file' "
        "holding it; repeatable. The server checks it and needs the engine images",
    )
    start.add_argument("--watch", action="store_true", help="follow the run until it ends")
    for name, text in (
        ("show", "show the run detail"),
        ("watch", "follow the live events until the run ends"),
        ("result", "show status and verified steps"),
        ("resume", "resume a paused run"),
    ):
        sub.add_parser(name, help=text).add_argument("run_id")
    pause = sub.add_parser("pause", help="pause a running run")
    pause.add_argument("run_id")
    pause.add_argument("--reason")
    propose = sub.add_parser("propose", help="propose a proof; the server checks it")
    propose.add_argument("run_id")
    propose.add_argument("proof", help="Lean proof, e.g. 'by simp'")
    stop = sub.add_parser("stop", help="stop a run for good")
    stop.add_argument("run_id")
    stop.add_argument("--yes", action="store_true", help="confirm that the run ends for good")

    workflows = groups.add_parser("workflows", help="start runs that execute a stored workflow")
    flow = workflows.add_subparsers(dest="action", required=True)
    begin = flow.add_parser("start", help="start a workflow on a task, problem or ended run")
    begin.add_argument("workflow", help="name of the workflow, e.g. verification")
    subject = begin.add_mutually_exclusive_group(required=True)
    subject.add_argument("task", nargs="?", help="task id of the golden list, e.g. g08")
    subject.add_argument("--problem", help="id of an imported problem with a confirmed statement")
    subject.add_argument("--run", dest="source_run", help="id of an ended run to post-process")
    begin.add_argument("--proof", help="Lean proof, for a workflow that checks a given one")
    begin.add_argument("--version", type=int, help="default is the standard, else the latest")
    begin.add_argument("--seed", type=int, default=0)
    begin.add_argument("--project", help="name of the research project the run belongs to")
    begin.add_argument("--watch", action="store_true", help="follow the run until it ends")
    intake = flow.add_parser("intake", help="turn an imported text into a formal candidate")
    intake.add_argument("problem", help="id of a problem imported as text or LaTeX")
    intake.add_argument("--workflow", default="problem_intake", help="default: %(default)s")
    intake.add_argument("--version", type=int, help="default is the standard, else the latest")
    intake.add_argument("--seed", type=int, default=0)
    intake.add_argument("--project", help="name of the research project the run belongs to")
    intake.add_argument("--watch", action="store_true", help="follow the run until it ends")
    promote = flow.add_parser(
        "promote", help="compare a version on the golden cases and set it as standard"
    )
    promote.add_argument("workflow", help="name of the workflow")
    promote.add_argument("--version", type=int, help="version to promote; default is the latest")
    problems = groups.add_parser("problems", help="import problems")
    prob = problems.add_subparsers(dest="action", required=True)
    imp = prob.add_parser("import", help="import a problem; no target is confirmed by this")
    imp.add_argument("file", type=Path, help="file with the problem; '-' reads stdin")
    imp.add_argument("--format", required=True, choices=["TEXT", "LATEX", "LEAN"])
    imp.add_argument("--title", required=True)
    imp.add_argument("--informal", help="informal statement; required for LEAN")
    imp.add_argument("--source")

    sources = groups.add_parser("sources", help="import papers, datasets and simulation models")
    src = sources.add_subparsers(dest="action", required=True)
    add = src.add_parser("import", help="archive a document; nothing in it is a claim")
    add.add_argument("file", type=Path, help="the document; '-' reads stdin")
    add.add_argument("--kind", required=True, choices=["PAPER", "DATASET", "SIMULATION_MODEL"])
    add.add_argument("--title", required=True)
    add.add_argument(
        "--media-type", required=True, help="e.g. application/x-latex, text/markdown or text/csv"
    )
    add.add_argument("--origin", help="where the document came from, e.g. a URL")
    src.add_parser("show", help="kind, title, origin and the sections of a paper").add_argument(
        "source_id"
    )
    section = src.add_parser("problem", help="make a section of a paper a problem")
    section.add_argument("source_id")
    section.add_argument("section", type=int, help="index of the section from 'sources show'")

    artifacts = groups.add_parser("artifacts", help="download artifacts")
    art = artifacts.add_subparsers(dest="action", required=True)
    get = art.add_parser("get", help="download an artifact by reference")
    get.add_argument("ref")
    get.add_argument("-o", "--output", type=Path, help="file to write (default: stdout)")

    examples = groups.add_parser("counterexamples", help="export and reproduce counterexamples")
    example = examples.add_subparsers(dest="action", required=True)
    export = example.add_parser("export", help="download a counterexample with its conditions")
    export.add_argument("run_id")
    export.add_argument("counterexample_id")
    export.add_argument("-o", "--output", type=Path, help="file to write (default: stdout)")
    again = example.add_parser(
        "reproduce", help="evaluate an exported counterexample exactly, without a server"
    )
    again.add_argument("file", type=Path, help="the exported file; '-' reads stdin")

    suite = groups.add_parser("golden-suite", help="run the golden suite and print its report")
    suite.add_argument("--task", action="append", dest="tasks", help="task id; repeatable")
    suite.add_argument("--samples", type=int, default=1)
    suite.add_argument("--k", action="append", type=int, dest="ks", help="k of Pass@k; repeatable")
    suite.add_argument("--model-calls", type=int, default=4)
    suite.add_argument("--runtime-seconds", type=int, default=300)
    return parser


def run(args: argparse.Namespace, client: Client, out: TextIO) -> int:
    def emit(value: Any, text: str) -> None:
        out.write((json.dumps(value, indent=2) if args.json else text) + "\n")

    if args.group == "counterexamples" and args.action == "reproduce":
        return _reproduce(args, emit)
    if args.group in ("artifacts", "counterexamples"):
        data = client.download(
            f"/artifacts/{args.ref}"
            if args.group == "artifacts"
            else f"/runs/{args.run_id}/counterexamples/{args.counterexample_id}/export"
        )
        if args.output is None:
            sys.stdout.buffer.write(data)
        else:
            args.output.write_bytes(data)
            out.write(f"{len(data)} bytes written to {args.output}\n")
        return 0
    if args.group == "problems":
        # Bytes, not read_text: the original must reach the server unchanged, line ends included.
        raw = sys.stdin.buffer.read() if str(args.file) == "-" else args.file.read_bytes()
        content = raw.decode("utf-8")
        problem: dict[str, Any] = {"format": args.format, "content": content, "title": args.title}
        if args.informal:
            problem["informal_statement"] = args.informal
        if args.source:
            problem["source"] = args.source
        imported = client.post("/problems", problem)
        emit(imported, f"imported problem {imported['problem_id']}")
        return 0
    if args.group == "sources":
        return _sources(args, client, emit)
    if args.group == "golden-suite":
        body: dict[str, Any] = {
            "samples": args.samples,
            "ks": args.ks or [1],
            "model_calls": args.model_calls,
            "runtime_seconds": args.runtime_seconds,
        }
        if args.tasks:
            body["task_ids"] = args.tasks
        report = client.post("/golden-suite/runs", body, timeout=SUITE_TIMEOUT_SECONDS)
        out.write(json.dumps(report, indent=2) + "\n")
        return 0

    if args.group == "workflows" and args.action == "promote":
        wanted: dict[str, Any] = {"workflow": args.workflow}
        if args.version is not None:
            wanted["version"] = args.version
        promotion = client.post("/workflow-standards", wanted, timeout=SUITE_TIMEOUT_SECONDS)
        candidate = promotion["comparison"]["candidate"]["version"]
        verdict_text = (
            "is now the standard" if promotion["promoted"] else f"refused: {promotion['refusal']}"
        )
        emit(promotion, f"{args.workflow} v{candidate} {verdict_text}")
        return 0 if promotion["promoted"] else 1
    if args.group == "workflows":
        launch: dict[str, Any] = {"workflow": args.workflow, "seed": args.seed}
        for key, value in (("version", args.version), ("project", args.project)):
            if value is not None:
                launch[key] = value
        path = "/workflow-runs"
        if args.action == "intake":
            path = "/intake-runs"
            launch["problem_id"] = args.problem
        elif args.problem is not None:
            launch["problem_id"] = args.problem
        elif args.source_run is not None:
            launch["source_run_id"] = args.source_run
        else:
            launch["golden_task_id"] = args.task
        if args.action == "start" and args.proof is not None:
            launch["proof"] = args.proof
        started = client.post(path, launch)
        version = started["workflow"]["version"]
        emit(started, f"started run {started['run_id']}: {args.workflow} v{version}")
        if args.watch:
            status = watch(client, started["run_id"], out, as_json=args.json)
            return 0 if status == "COMPLETED" else 1
        return 0

    action = args.action
    if action == "list":
        listed = client.get("/runs" + (f"?status={args.status}" if args.status else ""))
        emit(listed, "\n".join(_summary_line(r) for r in listed["runs"]) or "no runs")
    elif action == "start":
        request: dict[str, Any] = {
            "model_calls": args.model_calls,
            "runtime_seconds": args.runtime_seconds,
            "proposals_only": args.proposals_only,
        }
        if args.studies:
            request["studies"] = args.studies
        if args.project is not None:
            request["project"] = args.project
        if args.problem is not None:
            request["problem_id"] = args.problem
        else:
            request["golden_task_id"] = args.task
        started = client.post("/runs", request)
        subject = started["golden_task_id"] or f"problem {started['problem_id']}"
        emit(started, f"started run {started['run_id']} on {subject}")
        if args.watch:
            status = watch(client, started["run_id"], out, as_json=args.json)
            return 0 if status == "COMPLETED" else 1
    elif action == "show":
        detail = client.get(f"/runs/{args.run_id}")
        emit(detail, _summary_line(detail))
    elif action == "watch":
        status = watch(client, args.run_id, out, as_json=args.json)
        return 0 if status == "COMPLETED" else 1
    elif action == "result":
        res = result(client, args.run_id)
        if args.json:
            emit(res, "")
        else:
            _print_result(res, out)
    elif action == "propose":
        verdict = client.propose(args.run_id, args.proof)
        emit(verdict, f"step {verdict['step_id']}: {verdict['status']}")
        return 0 if verdict["status"] == "VERIFIED" else 1
    elif action in ("pause", "resume", "stop"):
        parameters: dict[str, Any] = {}
        if action == "pause" and args.reason:
            parameters["reason"] = args.reason
        if action == "stop":
            if not args.yes:
                sys.stderr.write("runs stop ends the run for good; repeat with --yes\n")
                return 2
            parameters["confirm"] = True
        ack = _command(client, args.run_id, f"run.{action}", parameters)
        emit(ack, f"{action}: run {ack['run_id']} is {ack['run_status']}")
    return 0


def main(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
    out: TextIO | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    env = settings.process_environment() if env is None else env
    try:
        client = Client(args.url or settings.api_url(env))
    except ValueError as error:
        sys.stderr.write(f"error: {error}\n")
        return 1
    try:
        return run(args, client, out or sys.stdout)
    except ApiError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 1
    except UnreachableError as exc:
        sys.stderr.write(f"error: server not reachable: {exc}\n")
        return 2
    except NoAnswerError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 3


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
