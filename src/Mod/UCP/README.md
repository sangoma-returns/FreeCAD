# UCP Compute for FreeCAD

Analyze a selection through the Universal Compute Protocol Python SDK. Two read-only reports use Fieldkit and an optional third sends geometry to the UCP cad-inspect package. The device broker selects an eligible provider by cost. These reports do not require a GPU or a Genrl API key. Opening the workbench does not send data.

## Install

Use a Linux or macOS account with private local storage. FreeCAD runs the SDK in an isolated Python process so its embedded Python needs no new packages. The helper uses POSIX locks and owner-only files. The tested host is Linux with FreeCAD 1.0 and Python 3.12.

1. Build the fork with the GUI enabled or copy this UCP folder to the Mod directory in FreeCAD’s user data folder. Run `App.getUserAppDataDir()` in the FreeCAD Python console to locate it. The installed path ends in `Mod/UCP/InitGui.py`. Use one installation only.
2. Install the SDK with Python 3.11 or newer. From an authorized checkout of the Universal Compute Protocol SDK run the commands below. The tested version is `ucp-working-group-client 0.3.0.dev7`. You can substitute the supplied wheel path for the dot on the install line.
3. Set the two environment variables in the shell or launcher that starts FreeCAD. Replace the example HTTPS origin with your trusted device broker’s exact origin, without a trailing slash.

```sh
python3 -m venv "$HOME/.venvs/freecad-ucp"
export FREECAD_UCP_PYTHON="$HOME/.venvs/freecad-ucp/bin/python"
"$FREECAD_UCP_PYTHON" -m pip install .
export FREECAD_UCP_ORIGIN=https://broker.example
freecad
```

## Pair and run

The broker operator must enroll the subscriber and pin the signed Fieldkit workloads. On the trusted broker host, approve only the required packages. For example, use a new ticket path and the operator’s profile directory.

```sh
ucp-device --client "$PROFILE" approve freecad build-order statistics --out "$HOME/freecad.ticket"
```

Transfer just the ticket privately to the desktop and ensure it has mode 0600. Reissuing the same label invalidates the previous installation. Never copy the subscriber profile, issuer keys or provider credentials into FreeCAD.

1. Open **UCP Compute → UCP → Analyze Selection**. Verify the broker origin, choose **Pair** and open the one-time ticket within five minutes. Remove the used ticket. Check the shared plan allowance.
2. Select whole objects in the active document. Recompute before measuring solids. Set a maximum charge in plan units for this job. A per-job ceiling does not limit lifetime spending.
3. Choose **Review Selection**, inspect the data under **Show Details**, and confirm only if the broker and its providers may receive it. Closing the window does not cancel a submitted job.
4. Read the verified report, provider, charge, receipt ID and support reference. **Check Job** retrieves a pending job by its original UUID or reopens the last report locally. The report describes the original selection even if the document has since changed.

**Object dependency order** sends the graph of direct outgoing references, including transitive prerequisites, as numeric IDs. Names stay local. The result orders each prerequisite before its dependents. This is a reference graph, not an instruction to rebuild or manufacture parts. Cycles, external references, over 5,000 objects and over 50,000 links are rejected.

**Solid volume summary** sends up to 1,000 positive integers derived from whole-object volumes. A common power-of-ten step in mm³ keeps each integer within the package limit. Each volume is rounded to the nearest step. The total sums the rounded values, counting overlaps and parent/child selections independently. Select only the solids you intend to count. No document files, paths, shapes or object labels are sent. Even anonymous graph structure and measured volumes may be sensitive.

**Solid interference and area (mesh)** requires the broker operator to install the UCP package in `examples/cad-inspect` and explicitly include `cad-inspect` in the approval ticket. Existing approvals keep their original permissions. Select up to 32 top-level solids in one coordinate frame. The workbench tessellates copies with 0.05 mm deflection and shows the vertex and triangle counts before submission. This option shares reconstructable 3D surface geometry and positions with the broker and worker. Only approve it for designs you can share.

The UCP worker measures each part and computes pairwise intersections. Surface tessellation introduces error, particularly on curved faces. Zero mesh overlap does not certify clearance or manufacturing tolerances. Use an exact solid check for critical fits. Open, excessively large or unsupported meshes may be rejected.

## Recovery and storage

The SDK checks the broker response, ID and receipt ceiling. The workbench checks the artifact length and independently verifies the order or all four summary values. The workbench saves a job ID and the local data needed to interpret the result before submission. It omits mesh bytes from the recovery file. There is no automatic replacement job. A pending record blocks further spending until recovery. The SDK follows the original request automatically for up to 20 minutes and shows the available job stage. After a longer wait or an app restart, use **Check Job**. If a request remains unknown, have the operator reconcile the UUID before moving the pending record aside. A failure or review may still involve a charge.

The OS account owns `~/.freecad-ucp` (0700). Its permission, pending snapshot, and last report are private files (0600). The grant is bound to its broker. Use **Disconnect** to revoke it and remove the last report before changing profiles. For an already revoked grant, first reconcile outstanding jobs with the operator, then remove the stale local profile. Do not share this directory or include it in support logs.

## Local verification

From the UCP SDK checkout follow `examples/fieldkit/README.md` to start the disposable two-provider network. Use the lab's device directory for the approval above, with a separate FreeCAD label. Only for this test, set `FREECAD_UCP_LAB=1` and `FREECAD_UCP_ORIGIN=http://127.0.0.1:29450`. The flag permits HTTP on IPv4 loopback only. Use a separate test home and synthetic documents. All units in this network are synthetic.

From this source folder run `"$FREECAD_UCP_PYTHON" -m unittest discover -s tests`. For a desktop check, create two boxes of volumes 1,000 and 2,000 mm³ and a fusion referencing them. Select the fusion for order, then only the boxes for volume. Expect both boxes before the fusion and 3,000 mm³ total. Check the same receipt after reopening the report. With the default Fieldkit offers a cap of seven units should return NO_OFFER.
