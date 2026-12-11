# Standard Libraries
import bisect
import sys
import tkinter
import tkinter.font as tkfont
from tkinter import colorchooser, filedialog, messagebox

# Third Party Imports
import customtkinter

# Local Imports
import yttconverter

try:
    import tsg_transcript
    TRANSCRIPT_IMPORTED = True
except ModuleNotFoundError:
    TRANSCRIPT_IMPORTED = False

# --------------------------------------------------------------------------
# Screen Preview Module State
# --------------------------------------------------------------------------

# References injected from TwitchSubtitleGUI via initScreenPreview()
screenContainer = None
screenCanvas = None
screenUI = {}

screenGetPlayhead = lambda: 0.0
screenGetSections = lambda: []
screenIsActive = lambda: False
screenLoadMessages = lambda index: []
screenGetSettings = lambda: {}

# Internal viewport, cue cache, and font cache
screenBox = {"x": 0, "y": 0, "w": 0, "h": 0, "aspect": 16 / 9}
screenCues = []        # Cached (start_ms, end_ms, [(name, body, color), ...]) from yttconverter
screenCueStarts = []   # Parallel list of start_ms for fast bisect lookup
screenCacheKey = None  # Tracks (sections_state, duration, height) so cache auto-invalidates
screenFontCache = {}   # Local font cache to avoid mutating active Tk Font objects
screenTranscript = None # Loaded transcript dict from tsg_transcript.transcriptLoadFile()

# YouTube .ytt 3x3 anchor grid (ap = anchor point, ah/av = horizontal/vertical %, ju = text align)
screenAnchors = {
    "top-left":      {"ap": 0, "ah": 0,   "av": 0,   "ju": 0, "col": 0, "row": 0},
    "top-center":    {"ap": 1, "ah": 50,  "av": 0,   "ju": 2, "col": 1, "row": 0},
    "top-right":     {"ap": 2, "ah": 100, "av": 0,   "ju": 1, "col": 2, "row": 0},
    "middle-left":   {"ap": 3, "ah": 0,   "av": 50,  "ju": 0, "col": 0, "row": 1},
    "center":        {"ap": 4, "ah": 50,  "av": 50,  "ju": 2, "col": 1, "row": 1},
    "middle-right":  {"ap": 5, "ah": 100, "av": 50,  "ju": 1, "col": 2, "row": 1},
    "bottom-left":   {"ap": 6, "ah": 0,   "av": 100, "ju": 0, "col": 0, "row": 2},
    "bottom-center": {"ap": 7, "ah": 50,  "av": 100, "ju": 2, "col": 1, "row": 2},
    "bottom-right":  {"ap": 8, "ah": 100, "av": 100, "ju": 1, "col": 2, "row": 2},
}
screenGridLookup = {(v["col"], v["row"]): k for k, v in screenAnchors.items()}
screenPositions = {
    "chat": "bottom-left",
    "transcript": "top-right",
}
screenOppositeZones = {
    "top-left":      "bottom-right",
    "top-center":    "bottom-center",
    "top-right":     "bottom-left",
    "middle-left":   "middle-right",
    "center":        "bottom-right",
    "middle-right":  "middle-left",
    "bottom-left":   "top-right",
    "bottom-center": "top-center",
    "bottom-right":  "top-left",
}
screenTrackColors = {
    "chat":       {"fill": "#1e1529", "outline": "#8c58b3", "accent": "#a970ff", "label": "#9f77bd"},
    "transcript": {"fill": "#12242b", "outline": "#3b8ea5", "accent": "#5bc0de", "label": "#6ec5dd"},
}
screenDragState = {
    "track": None,          # Active track being dragged ("chat" or "transcript")
    "hoverZone": None,      # Zone currently highlighted during a drag
    "hoverTrack": None,     # Track under the mouse cursor
    "hoveringStage": False, # Whether cursor is inside the 16:9 viewport
    "rects": {},            # Hitboxes {"chat": (x1, y1, x2, y2), ...} updated on render
}

# --------------------------------------------------------------------------
# Initialization
# --------------------------------------------------------------------------

def initScreenPreview(container, getPlayhead, getSections, isActive, loadMessages, getSettings):
    global screenContainer, screenCanvas
    global screenGetPlayhead, screenGetSections, screenIsActive, screenLoadMessages, screenGetSettings

    screenContainer = container
    screenGetPlayhead = getPlayhead
    screenGetSections = getSections
    screenIsActive = isActive
    screenLoadMessages = loadMessages
    screenGetSettings = getSettings

    screenContainer.grid_columnconfigure(0, weight=1)
    screenContainer.grid_rowconfigure(0, weight=1)
    screenContainer.grid_rowconfigure(1, weight=0)
    screenContainer.grid_rowconfigure(2, weight=0)

    screenCanvas = tkinter.Canvas(
        screenContainer,
        bg="#181818",
        highlightthickness=0
    )
    screenCanvas.grid(row=0, column=0, sticky="nsew")

    # Dedicated transcript controls docked at the bottom of Screen Preview
    if TRANSCRIPT_IMPORTED:
        toolbar = customtkinter.CTkFrame(master=screenContainer, fg_color="#1d1d1d", height=34, corner_radius=6)
        toolbar.grid(row=1, column=0, pady=(4, 0), sticky="ew")
        toolbar.grid_columnconfigure(1, weight=1)

        importBtn = customtkinter.CTkButton(
            master=toolbar,
            text="Import Transcript",
            font=("Roboto", 12),
            height=26,
            width=125,
            fg_color="#1f6a7a",
            hover_color="#164d59",
            command=screenImportTranscriptPrompt
        )
        importBtn.grid(row=0, column=0, padx=(6, 8), pady=4, sticky="w")

        chip = customtkinter.CTkFrame(
            master=toolbar,
            fg_color="transparent",
            border_width=0,
            border_color="#2c6473",
            corner_radius=6
        )
        chip.grid(row=0, column=1, padx=2, pady=4, sticky="w")

        label = customtkinter.CTkLabel(
            master=chip,
            text="No audio transcript loaded (.srt, .vtt, .sbv)",
            font=("Roboto", 12),
            text_color="#777777",
            height=22
        )
        label.grid(row=0, column=0, padx=(6, 4), pady=2)

        editBtn = customtkinter.CTkButton(
            master=chip,
            text="⚙",
            font=("Roboto", 16),
            width=22,
            height=20,
            corner_radius=4,
            fg_color="transparent",
            hover_color="#2c6473",
            text_color="#b8d8e0",
            command=screenToggleTranscriptSettings
        )
        editBtn.grid(row=0, column=1, padx=(2, 2), pady=2)
        editBtn.grid_remove()

        clearBtn = customtkinter.CTkButton(
            master=chip,
            text="✕",
            font=("Roboto", 11),
            width=22,
            height=20,
            corner_radius=4,
            fg_color="transparent",
            hover_color="#5c1e1e",
            text_color="#b8d8e0",
            command=screenClearTranscript
        )
        clearBtn.grid(row=0, column=2, padx=(0, 4), pady=2)
        clearBtn.grid_remove()

        # Collapsible transcript font/size/opacity bar (toggled by the gear button)
        settingsRow = customtkinter.CTkFrame(master=screenContainer, fg_color="#1a2226", height=34, corner_radius=6)
        settingsRow.grid(row=2, column=0, pady=(4, 0), sticky="ew")
        settingsRow.grid_remove()

        customtkinter.CTkLabel(master=settingsRow, text="Font:", font=("Roboto", 12), text_color="#b8d8e0").grid(row=0, column=0, padx=(8, 4), pady=4)
        fontOption = customtkinter.CTkOptionMenu(
            master=settingsRow,
            values=["Sans-serif", "Serif", "Monospace", "Casual", "Cursive", "Small Caps"],
            width=108,
            height=24,
            font=("Roboto", 12),
            fg_color="#1f6a7a",
            button_color="#164d59",
            button_hover_color="#123e48",
            command=lambda val: screenRefreshFromSettings()
        )
        fontOption.set("Sans-serif")
        fontOption.grid(row=0, column=1, padx=(0, 10), pady=4)

        customtkinter.CTkLabel(master=settingsRow, text="Size:", font=("Roboto", 12), text_color="#b8d8e0").grid(row=0, column=2, padx=(0, 4), pady=4)
        sizeEntry = customtkinter.CTkEntry(master=settingsRow, width=44, height=24, placeholder_text="100", justify="center")
        sizeEntry.insert(0, "100")
        sizeEntry.bind("<KeyRelease>", screenRefreshFromSettings)
        sizeEntry.grid(row=0, column=3, padx=(0, 10), pady=4)

        customtkinter.CTkLabel(master=settingsRow, text="Opacity:", font=("Roboto", 12), text_color="#b8d8e0").grid(row=0, column=4, padx=(0, 4), pady=4)
        opacitySlider = customtkinter.CTkSlider(
            master=settingsRow,
            from_=0,
            to=100,
            number_of_steps=100,
            width=84,
            height=14,
            progress_color="#3b8ea5",
            button_color="#5bc0de",
            button_hover_color="#3b8ea5",
            command=lambda val: screenRefreshFromSettings()
        )
        opacitySlider.set(100)
        opacitySlider.grid(row=0, column=5, padx=(0, 8), pady=4)

        customtkinter.CTkLabel(master=settingsRow, text="Color:", font=("Roboto", 12), text_color="#b8d8e0").grid(row=0, column=6, padx=(4, 4), pady=4)
        colorBtn = customtkinter.CTkButton(
            master=settingsRow,
            text="",
            width=24,
            height=22,
            corner_radius=4,
            fg_color="#ffffff",
            hover_color="#dddddd",
            border_width=1,
            border_color="#666666",
            command=screenPickTranscriptColor
        )
        colorBtn.grid(row=0, column=7, padx=(0, 8), pady=4)

        screenUI.update({
            "chip": chip,
            "label": label,
            "editBtn": editBtn,
            "clearBtn": clearBtn,
            "settingsRow": settingsRow,
            "settingsOpen": False,
            "fontOption": fontOption,
            "sizeEntry": sizeEntry,
            "opacitySlider": opacitySlider,
            "colorBtn": colorBtn,
            "color": "#ffffff",
        })

    screenCanvas.bind("<Configure>", screenOnResize)
    screenBindings()

# --------------------------------------------------------------------------
# Transcript Import & Accessors
# --------------------------------------------------------------------------

def screenHasTranscript():
    return bool(screenTranscript and screenTranscript.get("cues"))

def screenGetTranscript():
    return screenTranscript

def screenFormatDuration(ms):
    totalSec = max(0, int(round(ms / 1000.0)))
    h, rem = divmod(totalSec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02}:{m:02}:{s:02}"

def screenPickTranscriptColor():
    current = screenUI.get("color", "#ffffff")
    _, hexColor = colorchooser.askcolor(color=current, title="Transcript Text Color")
    if hexColor:
        screenUI["color"] = hexColor
        screenUI["colorBtn"].configure(fg_color=hexColor, hover_color=hexColor)
        screenRefreshFromSettings()

def screenGetTranscriptSettings():
    fontChoice = screenUI["fontOption"].get() if "fontOption" in screenUI else "Sans-serif"
    rawSize = screenUI["sizeEntry"].get() if "sizeEntry" in screenUI else "100"
    try:
        size = max(1, int(rawSize or "100"))
    except ValueError:
        size = 100
    rawOpacity = screenUI["opacitySlider"].get() if "opacitySlider" in screenUI else 100
    opacity = max(0.0, min(1.0, float(rawOpacity) / 100.0))
    return {
        "font": fontChoice,
        "size": size,
        "opacity": opacity,
        "color": screenUI.get("color", "#ffffff"),
    }

def screenToggleTranscriptSettings(force=None):
    row = screenUI.get("settingsRow")
    if row is None:
        return
    isOpen = (not screenUI.get("settingsOpen", False)) if force is None else bool(force)
    screenUI["settingsOpen"] = isOpen
    if isOpen:
        row.grid()
        screenUI["editBtn"].configure(fg_color="#2c6473", text_color="#ffffff")
    else:
        row.grid_remove()
        screenUI["editBtn"].configure(fg_color="transparent", text_color="#b8d8e0")

def screenUpdateTranscriptUI():
    chip = screenUI.get("chip")
    if chip is None:
        return

    if screenHasTranscript():
        durationMs = max((end for _, end, _ in screenTranscript["cues"]), default=0)
        name = screenTranscript["name"]
        if len(name) > 24:
            name = name[:21] + "..."
        chip.configure(fg_color="#16292e", border_width=1)
        screenUI["label"].configure(
            text=f"{name}  ({screenFormatDuration(durationMs)})",
            text_color="#8fd3e6"
        )
        screenUI["editBtn"].grid()
        screenUI["clearBtn"].grid()
    else:
        chip.configure(fg_color="transparent", border_width=0)
        screenUI["label"].configure(
            text="No audio transcript loaded (.srt, .vtt, .sbv)",
            text_color="#777777"
        )
        screenUI["editBtn"].grid_remove()
        screenUI["clearBtn"].grid_remove()
        screenToggleTranscriptSettings(force=False)

def screenLoadTranscriptFile(filePath):
    global screenTranscript
    if not TRANSCRIPT_IMPORTED:
        return False

    try:
        loaded = tsg_transcript.transcriptLoadFile(filePath)
    except Exception as error:
        messagebox.showerror("Transcript Import Failed", f"Could not load transcript:\n{error}")
        return False

    if not loaded["cues"]:
        messagebox.showwarning("Empty Transcript", "No timed captions were found in that file.")
        return False

    screenTranscript = loaded
    screenPositions["transcript"] = screenOppositeZone(screenPositions.get("chat", "bottom-left"))
    screenUpdateTranscriptUI()
    if screenIsActive():
        screenRender(screenGetPlayhead())
    return True

def screenImportTranscriptPrompt():
    if not TRANSCRIPT_IMPORTED:
        return

    filePath = filedialog.askopenfilename(
        title="Import Audio Transcript",
        filetypes=[
            ("Subtitle transcripts", "*.srt *.vtt *.sbv"),
            ("SubRip (*.srt)", "*.srt"),
            ("WebVTT (*.vtt)", "*.vtt"),
            ("SubViewer (*.sbv)", "*.sbv"),
            ("All files", "*.*"),
        ]
    )
    if filePath:
        screenLoadTranscriptFile(filePath)

def screenClearTranscript():
    global screenTranscript
    screenTranscript = None
    if screenDragState["track"] == "transcript":
        screenDragState["track"] = None
        screenDragState["hoverZone"] = None
    if screenDragState["hoverTrack"] == "transcript":
        screenDragState["hoverTrack"] = None
    screenUpdateTranscriptUI()
    if screenIsActive():
        screenRender(screenGetPlayhead())

# --------------------------------------------------------------------------
# Helpers & Position Accessors
# --------------------------------------------------------------------------

def screenGetAnchor(track="chat"):
    zone = screenPositions.get(track, "bottom-left")
    return screenAnchors[zone].copy()

def screenGetFont(family, size):
    key = (family, size)
    if key not in screenFontCache:
        screenFontCache[key] = tkfont.Font(family=family, size=size)
    return screenFontCache[key]

def screenGetFontFamily(fontChoice):
    fontDict = {
        "Sans-serif": "Roboto",
        "Serif": "Times New Roman",
        "Monospace": "Lucida Console",
        "Casual": "Comic Sans MS",
        "Cursive": "Monotype Corsiva",
        "Small Caps": "Arial"
    }
    if sys.platform == "darwin":
        fontDict.update({
            "Sans-serif": "Helvetica",
            "Monospace": "Monaco",
            "Cursive": "Apple Chancery"
        })
    return fontDict.get(fontChoice, "Roboto")

def screenFormatSmallCaps(text, enabled):
    if not enabled:
        return text
    return text.translate(str.maketrans(
        "abcdefghijklmnopqrstuvwxyz",
        "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢ"
    ))

def screenFadeHex(hexColor, alpha):
    r = int(int(hexColor[1:3], 16) * alpha)
    g = int(int(hexColor[3:5], 16) * alpha)
    b = int(int(hexColor[5:7], 16) * alpha)
    return f"#{r:02x}{g:02x}{b:02x}"

def screenRefreshFromSettings(event=None):
    if screenIsActive():
        screenRender(screenGetPlayhead())

def screenOnResize(event=None):
    screenRender(screenGetPlayhead())

# --------------------------------------------------------------------------
# Cue Simulation & Lookup
# --------------------------------------------------------------------------

def screenBuildCues():
    global screenCues, screenCueStarts, screenCacheKey

    settings = screenGetSettings()
    sections = screenGetSections()

    try:
        lifetime = max(0.1, float(settings.get("duration") or "10"))
    except ValueError:
        lifetime = 10.0

    try:
        maxLines = max(1, int(settings.get("height") or "6"))
    except ValueError:
        maxLines = 6

    fontChoice = settings.get("font", "Sans-serif")
    try:
        fontSize = max(1, int(settings.get("size") or "10"))
    except ValueError:
        fontSize = 10

    # Auto-rebuild whenever sections, lifetime, height, font, or size change
    sectionSig = tuple((s["jsonIndex"], s["start"], s["end"]) for s in sections)
    cacheKey = (sectionSig, lifetime, maxLines, fontSize, fontChoice)
    if cacheKey == screenCacheKey:
        return

    parsed = []
    timeShift = 0.0
    for sec in sections:
        messages = screenLoadMessages(sec["jsonIndex"])
        sectStart = sec["start"]
        sectEnd = sec["end"]

        if messages:
            left = bisect.bisect_left(messages, (sectStart,))
            right = bisect.bisect_right(messages, (sectEnd, "\uffff"))
            for msgTime, name, body, color in messages[left:right]:
                adjusted = timeShift + (msgTime - sectStart)
                time_ms = max(0, int(adjusted * 1000))
                estLines = yttconverter.estimate_message_lines(name, body, fontSize, fontChoice)
                parsed.append((time_ms, (name, body, color), estLines))

        timeShift += sectEnd - sectStart

    screenCues = yttconverter.simulate_cues(
        parsed,
        comment_duration=lifetime,
        comment_height=maxLines,
        ticks_per_sec=4
    )
    screenCueStarts = [cue[0] for cue in screenCues]
    screenCacheKey = cacheKey

def screenGetActiveMessages(timelineSeconds):
    if not screenGetSections():
        return []

    screenBuildCues()
    if not screenCues:
        return []

    t_ms = int(max(0.0, timelineSeconds) * 1000)
    idx = bisect.bisect_right(screenCueStarts, t_ms) - 1
    if idx < 0:
        return []

    start_ms, end_ms, active_msgs = screenCues[idx]
    if start_ms <= t_ms < end_ms:
        return active_msgs
    return []

# --------------------------------------------------------------------------
# Drag-and-Snap Helpers
# --------------------------------------------------------------------------

def screenOppositeZone(zone):
    return screenOppositeZones.get(zone, "top-right")

def screenActiveTracks():
    tracks = []
    if screenGetSections():
        tracks.append("chat")
    if screenHasTranscript():
        tracks.append("transcript")
    return tracks

# Returns the live zone for a track, including live swap preview while dragging
def screenZoneForTrack(track):
    dragged = screenDragState["track"]
    hoverZone = screenDragState["hoverZone"]
    if dragged is None or hoverZone is None:
        return screenPositions[track]
    if track == dragged:
        return hoverZone
    if screenPositions[track] == hoverZone:
        return screenPositions[dragged]
    return screenPositions[track]

# Converts a canvas (x, y) point into one of the 9 anchor zone names inside screenBox
def screenZoneAt(x, y):
    x0, y0, boxW, boxH = screenBox["x"], screenBox["y"], screenBox["w"], screenBox["h"]
    if boxW <= 0 or boxH <= 0:
        return "bottom-left"
    relX = max(0.0, min(0.999, (x - x0) / boxW))
    relY = max(0.0, min(0.999, (y - y0) / boxH))
    col = int(relX * 3)
    row = int(relY * 3)
    return screenGridLookup[(col, row)]

# Highlights a single nonant sector (used both on hover and during drag)
def screenDrawZoneHighlight(zone, track="chat", showLabel=True):
    if zone not in screenAnchors:
        return
    palette = screenTrackColors.get(track, screenTrackColors["chat"])
    x0, y0, boxW, boxH = screenBox["x"], screenBox["y"], screenBox["w"], screenBox["h"]
    cellW = boxW / 3.0
    cellH = boxH / 3.0
    info = screenAnchors[zone]
    cx0 = x0 + info["col"] * cellW
    cy0 = y0 + info["row"] * cellH

    screenCanvas.create_rectangle(
        cx0 + 2, cy0 + 2, cx0 + cellW - 2, cy0 + cellH - 2,
        fill=palette["fill"], outline=palette["outline"], width=2, dash=(4, 3), tags="stage_grid"
    )
    if showLabel:
        screenCanvas.create_text(
            cx0 + cellW / 2, cy0 + cellH / 2,
            text=zone.replace("-", " ").title(),
            fill=palette["label"], font=("Roboto", 10), tags="stage_grid"
        )

# Draws the full 3x3 snap grid overlay while a track is actively being dragged
def screenDrawSnapGrid():
    x0, y0, boxW, boxH = screenBox["x"], screenBox["y"], screenBox["w"], screenBox["h"]
    cellW = boxW / 3.0
    cellH = boxH / 3.0

    screenDrawZoneHighlight(screenDragState["hoverZone"], track=screenDragState["track"], showLabel=True)

    # Subtle 3x3 divider lines
    for i in (1, 2):
        lx = x0 + cellW * i
        ly = y0 + cellH * i
        screenCanvas.create_line(lx, y0, lx, y0 + boxH, fill="#2e2e2e", dash=(4, 4), tags="stage_grid")
        screenCanvas.create_line(x0, ly, x0 + boxW, ly, fill="#2e2e2e", dash=(4, 4), tags="stage_grid")

# Attaches drag-and-snap mouse events to screenCanvas
def screenBindings():
    def hitTest(x, y):
        activeTracks = screenActiveTracks()
        if not activeTracks:
            return None

        x0, y0, boxW, boxH = screenBox["x"], screenBox["y"], screenBox["w"], screenBox["h"]
        if not (x0 <= x <= x0 + boxW and y0 <= y <= y0 + boxH):
            return None

        # Primary grab area: the entire nonant occupied by an active track
        zone = screenZoneAt(x, y)
        for track in activeTracks:
            if screenPositions.get(track) == zone:
                return track

        # Fallback: catch long lines that overflow into a neighboring nonant
        for track in activeTracks:
            rect = screenDragState["rects"].get(track)
            if rect:
                x1, y1, x2, y2 = rect
                if x1 - 4 <= x <= x2 + 4 and y1 - 4 <= y <= y2 + 4:
                    return track
        return None

    def onPress(event):
        track = hitTest(event.x, event.y)
        if not track:
            return
        screenDragState["track"] = track
        screenDragState["hoverZone"] = screenPositions[track]
        screenCanvas.configure(cursor="fleur")
        screenRender(screenGetPlayhead())

    def onDrag(event):
        if not screenDragState["track"]:
            return
        newZone = screenZoneAt(event.x, event.y)
        if newZone != screenDragState["hoverZone"]:
            screenDragState["hoverZone"] = newZone
            screenRender(screenGetPlayhead())

    def onRelease(event):
        track = screenDragState["track"]
        if not track:
            return
        newZone = screenDragState["hoverZone"] or screenPositions[track]
        oldZone = screenPositions[track]

        # Swap if another track already occupies the destination zone
        if newZone != oldZone:
            for otherTrack, otherZone in screenPositions.items():
                if otherTrack != track and otherZone == newZone:
                    screenPositions[otherTrack] = oldZone
                    break
            screenPositions[track] = newZone

        screenDragState["track"] = None
        screenDragState["hoverZone"] = None
        screenDragState["hoverTrack"] = hitTest(event.x, event.y)
        screenCanvas.configure(cursor="fleur" if screenDragState["hoverTrack"] else "")
        screenRender(screenGetPlayhead())

    def onMotion(event):
        if screenDragState["track"]:
            return
        x0, y0, boxW, boxH = screenBox["x"], screenBox["y"], screenBox["w"], screenBox["h"]
        inStage = (x0 <= event.x <= x0 + boxW) and (y0 <= event.y <= y0 + boxH)
        track = hitTest(event.x, event.y)

        needsRedraw = (inStage != screenDragState["hoveringStage"]) or (track != screenDragState["hoverTrack"])
        screenDragState["hoveringStage"] = inStage
        screenDragState["hoverTrack"] = track
        screenCanvas.configure(cursor="fleur" if track else "")
        if needsRedraw:
            screenRender(screenGetPlayhead())

    def onLeave(event):
        if screenDragState["track"]:
            return
        if screenDragState["hoveringStage"] or screenDragState["hoverTrack"]:
            screenDragState["hoveringStage"] = False
            screenDragState["hoverTrack"] = None
            screenCanvas.configure(cursor="")
            screenRender(screenGetPlayhead())

    screenCanvas.bind("<Button-1>", onPress)
    screenCanvas.bind("<B1-Motion>", onDrag)
    screenCanvas.bind("<ButtonRelease-1>", onRelease)
    screenCanvas.bind("<Motion>", onMotion)
    screenCanvas.bind("<Leave>", onLeave)

# --------------------------------------------------------------------------
# Stage Rendering
# --------------------------------------------------------------------------

def screenWrapLine(stageFont, label, text, maxTextW):
    nameW = stageFont.measure(label) if label else 0
    words = text.split(" ")
    lines = []
    current = ""
    firstLine = True

    for word in words:
        candidate = f"{current} {word}".strip() if current else word
        availW = (maxTextW - nameW) if firstLine else maxTextW
        if stageFont.measure(candidate) <= availW or not current:
            current = candidate
        else:
            lines.append((label if firstLine else "", current))
            firstLine = False
            current = word

    lines.append((label if firstLine else "", current))
    return lines

def screenDrawTrackLines(track, flatLines, stageFont, lineH, padX, maxTextW, textAlpha, ghostTitle, bodyColor="#ffffff"):
    x0, y0, boxW, boxH = screenBox["x"], screenBox["y"], screenBox["w"], screenBox["h"]
    marginX = int(boxW * 0.02)
    marginY = int(boxH * 0.025)
    zone = screenZoneForTrack(track)
    anchor = screenAnchors[zone]
    palette = screenTrackColors[track]
    isFocused = (screenDragState["hoverTrack"] == track or screenDragState["track"] == track)

    # Keep a grabbable ghost box at the anchor when no captions are on screen at this timestamp
    if not flatLines:
        ghostW = max(100, int(boxW * 0.25))
        ghostH = max(24, lineH + 6)
        if anchor["ju"] == 0:
            gx = x0 + marginX
        elif anchor["ju"] == 2:
            gx = x0 + (boxW - ghostW) // 2
        else:
            gx = x0 + boxW - marginX - ghostW

        if anchor["av"] == 0:
            gy = y0 + marginY
        elif anchor["av"] == 50:
            gy = y0 + (boxH - ghostH) // 2
        else:
            gy = y0 + boxH - marginY - ghostH

        screenDragState["rects"][track] = (gx, gy, gx + ghostW, gy + ghostH)

        if screenDragState["hoveringStage"] or screenDragState["track"] is not None:
            screenCanvas.create_rectangle(
                gx, gy, gx + ghostW, gy + ghostH,
                fill="#161616", outline=palette["accent"] if isFocused else "#555555",
                width=1, dash=(4, 3), tags="stage_captions"
            )
            screenCanvas.create_text(
                gx + ghostW // 2, gy + ghostH // 2,
                text=ghostTitle, fill=palette["label"] if isFocused else "#888888",
                font=("Roboto", 10), tags="stage_captions"
            )
        return

    # Clamp to viewport height, keeping the newest lines
    maxVisible = max(1, (boxH - marginY * 2) // lineH)
    flatLines = flatLines[-maxVisible:]

    blockH = len(flatLines) * lineH
    if anchor["av"] == 0:
        startY = y0 + marginY
    elif anchor["av"] == 50:
        startY = y0 + (boxH - blockH) // 2
    else:
        startY = y0 + boxH - marginY - blockH

    minX, maxX = x0 + boxW, x0
    for i, (lineLabel, lineBody, labelColor) in enumerate(flatLines):
        nameW = stageFont.measure(lineLabel) if lineLabel else 0
        bodyW = stageFont.measure(lineBody)
        totalW = min(maxTextW, nameW + bodyW)
        rowW = totalW + (padX * 2)

        if anchor["ju"] == 0:
            boxX = x0 + marginX
        elif anchor["ju"] == 2:
            boxX = x0 + (boxW - rowW) // 2
        else:
            boxX = x0 + boxW - marginX - rowW
        boxX = max(x0 + marginX, boxX)

        topY = startY + (i * lineH)
        botY = topY + lineH
        minX = min(minX, boxX)
        maxX = max(maxX, boxX + rowW)

        screenCanvas.create_rectangle(
            boxX, topY, boxX + rowW, botY,
            fill="#000000", outline="", tags="stage_captions"
        )

        textY = topY + lineH // 2
        if lineLabel:
            screenCanvas.create_text(
                boxX + padX, textY,
                text=lineLabel, fill=screenFadeHex(labelColor, textAlpha), font=stageFont, anchor="w", tags="stage_captions"
            )
        screenCanvas.create_text(
            boxX + padX + nameW, textY,
            text=lineBody, fill=screenFadeHex(bodyColor, textAlpha), font=stageFont, anchor="w", tags="stage_captions"  # <-- change "#ffffff" to bodyColor here
        )

    screenDragState["rects"][track] = (minX, startY, maxX, startY + blockH)

    # Subtle grab outline when hovered or dragging
    if isFocused:
        screenCanvas.create_rectangle(
            minX - 2, startY - 2, maxX + 2, startY + blockH + 2,
            fill="", outline=palette["accent"], width=1, dash=(4, 3), tags="stage_captions"
        )

def screenRender(timelineSeconds=None):
    if screenCanvas is None:
        return

    cw = screenCanvas.winfo_width()
    ch = screenCanvas.winfo_height()
    if cw <= 1 or ch <= 1:
        return

    if timelineSeconds is None:
        timelineSeconds = screenGetPlayhead()

    # Calculate centered viewport using the active aspect ratio
    pad = 12
    availW = max(1, cw - pad * 2)
    availH = max(1, ch - pad * 2)
    aspect = screenBox["aspect"]
    if availW / availH > aspect:
        boxH = availH
        boxW = int(boxH * aspect)
    else:
        boxW = availW
        boxH = int(boxW / aspect)

    x0 = (cw - boxW) // 2
    y0 = (ch - boxH) // 2
    screenBox.update({"x": x0, "y": y0, "w": boxW, "h": boxH})
    screenDragState["rects"].clear()

    screenCanvas.delete("all")
    screenCanvas.create_rectangle(
        x0, y0, x0 + boxW, y0 + boxH,
        fill="#0d0d0d", outline="#3a3a3a", width=2, tags="stage_bg"
    )

    hasChat = bool(screenGetSections())
    hasTranscript = screenHasTranscript()

    # Empty state when neither chat sections nor a transcript exist yet
    if not hasChat and not hasTranscript:
        screenCanvas.create_text(
            x0 + boxW // 2, y0 + boxH // 2,
            text="No sections in output timeline",
            fill="#777777", font=("Roboto", 13), justify="center", tags="stage_placeholder"
        )
        return

    # Full 3x3 snap grid while dragging; single nonant highlight when hovering an active track
    if screenDragState["track"] is not None:
        screenDrawSnapGrid()
    elif screenDragState["hoverTrack"] is not None:
        hoverTrack = screenDragState["hoverTrack"]
        screenDrawZoneHighlight(screenPositions[hoverTrack], track=hoverTrack, showLabel=False)

    marginX = int(boxW * 0.02)

    # --- Render Generated Chat Track ---
    if hasChat:
        settings = screenGetSettings()
        fontChoice = settings.get("font", "Sans-serif")
        try:
            baseSize = max(1, int(settings.get("size") or "10"))
        except ValueError:
            baseSize = 10

        ytScale = max(0.25, 1.0 + (baseSize - 100) / 400.0)
        chatPx = max(7, int(boxH * 0.045 * ytScale))
        chatFont = screenGetFont(screenGetFontFamily(fontChoice), -chatPx)
        chatLineH = chatFont.metrics("linespace") + 2
        chatPadX = max(3, chatPx // 3)
        chatMaxW = max(50, boxW - (marginX * 2) - (chatPadX * 2))

        useSmallCaps = (fontChoice == "Small Caps")
        chatAlpha = max(0.0, min(1.0, float(settings.get("opacity", 100)) / 100.0))

        flatChat = []
        for name, body, color in screenGetActiveMessages(timelineSeconds):
            label = screenFormatSmallCaps(f"{name}: ", useSmallCaps) if name else ""
            msgText = screenFormatSmallCaps(body, useSmallCaps)
            for lineLabel, lineBody in screenWrapLine(chatFont, label, msgText, chatMaxW):
                flatChat.append((lineLabel, lineBody, color))

        screenDrawTrackLines("chat", flatChat, chatFont, chatLineH, chatPadX, chatMaxW, chatAlpha, "Chat (drag to move)")

    # --- Render Imported Audio Transcript Track ---
    if hasTranscript and TRANSCRIPT_IMPORTED:
        ccSettings = screenGetTranscriptSettings()
        ccFontChoice = ccSettings["font"]
        ccScale = max(0.25, 1.0 + (ccSettings["size"] - 100) / 400.0)
        ccPx = max(7, int(boxH * 0.045 * ccScale))
        ccFont = screenGetFont(screenGetFontFamily(ccFontChoice), -ccPx)
        ccLineH = ccFont.metrics("linespace") + 2
        ccPadX = max(4, ccPx // 3)
        ccMaxW = max(50, boxW - (marginX * 2) - (ccPadX * 2))
        ccSmallCaps = (ccFontChoice == "Small Caps")

        flatCC = []
        for rawLine in tsg_transcript.transcriptGetActiveLines(screenTranscript, timelineSeconds):
            formatted = screenFormatSmallCaps(rawLine, ccSmallCaps)
            for _, wrappedBody in screenWrapLine(ccFont, "", formatted, ccMaxW):
                flatCC.append(("", wrappedBody, "#ffffff"))

        screenDrawTrackLines(
            "transcript", flatCC, ccFont, ccLineH, ccPadX, ccMaxW,
            ccSettings["opacity"], "Transcript (drag to move)", bodyColor=ccSettings["color"])