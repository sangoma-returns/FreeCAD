# SPDX-License-Identifier: LGPL-2.1-or-later

set(UCP_Scripts
    Init.py
    InitGui.py
    ucp_tasks.py
    ucp_bridge.py
    ucp_panel.py
    ucp.svg
    README.md
)
add_custom_target(UCPScripts ALL SOURCES ${UCP_Scripts})
fc_target_copy_resource(UCPScripts
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_BINARY_DIR}/Mod/UCP
    ${UCP_Scripts})
install(FILES ${UCP_Scripts} DESTINATION Mod/UCP)
