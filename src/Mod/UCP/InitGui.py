# SPDX-License-Identifier: LGPL-2.1-or-later
import FreeCADGui as Gui


class UCPWorkbench(Gui.Workbench):
    from PySide.QtCore import QT_TRANSLATE_NOOP

    MenuText = QT_TRANSLATE_NOOP("Workbench", "UCP Compute")
    ToolTip = QT_TRANSLATE_NOOP("Workbench", "Analyzes selections using a paired compute plan")

    def Initialize(self):
        import FreeCADGui as Gui

        import ucp_panel

        Gui.addCommand("UCP_Analyze", ucp_panel.Analyze())
        self.appendToolbar("UCP", ["UCP_Analyze"])
        self.appendMenu("UCP", ["UCP_Analyze"])

    def GetClassName(self):
        return "Gui::PythonWorkbench"


Gui.addWorkbench(UCPWorkbench())
