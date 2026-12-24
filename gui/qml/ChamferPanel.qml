import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes

Item {
    id: root
    property string title: ""
    property string badgeText: ""
    property color accentColor: "#00F0FF"
    property color badgeColor: "#00F0FF"
    property real chamfer: 14
    default property alias contentData: innerContainer.data

    Shape {
        id: frameShape
        anchors.fill: parent
        layer.enabled: true
        layer.samples: 4

        ShapePath {
            strokeWidth: 1.4
            strokeColor: Qt.rgba(root.accentColor.r, root.accentColor.g, root.accentColor.b, 0.72)
            fillColor: "#CC07101F"

            startX: root.chamfer
            startY: 1
            PathLine { x: root.width - 1; y: 1 }
            PathLine { x: root.width - 1; y: root.height - root.chamfer }
            PathLine { x: root.width - root.chamfer; y: root.height - 1 }
            PathLine { x: 1; y: root.height - 1 }
            PathLine { x: 1; y: root.chamfer }
            PathLine { x: root.chamfer; y: 1 }
        }
    }

    // Subtle top accent highlight bar
    Rectangle {
        x: root.chamfer + 6
        y: 1
        width: Math.min(84, Math.max(24, root.width * 0.28))
        height: 2
        color: root.accentColor
        opacity: 0.9
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 12
        spacing: 8

        RowLayout {
            Layout.fillWidth: true
            visible: root.title !== "" || root.badgeText !== ""

            Rectangle {
                width: 6
                height: 6
                radius: 3
                color: root.accentColor
                visible: root.title !== ""
            }

            Text {
                text: root.title
                color: "#E2F6FF"
                font.family: "JetBrains Mono"
                font.pixelSize: 11
                font.bold: true
                font.letterSpacing: 1.8
                Layout.fillWidth: true
                elide: Text.ElideRight
            }

            Rectangle {
                visible: root.badgeText !== ""
                color: Qt.rgba(root.badgeColor.r, root.badgeColor.g, root.badgeColor.b, 0.14)
                border.color: Qt.rgba(root.badgeColor.r, root.badgeColor.g, root.badgeColor.b, 0.6)
                border.width: 1
                radius: 4
                implicitWidth: badgeLbl.implicitWidth + 12
                implicitHeight: 18

                Text {
                    id: badgeLbl
                    anchors.centerIn: parent
                    text: root.badgeText
                    color: root.badgeColor
                    font.family: "JetBrains Mono"
                    font.pixelSize: 9
                    font.bold: true
                }
            }
        }

        Item {
            id: innerContainer
            Layout.fillWidth: true
            Layout.fillHeight: true
        }
    }
}
