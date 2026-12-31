# SPDX-License-Identifier: LGPL-2.1-or-later
"""Run with the SDK's isolated Python. One process per user action, JSON over pipes."""

import asyncio
import fcntl
import json
import os
import stat
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

from ucp_v03 import DeviceClient, Problem, failure
from ucp_v03.cli import read_regular, secret

# Python -I excludes the script directory. Load only the bundled task adapter.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ucp_tasks import verify, wire_arguments  # noqa: E402


def load_job(path):
    # A graph with 5,000 nodes can exceed the SDK’s 64 KiB secret-file limit.
    return json.loads(read_regular(path, 4 * 1024**2, private=True))


def save(path, value):
    """Publish the whole record before attempting a request."""
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as stream:
        json.dump(value, stream, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(stream.name, path)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def progress(phase):
    print(json.dumps({"phase": phase}), file=sys.stderr, flush=True)


async def compute(client, job, submit, arguments=None):
    task = job["task"]
    rid, cap = job["id"], job["cap"]
    if submit:
        reply = await client.submit(
            task["workload"],
            request_id=rid,
            max_units=cap,
            objective="cost",
            maxOutputBytes=1048576,
            **arguments,
        )
    else:
        reply = await client.status(rid, max_units=cap)
    if reply["state"] == "pending":
        progress(reply.get("phase", "pending"))
        reply = await client.wait(rid, max_units=cap, on_progress=progress)
    result = dict(state=reply["state"], id=rid, reference=reply["reference"])
    if reply["state"] != "succeeded":
        return dict(result, error=reply["error"])
    return dict(result, report=verify(task, reply), step=task.get("step"), receipt=reply["receipt"])


async def dispatch(folder, request):
    action = request["action"]
    origin = os.environ["FREECAD_UCP_ORIGIN"]
    local = os.environ.get("FREECAD_UCP_LAB") == "1"
    permission = folder / "permission.json"
    pending = folder / "pending.json"
    if action == "pair":
        if permission.exists():
            return dict(error="ALREADY_PAIRED")
        ticket = secret(Path(request["ticket"])).decode().strip()
        grant = await DeviceClient.pair(origin, ticket, allow_local_http=local)
        save(permission, dict(origin=origin, grant=grant))
        return dict(state="paired")

    if not permission.exists():
        return dict(error="PAIR_FIRST")
    profile = json.loads(secret(permission))
    if profile["origin"] != origin:
        return dict(error="BROKER_CHANGED")
    client = DeviceClient(origin, profile["grant"], allow_local_http=local)
    if action == "allowance":
        return dict(state="allowance", balance=await client.allowance())
    if action == "disconnect":
        if pending.exists():
            return dict(error="CHECK_JOB_FIRST")
        await client.disconnect()
        permission.unlink()
        (folder / "last.json").unlink(missing_ok=True)
        return dict(state="disconnected")

    arguments = None
    if action == "submit":
        if pending.exists():
            return dict(error="CHECK_JOB_FIRST")
        job = dict(task=request["task"], cap=request["cap"], id=str(uuid4()))
        try:
            arguments = wire_arguments(job["task"])
        except (ImportError, ValueError):
            return dict(error="INVALID_SNAPSHOT")
        # Recovery only uses GET. Never journal the mesh or replay the upload.
        job["task"].pop("meshes", None)
        save(pending, job)
    elif action == "status":
        if not pending.exists():
            last = folder / "last.json"
            return load_job(last) if last.exists() else dict(error="NO_JOB")
        job = load_job(pending)
    else:
        raise ValueError("action")

    try:
        result = await compute(client, job, action == "submit", arguments)
    except TimeoutError:
        return dict(state="pending", id=job["id"])
    except Problem as error:
        # An admission rejection has no journal entry at the broker. Never
        # discard an ambiguous outcome or send another POST during recovery.
        if action == "submit" and error.code in (
            "UNAPPROVED_PACKAGE",
            "INVALID_BUDGET",
            "INVALID_REQUEST",
            "CAPACITY",
        ):
            pending.unlink()
        return dict(error=failure(error), id=job["id"])
    except Exception as error:
        return dict(error=failure(error), id=job["id"])

    save(folder / "last.json", result)
    pending.unlink()
    return result


def main():
    folder = Path.home() / ".freecad-ucp"
    folder.mkdir(mode=0o700, exist_ok=True)
    info = folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        return dict(error="PRIVATE_FOLDER_REQUIRED")
    # Serialize across FreeCAD windows and processes, including recovery.
    with (folder / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return dict(error="BUSY")
        return asyncio.run(dispatch(folder, json.load(sys.stdin)))


if __name__ == "__main__":
    try:
        response = main()
    except Exception as exc:
        response = dict(error=failure(exc))
    print(json.dumps(response, allow_nan=False))
