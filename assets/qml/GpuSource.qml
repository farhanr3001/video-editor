import QtQuick
import QtMultimedia

Item {
    id: host
    property alias sink: video.videoSink
    property alias texture: captured
    property bool admitted: false
    // A transparent compound: picture above, its coverage below (kinetic_cut/matte.py).
    property bool packed: false
    readonly property int decodedHeight: packed ? pixelHeight * 2 : pixelHeight
    property int pixelWidth: 1920
    property int pixelHeight: 1080
    width: pixelWidth; height: pixelHeight
    VideoOutput {
        id: video
        width: host.pixelWidth; height: host.decodedHeight
        fillMode: VideoOutput.Stretch
        endOfStreamPolicy: VideoOutput.KeepLastFrame
    }
    ShaderEffectSource {
        id: doubled
        sourceItem: host.packed ? video : null
        hideSource: true
        visible: false
        live: host.admitted
        textureSize: Qt.size(host.pixelWidth, host.decodedHeight)
        smooth: true
    }
    ShaderEffect {
        id: opened
        visible: host.packed
        anchors.fill: parent
        property var source: doubled
        fragmentShader: host.packed ? "../shaders/unpack.frag.qsb" : ""
    }
    ShaderEffectSource {
        id: captured
        objectName: "texture"
        sourceItem: host.packed ? opened : video
        hideSource: true
        visible: false
        live: host.admitted
        textureSize: Qt.size(host.pixelWidth, host.pixelHeight)
        smooth: true
        mipmap: true
    }
}
