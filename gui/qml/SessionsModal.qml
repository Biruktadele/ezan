import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Popup {
    id: root
    modal: true
    focus: true
    anchors.centerIn: Overlay.overlay
    width: Math.min(720, parent ? parent.width * 0.85 : 700)
    height: Math.min(540, parent ? parent.height * 0.82 : 520)
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    property var bridge: null
    property int currentTab: 0
    property int selectedSessionIdx: -1
    property int selectedEpisodeIdx: -1

    background: Rectangle {
        color: "#081121"
        border.color: "#00F0FF"
        border.width: 1.4
        radius: 10
    }

    onOpened: {
        if (bridge) bridge.refresh_sessions_and_episodes();
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 12

        RowLayout {
            Layout.fillWidth: true
            Text {
                text: "MEMORY CORE // CHECKPOINTS & EPISODES"
                color: "#00F0FF"
                font.family: "JetBrains Mono"
                font.pixelSize: 13
                font.bold: true
                font.letterSpacing: 1.5
                Layout.fillWidth: true
            }
            Button {
                text: "✕ Close"
                onClicked: root.close()
                background: Rectangle {
                    color: "#112038"
                    border.color: "#1C3554"
                    radius: 6
                }
                contentItem: Text {
                    text: parent.text
                    color: "#E2E8F0"
                    font.family: "JetBrains Mono"
                    font.pixelSize: 11
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
            }
        }

        // Tab Switcher
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Repeater {
                model: ["Conversation Checkpoints", "Episodic Memory"]
                Button {
                    text: modelData
                    Layout.fillWidth: true
                    onClicked: root.currentTab = index
                    background: Rectangle {
                        color: root.currentTab === index ? "#0F2942" : "#0B1628"
                        border.color: root.currentTab === index ? "#00F0FF" : "#1C2E4A"
                        radius: 6
                    }
                    contentItem: Text {
                        text: parent.text
                        color: root.currentTab === index ? "#00F0FF" : "#94A3B8"
                        font.family: "JetBrains Mono"
                        font.pixelSize: 11
                        font.bold: true
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                }
            }
        }

        // Tab 0: Sessions
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: root.currentTab === 0
            spacing: 8

            ListView {
                id: sessListView
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 6
                model: root.bridge ? root.bridge.sessionsModel : null

                delegate: Rectangle {
                    width: sessListView.width
                    height: 54
                    radius: 6
                    color: root.selectedSessionIdx === index ? "#132B47" : "#0C182B"
                    border.color: isActive ? "#00FFA3" : (root.selectedSessionIdx === index ? "#00F0FF" : "#1B2E4B")

                    MouseArea {
                        anchors.fill: parent
                        onClicked: root.selectedSessionIdx = index
                    }

                    Column {
                        anchors.fill: parent
                        anchors.margins: 8
                        spacing: 2
                        Text {
                            text: itemTitle + (isActive ? "  [ACTIVE]" : "")
                            color: isActive ? "#00FFA3" : "#F8FAFC"
                            font.family: "JetBrains Mono"
                            font.pixelSize: 12
                            font.bold: true
                            elide: Text.ElideRight
                            width: parent.width
                        }
                        Text {
                            text: itemSubtitle
                            color: "#94A3B8"
                            font.family: "JetBrains Mono"
                            font.pixelSize: 10
                            elide: Text.ElideRight
                            width: parent.width
                        }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Button {
                    text: "▶ Resume Selected"
                    Layout.fillWidth: true
                    onClicked: {
                        if (!root.bridge || root.selectedSessionIdx < 0) return;
                        var item = sessListView.itemAtIndex(root.selectedSessionIdx);
                        var idx = root.bridge.sessionsModel.index(root.selectedSessionIdx, 0);
                        var sid = root.bridge.sessionsModel.data(idx, 257); // IdRole = UserRole + 1 = 257
                        if (sid) {
                            root.bridge.resume_session(sid);
                            root.close();
                        }
                    }
                    background: Rectangle { color: "#005580"; border.color: "#00F0FF"; radius: 6 }
                    contentItem: Text {
                        text: parent.text; color: "#FFFFFF"; font.family: "JetBrains Mono"; font.pixelSize: 11; font.bold: true
                        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                    }
                }
                Button {
                    text: "🗑️ Delete Selected"
                    onClicked: {
                        if (!root.bridge || root.selectedSessionIdx < 0) return;
                        var idx = root.bridge.sessionsModel.index(root.selectedSessionIdx, 0);
                        var sid = root.bridge.sessionsModel.data(idx, 257);
                        if (sid) {
                            root.bridge.delete_session(sid);
                            root.selectedSessionIdx = -1;
                        }
                    }
                    background: Rectangle { color: "#4C0A18"; border.color: "#FF3366"; radius: 6 }
                    contentItem: Text {
                        text: parent.text; color: "#FFFFFF"; font.family: "JetBrains Mono"; font.pixelSize: 11; font.bold: true
                        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                    }
                }
            }
        }

        // Tab 1: Episodic Memory
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: root.currentTab === 1
            spacing: 8

            ListView {
                id: epListView
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 6
                model: root.bridge ? root.bridge.episodesModel : null

                delegate: Rectangle {
                    width: epListView.width
                    height: 52
                    radius: 6
                    color: root.selectedEpisodeIdx === index ? "#1B1638" : "#0C182B"
                    border.color: root.selectedEpisodeIdx === index ? "#A78BFA" : "#1B2E4B"

                    MouseArea {
                        anchors.fill: parent
                        onClicked: root.selectedEpisodeIdx = index
                    }

                    Column {
                        anchors.fill: parent
                        anchors.margins: 8
                        spacing: 2
                        Text {
                            text: itemTitle
                            color: "#E2E8F0"
                            font.family: "JetBrains Mono"
                            font.pixelSize: 11
                            elide: Text.ElideRight
                            width: parent.width
                        }
                        Text {
                            text: itemSubtitle
                            color: "#94A3B8"
                            font.family: "JetBrains Mono"
                            font.pixelSize: 9
                            elide: Text.ElideRight
                            width: parent.width
                        }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                TextField {
                    id: epInput
                    Layout.fillWidth: true
                    placeholderText: "Remember a fact or preference..."
                    color: "#FFFFFF"
                    placeholderTextColor: "#64748B"
                    font.family: "JetBrains Mono"
                    font.pixelSize: 11
                    background: Rectangle { color: "#091324"; border.color: "#1C3554"; radius: 6 }
                    onAccepted: {
                        if (root.bridge && text.trim() !== "") {
                            root.bridge.add_episode(text);
                            text = "";
                        }
                    }
                }
                Button {
                    text: "+ Remember"
                    onClicked: {
                        if (root.bridge && epInput.text.trim() !== "") {
                            root.bridge.add_episode(epInput.text);
                            epInput.text = "";
                        }
                    }
                    background: Rectangle { color: "#005580"; border.color: "#00F0FF"; radius: 6 }
                    contentItem: Text {
                        text: parent.text; color: "#FFFFFF"; font.family: "JetBrains Mono"; font.pixelSize: 11; font.bold: true
                        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                    }
                }
                Button {
                    text: "🗑️ Forget"
                    onClicked: {
                        if (!root.bridge || root.selectedEpisodeIdx < 0) return;
                        var idx = root.bridge.episodesModel.index(root.selectedEpisodeIdx, 0);
                        var eid = root.bridge.episodesModel.data(idx, 257);
                        if (eid) {
                            root.bridge.forget_episode(eid);
                            root.selectedEpisodeIdx = -1;
                        }
                    }
                    background: Rectangle { color: "#1E293B"; border.color: "#475569"; radius: 6 }
                    contentItem: Text {
                        text: parent.text; color: "#E2E8F0"; font.family: "JetBrains Mono"; font.pixelSize: 11
                        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                    }
                }
            }
        }
    }
}
