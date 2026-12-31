# SPDX-License-Identifier: LGPL-2.1-or-later
"""Exercise FreeCAD snapshots and the approved SDK boundary without network access."""

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from ucp_v03 import DeviceClient, Problem

import ucp_bridge as bridge
import ucp_tasks as tasks


def obj(name, *edges):
    return SimpleNamespace(Name=name, Document="local", OutList=edges)


def solid(value):
    shape = SimpleNamespace(Volume=value, Solids=[1], isNull=lambda: False)
    return SimpleNamespace(Shape=shape, State=[], isValid=lambda: True)


def artifact(name, value):
    data = json.dumps(value).encode()
    return dict(files={name: data}, output=dict(bytes=len(data)))


class Tasks(unittest.TestCase):
    def test_anonymous_graph_and_verified_order(self):
        base = obj("Confidential")
        part = obj("Part", base, base)
        task = tasks.snapshot(tasks.ORDER, [part, obj("Second", base)])
        args = tasks.wire_arguments(task)
        self.assertNotIn("Confidential", str(args))
        self.assertEqual(json.loads(args["files"]["graph.json"]), {"0": ["1"], "1": [], "2": ["1"]})
        reply = artifact("order.json", ["1", "2", "0"])
        self.assertEqual(tasks.verify(task, reply), ["Confidential", "Second", "Part"])
        for bad in (["0", "1", "2"], ["1", "2"], ["1", "1", "0"], ["1", "3", "0"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                tasks.verify(task, artifact("order.json", bad))

    def test_cycles_and_external_dependencies(self):
        a = obj("A")
        a.OutList = [a]
        with self.assertRaises(ValueError):
            tasks.snapshot(tasks.ORDER, [a])
        a.Document = "external"
        with self.assertRaises(ValueError):
            tasks.snapshot(tasks.ORDER, [obj("B", a)])

    def test_volume_resolution(self):
        task = tasks.snapshot(tasks.VOLUME, [solid(10), solid(2.231405)])
        self.assertEqual(task["step"], 0.00001)
        args = tasks.wire_arguments(task)
        self.assertEqual(args["inputs"], {"values": [1000000, 223140]})
        self.assertNotIn("files", args)
        values = dict(minimum=223140, maximum=1000000, count=2, total=1223140)
        reply = artifact("stats.json", values)
        self.assertEqual(tasks.verify(task, reply), values)
        reply["output"]["bytes"] += 1
        with self.assertRaises(ValueError):
            tasks.verify(task, reply)
        for change in (dict(count=2.0), dict(total=0)):
            with self.assertRaises(ValueError):
                tasks.verify(task, artifact("stats.json", dict(values, **change)))

    def test_invalid_selection(self):
        stale = solid(12)
        stale.State.append("Touched")
        for items in (
            [stale],
            [],
            [solid(2)] * 1001,
            [solid(0)],
            [solid(float("nan"))],
            [solid(0.1), solid(1e8)],
            [obj("Sketch")],
        ):
            with self.assertRaises(ValueError):
                tasks.snapshot(tasks.VOLUME, items)


class Connection(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        env = patch.dict(
            os.environ, FREECAD_UCP_ORIGIN="https://broker.example", FREECAD_UCP_LAB="0"
        )
        env.start()
        self.addCleanup(env.stop)
        bridge.save(
            self.folder / "permission.json", dict(origin="https://broker.example", grant="a" * 43)
        )
        self.submit = dict(action="submit", task=tasks.snapshot(tasks.ORDER, [obj("Body")]), cap=12)

    async def test_saved_before_post_and_resume_without_reposting(self):
        pending = self.folder / "pending.json"

        async def interrupted(*args, **kwargs):
            saved = json.loads(pending.read_text())
            self.assertEqual(saved["id"], kwargs["request_id"])
            self.assertEqual(kwargs["max_units"], 12)
            self.assertEqual(kwargs["objective"], "cost")
            self.assertNotIn("Body", str(kwargs))
            raise TimeoutError("private input")

        with patch.object(DeviceClient, "submit", side_effect=interrupted) as submit:
            lost = await bridge.dispatch(self.folder, self.submit)
            self.assertNotIn("private input", str(lost))
            busy = await bridge.dispatch(self.folder, self.submit)
            self.assertEqual(busy["error"], "CHECK_JOB_FIRST")
            self.assertEqual(
                (await bridge.dispatch(self.folder, dict(action="disconnect")))["error"],
                "CHECK_JOB_FIRST",
            )
            reply = dict(
                artifact("order.json", ["0"]), state="succeeded", reference="ref", receipt={}
            )
            with patch.object(DeviceClient, "status", return_value=reply) as status:
                restored = await bridge.dispatch(self.folder, dict(action="status"))
                self.assertEqual(restored["report"], ["Body"])
                self.assertFalse(pending.exists())
                self.assertEqual(
                    await bridge.dispatch(self.folder, dict(action="status")), restored
                )
                status.assert_awaited_once_with(lost["id"], max_units=12)
            submit.assert_awaited_once()

    async def test_pending_uses_sdk_wait_and_one_submission(self):
        pending = dict(state="pending", reference="ref")
        reply = dict(artifact("order.json", ["0"]), state="succeeded", reference="ref", receipt={})
        with patch.object(DeviceClient, "submit", return_value=pending) as submit:
            with patch.object(DeviceClient, "wait", return_value=reply) as wait:
                result = await bridge.dispatch(self.folder, self.submit)
        self.assertEqual(result["report"], ["Body"])
        self.assertEqual(wait.await_args.args[0], submit.await_args.kwargs["request_id"])
        self.assertEqual(wait.await_args.kwargs["max_units"], 12)
        submit.assert_awaited_once()
        self.assertFalse((self.folder / "pending.json").exists())

    async def test_mesh_upload_has_no_names_or_persisted_geometry(self):
        verts = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]
        faces = [(2, 1, 0), (0, 1, 3), (1, 2, 3), (0, 3, 2)]
        task = dict(workload=tasks.INSPECT, meshes=[(verts, faces)], names=["Private"])
        with patch.object(DeviceClient, "submit", side_effect=TimeoutError) as submit:
            result = await bridge.dispatch(self.folder, dict(self.submit, task=task))
        self.assertEqual(result["state"], "pending")
        self.assertNotIn("Private", str(submit.await_args.kwargs))
        self.assertNotIn("meshes", (self.folder / "pending.json").read_text())
        payload = dict(parts=[dict(area_mm2=2.366, volume_mm3=1 / 6)], pairs=[])
        reply = dict(artifact("inspection.json", payload), state="succeeded", reference="x", receipt={})
        with patch.object(DeviceClient, "status", return_value=reply):
            result = await bridge.dispatch(self.folder, dict(action="status"))
        self.assertEqual(result["report"]["names"], ["Private"])

    def test_large_private_snapshot(self):
        path = self.folder / "pending.json"
        task = tasks.snapshot(tasks.ORDER, [obj(f"Item{i}") for i in range(5000)])
        bridge.save(path, task)
        self.assertGreater(path.stat().st_size, 65536)
        self.assertEqual(bridge.load_job(path), task)
        path.chmod(0o644)
        with self.assertRaises(Problem):
            bridge.load_job(path)

    async def test_pairing_and_revoke(self):
        grant = self.folder / "permission.json"
        grant.unlink()
        ticket = self.folder / "ticket"
        ticket.write_text("t" * 43)
        ticket.chmod(0o644)
        req = dict(action="pair", ticket=str(ticket))
        with patch.object(DeviceClient, "pair", return_value="a" * 43) as pair:
            with self.assertRaises(Problem):
                await bridge.dispatch(self.folder, req)
            ticket.chmod(0o600)
            await bridge.dispatch(self.folder, req)
            self.assertEqual(stat.S_IMODE(grant.stat().st_mode), 0o600)
            self.assertEqual((await bridge.dispatch(self.folder, req))["error"], "ALREADY_PAIRED")
            pair.assert_awaited_once()
        with patch.object(DeviceClient, "disconnect", new_callable=AsyncMock) as disconnect:
            await bridge.dispatch(self.folder, dict(action="disconnect"))
            disconnect.assert_awaited_once()
            self.assertFalse(grant.exists())

    async def test_origin_bound_and_no_plaintext(self):
        with patch.dict(os.environ, FREECAD_UCP_ORIGIN="https://other.example"):
            self.assertEqual(
                (await bridge.dispatch(self.folder, self.submit))["error"], "BROKER_CHANGED"
            )
        with self.assertRaises(Problem):
            DeviceClient("http://127.0.0.1:29450", "a" * 43)

    async def test_rejected_job_does_not_lock_next_job(self):
        with patch.object(DeviceClient, "submit", side_effect=Problem(403, "UNAPPROVED_PACKAGE")):
            reply = await bridge.dispatch(self.folder, self.submit)
            self.assertIn("error", reply)
            self.assertFalse((self.folder / "pending.json").exists())


if __name__ == "__main__":
    unittest.main()
