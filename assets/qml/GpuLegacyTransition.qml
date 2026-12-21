import QtQuick
// One of the 25 original transitions: both clips are drawn into the same rectangle
// (box) on two frame-sized surfaces, and the shader works inside that rectangle.
Item {
    id: pair
    property real progress: 0
    property vector4d box: Qt.vector4d(0,0,1,1)
    property vector4d tint: Qt.vector4d(0,0,0,1)
    property vector4d flags: Qt.vector4d(1,1,1080,1920)
    property vector4d more: Qt.vector4d(0,0,0,0)
    property vector4d p1: Qt.vector4d(1,8,0,0)
    property vector4d p2: Qt.vector4d(1,0,0,1)
    property url shader: "../shaders/transition_25.frag.qsb"
    property real rasterScale: Math.min(1,2048/Math.max(1,width,height))
    property size rasterSize: Qt.size(Math.max(2,Math.ceil(width*rasterScale)),Math.max(2,Math.ceil(height*rasterScale)))
    Item { id: outgoing; objectName: "outgoing"; anchors.fill: parent }
    Item { id: incoming; objectName: "incoming"; anchors.fill: parent }
    ShaderEffectSource { id: a; sourceItem: outgoing; hideSource: true; visible: false; textureSize: pair.rasterSize }
    ShaderEffectSource { id: b; sourceItem: incoming; hideSource: true; visible: false; textureSize: pair.rasterSize }
    ShaderEffect {
        anchors.fill: parent
        property var sourceA: a
        property var sourceB: b
        property real effectTime: pair.progress
        property vector4d box: pair.box
        property vector4d tint: pair.tint
        property vector4d flags: pair.flags
        property vector4d more: pair.more
        property vector4d p1: pair.p1
        property vector4d p2: pair.p2
        fragmentShader: pair.shader
    }
}
