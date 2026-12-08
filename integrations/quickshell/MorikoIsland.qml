// Isola di Moriko, fatta come le altre isole: chiusa mostra la faccina animata e ciò che gli
// manca; un clic la espande con la stessa molla. Si chiude uscendo col mouse, con Esc o dopo
// una scelta, e per qualche secondo mostra l'esito nella pillola.
// Dati e comandi arrivano da `moriko view --json` (la stessa vista dell'app): nessuna regola
// di gioco qui dentro. Si apre anche con  qs ipc call moriko toggle.
import QtQuick
import Quickshell
import Quickshell.Io

Item {
    id: mi
    property string fontName: "JetBrainsMono Nerd Font"
    // dove si trova il comando moriko (lanciatore del progetto, o `moriko` se installato)
    // il comando moriko: MORIKO_BIN se impostata, altrimenti quello di install.sh
    property string bin: Quickshell.env("MORIKO_BIN") || (Quickshell.env("HOME") + "/.local/bin/moriko")
    readonly property string dataDir: (Quickshell.env("XDG_DATA_HOME") || (Quickshell.env("HOME") + "/.local/share")) + "/moriko"

    property var view: null
    property bool expanded: false
    property string group: ""          // gruppo di azioni aperto (Cibo, Pulizia)
    property string toast: ""          // esito dell'ultima azione o notizia
    property int newsShown: 0
    readonly property bool living: view !== null && view.needs.length > 0
    readonly property var openGroup: view && group !== "" ? view.actions.find(a => a.id === group) || null : null

    onExpandedChanged: { group = ""; if (expanded) { toast = ""; refresh() } }
    function toggle() { expanded = !expanded }
    function refresh() { if (!reader.running) reader.running = true }
    function run(args) {
        if (!args) return
        expanded = false
        if (args[0] === "panel") {             // l'app resta aperta: staccata, senza leggerne l'output
            Quickshell.execDetached([mi.bin].concat(args))
            return
        }
        if (runner.running) return
        runner.command = [mi.bin].concat(args)
        runner.running = true
    }
    // mostra solo ciò che Moriko scrive per te: l'esito, o un errore "moriko: …";
    // qualsiasi altra riga (avvisi di Python o GTK) viene ignorata
    function showToast(text, isError) {
        const lines = text.split("\n").map(l => l.trim()).filter(l => l !== "")
        const line = isError ? (lines.find(l => l.startsWith("moriko: ")) || "").slice(8) : (lines[0] || "")
        if (line === "" || line.startsWith("(") || line.startsWith("Traceback")) return
        toast = line
        toastTimer.restart()
    }
    function src(icon) { return icon ? "file://" + icon.file : "" }
    function clip(icon) { return icon ? Qt.rect(0, 0, icon.width, icon.height) : Qt.rect(0, 0, 0, 0) }

    Process {
        id: reader
        command: [mi.bin, "view", "--json"]
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    const d = JSON.parse(text)
                    if (!d.ok) return
                    mi.view = d.view
                    // evoluzione appena avvenuta: l'isola la annuncia una volta sola
                    const n = d.view.news
                    if (n && n.id !== mi.newsShown) {
                        mi.newsShown = n.id
                        mi.toast = n.text
                        toastTimer.restart()
                    }
                } catch (e) {}
            }
        }
    }
    Process {
        id: runner
        stdout: StdioCollector { onStreamFinished: mi.showToast(text, false) }
        stderr: StdioCollector { onStreamFinished: mi.showToast(text, true) }
        onExited: soon.restart()
    }
    // reagisce subito ai cambiamenti dello stato; il timer lento è solo una rete di sicurezza
    FileView { path: mi.dataDir + "/state.json"; watchChanges: true; onFileChanged: soon.restart() }
    Timer { id: soon; interval: 300; onTriggered: mi.refresh() }
    Timer { interval: 30000; running: true; repeat: true; triggeredOnStart: true; onTriggered: mi.refresh() }
    Timer { id: toastTimer; interval: 5000; onTriggered: mi.toast = "" }

    // fotogramma corrente dell'animazione (pixel art: niente sfumature)
    property int frame: 0
    readonly property var anim: view && view.animation ? view.animation : null
    Timer {
        interval: mi.anim ? Math.max(80, 1000 / mi.anim.fps) : 1000
        running: mi.anim !== null && mi.anim.frames > 1
        repeat: true
        onTriggered: mi.frame = (mi.frame + 1) % mi.anim.frames
    }
    component MorikoFace: Image {
        property int size: 32
        source: mi.anim ? "file://" + mi.anim.file : ""
        sourceClipRect: mi.anim ? Qt.rect((mi.frame % mi.anim.frames) * mi.anim.width, 0, mi.anim.width, mi.anim.height) : Qt.rect(0, 0, 0, 0)
        width: size; height: size
        smooth: false
    }
    component MorikoPixel: Image {
        property var icon: null
        property int size: 16
        source: mi.src(icon)
        sourceClipRect: mi.clip(icon)
        width: size; height: size
        fillMode: Image.PreserveAspectFit
        smooth: false
    }

    // misure come le altre isole
    readonly property int openW: 320
    readonly property int openH: openCol.implicitHeight + 28
    readonly property int closedW: (toast !== "" ? toastRow.implicitWidth : closedRow.implicitWidth) + 20
    width: body.width
    height: body.height
    focus: expanded

    Timer { id: closeTimer; interval: 500; onTriggered: mi.expanded = false }
    Keys.onEscapePressed: mi.expanded = false

    Repeater {
        model: 3
        Rectangle {
            x: -(index + 1) * 2
            y: 2 + index
            width: body.width + (index + 1) * 4
            height: body.height + (index + 1) * 2
            radius: body.radius + (index + 1) * 2
            color: Theme.a(Theme.text, 0.059)
        }
    }

    Rectangle {
        id: body
        width: mi.expanded ? mi.openW : mi.closedW
        height: mi.expanded ? mi.openH : Ui.pillH
        radius: mi.expanded ? 22 : height / 2
        color: Theme.a(Theme.glass, Ui.glass)
        clip: true
        Behavior on width  { SpringAnimation { spring: 3.2; damping: 0.42; epsilon: 0.3 } }
        Behavior on height { SpringAnimation { spring: 3.2; damping: 0.42; epsilon: 0.3 } }
        Behavior on radius { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

        Rectangle {
            anchors.fill: parent
            radius: parent.radius
            gradient: Gradient {
                GradientStop { position: 0.0; color: Theme.a(Theme.sheen, 0.2) }
                GradientStop { position: 0.55; color: Theme.a(Theme.sheen, 0.0) }
            }
        }
        Rectangle {
            anchors.top: parent.top
            anchors.topMargin: 1.5
            anchors.horizontalCenter: parent.horizontalCenter
            width: Math.max(0, parent.width - parent.radius * 1.6)
            height: 1
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: Theme.a(Theme.sheen, 0.0) }
                GradientStop { position: 0.5; color: Theme.a(Theme.sheen, 0.702) }
                GradientStop { position: 1.0; color: Theme.a(Theme.sheen, 0.0) }
            }
        }

        MouseArea {
            anchors.fill: parent
            cursorShape: mi.expanded ? Qt.ArrowCursor : Qt.PointingHandCursor
            onClicked: if (!mi.expanded) mi.expanded = true
        }
        HoverHandler {
            onHoveredChanged: hovered ? closeTimer.stop() : (mi.expanded ? closeTimer.restart() : null)
        }

        // --- chiusa: faccina + icona di ciò che gli manca -------------------------------
        Row {
            id: closedRow
            x: 10
            anchors.verticalCenter: parent.verticalCenter
            spacing: 4
            visible: opacity > 0
            opacity: !mi.expanded && mi.toast === "" ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 90 } }
            MorikoFace { anchors.verticalCenter: parent.verticalCenter; size: 28; visible: mi.anim !== null }
            MorikoPixel {
                id: alertIcon
                anchors.verticalCenter: parent.verticalCenter
                icon: mi.view ? mi.view.alert_icon : null
                visible: icon !== null
                SequentialAnimation on opacity {
                    running: alertIcon.visible; loops: Animation.Infinite
                    NumberAnimation { from: 1; to: 0.45; duration: 900; easing.type: Easing.InOutSine }
                    NumberAnimation { from: 0.45; to: 1; duration: 900; easing.type: Easing.InOutSine }
                }
            }
        }

        // --- chiusa, subito dopo un'azione: l'esito ---------------------------------------
        Row {
            id: toastRow
            x: 10
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6
            visible: opacity > 0
            opacity: !mi.expanded && mi.toast !== "" ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 150 } }
            MorikoFace { anchors.verticalCenter: parent.verticalCenter; size: 28; visible: mi.anim !== null }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                width: Math.min(implicitWidth, 260)
                text: mi.toast
                elide: Text.ElideRight
                color: Theme.text
                font.family: mi.fontName; font.pixelSize: Ui.fs(12); font.weight: Font.Bold
            }
        }

        // --- aperta ----------------------------------------------------------------------
        Column {
            id: openCol
            x: 14; y: 14
            width: mi.openW - 28
            spacing: 12
            visible: opacity > 0
            opacity: mi.expanded ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }

            // chi è e come sta
            Row {
                width: parent.width
                spacing: 10
                Rectangle {
                    width: 48; height: 48; radius: 14
                    color: Theme.a(Theme.text, 0.06)
                    MorikoFace { anchors.centerIn: parent; size: 32 }
                }
                Column {
                    width: parent.width - 58
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 1
                    Text {
                        text: mi.view ? mi.view.title : "Moriko"
                        color: Theme.text
                        font.family: mi.fontName; font.pixelSize: Ui.fs(15); font.weight: Font.Black
                    }
                    Text {
                        width: parent.width
                        visible: text !== ""
                        text: mi.view ? mi.view.subtitle : ""
                        elide: Text.ElideRight
                        color: Look.textSoft
                        font.family: mi.fontName; font.pixelSize: Ui.fs(11)
                    }
                    Text {
                        width: parent.width
                        visible: text !== ""
                        readonly property bool alerting: mi.view !== null && mi.view.alerts.length > 0
                        text: !mi.view ? "" : alerting ? mi.view.alerts.map(a => a.text).join(" · ") : mi.view.mood
                        wrapMode: Text.WordWrap
                        color: alerting ? Look.warning : Look.textSoft
                        font.family: mi.fontName; font.pixelSize: Ui.fs(11); font.weight: alerting ? Font.Bold : Font.Normal
                    }
                }
            }

            // messaggio (sta dormendo, si schiude tra…, cosa è successo)
            Text {
                width: parent.width
                visible: text !== ""
                text: mi.view ? mi.view.message : ""
                wrapMode: Text.WordWrap
                color: Look.textSoft
                font.family: mi.fontName; font.pixelSize: Ui.fs(11)
            }

            // bisogni: una riga sola, icona + barretta + nome
            Row {
                visible: mi.living
                width: parent.width
                spacing: 4
                Repeater {
                    model: mi.view ? mi.view.needs : []
                    Column {
                        required property var modelData
                        width: (openCol.width - 4 * 4) / 5
                        spacing: 4
                        MorikoPixel { anchors.horizontalCenter: parent.horizontalCenter; icon: modelData.icon }
                        Rectangle {
                            width: parent.width; height: 5; radius: 2.5
                            color: Theme.a(Theme.text, 0.12)
                            Rectangle {
                                width: parent.width * modelData.value / 100; height: parent.height; radius: 2.5
                                color: modelData.level === "critical" ? Theme.error
                                     : modelData.level === "low" ? Theme.warning : Theme.accent
                                Behavior on width { NumberAnimation { duration: 400; easing.type: Easing.OutCubic } }
                            }
                        }
                        Text {
                            width: parent.width
                            horizontalAlignment: Text.AlignHCenter
                            text: modelData.label
                            elide: Text.ElideRight
                            color: modelData.level === "ok" ? Look.textSoft : Look.text
                            font.family: mi.fontName; font.pixelSize: Ui.fs(9)
                        }
                    }
                }
            }

            // azioni: tessere uguali; i gruppi si aprono qui sotto
            Row {
                id: tiles
                width: parent.width
                spacing: 6
                readonly property int n: mi.view ? mi.view.actions.length : 0
                Repeater {
                    model: mi.view ? mi.view.actions : []
                    Rectangle {
                        id: tile
                        required property var modelData
                        readonly property bool isGroup: modelData.children.length > 0
                        readonly property bool selected: mi.group === modelData.id
                        width: (tiles.width - (tiles.n - 1) * tiles.spacing) / Math.max(1, tiles.n)
                        height: 62; radius: 14
                        opacity: modelData.enabled ? 1 : 0.4
                        color: tileArea.containsMouse && modelData.enabled ? Theme.accentSoft
                             : selected ? Theme.a(Theme.accent, 0.32)
                             : modelData.highlight ? Theme.a(Theme.accent, 0.22) : Theme.a(Theme.text, 0.06)
                        border.width: modelData.highlight ? 1 : 0
                        border.color: Theme.accent2
                        Behavior on color { ColorAnimation { duration: 120 } }
                        Column {
                            anchors.centerIn: parent
                            width: parent.width - 8
                            spacing: 4
                            MorikoPixel { anchors.horizontalCenter: parent.horizontalCenter; icon: tile.modelData.icon; size: 24 }
                            Text {
                                width: parent.width
                                horizontalAlignment: Text.AlignHCenter
                                text: tile.modelData.label
                                wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight
                                lineHeight: 0.9
                                color: tileArea.containsMouse && tile.modelData.enabled ? Look.onAccentSoft : Theme.text
                                font.family: mi.fontName; font.pixelSize: Ui.fs(10); font.weight: Font.Bold
                            }
                        }
                        MouseArea {
                            id: tileArea
                            anchors.fill: parent; hoverEnabled: true
                            cursorShape: tile.modelData.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                            onClicked: {
                                if (!tile.modelData.enabled) return
                                if (tile.isGroup) mi.group = tile.selected ? "" : tile.modelData.id
                                else mi.run(tile.modelData.command)
                            }
                        }
                    }
                }
            }

            // perché un'azione è spenta (es. sta dormendo)
            Text {
                width: parent.width
                visible: text !== "" && mi.openGroup === null && (mi.view ? mi.view.message === "" : false)
                text: mi.view ? (mi.view.actions.find(a => !a.enabled && a.hint) || { hint: "" }).hint : ""
                wrapMode: Text.WordWrap
                color: Look.textSoft
                font.family: mi.fontName; font.pixelSize: Ui.fs(10)
            }

            // gruppo aperto: le sue scelte
            Column {
                width: parent.width
                spacing: 2
                visible: mi.openGroup !== null
                Repeater {
                    model: mi.openGroup ? mi.openGroup.children : []
                    Rectangle {
                        id: choice
                        required property var modelData
                        width: openCol.width; height: choiceRow.implicitHeight + 14; radius: 18
                        opacity: modelData.enabled ? 1 : 0.45
                        color: choiceArea.containsMouse && modelData.enabled ? Theme.accentSoft
                             : modelData.highlight ? Theme.a(Theme.accent, 0.22) : "transparent"
                        Behavior on color { ColorAnimation { duration: 120 } }
                        Row {
                            id: choiceRow
                            x: 12; anchors.verticalCenter: parent.verticalCenter
                            spacing: 10
                            MorikoPixel { anchors.verticalCenter: parent.verticalCenter; icon: choice.modelData.icon; size: 20 }
                            Column {
                                anchors.verticalCenter: parent.verticalCenter
                                Text {
                                    text: choice.modelData.label
                                    color: choiceArea.containsMouse && choice.modelData.enabled ? Look.onAccentSoft : Theme.text
                                    font.family: mi.fontName; font.pixelSize: Ui.fs(12); font.weight: Font.Bold
                                }
                                Text {    // perché ora non si può
                                    visible: !choice.modelData.enabled && choice.modelData.hint !== ""
                                    width: openCol.width - 54
                                    text: choice.modelData.hint
                                    wrapMode: Text.WordWrap
                                    color: Look.textSoft
                                    font.family: mi.fontName; font.pixelSize: Ui.fs(10)
                                }
                            }
                        }
                        MouseArea {
                            id: choiceArea
                            anchors.fill: parent; hoverEnabled: true
                            cursorShape: choice.modelData.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                            onClicked: if (choice.modelData.enabled) mi.run(choice.modelData.command)
                        }
                    }
                }
            }

            // l'app completa: dettagli e album
            Rectangle {
                anchors.right: parent.right
                width: appRow.implicitWidth + 20; height: 26; radius: 13
                color: appArea.containsMouse ? Theme.accentSoft : "transparent"
                Row {
                    id: appRow
                    anchors.centerIn: parent
                    spacing: 6
                    MorikoPixel { anchors.verticalCenter: parent.verticalCenter; icon: mi.view ? mi.view.open_app.icon : null; size: 14 }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: (mi.view ? mi.view.open_app.label : "Moriko") + " ↗"
                        color: appArea.containsMouse ? Look.onAccentSoft : Look.textSoft
                        font.family: mi.fontName; font.pixelSize: Ui.fs(11); font.weight: Font.Bold
                    }
                }
                MouseArea {
                    id: appArea
                    anchors.fill: parent; hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: mi.run(mi.view ? mi.view.open_app.command : ["panel"])
                }
            }
        }
    }

    // bordo colorato, lo stesso delle altre isole
    Canvas {
        x: body.x; y: body.y
        width: body.width; height: body.height
        property real r: body.radius
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onRChanged: requestPaint()
        property int themeRevision: Theme.revision
        onThemeRevisionChanged: requestPaint()
        onPaint: {
            var ctx = getContext("2d")
            ctx.reset()
            var lw = 1.5
            var g = ctx.createLinearGradient(0, 0, width, height)
            g.addColorStop(0, Theme.a(Theme.secondaryLight, 0.902))
            g.addColorStop(1, Theme.a(Theme.accent, 0.902))
            ctx.strokeStyle = g
            ctx.lineWidth = lw
            ctx.beginPath()
            var rr = Math.max(0, Math.min(r, height / 2) - lw / 2)
            ctx.roundedRect(lw / 2, lw / 2, width - lw, height - lw, rr, rr)
            ctx.stroke()
        }
    }
}
