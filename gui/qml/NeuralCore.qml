import QtQuick
import QtQuick.Shapes

Item {
    id: root
    property string coreState: "IDLE"
    property real gazeX: 0.5
    property real gazeY: 0.5

    property real phase: 0.0
    property real smoothGazeX: 0.5
    property real smoothGazeY: 0.5

    property color stateColor: {
        if (coreState === "LISTENING") return "#00FFA3";
        if (coreState === "THINKING") return "#FFB800";
        if (coreState === "SPEAKING") return "#33F6FF";
        if (coreState === "STOPPED") return "#FF3366";
        return "#00E5FF";
    }

    Behavior on stateColor {
        ColorAnimation { duration: 220 }
    }

    Timer {
        interval: 16
        running: true
        repeat: true
        onTriggered: {
            var speed = (root.coreState === "SPEAKING" || root.coreState === "THINKING") ? 0.055 : 0.022;
            root.phase += speed;
            root.smoothGazeX += (root.gazeX - root.smoothGazeX) * 0.14;
            root.smoothGazeY += (root.gazeY - root.smoothGazeY) * 0.14;
            holoCanvas.requestPaint();
        }
    }

    Canvas {
        id: holoCanvas
        anchors.fill: parent

        onPaint: {
            var ctx = getContext("2d");
            var w = width;
            var h = height;
            ctx.clearRect(0, 0, w, h);

            var cx = w * 0.5;
            var cy = h * 0.45;
            var R = Math.min(w, h) * 0.40;
            var col = root.stateColor;
            var pulse = 0.5 + 0.5 * Math.sin(root.phase * 2.2);

            var gx = (root.smoothGazeX - 0.5) * 14;
            var gy = (root.smoothGazeY - 0.5) * 10;

            // 1. Deep radial holographic aura
            var aura = ctx.createRadialGradient(cx, cy, R * 0.1, cx, cy, R * 1.25);
            aura.addColorStop(0.0, Qt.rgba(col.r, col.g, col.b, 0.24 + 0.10 * pulse));
            aura.addColorStop(0.55, Qt.rgba(0.0, 0.45, 0.95, 0.10));
            aura.addColorStop(1.0, Qt.rgba(0.0, 0.0, 0.0, 0.0));
            ctx.fillStyle = aura;
            ctx.beginPath();
            ctx.arc(cx, cy, R * 1.25, 0, Math.PI * 2);
            ctx.fill();

            // 2. Outer rotating concentric HUD rings
            ctx.save();
            ctx.translate(cx, cy);
            ctx.rotate(root.phase * 0.35);
            ctx.strokeStyle = Qt.rgba(col.r, col.g, col.b, 0.36);
            ctx.lineWidth = 1.4;
            for (var i = 0; i < 36; i++) {
                var a = (i / 36.0) * Math.PI * 2;
                var len = (i % 3 === 0) ? 10 : 5;
                ctx.beginPath();
                ctx.moveTo(Math.cos(a) * (R * 0.96), Math.sin(a) * (R * 0.96));
                ctx.lineTo(Math.cos(a) * (R * 0.96 + len), Math.sin(a) * (R * 0.96 + len));
                ctx.stroke();
            }
            ctx.restore();

            // Counter-rotating segmented tech arcs
            ctx.save();
            ctx.translate(cx, cy);
            ctx.rotate(-root.phase * 0.65);
            ctx.strokeStyle = Qt.rgba(col.r, col.g, col.b, 0.72);
            ctx.lineWidth = 2.4;
            for (var s = 0; s < 4; s++) {
                var sa = s * Math.PI * 0.5 + 0.15;
                ctx.beginPath();
                ctx.arc(0, 0, R * 0.84, sa, sa + 1.05);
                ctx.stroke();
            }
            ctx.restore();

            // Inner dashed orbit
            ctx.save();
            ctx.translate(cx, cy);
            ctx.rotate(root.phase * 0.9);
            ctx.strokeStyle = Qt.rgba(col.r, col.g, col.b, 0.45);
            ctx.lineWidth = 1.2;
            ctx.setLineDash([6, 8]);
            ctx.beginPath();
            ctx.arc(0, 0, R * 0.71, 0, Math.PI * 2);
            ctx.stroke();
            ctx.setLineDash([]);
            ctx.restore();

            // 3. Stylized Iron Man / JARVIS Holographic Helmet Silhouette
            var hx = cx + gx * 0.45;
            var hy = cy - R * 0.10 + gy * 0.45;
            var hw = R * 0.38;
            var hh = R * 0.50;

            // Helmet outer metallic armor shell
            var shellGrad = ctx.createLinearGradient(hx - hw, hy - hh, hx + hw, hy + hh);
            shellGrad.addColorStop(0.0, "#192A45");
            shellGrad.addColorStop(0.5, "#0C1526");
            shellGrad.addColorStop(1.0, "#10223C");

            ctx.fillStyle = shellGrad;
            ctx.strokeStyle = Qt.rgba(col.r, col.g, col.b, 0.85);
            ctx.lineWidth = 1.6;
            ctx.beginPath();
            ctx.moveTo(hx, hy - hh);
            ctx.bezierCurveTo(hx + hw * 0.92, hy - hh * 0.95, hx + hw, hy - hh * 0.15, hx + hw * 0.86, hy + hh * 0.35);
            ctx.lineTo(hx + hw * 0.56, hy + hh * 0.85);
            ctx.lineTo(hx + hw * 0.22, hy + hh * 1.02);
            ctx.lineTo(hx - hw * 0.22, hy + hh * 1.02);
            ctx.lineTo(hx - hw * 0.56, hy + hh * 0.85);
            ctx.lineTo(hx - hw * 0.86, hy + hh * 0.35);
            ctx.bezierCurveTo(hx - hw, hy - hh * 0.15, hx - hw * 0.92, hy - hh * 0.95, hx, hy - hh);
            ctx.closePath();
            ctx.fill();
            ctx.stroke();

            // Faceplate inner seam lines
            ctx.strokeStyle = Qt.rgba(col.r, col.g, col.b, 0.35);
            ctx.lineWidth = 1.0;
            ctx.beginPath();
            ctx.moveTo(hx - hw * 0.42, hy - hh * 0.62);
            ctx.lineTo(hx - hw * 0.28, hy - hh * 0.22);
            ctx.lineTo(hx - hw * 0.62, hy + hh * 0.22);
            ctx.moveTo(hx + hw * 0.42, hy - hh * 0.62);
            ctx.lineTo(hx + hw * 0.28, hy - hh * 0.22);
            ctx.lineTo(hx + hw * 0.62, hy + hh * 0.22);
            ctx.stroke();

            // Forehead neural node
            ctx.fillStyle = col;
            ctx.beginPath();
            ctx.arc(hx, hy - hh * 0.56, 3.8 + pulse * 1.3, 0, Math.PI * 2);
            ctx.fill();

            // Glowing Visor Eyes (track Biruk's gaze slightly!)
            var exOff = gx * 0.25;
            var eyOff = gy * 0.20;
            ctx.fillStyle = col;
            ctx.shadowColor = col;
            ctx.shadowBlur = 12;

            // Left visor eye
            ctx.beginPath();
            ctx.moveTo(hx - hw * 0.58 + exOff, hy - hh * 0.12 + eyOff);
            ctx.lineTo(hx - hw * 0.15 + exOff, hy - hh * 0.01 + eyOff);
            ctx.lineTo(hx - hw * 0.22 + exOff, hy + hh * 0.09 + eyOff);
            ctx.lineTo(hx - hw * 0.55 + exOff, hy + hh * 0.01 + eyOff);
            ctx.closePath();
            ctx.fill();

            // Right visor eye
            ctx.beginPath();
            ctx.moveTo(hx + hw * 0.58 + exOff, hy - hh * 0.12 + eyOff);
            ctx.lineTo(hx + hw * 0.15 + exOff, hy - hh * 0.01 + eyOff);
            ctx.lineTo(hx + hw * 0.22 + exOff, hy + hh * 0.09 + eyOff);
            ctx.lineTo(hx + hw * 0.55 + exOff, hy + hh * 0.01 + eyOff);
            ctx.closePath();
            ctx.fill();
            ctx.shadowBlur = 0;

            // 4. Chest Arc Reactor Core below helmet
            var ry = cy + R * 0.56;
            var rr = R * 0.20;
            var reactorGrad = ctx.createRadialGradient(cx, ry, 2, cx, ry, rr * 1.4);
            reactorGrad.addColorStop(0.0, "#FFFFFF");
            reactorGrad.addColorStop(0.35, col);
            reactorGrad.addColorStop(1.0, Qt.rgba(col.r, col.g, col.b, 0.0));
            ctx.fillStyle = reactorGrad;
            ctx.beginPath();
            ctx.arc(cx, ry, rr * 1.4, 0, Math.PI * 2);
            ctx.fill();

            ctx.strokeStyle = col;
            ctx.lineWidth = 2.0;
            ctx.beginPath();
            ctx.arc(cx, ry, rr, 0, Math.PI * 2);
            ctx.stroke();

            ctx.strokeStyle = Qt.rgba(1, 1, 1, 0.75);
            ctx.lineWidth = 1.4;
            ctx.beginPath();
            ctx.arc(cx, ry, rr * 0.52, 0, Math.PI * 2);
            ctx.stroke();
        }
    }

    // Holographic J A R V I S Nameplate
    Shape {
        id: plate
        width: 240
        height: 46
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 2

        ShapePath {
            strokeWidth: 1.5
            strokeColor: root.stateColor
            fillColor: "#D0061224"
            startX: 16; startY: 1
            PathLine { x: plate.width - 16; y: 1 }
            PathLine { x: plate.width - 1; y: plate.height - 1 }
            PathLine { x: 1; y: plate.height - 1 }
            PathLine { x: 16; y: 1 }
        }

        Column {
            anchors.centerIn: parent
            spacing: 1
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "J A R V I S"
                color: "#FFFFFF"
                font.family: "JetBrains Mono"
                font.pixelSize: 17
                font.bold: true
                font.letterSpacing: 5
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "YOUR AI ASSISTANT · " + root.coreState
                color: root.stateColor
                font.family: "JetBrains Mono"
                font.pixelSize: 9
                font.bold: true
                font.letterSpacing: 1.8
            }
        }
    }
}
