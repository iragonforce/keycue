import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland
import Quickshell.Wayland

ShellRoot {
    id: root
    // This remains invisible until the super-hold event, or KEYCUE_DEMO=1.
    property bool held: false
    property bool dismissed: false
    property bool showing: false
    property var groups: []
    property string activeLayer: "SUPER"
    property bool appScope: false
    property bool refreshPending: false
    property string appName: "Desktop"
    property string appClass: ""
    property bool hasAppShortcuts: false
    property string notice: "Curated labels are not verified live dispatcher semantics"
    property bool demo: Quickshell.env("KEYCUE_DEMO") === "1"
    property var targetScreen: Quickshell.screens.find(s => s.name === "DP-5") || null


    // Keep real Super-based bindings. Additional modifiers only change
    // emphasis; the category positions remain stable.
    function prepareGroups(source) {
        // Keep every registered desktop and discovered application shortcut.
        // Modifiers alter emphasis, never remove rows from the sheet.
        return source.filter(group => group.items && group.items.length)
    }

    // Model actual QML rows (25px + 8px Column spacing) when choosing a
    // column count. The final sheet height uses menus.implicitHeight so this
    // estimate never determines clipping or the scroll viewport height.
    function sectionHeight(group) {
        return 35 + group.items.length * 33
    }

    function screenBodyLimit() {
        const h = targetScreen ? targetScreen.height : 900
        return Math.max(250, h - 300)
    }

    function screenColumnLimit() {
        const w = targetScreen ? targetScreen.width : 1600
        return Math.max(1, Math.min(6, Math.floor((w - 120) / 340)))
    }

    function chunkGroups(groups) {
        // A single huge category can otherwise be taller than the screen.
        const maxRows = Math.max(3, Math.floor((screenBodyLimit() - 40) / 33))
        const output = []
        for (const group of groups) {
            for (let start = 0; start < group.items.length; start += maxRows) {
                output.push({
                    title: group.title + (start ? " · continued" : ""),
                    items: group.items.slice(start, start + maxRows)
                })
            }
        }
        return output
    }

    function packGroups(groups, count) {
        const columns = []
        const heights = []
        for (let i = 0; i < count; ++i) {
            columns.push([])
            heights.push(0)
        }
        for (const group of groups) {
            let best = 0
            for (let i = 1; i < count; ++i)
                if (heights[i] < heights[best]) best = i
            if (columns[best].length) heights[best] += 26
            columns[best].push(group)
            heights[best] += sectionHeight(group)
        }
        let highest = 0
        for (const value of heights) highest = Math.max(highest, value)
        return {columns: columns, height: highest}
    }

    function balanceGroups(groups) {
        const parts = chunkGroups(groups)
        const maxColumns = screenColumnLimit()
        const preferredHeight = Math.min(740, screenBodyLimit())
        let result = packGroups(parts, 1)
        for (let count = 2;
             count <= maxColumns && result.height > preferredHeight;
             ++count) {
            result = packGroups(parts, count)
        }
        return result.columns
    }

    function maxPanelHeight() {
        return Math.max(300, (targetScreen ? targetScreen.height : 900) - 64)
    }

    function maxPanelWidth() {
        return Math.max(440, (targetScreen ? targetScreen.width : 1600) - 64)
    }

    function modifierPart(shortcut) {
        const first = String(shortcut).split(">")[0]
        const parts = first.split("+")
        parts.pop()
        return parts.join("+")
    }

    // Desktop entries highlight the exact held chord. For application
    // entries Super merely opens this panel; extra modifiers narrow the list.
    // A Ghostty Ctrl+Shift+T binding therefore remains visible even though
    // Super itself is not part of that application's actual shortcut.
    function matchesCurrentLayer(item) {
        const chord = modifierPart(item.shortcut)
        if (!appScope)
            return chord === activeLayer

        const activeExtras = activeLayer.split("+").filter(m => m !== "SUPER")
        const appMods = chord ? chord.split("+") : []
        return activeExtras.every(m => appMods.includes(m))
    }

    function groupHasActive(layer, group) {
        return group.items.some(item => matchesCurrentLayer(item))
    }

    function countActive(layer) {
        let count = 0
        for (const group of menuGroups)
            for (const item of group.items)
                if (matchesCurrentLayer(item)) ++count
        return count
    }

    function modifierSymbol(part) {
        return ({
            SUPER: "⌘", SHIFT: "⇧", CTRL: "⌃", ALT: "⌥"
        })[part] || part
    }

    function prettyLayer(layer) {
        return layer.split("+").map(modifierSymbol).join(" + ")
    }

    function prettyShortcut(shortcut) {
        const names = {
            SPACE: "Space", TAB: "⇥", BACKSPACE: "⌫",
            LEFT: "←", RIGHT: "→", UP: "↑", DOWN: "↓",
            ENTER: "↵", ESC: "Esc", DELETE: "Del",
            PLUS: "+", PAGEUP: "PgUp", PAGEDOWN: "PgDn"
        }
        return String(shortcut).split(">").map(chord => {
            const parts = chord.split("+")
            const key = parts.pop()
            return parts.map(modifierSymbol).join("") + "  " +
                   (names[key] || key)
        }).join("  →  ")
    }

    function sectionName(name) {
        return String(name).replace(/^Desktop · /, "")
                           .replace(/^App · /, "")
    }

    property var menuGroups: root.prepareGroups(root.groups)
    property var menuColumns: root.balanceGroups(root.menuGroups)

    function dismiss() {
        held = false
        dismissed = true
        showing = false
        holdTimer.stop()
        snapshotProcess.running = false
        refreshPending = false
    }

    function refresh() {
        if (!held || dismissed) return

        // Do not interrupt an active snapshot.
        // Quickshell sends SIGTERM when running becomes false.
        if (snapshotProcess.running) {
            refreshPending = true
            return
        }

        snapshotProcess.running = true
    }

    function receive(eventName) {
        if (eventName.startsWith("keycue:layer:")) {
            if (held && !dismissed)
                activeLayer = eventName.substring("keycue:layer:".length)
            return
        }
        if (eventName === "keycue:down") {
            held = true
            dismissed = false
            showing = false
            refreshPending = false
            activeLayer = "SUPER"
            holdTimer.restart()
        } else if (eventName === "keycue:up" || eventName === "keycue:cancel") {
            dismiss()
        }
    }

    Timer {
        id: holdTimer
        interval: 500
        repeat: false
        onTriggered: root.refresh()
    }

    Process {
        id: snapshotProcess
        running: false
        command: ["python3", "-m", "keycue.cheatsheet", "snapshot"]
        stdout: StdioCollector {
            onStreamFinished: {
                if (!root.held || root.dismissed) return
                try {
                    const payload = String(text).trim()
                    if (!payload) {
                        console.warn("Keycue: snapshot stdout is empty")
                        return
                    }
                    const value = JSON.parse(payload)
                    if (value.schema !== 1 || !Array.isArray(value.groups)) return
                    root.groups = value.groups
                    root.appName = value.app.name
                    root.appClass = value.app.class
                    root.hasAppShortcuts = value.app_shortcuts_catalogued
                    root.appScope = value.display_scope === "application"
                    root.notice = value.notice
                    root.showing = true
                } catch (e) {
                    console.warn("Keycue: JSON error:", String(e),
                                 "stdout chars:", payload.length,
                                 "first 120 chars:", JSON.stringify(payload.slice(0, 120)))
                }
            }
        }
        stderr: StdioCollector {
            onStreamFinished: {
                const message = String(text).trim()
                if (message)
                    console.warn("Keycue: snapshot stderr:", message.slice(0, 600))
            }
        }
        onExited: function(exitCode) {
            if (exitCode !== 0 && root.held && !root.dismissed)
                console.warn("Keycue: snapshot exit code:", exitCode)
            if (root.refreshPending && root.held && !root.dismissed) {
                root.refreshPending = false
                Qt.callLater(root.refresh)
            }
        }
    }

    Connections {
        target: Hyprland
        function onRawEvent(event) {
            if (event.name === "custom" && event.data.startsWith("keycue:")) {
                root.receive(event.data)
            } else if (root.showing &&
                       (event.name === "activewindow" || event.name === "activewindowv2")) {
                // Keep the catalogue synchronized if focus changes while held.
                root.refresh()
            }
        }
    }

    Component.onCompleted: {
        if (demo) {
            held = true
            dismissed = false
            snapshotProcess.running = true
        }
    }


    PanelWindow {
        id: sheet
        visible: root.showing && root.targetScreen !== null
        screen: root.targetScreen
        // All anchors disabled: center on DP-5, both horizontally and vertically.
        anchors { top: false; bottom: false; left: false; right: false }
        implicitWidth: Math.min(
            root.maxPanelWidth(),
            Math.max(480, 60 + root.menuColumns.length * 310 +
                     Math.max(0, root.menuColumns.length - 1) * 28)
        )
        // The displayed Column's measured implicitHeight is authoritative.
        // There is no arbitrary 650px height cap or approximate row math.
        implicitHeight: Math.min(root.maxPanelHeight(), Math.max(
            205,
            Math.ceil(menus.implicitHeight) +
            Math.ceil(header.implicitHeight) +
            Math.ceil(footer.implicitHeight) +
            30 + 23 + 15 + 30 + 14
        ))
        exclusiveZone: 0
        focusable: false
        color: "transparent"
        aboveWindows: true
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
        WlrLayershell.namespace: "keycue-cheatsheet"

        Rectangle {
            anchors.fill: parent
            color: "#FBFBFC"
            radius: 16
            border.width: 1
            border.color: "#D4D8DF"

            Column {
                id: header
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.margins: 30
                spacing: 12

                Row {
                    width: parent.width
                    spacing: 18

                    Text {
                        text: root.appName
                        font.family: "sans-serif"
                        font.pixelSize: 30
                        font.weight: Font.DemiBold
                        color: "#17202B"
                    }

                    Text {
                        text: root.appScope ? "KEYCUE  /  APPLICATION SHORTCUTS"
                                            : "KEYCUE  /  DESKTOP SHORTCUTS"
                        anchors.verticalCenter: parent.verticalCenter
                        font.pixelSize: 12
                        font.letterSpacing: 1.8
                        color: "#88929F"
                    }
                }

                Row {
                    spacing: 24

                    Text {
                        text: root.prettyLayer(root.activeLayer) +
                              "  ·  " +
                              root.countActive(root.activeLayer) +
                              " matching shortcuts"
                        font.pixelSize: 15
                        font.weight: Font.DemiBold
                        color: "#35465B"
                    }

                    Text {
                        text: "Hold ⌘  ·  Add modifiers to narrow  ·  Release to dismiss"
                        font.pixelSize: 14
                        color: "#85909E"
                    }
                }

                Rectangle {
                    width: parent.width
                    height: 1
                    color: "#E1E5EA"
                }
            }

            Flickable {
                id: scroll
                anchors.top: header.bottom
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: footer.top
                anchors.leftMargin: 30
                anchors.rightMargin: 30
                anchors.topMargin: 23
                anchors.bottomMargin: 15
                contentWidth: width
                contentHeight: menus.implicitHeight + 12
                boundsBehavior: Flickable.StopAtBounds
                clip: true

                Row {
                    id: menus
                    width: scroll.width
                    spacing: 28

                    Repeater {
                        model: root.menuColumns

                        Column {
                            id: menuColumn
                            required property var modelData
                            width: (menus.width - menus.spacing * (root.menuColumns.length - 1)) / root.menuColumns.length
                            spacing: 26

                            Repeater {
                                model: menuColumn.modelData

                                Column {
                                    id: section
                                    required property var modelData
                                    width: menuColumn.width
                                    spacing: 8

                                    opacity: root.groupHasActive(
                                        root.activeLayer, modelData
                                    ) ? 1.0 : 0.68

                                    Behavior on opacity {
                                        NumberAnimation {
                                            duration: 150
                                            easing.type: Easing.OutCubic
                                        }
                                    }

                                    Text {
                                        text: root.sectionName(section.modelData.title)
                                        font.pixelSize: 18
                                        font.weight: Font.DemiBold
                                        color: "#1C2633"
                                    }

                                    Rectangle {
                                        width: parent.width
                                        height: 1
                                        color: "#E5E8EC"
                                    }

                                    Repeater {
                                        model: section.modelData.items

                                        Item {
                                            id: shortcutRow
                                            required property var modelData
                                            width: section.width
                                            height: 25

                                            opacity: root.matchesCurrentLayer(modelData)
                                                ? 1.0 : 0.34

                                            Behavior on opacity {
                                                NumberAnimation {
                                                    duration: 135
                                                    easing.type: Easing.OutCubic
                                                }
                                            }

                                            Row {
                                                anchors.fill: parent
                                                spacing: 12

                                                Text {
                                                    width: Math.min(
                                                        155, parent.width * 0.35
                                                    )
                                                    text: root.prettyShortcut(
                                                        shortcutRow.modelData.shortcut
                                                    )
                                                    font.pixelSize: 14
                                                    font.weight: Font.DemiBold
                                                    color: "#273B51"
                                                    elide: Text.ElideRight
                                                }

                                                Text {
                                                    width: parent.width -
                                                        Math.min(155, parent.width * 0.35) - 12
                                                    text: shortcutRow.modelData.action
                                                    font.pixelSize: 14
                                                    color: "#26303C"
                                                    elide: Text.ElideRight
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            Column {
                id: footer
                anchors.bottom: parent.bottom
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.margins: 30
                spacing: 10

                Rectangle {
                    width: parent.width
                    height: 1
                    color: "#E1E5EA"
                }

                Text {
                    // Opacity keeps footer geometry constant and avoids an
                    // implicitHeight -> scroll.height -> visible binding loop.
                    opacity: scroll.contentHeight > scroll.height + 2 ? 1 : 0
                    width: parent.width
                    text: "Additional shortcuts below · Scroll to see the rest"
                    color: "#5F6E7D"
                    font.pixelSize: 12
                }

                Text {
                    width: parent.width
                    text: root.notice
                    font.pixelSize: 12
                    color: "#929BA6"
                    elide: Text.ElideRight
                }
            }
        }
    }
}
