import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Shapes

ApplicationWindow {
    id: win
    visible: true
    width: 1380
    height: 860
    minimumWidth: 1180
    minimumHeight: 760
    color: "#040811"
    title: "EZAN — Holographic Neural Cockpit (Qt Quick · RTX 4070)"

    property bool consoleExpanded: false
    property var commandHistory: []
    property int historyCursor: -1

    onClosing: function(close) {
        if (jarvisBridge) jarvisBridge.shutdown();
    }

    // Global Keyboard Shortcuts
    Shortcut { sequence: "Escape"; onActivated: jarvisBridge.stop_voice() }
    Shortcut { sequence: "F2"; onActivated: jarvisBridge.trigger_mic() }
    Shortcut { sequence: "F3"; onActivated: jarvisBridge.toggle_ambient() }

    // Subtle Sci-Fi Grid + Radial Vignette Backdrop
    Canvas {
        id: backdropCanvas
        anchors.fill: parent
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onPaint: {
            var ctx = getContext("2d");
            var w = width;
            var h = height;
            ctx.clearRect(0, 0, w, h);

            var bg = ctx.createRadialGradient(w * 0.5, h * 0.38, 40, w * 0.5, h * 0.45, Math.max(w, h) * 0.72);
            bg.addColorStop(0.0, "#0A1B33");
            bg.addColorStop(0.55, "#050B16");
            bg.addColorStop(1.0, "#02050B");
            ctx.fillStyle = bg;
            ctx.fillRect(0, 0, w, h);

            ctx.strokeStyle = "rgba(0, 229, 255, 0.045)";
            ctx.lineWidth = 1;
            var step = 44;
            for (var x = 0; x < w; x += step) {
                ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
            }
            for (var y = 0; y < h; y += step) {
                ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
            }
        }
    }

    SessionsModal {
        id: sessionsModal
        bridge: jarvisBridge
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 14
        spacing: 10

        // ============================================================
        // TOP HUD CONTROL BAR
        // ============================================================
        Rectangle {
            Layout.fillWidth: true
            height: 46
            color: "#B807101F"
            border.color: "#1B3452"
            border.width: 1
            radius: 10

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 14
                anchors.rightMargin: 12
                spacing: 10

                Rectangle {
                    width: 8; height: 8; radius: 4
                    color: "#00FFA3"
                }

                Text {
                    text: "EZAN // MARK-VII"
                    color: "#00F0FF"
                    font.family: "JetBrains Mono"
                    font.pixelSize: 14
                    font.bold: true
                    font.letterSpacing: 2.2
                }

                Text {
                    text: "QTQUICK HUD · WAYLAND · CUDA"
                    color: "#64748B"
                    font.family: "JetBrains Mono"
                    font.pixelSize: 10
                    font.letterSpacing: 1.2
                }

                // Presence Badge
                Rectangle {
                    height: 24
                    radius: 6
                    color: "#0C182A"
                    border.color: jarvisBridge.presenceState === "IN-VIEW" ? "#00FFA3" : "#1E304A"
                    implicitWidth: presLbl.implicitWidth + 16
                    Text {
                        id: presLbl
                        anchors.centerIn: parent
                        text: "● BIRUK: " + jarvisBridge.presenceState
                        color: jarvisBridge.presenceState === "IN-VIEW" ? "#00FFA3" : "#94A3B8"
                        font.family: "JetBrains Mono"
                        font.pixelSize: 10
                        font.bold: true
                    }
                }

                Item { Layout.fillWidth: true }

                // Tool Status Indicator
                Text {
                    visible: jarvisBridge.toolStatus !== ""
                    text: jarvisBridge.toolStatus
                    color: "#FFB800"
                    font.family: "JetBrains Mono"
                    font.pixelSize: 10
                    font.bold: true
                    elide: Text.ElideRight
                    Layout.maximumWidth: 240
                }

                // Control Buttons
                HudButton {
                    text: jarvisBridge.ambientActive ? "🤖 Ambient: ON" : "🤖 Ambient: OFF"
                    accent: jarvisBridge.ambientActive ? "#00FFA3" : "#334155"
                    textColor: jarvisBridge.ambientActive ? "#00FFA3" : "#CBD5E1"
                    onClicked: jarvisBridge.toggle_ambient()
                }
                HudButton {
                    text: "🛑 Stop"
                    enabled: jarvisBridge.isBusy || jarvisBridge.coreState === "SPEAKING"
                    accent: enabled ? "#FF3366" : "#253042"
                    fillCol: enabled ? "#4A0A1A" : "#0A1220"
                    textColor: enabled ? "#FFFFFF" : "#64748B"
                    onClicked: jarvisBridge.stop_voice()
                }
                HudButton {
                    text: jarvisBridge.voiceEnabled ? "🔊 Voice ON" : "🔇 Muted"
                    accent: jarvisBridge.voiceEnabled ? "#00F0FF" : "#FF3366"
                    textColor: jarvisBridge.voiceEnabled ? "#E2F6FF" : "#FF809E"
                    onClicked: jarvisBridge.toggle_voice()
                }
                HudButton {
                    text: "🗜️ Compact"
                    onClicked: jarvisBridge.compact_now()
                }
                HudButton {
                    text: "🗂️ Sessions"
                    onClicked: sessionsModal.open()
                }
                HudButton {
                    text: "🆕 New"
                    onClicked: jarvisBridge.new_session()
                }
            }
        }

        // ============================================================
        // 3-COLUMN HOLOGRAPHIC COCKPIT
        // ============================================================
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 12

            // --------------------------------------------------------
            // LEFT COLUMN: VISION · WAVEFORM · COMMANDS
            // --------------------------------------------------------
            ColumnLayout {
                Layout.preferredWidth: 315
                Layout.minimumWidth: 270
                Layout.fillHeight: true
                spacing: 10

                // 1. Visual Perception Camera Card
                ChamferPanel {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 235
                    title: "VISUAL PERCEPTION"
                    badgeText: jarvisBridge.cameraFps
                    badgeColor: jarvisBridge.cameraActive ? "#00FFA3" : "#94A3B8"

                    ColumnLayout {
                        anchors.fill: parent
                        spacing: 6

                        Rectangle {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            color: "#03070E"
                            border.color: "#16304D"
                            radius: 6
                            clip: true

                            Image {
                                anchors.fill: parent
                                source: "image://camera/" + jarvisBridge.cameraFrameSeq
                                cache: false
                                fillMode: Image.PreserveAspectCrop
                                visible: jarvisBridge.cameraActive
                            }

                            Text {
                                anchors.centerIn: parent
                                visible: !jarvisBridge.cameraActive
                                text: "OPTICAL SENSORS STANDBY"
                                color: "#64748B"
                                font.family: "JetBrains Mono"
                                font.pixelSize: 11
                            }

                            Rectangle {
                                anchors.left: parent.left
                                anchors.bottom: parent.bottom
                                anchors.margins: 6
                                color: "#B0050C18"
                                radius: 4
                                implicitWidth: camStLbl.implicitWidth + 10
                                implicitHeight: 18
                                Text {
                                    id: camStLbl
                                    anchors.centerIn: parent
                                    text: jarvisBridge.cameraStatus
                                    color: "#00F0FF"
                                    font.family: "JetBrains Mono"
                                    font.pixelSize: 9
                                }
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            HudButton {
                                Layout.fillWidth: true
                                text: jarvisBridge.cameraActive ? "⏸ Pause" : "▶ Start"
                                onClicked: jarvisBridge.toggle_camera()
                            }
                            HudButton {
                                text: jarvisBridge.cameraMirror ? "🔄 Mirror" : "Normal"
                                onClicked: jarvisBridge.toggle_mirror()
                            }
                            HudButton {
                                text: "📸 Snap"
                                onClicked: jarvisBridge.capture_snapshot()
                            }
                        }
                    }
                }

                // 2. Listening / Acoustic Spectrum Panel
                ChamferPanel {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 112
                    title: jarvisBridge.coreState === "LISTENING" ? "LISTENING..." : (jarvisBridge.coreState === "SPEAKING" ? "VOCALIZING..." : "ACOUSTIC SPECTRUM")
                    badgeText: jarvisBridge.coreState
                    badgeColor: jarvisBridge.coreState === "LISTENING" ? "#00FFA3" : (jarvisBridge.coreState === "THINKING" ? "#FFB800" : "#00F0FF")

                    WaveformBar {
                        anchors.fill: parent
                        coreState: jarvisBridge.coreState
                    }
                }

                // 3. Commands Deck
                ChamferPanel {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    title: "COMMANDS"
                    badgeText: "STAGE 2"
                    badgeColor: "#00FFA3"

                    ListView {
                        anchors.fill: parent
                        clip: true
                        spacing: 6
                        model: [
                            { icon: "⚡", label: "GPU TELEMETRY", cmd: "Inspect GPU status, temperature, and VRAM" },
                            { icon: "🌐", label: "SEARCH WEB", cmd: "Search the web for Arch Linux Hyprland IPC documentation" },
                            { icon: "🔍", label: "REVIEW CODE", cmd: "Review the code in core/dev_skills.py" },
                            { icon: "📝", label: "GIT COMMIT PREVIEW", cmd: "Preview a git commit message for /home/biruk/dev/astu_connect" },
                            { icon: "📦", label: "REPO HEALTH SKILL", cmd: "Run the repo_health custom skill" },
                            { icon: "👁️", label: "SCREEN SCAN", cmd: "Inspect what is visible on my screen" },
                            { icon: "🖥️", label: "OPEN WINDOWS", cmd: "List open windows and applications on my desktop" },
                            { icon: "🧠", label: "REMEMBER FACE", cmd: "Remember my face as Biruk, Commander" },
                            { icon: "🎮", label: "CYBERPONG AI", action: "pong" }
                        ]

                        delegate: Rectangle {
                            width: ListView.view.width
                            height: 33
                            radius: 6
                            color: cmdMouse.containsMouse ? "#122947" : "#0B1628"
                            border.color: cmdMouse.containsMouse ? "#00F0FF" : "#182B45"

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 10
                                anchors.rightMargin: 10
                                spacing: 10
                                Text { text: modelData.icon; font.pixelSize: 13 }
                                Text {
                                    text: modelData.label
                                    color: cmdMouse.containsMouse ? "#00F0FF" : "#DCEAF7"
                                    font.family: "JetBrains Mono"
                                    font.pixelSize: 11
                                    font.bold: true
                                    font.letterSpacing: 1.0
                                    Layout.fillWidth: true
                                }
                                Text {
                                    text: "›"
                                    color: "#00F0FF"
                                    font.pixelSize: 14
                                    opacity: cmdMouse.containsMouse ? 1.0 : 0.4
                                }
                            }

                            MouseArea {
                                id: cmdMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    if (modelData.action === "pong") {
                                        jarvisBridge.launch_cyberpong();
                                    } else {
                                        jarvisBridge.submit_query(modelData.cmd);
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // --------------------------------------------------------
            // CENTER COLUMN: HERO NEURAL CORE · CHAT · FLOATING PILL
            // --------------------------------------------------------
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 10

                // Hero Holographic Core
                NeuralCore {
                    Layout.fillWidth: true
                    Layout.preferredHeight: win.consoleExpanded ? 135 : 275
                    coreState: jarvisBridge.coreState
                    gazeX: jarvisBridge.gazeX
                    gazeY: jarvisBridge.gazeY

                    Behavior on Layout.preferredHeight {
                        NumberAnimation { duration: 220; easing.type: Easing.OutCubic }
                    }
                }

                // Translucent Holographic Chat Console
                ChamferPanel {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    title: "TACTICAL NEURAL CONSOLE"
                    badgeText: win.consoleExpanded ? "EXPANDED" : "LIVE STREAM"
                    accentColor: "#00D4FF"

                    ColumnLayout {
                        anchors.fill: parent
                        spacing: 6

                        RowLayout {
                            Layout.fillWidth: true
                            Item { Layout.fillWidth: true }
                            HudButton {
                                text: win.consoleExpanded ? "⤡ Show Core" : "⤢ Expand Chat"
                                onClicked: win.consoleExpanded = !win.consoleExpanded
                            }
                        }

                        ListView {
                            id: chatList
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            spacing: 8
                            model: jarvisBridge.chatModel

                            onCountChanged: Qt.callLater(positionViewAtEnd)

                            delegate: Item {
                                width: chatList.width
                                height: msgContainer.implicitHeight + 4

                                Column {
                                    id: msgContainer
                                    width: parent.width

                                    // Center System Notice
                                    Rectangle {
                                        visible: msgRole === "system" || msgRole === "badge"
                                        anchors.horizontalCenter: parent.horizontalCenter
                                        color: msgRole === "badge" ? "#111D36" : "transparent"
                                        border.color: msgRole === "badge" ? "#1E3A5F" : "transparent"
                                        radius: 6
                                        implicitWidth: Math.min(parent.width * 0.92, sysTxt.implicitWidth + 20)
                                        implicitHeight: sysTxt.implicitHeight + 10

                                        Text {
                                            id: sysTxt
                                            anchors.centerIn: parent
                                            width: Math.min(msgContainer.width * 0.88, implicitWidth)
                                            text: msgText
                                            color: msgRole === "badge" ? "#38BDF8" : "#7C8EA6"
                                            font.family: "JetBrains Mono"
                                            font.pixelSize: 10
                                            wrapMode: Text.Wrap
                                            horizontalAlignment: Text.AlignHCenter
                                        }
                                    }

                                    // Tool Invocation Pill
                                    Rectangle {
                                        visible: msgRole === "tool"
                                        color: "#1B1506"
                                        border.color: "#7C5E10"
                                        radius: 6
                                        implicitWidth: Math.min(parent.width * 0.94, toolTxt.implicitWidth + 20)
                                        implicitHeight: toolTxt.implicitHeight + 10

                                        Text {
                                            id: toolTxt
                                            anchors.centerIn: parent
                                            width: Math.min(msgContainer.width * 0.88, implicitWidth)
                                            text: "⚡ " + sender + "  " + msgText
                                            color: "#FBBF24"
                                            font.family: "JetBrains Mono"
                                            font.pixelSize: 10
                                            wrapMode: Text.Wrap
                                        }
                                    }

                                    // User / Assistant / Robot Bubble
                                    Rectangle {
                                        visible: msgRole === "user" || msgRole === "assistant" || msgRole === "streaming" || msgRole === "robot"
                                        anchors.right: msgRole === "user" ? parent.right : undefined
                                        anchors.left: msgRole !== "user" ? parent.left : undefined
                                        width: Math.min(parent.width * 0.86, Math.max(220, bubbleCol.implicitWidth + 26))
                                        implicitHeight: bubbleCol.implicitHeight + 18
                                        radius: 10
                                        color: msgRole === "user" ? "#12223C" : "#0A1426"
                                        border.color: msgRole === "user" ? "#00FFA3" : (msgRole === "robot" ? "#9D8CFF" : "#00C8FF")
                                        border.width: 1

                                        Column {
                                            id: bubbleCol
                                            anchors.fill: parent
                                            anchors.margins: 10
                                            spacing: 4

                                            RowLayout {
                                                width: parent.width
                                                Text {
                                                    text: sender
                                                    color: msgRole === "user" ? "#00FFA3" : (msgRole === "robot" ? "#A78BFA" : "#00F0FF")
                                                    font.family: "JetBrains Mono"
                                                    font.pixelSize: 9
                                                    font.bold: true
                                                    font.letterSpacing: 1.2
                                                    Layout.fillWidth: true
                                                }
                                                Text {
                                                    text: msgTime
                                                    color: "#64748B"
                                                    font.family: "JetBrains Mono"
                                                    font.pixelSize: 9
                                                }
                                            }

                                            TextEdit {
                                                width: parent.width
                                                text: msgText
                                                readOnly: true
                                                selectByMouse: true
                                                wrapMode: Text.Wrap
                                                color: "#F1F5F9"
                                                font.family: "JetBrains Mono"
                                                font.pixelSize: 12
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // Glowing Floating Prompt Pill (matching reference bottom bar)
                Rectangle {
                    Layout.fillWidth: true
                    height: 54
                    radius: 27
                    color: "#D9081326"
                    border.color: promptInput.activeFocus ? "#00F0FF" : "#1D4A6E"
                    border.width: 1.6

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 8
                        anchors.rightMargin: 8
                        spacing: 10

                        // Circular Glowing Mic Button
                        Rectangle {
                            width: 40; height: 40; radius: 20
                            color: jarvisBridge.coreState === "LISTENING" ? "#006644" : "#0A2A4A"
                            border.color: jarvisBridge.coreState === "LISTENING" ? "#00FFA3" : "#00F0FF"
                            border.width: 1.5
                            Text {
                                anchors.centerIn: parent
                                text: "🎙️"
                                font.pixelSize: 16
                            }
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: jarvisBridge.trigger_mic()
                            }
                        }

                        TextField {
                            id: promptInput
                            Layout.fillWidth: true
                            enabled: !jarvisBridge.isBusy
                            placeholderText: "How can I help you, Sir? (Enter to transmit · Up/Down history · F2 Talk · Esc Stop)"
                            placeholderTextColor: "#64748B"
                            color: "#F8FAFC"
                            font.family: "JetBrains Mono"
                            font.pixelSize: 13
                            background: Item {}

                            onAccepted: {
                                var txt = text.trim();
                                if (txt !== "" && !jarvisBridge.isBusy) {
                                    win.commandHistory.push(txt);
                                    win.historyCursor = win.commandHistory.length;
                                    text = "";
                                    jarvisBridge.submit_query(txt);
                                }
                            }

                            Keys.onUpPressed: {
                                if (win.commandHistory.length > 0 && win.historyCursor > 0) {
                                    win.historyCursor -= 1;
                                    text = win.commandHistory[win.historyCursor];
                                }
                            }
                            Keys.onDownPressed: {
                                if (win.commandHistory.length > 0 && win.historyCursor < win.commandHistory.length - 1) {
                                    win.historyCursor += 1;
                                    text = win.commandHistory[win.historyCursor];
                                } else {
                                    win.historyCursor = win.commandHistory.length;
                                    text = "";
                                }
                            }
                        }

                        Button {
                            text: "Transmit ➔"
                            enabled: !jarvisBridge.isBusy
                            onClicked: promptInput.accepted()
                            implicitHeight: 36
                            implicitWidth: 112
                            background: Rectangle {
                                radius: 18
                                gradient: Gradient {
                                    orientation: Gradient.Horizontal
                                    GradientStop { position: 0.0; color: "#00598C" }
                                    GradientStop { position: 1.0; color: "#0088FF" }
                                }
                                border.color: "#00F0FF"
                            }
                            contentItem: Text {
                                text: parent.text
                                color: "#FFFFFF"
                                font.family: "JetBrains Mono"
                                font.pixelSize: 11
                                font.bold: true
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                            }
                        }
                    }
                }
            }

            // --------------------------------------------------------
            // RIGHT COLUMN: PIPELINE · SYSTEM STATUS · TODAY
            // --------------------------------------------------------
            ColumnLayout {
                Layout.preferredWidth: 300
                Layout.minimumWidth: 260
                Layout.fillHeight: true
                spacing: 10

                // 1. Cognitive Pipeline Ring + Stages
                ChamferPanel {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 180
                    title: "COGNITIVE PIPELINE"
                    badgeText: jarvisBridge.llmModel
                    badgeColor: "#FFB800"

                    RowLayout {
                        anchors.fill: parent
                        spacing: 10

                        // Rotating Mini Holographic Globe Ring
                        Canvas {
                            id: miniGlobe
                            Layout.preferredWidth: 104
                            Layout.preferredHeight: 104
                            property real rot: 0
                            Timer {
                                interval: 32; running: true; repeat: true
                                onTriggered: { miniGlobe.rot += 0.04; miniGlobe.requestPaint(); }
                            }
                            onPaint: {
                                var ctx = getContext("2d");
                                var w = width, h = height, cx = w/2, cy = h/2, r = 40;
                                ctx.clearRect(0, 0, w, h);
                                ctx.save();
                                ctx.translate(cx, cy);
                                ctx.rotate(miniGlobe.rot);
                                ctx.strokeStyle = "rgba(0, 240, 255, 0.75)";
                                ctx.lineWidth = 2;
                                ctx.beginPath(); ctx.arc(0, 0, r, 0.2, 2.5); ctx.stroke();
                                ctx.beginPath(); ctx.arc(0, 0, r, 3.3, 5.7); ctx.stroke();
                                ctx.rotate(-miniGlobe.rot * 2.1);
                                ctx.strokeStyle = "rgba(0, 255, 163, 0.65)";
                                ctx.lineWidth = 1.4;
                                ctx.beginPath(); ctx.arc(0, 0, r * 0.72, 0, Math.PI * 1.4); ctx.stroke();
                                ctx.restore();

                                var g = ctx.createRadialGradient(cx, cy, 2, cx, cy, r * 0.55);
                                g.addColorStop(0, "rgba(0, 240, 255, 0.7)");
                                g.addColorStop(1, "rgba(0, 80, 180, 0.05)");
                                ctx.fillStyle = g;
                                ctx.beginPath(); ctx.arc(cx, cy, r * 0.55, 0, Math.PI * 2); ctx.fill();
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            Repeater {
                                model: [
                                    { name: "ANALYZING", activeWhen: "THINKING" },
                                    { name: "PROCESSING", activeWhen: "THINKING" },
                                    { name: "LEARNING", activeWhen: "LISTENING" },
                                    { name: "ADAPTING", activeWhen: "SPEAKING" },
                                    { name: "READY", activeWhen: "IDLE" }
                                ]
                                delegate: RowLayout {
                                    spacing: 8
                                    property bool lit: jarvisBridge.coreState === modelData.activeWhen
                                    Rectangle {
                                        width: 10; height: 10; radius: 5
                                        color: lit ? "#00F0FF" : "transparent"
                                        border.color: lit ? "#00F0FF" : "#2D4B6E"
                                        border.width: 1.4
                                    }
                                    Text {
                                        text: modelData.name
                                        color: lit ? "#FFFFFF" : "#64748B"
                                        font.family: "JetBrains Mono"
                                        font.pixelSize: 10
                                        font.bold: lit
                                        font.letterSpacing: 1.2
                                    }
                                }
                            }
                        }
                    }
                }

                // 2. System Status Progress Bars
                ChamferPanel {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    title: "SYSTEM STATUS"
                    badgeText: jarvisBridge.gpuTemp + "°C"
                    badgeColor: jarvisBridge.gpuTemp >= 78 ? "#FF3366" : "#00FFA3"

                    ColumnLayout {
                        anchors.fill: parent
                        spacing: 12

                        TelemetryBar {
                            label: "RTX 4070 VRAM"
                            percent: jarvisBridge.gpuPercent
                            valueText: jarvisBridge.gpuVramText
                            barColor: "#00F0FF"
                        }
                        TelemetryBar {
                            label: "SYSTEM RAM"
                            percent: jarvisBridge.ramPercent
                            valueText: jarvisBridge.ramText
                            barColor: "#00FFA3"
                        }
                        TelemetryBar {
                            label: "STORAGE"
                            percent: jarvisBridge.diskPercent
                            valueText: jarvisBridge.diskText
                            barColor: "#38BDF8"
                        }
                        TelemetryBar {
                            label: "CTX BUDGET"
                            percent: jarvisBridge.contextPercent
                            valueText: jarvisBridge.contextText
                            barColor: jarvisBridge.contextPercent >= 75 ? "#FFB800" : "#A78BFA"
                        }

                        Item { Layout.fillHeight: true }
                    }
                }

                // 3. Today / Clock / Session Info
                ChamferPanel {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 150
                    title: "TODAY"

                    ColumnLayout {
                        anchors.fill: parent
                        spacing: 6

                        Text {
                            text: "📅  " + jarvisBridge.dateStr
                            color: "#CBD5E1"
                            font.family: "JetBrains Mono"
                            font.pixelSize: 11
                        }
                        Text {
                            text: "🕒  " + jarvisBridge.timeStr
                            color: "#00F0FF"
                            font.family: "JetBrains Mono"
                            font.pixelSize: 15
                            font.bold: true
                        }
                        Text {
                            text: "📍  Arch Linux · Hyprland Wayland"
                            color: "#94A3B8"
                            font.family: "JetBrains Mono"
                            font.pixelSize: 10
                        }
                        Text {
                            text: "🗂️  " + jarvisBridge.sessionInfo
                            color: "#00FFA3"
                            font.family: "JetBrains Mono"
                            font.pixelSize: 10
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                    }
                }
            }
        }
    }

    // Reusable Inline Components
    component HudButton: Button {
        property color accent: "#1F3A5A"
        property color fillCol: "#0C182B"
        property color textColor: "#E2E8F0"
        implicitHeight: 28
        leftPadding: 10
        rightPadding: 10
        background: Rectangle {
            color: parent.hovered ? "#152B48" : parent.fillCol
            border.color: parent.hovered ? "#00F0FF" : parent.accent
            border.width: 1
            radius: 6
        }
        contentItem: Text {
            text: parent.text
            color: parent.textColor
            font.family: "JetBrains Mono"
            font.pixelSize: 10
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
    }

    component TelemetryBar: ColumnLayout {
        property string label: ""
        property real percent: 0
        property string valueText: ""
        property color barColor: "#00F0FF"
        Layout.fillWidth: true
        spacing: 4

        RowLayout {
            Layout.fillWidth: true
            Text {
                text: label
                color: "#CBD5E1"
                font.family: "JetBrains Mono"
                font.pixelSize: 10
                font.bold: true
                Layout.fillWidth: true
            }
            Text {
                text: valueText
                color: barColor
                font.family: "JetBrains Mono"
                font.pixelSize: 10
            }
        }

        Rectangle {
            Layout.fillWidth: true
            height: 8
            radius: 4
            color: "#0B1628"
            border.color: "#172A45"
            clip: true

            Rectangle {
                height: parent.height
                width: Math.max(4, parent.width * Math.min(100, Math.max(0, percent)) / 100.0)
                radius: 4
                color: barColor
                Behavior on width { NumberAnimation { duration: 300 } }
            }
        }
    }
}
