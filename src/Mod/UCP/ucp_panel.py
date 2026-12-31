# SPDX-License-Identifier: LGPL-2.1-or-later
"""FreeCAD UI for private, read-only selection reports."""

import json
import os
from pathlib import Path

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore

try:
    from PySide import QtWidgets
except ImportError:  # FreeCAD's PySide compatibility module on Qt 5
    from PySide import QtGui as QtWidgets

from ucp_tasks import INSPECT, ORDER, VOLUME, snapshot

translate = App.Qt.translate
HERE = Path(__file__).resolve().parent


def format_reply(reply):
    state = reply.get("state")
    if state == "pending":
        return translate("UCP", "Result pending. Use Check Job to resume this request.")
    if state == "paired":
        return translate("UCP", "Paired. Check the plan allowance before submitting a job.")
    if state == "disconnected":
        return translate("UCP", "Compute access revoked.")
    if state == "allowance":
        return translate(
            "UCP", "Available {available} of {granted} units · Held {held} · Spent {spent}\n{unit}"
        ).format(**reply["balance"])
    if state == "succeeded":
        report = reply["report"]
        if isinstance(report, dict) and "parts" in report:
            names = report["names"]
            lines = [translate("UCP", "Mesh inspection (approximate)")]
            for name, part in zip(names, report["parts"]):
                lines.append(
                    translate("UCP", "{0} · {1:.3f} mm³ · {2:.3f} mm²").format(
                        name, part["volume_mm3"], part["area_mm2"]
                    )
                )
            for pair in report["pairs"]:
                lines.append(
                    translate("UCP", "{0} / {1} · overlap {2:.6g} mm³").format(
                        names[pair["a"]], names[pair["b"]], pair["overlap_mm3"]
                    )
                )
            summary = "\n".join(lines)
        elif isinstance(report, list):
            summary = (
                translate("UCP", "Dependency order")
                + "\n"
                + "\n".join(f"{index}. {name}" for index, name in enumerate(report, 1))
            )
        else:
            step = reply["step"]
            summary = translate(
                "UCP",
                "Objects {count}\nTotal {total:.12g} mm³\nMinimum {minimum:.12g} mm³\nMaximum {maximum:.12g} mm³\nRounded to {step:g} mm³ per object",
            ).format(
                count=report["count"],
                step=step,
                **{key: report[key] * step for key in ("total", "minimum", "maximum")},
            )
        return (
            summary
            + "\n\n"
            + translate(
                "UCP",
                "Charged {chargedUnits} units · {region}\nProvider {provider}\nReceipt {receiptId}",
            ).format(**reply["receipt"])
        )
    code = reply["error"]
    if code == "INVALID_SNAPSHOT":
        return translate("UCP", "Check the UCP SDK version and select closed, watertight solids.")
    if code == "CHECK_JOB_FIRST":
        return translate("UCP", "A previous job is unresolved. Use Check Job to recover it.")
    if code == "PAIR_FIRST":
        return translate("UCP", "Pair this installation with a FreeCAD approval ticket first.")
    if code == "NO_JOB":
        return translate("UCP", "No previous job on this installation.")
    if code == "BROKER_CHANGED":
        return translate(
            "UCP", "Restore the paired broker origin and disconnect before switching brokers."
        )
    if code == "ALREADY_PAIRED":
        return translate("UCP", "Already paired. Disconnect before pairing a different account.")
    if code == "NOT_FOUND":
        return translate(
            "UCP",
            "The broker has no record of this request. Review its status with the broker operator before clearing the pending file.",
        )
    if state == "failed":
        return translate("UCP", "Job failed ({0}). Check the plan for any charges.").format(code)
    if state == "review":
        return translate(
            "UCP", "The broker needs a review ({0}). Check settlement before starting a new job."
        ).format(code)
    return translate(
        "UCP", "Compute request failed ({0}). Check the last job before retrying."
    ).format(code)


class ComputeDialog(QtWidgets.QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(translate("UCP", "UCP Compute"))
        self.resize(520, 390)
        self.process = None
        self.elapsed = QtCore.QElapsedTimer()
        self.clock = QtCore.QTimer(self)
        self.clock.setInterval(1000)
        self.clock.timeout.connect(self.show_progress)
        self.origin = os.environ.get("FREECAD_UCP_ORIGIN", "")
        self.python = os.environ.get("FREECAD_UCP_PYTHON", "")
        layout = QtWidgets.QVBoxLayout(self)
        self.controls = QtWidgets.QWidget()
        layout.addWidget(self.controls)
        form = QtWidgets.QFormLayout(self.controls)
        form.setContentsMargins(0, 0, 0, 0)
        broker = QtWidgets.QLabel()
        broker.setTextFormat(QtCore.Qt.PlainText)
        broker.setText(self.origin or translate("UCP", "Not configured"))
        form.addRow(translate("UCP", "Broker"), broker)
        account = QtWidgets.QHBoxLayout()
        form.addRow(account)
        self.button(account, translate("UCP", "Pair…"), self.pair)
        self.button(account, translate("UCP", "Check Allowance"), lambda: self.send("allowance"))
        self.button(account, translate("UCP", "Disconnect"), self.disconnect)
        self.workload = QtWidgets.QComboBox()
        self.workload.addItem(translate("UCP", "Object dependency order"), ORDER)
        self.workload.addItem(translate("UCP", "Solid volume summary"), VOLUME)
        self.workload.addItem(translate("UCP", "Solid interference and area (mesh)"), INSPECT)
        form.addRow(translate("UCP", "Report"), self.workload)
        self.cap = QtWidgets.QSpinBox()
        self.cap.setRange(0, 1_000_000)
        self.cap.setValue(12)
        form.addRow(translate("UCP", "Maximum units per job"), self.cap)
        actions = QtWidgets.QHBoxLayout()
        form.addRow(actions)
        self.button(actions, translate("UCP", "Review Selection…"), self.review)
        self.button(actions, translate("UCP", "Check Job"), lambda: self.send("status"))
        self.output = QtWidgets.QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setAccessibleName(translate("UCP", "Compute result"))
        layout.addWidget(self.output)
        self.output.setPlainText(
            translate(
                "UCP",
                "Select whole objects in the active document and review the data before sending. Reports use a snapshot and leave the document unchanged.",
            )
        )
        if os.name != "posix":
            self.controls.setEnabled(False)
            self.output.setPlainText(translate("UCP", "Pairing currently requires Linux or macOS."))
        elif not self.origin or not Path(self.python).is_absolute():
            self.controls.setEnabled(False)
            self.output.setPlainText(
                translate(
                    "UCP",
                    "Set FREECAD_UCP_PYTHON to the SDK interpreter and FREECAD_UCP_ORIGIN to the trusted broker origin, then restart FreeCAD. See the UCP workbench README.",
                )
            )

    @staticmethod
    def button(layout, label, function):
        button = QtWidgets.QPushButton(label)
        button.setAutoDefault(False)
        button.clicked.connect(function)
        layout.addWidget(button)

    def pair(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, translate("UCP", "Open a One-Time FreeCAD Ticket")
        )
        if path:
            self.send("pair", ticket=path)

    def disconnect(self):
        if (
            QtWidgets.QMessageBox.question(
                self,
                self.windowTitle(),
                translate("UCP", "Revoke this installation’s access and remove the last report?"),
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.No,
            )
            == QtWidgets.QMessageBox.Yes
        ):
            self.send("disconnect")

    def review(self):
        doc = App.ActiveDocument
        selection = Gui.Selection.getSelection(doc.Name) if doc else []
        if not selection:
            self.output.setPlainText(
                translate("UCP", "Select objects in the active document first.")
            )
            return
        workload = self.workload.currentData()
        try:
            task = snapshot(workload, selection)
        except (ValueError, RuntimeError, OverflowError):
            if workload == INSPECT:
                self.output.setPlainText(
                    translate("UCP", "Select up to 32 valid, recomputed top-level solids within 1 MiB.")
                )
                return
            self.output.setPlainText(
                translate(
                    "UCP",
                    "Choose an acyclic selection in one document with at most 5,000 objects and 50,000 links.",
                )
                if workload == ORDER
                else translate(
                    "UCP",
                    "Recompute the document and select up to 1,000 valid solids with positive volumes of comparable scale.",
                )
            )
            return

        if workload == INSPECT:
            note = translate(
                "UCP",
                "Send the full surface geometry and positions of {0} parts as triangle meshes? "
                "The provider can reconstruct the shapes. Results are approximate.",
            ).format(len(task["meshes"]))
            payload = [
                {"vertices": len(points), "triangles": len(faces)}
                for points, faces in task["meshes"]
            ]
        elif workload == ORDER:
            note = translate(
                "UCP",
                "Send the dependency links for {0} objects, including prerequisites. Object names remain local.",
            ).format(len(task["graph"]))
            payload = task["graph"]
        else:
            note = translate(
                "UCP",
                "Send {0} volumes in steps of {1:g} mm³. Each selected object counts once, including overlaps.",
            ).format(len(task["values"]), task["step"])
            payload = task["values"]
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle(translate("UCP", "Review Compute Job"))
        box.setTextFormat(QtCore.Qt.PlainText)
        box.setText(note)
        box.setInformativeText(
            translate(
                "UCP",
                "The broker {0} can route this data to a provider. The job can cost up to {1} plan units. Submit now?",
            ).format(self.origin, self.cap.value())
        )
        box.setDetailedText(json.dumps(payload, indent=2))
        box.setStandardButtons(QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.Cancel)
        box.setDefaultButton(QtWidgets.QMessageBox.Cancel)
        if box.exec_() == QtWidgets.QMessageBox.Yes:
            self.send("submit", task=task, cap=self.cap.value())

    def send(self, action, **kwargs):
        if self.process is not None:
            return
        self.controls.setEnabled(False)
        self.output.setPlainText(translate("UCP", "Contacting the compute broker…"))
        self.process = QtCore.QProcess(self)
        if action in ("submit", "status"):
            self.stage = translate("UCP", "Contacting UCP")
            self.elapsed.start()
            self.clock.start()
            self.process.readyReadStandardError.connect(self.read_progress)
        self.process.finished.connect(self.process_finished)
        self.process.errorOccurred.connect(self.failed)
        env = QtCore.QProcessEnvironment.systemEnvironment()
        env.insert("FREECAD_UCP_ORIGIN", self.origin)
        self.process.setProcessEnvironment(env)
        self.process.start(self.python, ["-I", str(HERE / "ucp_bridge.py")])
        if self.process is not None:
            self.process.write(json.dumps(dict(action=action, **kwargs)).encode())
            self.process.closeWriteChannel()

    def read_progress(self):
        if self.process is None:
            return
        self.process.setReadChannel(QtCore.QProcess.StandardError)
        while self.process.canReadLine():
            try:
                phase = json.loads(bytes(self.process.readLine()))["phase"]
            except (ValueError, TypeError, KeyError):
                continue
            if phase in ("provisioning", "booting", "allocated"):
                self.stage = translate("UCP", "Provisioning compute")
            elif phase in ("dispatching", "validating", "claimed", "prepared"):
                self.stage = translate("UCP", "Starting worker")
            elif phase in ("closing", "released"):
                self.stage = translate("UCP", "Releasing compute and verifying the receipt")
            elif phase in ("admitting", "preparing"):
                self.stage = translate("UCP", "Checking the request")
            else:
                self.stage = translate("UCP", "Waiting for the result")
            self.show_progress()
        self.process.setReadChannel(QtCore.QProcess.StandardOutput)

    def show_progress(self):
        self.output.setPlainText(
            translate("UCP", "{0} · {1} s\nChecking automatically…").format(
                self.stage, self.elapsed.elapsed() // 1000
            )
        )

    def failed(self, *args):
        if self.process is None:
            return
        self.complete(
            translate(
                "UCP",
                "The SDK process stopped. Check the configured Python installation and use Check Job before retrying.",
            )
        )

    def process_finished(self, code, *args):
        if self.process is None:
            return
        if code:
            self.failed()
            return
        try:
            response = json.loads(bytes(self.process.readAllStandardOutput()))
            message = format_reply(response)
            if "id" in response:
                message += "\n" + translate("UCP", "Request {0}").format(response["id"])
            if "reference" in response:
                message += "\n" + translate("UCP", "Support reference {0}").format(
                    response["reference"]
                )
        except (KeyError, ValueError, TypeError):
            self.failed()
            return
        self.complete(message)

    def complete(self, message):
        self.clock.stop()
        self.output.setPlainText(message)
        self.process.deleteLater()
        self.process = None
        self.controls.setEnabled(True)


class Analyze:
    dialog = None

    def GetResources(self):
        return {
            "Pixmap": str(HERE / "ucp.svg"),
            "MenuText": translate("UCP", "Analyze Selection"),
            "ToolTip": translate("UCP", "Connects to a compute plan and analyzes selected objects"),
        }

    def Activated(self):
        if self.dialog is None:
            self.dialog = ComputeDialog(Gui.getMainWindow())
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()
