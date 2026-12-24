import QtQuick

Item {
    id: root
    property string coreState: "IDLE"
    property real phase: 0.0

    readonly property color waveColor: {
        if (coreState === "LISTENING") return "#00FFA3";
        if (coreState === "THINKING") return "#FFB800";
        if (coreState === "SPEAKING") return "#00F0FF";
        if (coreState === "STOPPED") return "#FF3366";
        return "#00B4D8";
    }

    readonly property bool isActive: coreState === "LISTENING" || coreState === "SPEAKING" || coreState === "THINKING"

    Timer {
        interval: 25
        running: true
        repeat: true
        onTriggered: {
            root.phase += root.isActive ? 0.22 : 0.06;
            waveCanvas.requestPaint();
        }
    }

    Canvas {
        id: waveCanvas
        anchors.fill: parent

        onPaint: {
            var ctx = getContext("2d");
            var w = width;
            var h = height;
            ctx.clearRect(0, 0, w, h);

            var midY = h * 0.5;
            var bars = 46;
            var step = w / bars;
            var col = root.waveColor;

            // Center horizon line
            ctx.strokeStyle = Qt.rgba(col.r, col.g, col.b, 0.35);
            ctx.lineWidth = 1;
            ctx.beginPath();
            ctx.moveTo(0, midY);
            ctx.lineTo(w, midY);
            ctx.stroke();

            for (var i = 0; i < bars; i++) {
                var norm = (i / (bars - 1)) * 2.0 - 1.0; // -1..1
                var envelope = Math.exp(-norm * norm * 3.2);
                var ampFactor = root.isActive ? (h * 0.42) : (h * 0.12);
                var wave1 = Math.sin(root.phase * 1.4 + i * 0.55);
                var wave2 = Math.cos(root.phase * 0.9 - i * 0.32);
                var barH = Math.max(3, Math.abs(wave1 * 0.65 + wave2 * 0.35) * ampFactor * envelope + (root.isActive ? 4 : 2));

                var x = i * step + step * 0.25;
                var bw = Math.max(2, step * 0.48);

                ctx.fillStyle = Qt.rgba(col.r, col.g, col.b, 0.30 + 0.65 * envelope);
                ctx.fillRect(x, midY - barH, bw, barH * 2);
            }
        }
    }
}
