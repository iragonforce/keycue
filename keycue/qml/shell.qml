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
    property string appName: "Desktop"
    property string appClass: ""
    property bool hasAppShortcuts: false
    property string notice: "Curated labels are not verified live dispatcher semantics"
    property bool demo: Quickshell.env("KEYCUE_DEMO") === "1"
    property var targetScreen: Quickshell.screens.find(s => s.name === "DP-3") || null

    function dismiss() {
        held = false
        dismissed = true
        showing = false
        holdTimer.stop()
        snapshotProcess.running = false
    }

    function refresh() {
        if (!held || dismissed) return

        // Do not interrupt an active snapshot.
        // Quickshell sends SIGTERM when running becomes false.
        if (snapshotProcess.running) return

        snapshotProcess.running = true
    }

    function receive(eventName) {
        if (eventName === "keycue:down") {
            held = true
            dismissed = false
            showing = false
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
            if (exitCode !== 0)
                console.warn("Keycue: snapshot exit code:", exitCode)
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
        anchors { top: true; left: true; right: true }
        margins { top: 80; left: 48; right: 48 }
        implicitHeight: 1020
        exclusiveZone: 0
        focusable: false
        color: "transparent"
        aboveWindows: true
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
        WlrLayershell.namespace: "keycue-cheatsheet"

        Rectangle {
            anchors.fill: parent
            color: "#F3141820"
            radius: 22
            border.width: 1
            border.color: "#495466"

            Column {
                id: header
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.margins: 30
                spacing: 10

                Row {
                    width: parent.width
                    spacing: 16
                    Text {
                        text: root.appName
                        font.family: "sans-serif"
                        font.pixelSize: 34
                        font.weight: Font.DemiBold
                        color: "#F2F6FF"
                    }
                    Text {
                        text: "SHORTCUTS"
                        font.pixelSize: 12
                        font.letterSpacing: 3
                        color: "#7FC6FF"
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
                Text {
                    width: parent.width
                    text: "Hold Super to view · Release Super to dismiss · " + root.appClass
                    font.pixelSize: 15
                    color: "#B3C0CF"
                    wrapMode: Text.Wrap
                }
                Rectangle { width: parent.width; height: 1; color: "#3C4655" }
            }

            Flickable {
                id: scroll
                anchors.top: header.bottom
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: footer.top
                anchors.leftMargin: 30
                anchors.rightMargin: 30
                anchors.topMargin: 22
                anchors.bottomMargin: 12
                clip: true
                contentHeight: content.implicitHeight
                boundsBehavior: Flickable.StopAtBounds

                Flow {
                    id: content
                    width: scroll.width
                    spacing: 18
                    Repeater {
                        model: root.groups
                        Rectangle {
                            required property var modelData
                            width: Math.max(230, (content.width - 18) / 2)
                            height: categoryColumn.implicitHeight + 28
                            radius: 14
                            color: "#E71E2632"
                            border.color: "#334152"
                            border.width: 1

                            Column {
                                id: categoryColumn
                                x: 15
                                y: 14
                                width: parent.width - 30
                                spacing: 9
                                Text {
                                    width: parent.width
                                    text: modelData.title
                                    color: "#81C8FF"
                                    font.pixelSize: 17
                                    font.weight: Font.DemiBold
                                    wrapMode: Text.Wrap
                                }
                                Repeater {
                                    model: modelData.items
                                    Row {
                                        required property var modelData
                                        width: categoryColumn.width
                                        spacing: 10
                                        Text {
                                            text: modelData.shortcut
                                            width: Math.min(175, categoryColumn.width * 0.44)
                                            font.family: "monospace"
                                            font.pixelSize: 12
                                            font.weight: Font.DemiBold
                                            color: "#F5D18A"
                                            elide: Text.ElideRight
                                        }
                                        Text {
                                            width: categoryColumn.width - Math.min(175, categoryColumn.width * 0.44) - 10
                                            text: modelData.action
                                            font.pixelSize: 13
                                            color: "#E4EAF4"
                                            wrapMode: Text.Wrap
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
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: 30
                spacing: 8
                Rectangle { width: parent.width; height: 1; color: "#3C4655" }
                Text {
                    width: parent.width
                    text: root.hasAppShortcuts ? "Application shortcuts: curated entries" : "Application-specific shortcuts not catalogued yet; showing registered desktop shortcuts"
                    font.pixelSize: 13
                    color: "#B3C0CF"
                    wrapMode: Text.Wrap
                }
                Text {
                    width: parent.width
                    text: root.notice
                    font.pixelSize: 11
                    color: "#7A899D"
                    wrapMode: Text.Wrap
                }
            }
        }
    }
}
