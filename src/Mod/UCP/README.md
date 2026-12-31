# UCP Compute for FreeCAD

Analyze a selection through the Universal Compute Protocol Python SDK. Two read-only reports use Fieldkit and an optional third sends geometry to the UCP cad-inspect package. The device broker selects an eligible provider by cost. These reports do not require a GPU or a Genrl API key. Opening the workbench does not send data.

## What you need

- A desktop with FreeCAD and private local storage. Tested with FreeCAD 1.0 on Linux and Python 3.12. The helper requires POSIX locks and owner-only files. Windows is unsupported. macOS has not been verified.
- The [public UCP app client](https://github.com/general-distribution-co/.github/tree/main/ucp-sdk), a trusted broker origin and a five-minute pairing ticket. Install the software first, then request the origin and ticket from your device operator.
- For real GENRL machines the operator needs a funded, authorised device and approved CPU packages. **Submitting work can spend credits.** Pairing and checking the allowance are free. The broker handles the wallet session, provider access and machine shutdown.

## Install the workbench

Use one copy only. If your build already includes **UCP Compute**, skip this step. Otherwise open FreeCAD's Python console and run `App.getUserAppDataDir()`. Close FreeCAD. Copy this directory (`src/Mod/UCP`) into the user data folder under `Mod`. Check that the path ends in `Mod/UCP/InitGui.py`. Avoid a second nested `UCP` folder.

## Install the Python SDK

Use Python 3.11 or newer in a separate environment. FreeCAD starts the helper with that interpreter. Its embedded Python needs no additional packages.

The app client is public. The commands below install a reviewed development snapshot, version 0.3.0.dev7, directly from GitHub. Use a fresh environment to keep the app separate from any operator tools. No GitHub account or wallet credentials are required for installation.

```sh
umask 077
python3 -m venv "$HOME/.venvs/freecad-ucp-app"
export FREECAD_UCP_PYTHON="$HOME/.venvs/freecad-ucp-app/bin/python"
"$FREECAD_UCP_PYTHON" -m pip install "https://github.com/general-distribution-co/.github/archive/0d1b0d2d3ce0e470f03f1e6de024789d30826a4d.zip#subdirectory=ucp-sdk"
"$FREECAD_UCP_PYTHON" -I -c 'from ucp_v03 import DeviceClient, geometry; from importlib.metadata import version; print(version("genrl-ucp-client"))'
```

For a no-cost client check before pairing, follow the [local example](https://github.com/general-distribution-co/.github/tree/main/ucp-sdk#try-it-locally). It uses simulated replies. To run actual FreeCAD reports you need a broker that offers the selected workloads.

## Launch FreeCAD

Set the interpreter and origin every time you start FreeCAD or add them to your launcher. Quit any running instance first. For the **funded reference broker on the same computer** using its default port, run the following.

```sh
export FREECAD_UCP_PYTHON="$HOME/.venvs/freecad-ucp-app/bin/python"
export FREECAD_UCP_ORIGIN=http://127.0.0.1:22448
export FREECAD_UCP_LAB=1
freecad
```

**`FREECAD_UCP_LAB=1` permits HTTP on IPv4 loopback. It does not disable billing.** For a remote broker, unset `FREECAD_UCP_LAB` and set `FREECAD_UCP_ORIGIN` to the exact trusted HTTPS origin the operator provided, without a path or trailing slash. The origin must point to the device broker. A wallet URL cannot redeem an app ticket.

## Approve the installation

**Operator only.** The following steps use the private deployment. Desktop users can [skip to pairing](#pair-and-run). Follow the [UCP operator guide](https://github.com/general-distribution-co/ucp/blob/main/docs/FREECAD.md) with repository access. Start the broker with Fieldkit and the built `cad-inspect` package for all three reports. From the UCP checkout in a second terminal, use the enrolled device state path and a unique installation label.

```sh
umask 077
. .venv/bin/activate
STATE="$HOME/.ucp-genrl"
TICKETS=$(mktemp -d)
ucp-device --client "$STATE/subscriber" approve freecad-desktop build-order statistics cad-inspect --out "$TICKETS/freecad.ticket"
```

For dependency and volume reports alone, omit `cad-inspect`. Transfer only `freecad.ticket` privately to the desktop with owner-only permissions (`0600`). Reusing the label revokes the old permission. Reconcile pending work first. Never give the app the subscriber profile, issuer keys or wallet credentials.

## Pair and run

1. Open **UCP Compute → UCP → Analyze Selection**. Verify the broker origin, choose **Pair** and open the one-time ticket within five minutes. Remove the used ticket. Check the shared plan allowance.
2. Select whole objects in the active document. Recompute before measuring solids. Set a maximum charge in plan units for this job. A per-job ceiling does not limit lifetime spending.
3. Choose **Review Selection**, inspect the data under **Show Details**, and confirm only if the broker and its providers may receive it. Closing the window does not cancel a submitted job.
4. Read the verified report, provider, charge, receipt ID and support reference. **Check Job** retrieves a pending job by its original UUID or reopens the last report locally. The report describes the original selection even if the document has since changed.

## Check the setup with two boxes

Each approved submission can purchase a machine. The funded example needs a ceiling of 12 plan units per request. Confirm the operator’s GCR limits first.

1. Make two separate, top-level Part boxes, each 10 × 10 × 10 mm. Leave the first at the origin and set the second placement to X = 8 mm, Y = Z = 0. Recompute and select both whole boxes.
2. Run **Solid interference and area (mesh)**. Expect approximately 1,000 mm³ and 600 mm² per box and 200 mm³ of overlap. Allow 0.01 mm³ for rounding in this overlap check.
3. Optionally run **Solid volume summary** on both boxes. Expect 2,000 mm³ because both volumes include the shared portion.
4. For **Object dependency order**, fuse the boxes and select the fusion. Expect both boxes before the fusion. Choose **Check Job** to reopen the report and check the receipt ID.

## What leaves the desktop

**Object dependency order** sends the graph of direct outgoing references, including transitive prerequisites, as numeric IDs. Names stay local. The result orders each prerequisite before its dependents. This is a reference graph, not an instruction to rebuild or manufacture parts. Cycles, external references, over 5,000 objects and over 50,000 links are rejected.

**Solid volume summary** sends up to 1,000 positive integers derived from whole-object volumes. A common power-of-ten step in mm³ keeps each integer within the package limit. Each volume is rounded to the nearest step. The total sums the rounded values, counting overlaps and parent/child selections independently. Select only the solids you intend to count. No document files, paths, shapes or object labels are sent. Even anonymous graph structure and measured volumes may be sensitive.

**Solid interference and area (mesh)** requires the broker operator to install the UCP package in `examples/cad-inspect` and explicitly include `cad-inspect` in the approval ticket. Existing approvals keep their original permissions. Select up to 32 top-level solids in one coordinate frame. The workbench tessellates copies with 0.05 mm deflection and shows the vertex and triangle counts before submission. This option shares reconstructable 3D surface geometry and positions with the broker and worker. Only approve it for designs you can share.

The UCP worker measures each part and computes pairwise intersections. Surface tessellation introduces error, particularly on curved faces. Zero mesh overlap does not certify clearance or manufacturing tolerances. Use an exact solid check for critical fits. Open, excessively large or unsupported meshes may be rejected.

## Recovery and storage

The SDK checks the broker response, ID and receipt ceiling. The workbench checks the artifact length and independently verifies the order or all four summary values. The workbench saves a job ID and the local data needed to interpret the result before submission. It omits mesh bytes from the recovery file. There is no automatic replacement job. A pending record blocks further spending until recovery. The SDK follows the original request automatically for up to 20 minutes and shows the available job stage. After a longer wait or an app restart, use **Check Job**. If a request remains unknown, have the operator reconcile the UUID before moving the pending record aside. A failure or review may still involve a charge.

The OS account owns `~/.freecad-ucp` (0700). Its permission, pending snapshot, and last report are private files (0600). The grant is bound to its broker. Use **Disconnect** to revoke it and remove the last report before changing profiles. For an already revoked grant, first reconcile outstanding jobs with the operator, then remove the stale local profile. Do not share this directory or include it in support logs.

## Troubleshooting and local verification

| Symptom | Action |
|---|---|
| Missing workbench | Check `Mod/UCP/InitGui.py` and restart FreeCAD. |
| Helper or SDK error | Run the isolated import check above in the shell used to launch FreeCAD. |
| Pairing fails | Check the displayed broker origin, owner-only permissions and ticket expiry. Use a fresh ticket if required. |
| Report unavailable | Verify both the broker’s package list and the grant. Adding a package does not expand existing permissions. |
| `NO_OFFER` | Check the unit ceiling, credit headroom, CPU availability and route with the operator. |
| Pending or interrupted | Reopen **Check Job** with the original profile. Keep the job ID and support reference. |

From this source folder run `"$FREECAD_UCP_PYTHON" -m unittest discover -s tests`. For a disposable Docker test, follow `examples/fieldkit/README.md` in the UCP checkout. Use the lab's device directory, a separate test home, synthetic documents, `FREECAD_UCP_LAB=1` and `FREECAD_UCP_ORIGIN=http://127.0.0.1:29450`. This lab uses synthetic units and provides the dependency and volume reports. The mesh report requires a separately registered `cad-inspect` worker.
