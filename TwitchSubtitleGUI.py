# Standard Libraries
import os        # for handling download management, filepaths
import sys       # for assigning the icon, determining platform during fonts
import ctypes    # for setting Windows taskbar icon
import atexit    # to auto-delete tempfiles on close
import tempfile  # tempfiles for downloaded jsons
import bisect    # for searching message rows
import random    # for random colors
import colorsys  # colormanip for color highlights on moused-over sections
import threading # important for downloading
import queue     # for queueing multiple downloads
import json      # used to parse json files
import re        # used to identify chatter name colors from the json (viewerParseComment)
import tkinter   # used for viewer module
import tkinter.font as tkfont # monospace font for viewer module.

from datetime import datetime, timedelta    # importing time and date to get downloaded vod dates from first message.
from tkinter import filedialog, messagebox  # for imports and errors
from PIL import Image, ImageTk              # library for building the icon, conditional as don't really want this to bleed into the mac build
from pathlib import Path                    # filepaths for tempfiles, json label fallbacks

# Third Party Imports
import customtkinter                            # the basis for this entire GUI
from CTkToolTip import *                        # tooltips for shifter buttons!
from CTkRangeSlider import *                    # range sliders for
from tkinterdnd2 import DND_FILES, TkinterDnD   # for dragging and dropping files as import method
from chat_downloader import ChatDownloader      # for downloading from twitch urls directly NOTE: SPECIFICALLY Indigo128's fork, as Xenova's does <<NOT>> work

# Local Imports
import yttconverter # export conversion process!

# MEDIA SEARCH MODULE IMPORT
try:
    from tsg_mediasearch import initMediaSearch, mediaCheckUsername, mediaSearch
    MEDIA_SEARCH_IMPORTED = True
except ImportError:
    MEDIA_SEARCH_IMPORTED = False

# SCREEN PREVIEW MODULE IMPORT
try:
    from tsg_screenpreview import (
        initScreenPreview, screenRender, screenRefreshFromSettings,
        screenGetAnchor, screenGetTranscript, screenGetTranscriptSettings,
        screenLoadTranscriptFile
    )
    SCREEN_PREVIEW_IMPORTED = True
except ModuleNotFoundError:
    SCREEN_PREVIEW_IMPORTED = False
    def screenRender(*args, **kwargs): pass
    def screenRefreshFromSettings(*args, **kwargs): pass
    def screenGetAnchor(*args, **kwargs): return {"ap": 6, "ah": 0, "av": 100, "ju": 0}
    def screenGetTranscript(): return None
    def screenGetTranscriptSettings(): return {"font": "Sans-serif", "size": 100, "opacity": 1.0, "color": "#ffffff"}
    def screenLoadTranscriptFile(*args, **kwargs): return False

'''
    ================== COMPILING NOTES ==================

    please first add to your python environment:
        * tkinterdnd2, 
        * pillow,
        * indigo128's chatdownloader fork 

    NOTE:
    * tkinterdnd2
    WIN: python -m pip install tkinterdnd2
        or
    MAC: python3 -m pip install tkinterdnd2

    NOTE:
    * pillow
    WIN: python -m pip install pillow
        or
    MAC: python3 -m pip install pillow

    NOTE:
    For ChatDownloader library, MAKE SURE to use Indigo128's fork.
    If you installed Xenova's ChatDownloader, run this:
        pip uninstall -y chat-downloader
    Then run this:
        pip install git+https://github.com/Indigo128/chat-downloader.git@all_current_fixes

    NOTE FOR COMPILING:
    Compile with:
    python -m PyInstaller --noconsole --onefile --collect-all customtkinter --collect-all chat_downloader --collect-all CTKRangeSlider --collect-all tkinterdnd2 --collect-all CTkToolTip --collect-all PIL --add-data "icons/icon.ico;icons" --icon=icons/icon.ico TwitchSubtitleGUI.py
        or, for Mac
    python3 -m PyInstaller --noconsole --onefile --collect-all customtkinter --collect-all chat_downloader --collect-all CTKRangeSlider --collect-all tkinterdnd2 --collect-all CTkToolTip --collect-all PIL --add-data "icons/icon.icns:icons" --icon=icons/icon.icns TwitchSubtitleGUI.py    

'''

# -------------------------------------------------------------------------------------------------------------------------------------------------------
# Class Wrapper (to allow drag-and-drop) (if we decide we don't want this, very easy to remove, just reassign "app" class to customtkinter accordingly)
# -------------------------------------------------------------------------------------------------------------------------------------------------------

class CTkDnD(customtkinter.CTk, TkinterDnD.DnDWrapper):

  def __init__(self, *args, **kwargs):
    super().__init__(*args, **kwargs)
    self.TkdndVersion = TkinterDnD._require(self)

# --------------------------------------------------------------------------
# Icon Resources
# --------------------------------------------------------------------------

def getIconPath(relativePath):
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relativePath)

if sys.platform == "win32":
  ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
      "ttvsubgui.ttvsubgui.1"
  )

# Prevent CTkTopLevel from overwriting inherited parent icons
if hasattr(customtkinter.CTkToplevel, "_windows_set_titlebar_icon"):
    customtkinter.CTkToplevel._windows_set_titlebar_icon = lambda self: None

'''
To update the icon file from a different png and not a dopey cat:

Make ".ico" file for  WIN: 
    python -c "from PIL import Image; Image.open('icons/icon.png').save('icons/ico.ico')"    

        or

Make ".icns" file for MAC: 
    python3 -c "from PIL import Image; Image.open('icons/icon.png').save('icons/ico.icns')"
'''

# --------------------------------------------------------------------------
# Exceptions
# --------------------------------------------------------------------------

class EmptyChatError(Exception):
    """Raised when downloaded chat is evidently empty."""
    pass

class NonMediaError(Exception):
    """Raised when user attempts to download a Twitch user's profile page."""
    pass

class ZeroLengthError(Exception):
    """Raised when a chat file has no concept of time."""
    pass

# --------------------------------------------------------------------------
# Startup Stuff
# --------------------------------------------------------------------------

# I guess we're hard coding a dark theme.
customtkinter.set_appearance_mode("dark")
customtkinter.set_default_color_theme("dark-blue")

#NOTE: Updated the app class to "CTkDnD" to allow drag and drop feature.
app = CTkDnD()  # creates the window
TkinterDnD.require(app) # for the class wrapper

app.geometry("1000x800")
app.resizable(True, True) #The timelines needed just a bit of encouragement. Resizing works now.

# Adding a little midwest whimsy never hurts
titleBits = ["How Do You Know It's Not Armadillo Shells?",
             "Green Squirrel in Pretty Bad Shape",
             "Monica Lewinskibidi",
             "*Equip Sunglasses*",
             "Feal Like Crab",
             "My Dad Told Me To Write a Nice One For Nana So This Is It",
             "This Software Is Called It's Called What's It Called",
             "Smahccked My Head Awf",
             "I Replied To Tyler With Three Blue Cars",
             "The Soundtrack to Missing a Slam Dunk",
             "I Don’t Think It’s the Right Time for Emojis",
             "Slumdog Scungillionaire",
             "Drink Milk and Run",
             "If You Had Spun Out In Your Oldsmobile, This Probably Wouldn’t Have Happened",
             "The Hammer Guy Is At It Again",
             "I Hate the Gooey Disk",
             "Pluto Was Never Really a Planet Either Even",
             "Please Don’t Cry, You Have Swag",
             "Mix Master Wade on the Beat",
             "Visited Salmon, I Mean Transit Balcony"]

titleBit = random.choice(titleBits) #very very important
app.title(f"TwitchChatSubber   —   {titleBit}")
app.focus_force()

raw_icon = None
# ICONS: Windows Icon
if sys.platform == "win32":
    icon_path = getIconPath("icons/icon.ico")           # executable icon will retain icon information
    app.iconbitmap(icon_path)                           # set windows taskbar icon
    raw_icon = Image.open(icon_path).convert("RGBA")
    tk_icon = ImageTk.PhotoImage(Image.open(icon_path)) # uses pillow to convert .ico into an image object to prevent garbage collection
    app.iconphoto(True, tk_icon)                        # push imagetk thing into window manager icon slot
    app.after(250, lambda: app.iconbitmap(icon_path))   # safeguard

# ICONS: Mac Icon
elif sys.platform == "darwin":
    try:
        COMPILED = getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS") # Not running from VSCode
        pathString = "icons/icon"
        pathString += ".icns" if COMPILED else ".png"
        icon_path = getIconPath(pathString)
        raw_icon = Image.open(icon_path).convert("RGBA")
        icon = tkinter.PhotoImage(file=getIconPath(pathString))
        app.after(250, lambda: app.iconphoto(True, icon))

    except Exception as e:
        print(f"Could not load macOS window icon: {e}")

viewerIcon = None # Initialize the icon in case for some reason we don't have one.
if raw_icon is not None:
    watermark = raw_icon.resize((96, 96), Image.Resampling.LANCZOS)
    r, g, b, a = watermark.split()
    opacity = 0.6
    faded = Image.merge("RGBA", (r, g, b, a.point(lambda px: int(px * opacity))))
    dimmed = Image.alpha_composite(Image.new("RGBA", watermark.size, (32, 32, 32, 100)), faded)
    viewerIcon = ImageTk.PhotoImage(dimmed)

# Colors
brightColors = [ # Some hand-picked OKLCH colors
    "#973c5d", "#964601", "#4c6c01", "#04733a",
    "#007078", "#0164a3", "#5c52a3", "#824387"]
yetDarkerColors = [ # Hand-picked darker, desaturated equivalents for visualizer.
  "#4d2634", "#5a4234", "#343d1f", "#234132",
  "#224143", "#304a5b", "#474466", "#5e4c5f"]
TwitchUserColors = ( # Random colors directly from Twitch for unassigned name colors
    "#0000FF", "#8A2BE2", "#5F9EA0", "#D2691E", "#FF7F50",
    "#1E90FF", "#B22222", "#DAA520", "#008000", "#FF69B4",
    "#FF4500", "#FF0000", "#2E8B57", "#00FF7F", "#9ACD32",)
lastColors = ["#000000", "#000000", "#000000", "#000000"] # Ensures that the last 4 colors aren't repeats

# Chatlog source management global variables
jsonData = []       # List of dictionaries for full chatlogs. "path", "name", "endTime"
currentJson = -1    # The index of the current JSON in jsonData

# Section management global variables
sections = []       # List of dictionaries. "jsonIndex", "start", "end", "button", "ogIndex", "color", "darkerColor"
currentSection = -1  # The index of the current section in sectionList

# Timeline and specific numeric global variables.
timelineMinx = 50   # The lefthand side of the timelines.
timelineMaxx = 950  # The righthand side of the timelines.
timelineMark = 8    # The delta y values of each mark on the timeline
jsonLine = 90       # The y values of the current chatlog timeline.
yttLine = 240       # The y values of the output timeline.

# Timeline slider global variables
chatlogPlayheadValue = 0      # Global variable storing first timeline playhead value for access.
outputPlayheadValue = 0       # Global variable storing second timeline playhead value for access.
rangePlayheadValue = 0        # Global variable storing last move range slider handle value. Literally ony used when creating or updating a section to move to one of the ends.
rangeSliderValues = {}        # Global dict storing keys assigned TRIPLES representing slider range left, right handle values AND slide ranger length.
rangeSpacerDefaults = 300     # Fixed value of added 5 minutes (to set section size) for "ranges" to give spacers in order to make ranges useful when "selecting" the spacer "json". 12 hours still the actual max.

# Viewer global variables
viewerTimes = []                    # Stored message times for viewer interaction with sliders
settingsSmallCaps = False           # Global check for if "Small Caps" font is enabled
viewerFontCache = {}                # Caching the fonts fixes the glitching with the interface during font changes

# Output global variables (to store viewer's output mode data)
outputTimes = []             # Stores all OUTPUT message times, used for bisect searching section endpoints
outputText = ""              # Cached text string
outputRanges = {}            # Cached tag ranges
outputStampWidth = 0         # Cached timestamp column width
outputFirstRows = {}         # Cached tracks section starting times
outputUseCache = False       # IF CALLED TRUE, tells viewerBuildOutput to use the above cached values or rebuild them from scratch.
outputJumppoint = "playhead" # Determines whether user last touched Output timeline playhead, or sections shelf. Determines what Viewer displays when returning to Output mode.

# Import related global variables
importState = {             # Holds state for queued URL downloads
    "queue": queue.Queue(),     # Holds vod_url, card tuples
    "running": False,           # Flag preventing multiple background download workers from spawning
                                    # False: No current download; True: There is a download happening
    "lock": threading.Lock(),   # Prevent simultaneous changes to the running flag
                                    # Unlocked: Safe to change "running" state; Locked: Another thread checking "running"
    "pending": [],              # List of placeholder CTkButton cards
    "cancelled": []             # List of cancelled buttons for downloaderLoop to skip/abort
    }

# Tempfile global variables
tempDownloads = [] #Any file downloaded by URL will be added to this list to be removed on shutdown
tempDir = tempfile.gettempdir()

# Viewer module global variables
viewerDefaultColor = "#bbbbbb"   # NOTE: CURRENTLY UNUSED, REPLACED BY TwitchUserColors. Used when a chatter has no color in the json
viewerSection = -1                 # Index in sectionList of the selected section, or -1 when a plain chatlog is shown
viewerOutputSection = -1           # hold on to the LAST KNOWN viewerSection for Output mode

# --------------------------------------------------------------------------
# ==== Functions Sections ======== #
# --------------------------------------------------------------------------

# --------------------------------------------------------------------------
# ALL GENERAL HELPERS
# --------------------------------------------------------------------------
# Helpers: Colors

# Lifts a hex color's lightness while keeping its hue and saturation intact
def helpBrightenHex(hexColor, boost=0.22):
    r, g, b = (int(hexColor[i:i+2], 16) / 255.0 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    r, g, b = colorsys.hls_to_rgb(h, min(1.0, l + boost), s)
    return f"#{round(r * 255):02x}{round(g * 255):02x}{round(b * 255):02x}"

# --------------------------------------------------------------------------
# Helpers: Keypress input related

# Keyboard Input
def KeyPress(event): #No switch statement cus I don't want to mess with python versions
    global currentSection, viewerSection
    if event.keysym == "Up":
        if currentSection > 0:
            sectionSwap(currentSection, currentSection - 1)
    elif event.keysym == "Down":
        if currentSection < len(sections) - 1:
            sectionSwap(currentSection, currentSection + 1)
    elif event.keysym == "Delete":
        if not isinstance(app.focus_get(), customtkinter.CTkEntry):
            sectionDelete(currentSection)  # Let the entry handle Delete normally

def callUp():
    app.event_generate("<Up>")
def callDown():
    app.event_generate("<Down>")
def callDelete():
    app.event_generate("<Delete>")

# --------------------------------------------------------------------------
# Helpers: Timestamp helpers

# Converts params into seconds.
def helpStampToSec(hours, minutes, seconds):
    sec = hours * 3600 + minutes * 60 + seconds
    return sec

# Converts seconds into a timecode string.
def helpSecToString(seconds):
    hours = int(seconds // 3600)
    seconds = seconds % 3600
    minutes = int(seconds // 60)
    seconds = seconds % 60
    if seconds % 1 == 0:
        # If whole number seconds.
        return f"{hours:02}:{minutes:02}:{int(seconds):02}"
    else:
        # If there are fractional seconds. Take off unnecessary zeroes from the right.
        return f"{hours:02}:{minutes:02}:{seconds:05.2f}".rstrip('0')

# --------------------------------------------------------------------------
# Helpers: Timeline info getters

# Always returns a list of section-shaped dicts: real sections if any exist,
# otherwise the full selected source as a single fallback entry.
def getSectionsOrSource():
    if sections:
        return sections
    if 0 < currentJson < len(jsonData):  # > 0 skips -1 and the hidden Spacer at index 0
        source = jsonData[currentJson]
        return [{
            "jsonIndex": currentJson,
            "start": 0,
            "end": source["endTime"],
            "color": source.get("color", "#1f538d"),
            "darkerColor": source.get("darkerColor", "#112e4d"),
            "ogIndex": -1,
        }]
    return []

# Returns the total time elapsed in the output file.
def getYTTDuration():
    totalTime = 0
    for section in getSectionsOrSource():
        totalTime += section["end"] - section["start"]
    return totalTime

# Returns a list of all the starting times of the sections relative to each cumulative addition.
def getSectionStarts():
    totalTime = 0
    starts = []
    for section in getSectionsOrSource():
        starts.append(totalTime)
        totalTime += section["end"] - section["start"]
    starts.append(totalTime)
    return starts

# --------------------------------------------------------------------------
# Helpers: Download related helpers

# For tempfile management, extracts VOD ID for use as a backend label.
def downloaderWriteID(vod_url):
    # Filename handling for downloaded temp files, based on vod ID number.
    if "www.twitch.tv/" and "videos/" in vod_url:
        return vod_url.strip().split("videos/")[-1].split("?")[0]
    elif "www.twitch.tv/" and "/clip/" in vod_url:
        return vod_url.strip().split("clip/")[-1].split("?")[0]
    elif "clips.twitch.tv/" in vod_url:
        return vod_url.strip().split("clips.twitch.tv/")[-1].split("?")[0]
    else:
        return str(random.randint(1, 1000000))

# Takes downloaded Twitch chat
# and formats it to best fit the
# style that the rest of this program expects.
def downloaderFormatComment(comment):
    return {
        'commenter': {
                'display_name': comment.get('author', {}).get('display_name', '')
        },
        'message': {
                'body': comment.get('message', ''),
                'user_color': comment.get('author', {}).get('colour')
        },
        'content_offset_seconds': comment.get('time_in_seconds', 0.0)
    }

# Writes the string for the Chatlog list labels.
def downloaderWriteLabel(metadata, vod_chat):
    # TODO: Make the logical organization of this less messy?
    if vod_chat:
        media_type = getattr(vod_chat, 'video_type', 'unknown')
        if media_type == "video":
            return f"{metadata['streamer']}, {metadata['date']}\nGame: {metadata['game']}"
        elif media_type == "clip":
            return f"Clip: {metadata['date']}"
        else:
            return f"Invalid Chatlog"
    else:
        return f"{metadata['streamer']}, {metadata['date']}\nGame: {metadata['game']}"

# Some VODs have a strange quirk where 
# messages go further than VOD metadata suggests.
# Fall back to last message as max length if so.
def downloaderCheckDuration(comments, duration):
    if not comments:
        return duration
    elif(comments[-1].get('content_offset_seconds') > duration):
        return comments[-1].get('content_offset_seconds')
    else:
        return duration

# --------------------------------------------------------------------------
# IMPORTS 
# --------------------------------------------------------------------------

# If a card fails and disappears while another file is added, card positions need to be re-sorted
# Otherwise large gaps appear
def importSortPending():
    for cardNum, card in enumerate(importState["pending"], start=1):
        if card.winfo_exists():
            card.grid(row=(len(jsonData) - 1) + cardNum, column=0, padx=5, pady=2, sticky="ew")

# Allows user to drag and drop files in!
def importFileDrop(event):
    dropped_files = app.tk.splitlist(event.data)

    for droppedFile in dropped_files:
        if droppedFile.lower().endswith(".json"):
            importFileJSON(droppedFile)
        elif SCREEN_PREVIEW_IMPORTED and droppedFile.lower().endswith((".srt", ".vtt", ".sbv")):
            if screenLoadTranscriptFile(droppedFile):
                viewerModeSelect("Screen Preview")
        else:
            messagebox.showerror("Import Failed", f"Please drop a valid Twitch JSON chat log.",)

#Opens JSON file picker, imports, and adds data to jsonData
def importFileJSON(droppedFile=None):

    promptUser = True if not droppedFile else False

    # Placeholder "Importing..." card
    # (BEFORE filedialog process because
    #  it seems to take the longest.)
    firstCard = customtkinter.CTkButton(
        master=jsonShelf,
        text="Importing...",
        state="disabled",  # Prevent clicking while loading
        fg_color="#374c64"  # Greyer color for loading state
    )
    firstCard.grid(row=len(jsonData) + len(importState["pending"]), column=0, padx=5, pady=2, sticky="ew")

    # Prompt user for JSON.
    if promptUser:
        filePaths = filedialog.askopenfilenames(
            title="Import JSON files",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )

    if droppedFile:
        filePaths = (droppedFile,)

    if not filePaths:
        # Delete "Importing..."" card if import is missing.
        app.after(0, firstCard.destroy)
        return

    app.update_idletasks()

    for filePath in filePaths:
        # Create a placeholder "Importing..." card
        if firstCard is not None:
            jsonCard = firstCard
            firstCard = None
        else:
            # Make more placeholder cards if there's more imports coming
            jsonCard = customtkinter.CTkButton(
                master=jsonShelf,
                text="Importing...",
                state="disabled",  # Prevent clicking while loading
                fg_color="#374c64"  # Greyer color for loading state
            )
            jsonCard.grid(row=len(jsonData) + len(importState["pending"]), column=0, padx=5, pady=2, sticky="ew")

        # Attempt import of JSON file.
        try:
            with open(filePath, "r", encoding="utf-8") as json_file:
                imported_data = json.load(json_file)
        except (OSError, json.JSONDecodeError) as error:
            # Delete "Importing..."" card if import fails to read.
            messagebox.showerror("Import Failed", f"Could not load this JSON file:\n{error}")
            app.after(0, jsonCard.destroy)
            continue

        # Take stream info metadata to create chatlog label.
        json_metadata = importQueryJSON(imported_data)

        # Write label info
        json_label = f"{json_metadata['streamer']}, {json_metadata['date']}\nGame: {json_metadata['game']}"
        duration = json_metadata.get('duration', 0)

        try: # Reject zero-length logs, typical sign of malformed JSON.
            if duration == 0:
                raise EmptyChatError

            # Warn the user if the chatlog is devoid of comments, but let them use it if they want to for some ungodly reason.
            if json_metadata.get('comments') == []:
                json_label += ", WARNING: EMPTY"
                app.after(0, lambda: messagebox.showwarning("Import Warning", f"No messages found for this file."))

            # If some data is missing, fallback to filename.
            if(not (json_metadata['streamer'] or json_metadata['game'] or json_metadata['date'])):
                json_label = Path(filePath).stem

            # Attach this JSON to the chain of chatlog information.
            jsonData.append({"path":filePath, "name":json_label, "endTime":duration, "button": jsonCard, "color": "#1f538d", "darkerColor": "#112e4d"})
            jsonCard.grid(row=len(jsonData) - 1, column=0, padx=5, pady=2, sticky="ew")
            importSortPending()

            # Update "Importing..." card to reflect the JSON's info.
                # "jsonData" as a list of dicts, containing: 
                # filepath, vod label, length, comments 
                # "comments" as list of dicts, containing commenter, messages, and content_offset_seconds
            jsonCard.configure(
                text=str(len(jsonData)-1)
                + " - " + jsonData[-1]["name"]
                + "\nDuration: "
                + "("
                + str(timedelta(seconds=duration)) + ")",
                state="normal",
                fg_color="#1f538d", hover_color="#14375e",
                command=lambda index=len(jsonData) - 1: jsonSelect(index)
            )
        except EmptyChatError as error:
            app.after(0, jsonCard.destroy)
            messagebox.showerror("Import Failed", "Imported file has invalid time data.")
            continue

        app.update_idletasks()

    if len(jsonData) > 1:
        jsonSelect(len(jsonData) - 1)

    viewerModeSelect(viewerModeButtons.get())

# NOTE: Make sure to build ChatDownloader with
# this specific build of chat-downloader.
# pip install git+https://github.com/Indigo128/chat-downloader.git@all_current_fixes

def importDownloadURL(urlPreset=None):

    if urlPreset is None:
        # Prompt user for URL
        dialog = customtkinter.CTkInputDialog(
                text=
                "Enter Twitch VOD URL below:\n\nOR\n\nEnter a username to browse:"
                    if MEDIA_SEARCH_IMPORTED else 
                "Enter Twitch VOD or Clip URL below:",

                title="Download Chat from Twitch",
                font=("Roboto", 15)
        )

        # Move the prompt a just below the button
        app.update_idletasks() #ask app to finish what it's doing first
        x = max(0, app.winfo_x() + 10)
        y = max(0, app.winfo_y() + 120)
        dialog.geometry(f"+{x}+{y}")

        # Initiate the dialog process. Abort if nothing input or cancelled.
        urlInput = dialog.get_input()
        if urlInput is None:
            return

        # Check if the input is actually a username.
        if MEDIA_SEARCH_IMPORTED:
            username = mediaCheckUsername(urlInput)
            if username:
                mediaSearch(username)
                # If input is a username, abort and switch to downloader to media search mode.
                return
    else:
        # Oh? Was something passed in? Take whatever is passed in.
        urlInput = urlPreset

    # Separate out any URLs in case there are multiple!
    def parseURLs(vod_urls):
        pattern = r'(?:https?://|www\.|clips\.twitch\.tv/|twitch\.tv/)(?:(?!(?:https?://|www\.|clips\.twitch\.tv/|twitch\.tv/))[^\s,])+'
        return re.findall(pattern, vod_urls, flags=re.IGNORECASE)

    # Sort input into a list format
    urlList = parseURLs(urlInput)
    urlCount = len(urlList)
    urlCards = []
    if not urlList: # If nothing was input, report to user.
        messagebox.showwarning("Import Failed", "Please enter a valid Twitch VOD or Clip URL.")
        return

    # Create placeholder cards
    for num, url, in enumerate(urlList, start=1):
        text = f"Downloading...\n0%"
        urlCard = customtkinter.CTkButton(
            master=jsonShelf,
            text=f"{text}\n0%",
            state="disabled",
            fg_color="#644040"
        )
        # Add pending card to list of pending cards
        importState["pending"].append(urlCard)

        if len(importState["pending"]) > 1:
            urlCard.configure(text="Download\nQueued...")

        # Place card in jsonShelf appropriate row
        urlCard.grid(row=(len(jsonData) - 1) + len(importState["pending"]), column=0, padx=5, pady=2, sticky="ew")

        # Cancel button destroys its parent card.
        def onCancel(card=urlCard):
            if card not in importState["cancelled"]:
                importState["cancelled"].append(card)
            if card in importState["pending"]:
                importState["pending"].remove(card)
            if card.winfo_exists():
                card.destroy()
            importSortPending()

        # Little button to cancel a download.
        cancelCard = customtkinter.CTkButton(
            master=urlCard,
            text="✕",
            width=12,
            height=12,
            font=("Roboto", 8),
            corner_radius=3,
            border_spacing=0,
            fg_color="#644040",
            hover_color="#5c1e1e",
            bg_color="#644040",
            command=onCancel
        )
        cancelCard.place(relx=1.0, rely=0.0, anchor="ne", x=-4, y=4)
        cancelCard.lift()

        # Add current card to queue of downloads
        importState["queue"].put((url, urlCard, cancelCard))

    # Initiate downloader loop only if one isn't already running
    with importState["lock"]:
        if importState["running"]:
            return
        importState["running"] = True

    # Inner function for downloading via ChatDownloader library.
    def downloadLoop():
        try:
            while True:                 # Keep going until empty queue
                try:
                    vod_url, urlCard, cancelCard = importState["queue"].get_nowait()
                except queue.Empty:
                    with importState["lock"]:
                        if importState["queue"].empty():
                            importState["running"] = False
                            break
                    continue

                    # End download task for cancelled downloads. 
                if urlCard in importState["cancelled"]:
                    importState["cancelled"].remove(urlCard)
                    importState["queue"].task_done()
                    continue

                # Update next-up card
                app.after(0, lambda card=urlCard: card.configure(text="Downloading...\n0%") if card not in importState["cancelled"] and card.winfo_exists() else None)
                
                try:
                    # == DOWNLOAD GENERATOR INIT ==
                    # Download chat "generator"(?) object using ChatDownloader library.
                    vod_chat = ChatDownloader().get_chat(vod_url)

                    # == RAISE EXCEPTIONS ==
                    # -----------------------------------------------------------
                    # Raw username links lock up Chat Downloader.
                    # Don't let them do that!!!
                    if getattr(vod_chat, 'status', '') in ['live', 'upcoming']:
                        raise NonMediaError()
                    
                    # Check the first message and STORE it, 
                    # Messages are otherwise LOST due to how "generator"  
                    # objects like "chat_downloader.sites.common.Chat" work.
                    try:
                        first_message = next(vod_chat)
                    except StopIteration: #Nothing found, stop.
                        raise EmptyChatError()
                    # -----------------------------------------------------------

                    #  == LABEL ==
                    # Get metadata for label information.
                    vod_metadata = importQueryVOD(vod_chat, first_message) #metadata dict
                    vod_label = downloaderWriteLabel(vod_metadata, vod_chat) #label string
                    vod_duration = vod_metadata.get('duration', 0) #shortens stuff later

                    # == INIT TEMPFILE ==
                    # Create tempfile for storing the downloaded JSON with a relevant ID.
                    vod_id = downloaderWriteID(vod_url)
                    vod_tempfile = str(Path(tempDir) / f"temp_chat_{vod_id}.json")
                    tempDownloads.append(vod_tempfile)

                    # Format JSON comments into expected format for converter.
                    downloadedComments = [downloaderFormatComment(first_message)]
                    lastPercent = -1
                    for vod_message in vod_chat:
                        if urlCard in importState["cancelled"]:
                            break

                        # Formatted comment info, get time for %
                        comment = downloaderFormatComment(vod_message)
                        time = comment.get("content_offset_seconds")

                        # Append comment to new list
                        downloadedComments.append(comment)

                        # Update "Downloading..." card to represent download progress.
                        percent = int(time / vod_duration * 100) if vod_duration > 0 else 0

                        if percent != lastPercent:
                            lastPercent = percent
                            # Change to app.after for thread safety, .configure from background thread is not thread safe
                            app.after(0, lambda card=urlCard, percent=percent: card.configure(text=f"Downloading...\n{percent}%") if card not in importState["cancelled"] and card.winfo_exists() else None)

                    # End download task for cancelled downloads. 
                    if urlCard in importState["cancelled"]:
                        importState["cancelled"].remove(urlCard)
                        importState["queue"].task_done()
                        continue

                    # == CHECK FOR WEIRD TIMES ==
                    # For some reason, some VODs have messages LATER 
                    # than the stream length according to metadata!
                    # Fall FORWARD to last comment timecode if so.
                    vod_duration = downloaderCheckDuration(downloadedComments, vod_duration)

                    # == WRITE TO TEMP FILE ==
                    # Dump formatted comments into a temp file,
                    # allows the program to treat all chatlogs
                    # agnostically between downloaded or file-imported
                    with open(vod_tempfile, "w", encoding="utf-8") as f:
                        json.dump({"comments": downloadedComments}, f, ensure_ascii=False, indent=4)

                # == Exceptions ==
                # Warnings for any invalid URLs:
                except NonMediaError as error:
                    def NonMediaException(card=urlCard): # card destruction and queue manipulation in one tick for thread safety
                        if card in importState["pending"]:
                            importState["pending"].remove(card)
                        card.destroy()                          # delete failed "Downloading..." card
                        importSortPending()
                        messagebox.showwarning("Import Failed", "Please enter a VOD or Clip URL, not a channel link.")
                    app.after(0, NonMediaException)
                    importState["queue"].task_done()
                    continue

                # Warn the user if the downloaded VOD has no comments,
                # Unfortunate, but it does happen.
                except EmptyChatError as error:
                    def EmptyChatException(card=urlCard, url=vod_url): # card destruction and queue manipulation in one tick for thread safety
                        if card in importState["pending"]:
                            importState["pending"].remove(card)
                        card.destroy()                          # delete failed "Downloading..." card
                        importSortPending()
                        messagebox.showwarning("Import Failed", f"No messages found for this VOD:\n{url}")
                    app.after(0, EmptyChatException)
                    importState["queue"].task_done()
                    continue

                # Any other errors.
                except Exception as error:
                    # Inheriting exceptions from chat_downloader.errors
                    def ExceptionDownloader(card=urlCard, url=vod_url, error=error): # card destruction and queue manipulation in one tick for thread safety
                        if card in importState["pending"]:
                            importState["pending"].remove(card)
                        card.destroy()                          # delete failed "Downloading..." card
                        importSortPending()

                        errorDict = {   "VideoUnavailable": "Video Does Not Exist",
                                        "NoChatReplay" : "No Messages",
                                        "VideoNotFound" : "Unresolvable Video ID",
                                        "SiteNotSupported" : "Check your URL",
                                        "RetriesExceeded" : "Rate Limited",
                                        "ParsingError" : "Parser Broke",
                                        "UserNotFound" : "Invalid URL Format"}
                        
                        errorType = errorDict.get(type(error).__name__, type(error).__name__)

                        messagebox.showerror(f"Import Failed: {errorType}", f"Could not fetch chat from URL:\nhttp://www.{url}\n\n{error}")
                    app.after(0, ExceptionDownloader)
                    importState["queue"].task_done()
                    continue

                ui_done = threading.Event()

                # Inner INNER function:
                # If successful download, attach VOD info to chatlog chain "jsonData".
                    # "jsonData" as a list of dicts, containing: 
                    # filepath, vod label, length, comments 
                    # "comments" as list of dicts, containing commenter, messages, and content_offset_seconds

                # Params changed to be explicit to capture current loop's variables
                def update_ui(card=urlCard, path=vod_tempfile, name=vod_label, duration=vod_duration, comments=downloadedComments, cancelCard=cancelCard):
                    try:
                        # Was a card deleted at the last second? Clean up then.
                        if card in importState["cancelled"] or not card.winfo_exists():
                            if card in importState["cancelled"]:
                                importState["cancelled"].remove(card)
                            return
        
                        # Successful download? Get rid of the cancel button.
                        if cancelCard.winfo_exists():
                            cancelCard.destroy()

                        # Successful download? Clean pending list.
                        if card in importState["pending"]: # Don't crash if there's no card to remove from pending list
                            importState["pending"].remove(card) # Remove completed download from pending list

                        # Update jsonData list.
                        jsonData.append({"path": path, "name": name, "endTime": duration, "comments": comments, "button": card, "color": "#7a2b2b", "darkerColor": "#471a1a"})
                        
                        # Index of current card
                            # If there is jsonData[0] (spacer) and jsonData[1], 
                            # then len(jsonData) == 2 to get to [1], 
                            # so subtract 1
                        index = len(jsonData) - 1

                        # Update the "downloading" label to reflect the VOD's information
                        card.configure(
                            text=f"{index} - {name}\nDuration: ({timedelta(seconds=duration)})",
                            state="normal",
                            fg_color="#7a2b2b", hover_color="#5c1e1e",
                            command=lambda index=index: jsonSelect(index)
                        )
                        card.grid(row=index, column=0, padx=5, pady=2, sticky="ew")
                        importSortPending() # Make sure cards are in the right place with no empty spaces in case one fails

                        # Only auto-select when no more URLs are waiting in the queue
                        if importState["queue"].empty():
                            jsonSelect(index)
                    finally:
                        ui_done.set()
                # Update UI after thread completes.
                app.after(0, update_ui)
                ui_done.wait()
                importState["queue"].task_done()

        finally:
            with importState["lock"]:
                importState["running"] = False

    # Entire program froze during download 
    # unless threading was brought in.
    threading.Thread(target=downloadLoop, daemon=True).start()
    viewerModeSelect(viewerModeButtons.get())

# Pokes around the esoteric Chat-Downloader backend to try and get
# things like game data and streamer name for the Chatlog labels.
# Returns a dictionary for the label.
def importQueryVOD(vod_chat, first_message):

    # Run query for metadata.
    vod_query = [{'operationName': 'VideoMetadata', 'variables': {'channelLogin': '', 'videoID': vod_chat.id}}]
    vod_data = vod_chat.site._download_gql(vod_query)[0]['data']['video']

    # Build label elements for "Imported Chatlogs" UI.
    vod_streamer = vod_data.get('owner', {}).get('displayName') if vod_data else "Unknown"
    vod_game = vod_data.get('game', {}).get('displayName') if vod_data and vod_data.get('game') else "Unknown"
    vod_utc = first_message.get('timestamp', 0)
    vod_date = datetime.fromtimestamp(vod_utc / 1000000).strftime(f"%m/%d/%y")
    vod_duration = getattr(vod_chat, 'duration', 0)

    # Clips struggle to provide information, so force some formatting.
    media_type = getattr(vod_chat, 'video_type', 'unknown')
    if media_type == "clip":
        streamer = 'Clip'

    # Return as metadata dictionary.
    return {
        "streamer": vod_streamer,
        "game": vod_game,
        "date": vod_date,
        "duration": vod_duration
    }

# Parses the imported JSON file to find information
# like streamer name, game name.
# If those can't be found, handle it accordingly.
# Return dictionary for the label. Return comments in dictionary as well
# in order to account for malformed "list" style chatlog JSONs with only chat.
def importQueryJSON(imported_data, json_comments = []):

    # Handling weird formatting in some JSON files.
    if type(imported_data) == list:
        # Some JSON downloaders seem to download as a list of comments only.
        # Force format to being a dictionary. Turn JSON list into the 'comments' block.
        json_comments = imported_data
        imported_data = {'comments': imported_data}
    else:
        json_comments = imported_data.get('comments', []) if imported_data else None

    # Extract higher level data.
    json_video_data = imported_data.get('video') if imported_data else None
    json_streamer_data = imported_data.get('streamer') if imported_data else None
    json_chapter_data = json_video_data.get('chapters', []) if json_video_data else None

    # Define date.
    json_date_data = str(json_video_data.get('created_at')) if json_video_data else None
    json_date_part = json_date_data.split("T")[0] if json_date_data else '00-00-00'
    year, month, day = json_date_part.split("-")

    # Create label. Get duration from metadata, otherwise fall back to last message time value.
    json_streamer = json_streamer_data.get('name') if json_streamer_data else 'Unknown'
    json_game = json_chapter_data[0].get('gameDisplayName') if json_chapter_data and len(json_chapter_data) > 0 else 'Unknown'
    json_date = f"{month}/{day}/{year[-2:]}" if json_date_data != None else 'Unknown Date'
    json_lastmsg = json_comments[-1] if json_comments else None
    json_lastsec = json_lastmsg.get("content_offset_seconds", json_lastmsg.get("time_in_seconds", 0)) if json_comments else 0
    json_duration = json_video_data.get('end', 0) if json_video_data else json_lastsec

    # There are some strange cases where 
    # chat message timestamps extend beyond metadata stream length.
    if(json_lastsec > json_duration):
        json_duration = json_lastsec

    # Return as metadata dictionary, along with "comments" to be parsed for time.
    return{
        'streamer': json_streamer,
        'game': json_game,
        'date': json_date,
        'duration': json_duration,
        'comments': json_comments
    }

# --------------------------------------------------------------------------
# EXPORT
# --------------------------------------------------------------------------

# The primary merging implementation, sends data to Berrin's converter and executes it.
def exportYTT():

    if len(sections) == 0:
        if len(jsonData) == 1:
            messagebox.showwarning("Export Error", "No sources or sections.\n\nNothing to export!")
            return
        elif 0 < currentJson < len(jsonData):
            ExportOnlySource = messagebox.askokcancel("Export Warning", "No sections created.\n\nExport selected source?")
            name = f" - {(jsonData[currentJson].get("name") or "").replace("\n", " - ").replace("/", "-")}"
            name = re.sub(r'[\\:*?"<>|\r]', "", name).strip(" .")   # ugh tedious getting rid of unsaveable characters
            if ExportOnlySource == False:
                return
        else:
            messagebox.showwarning("Export Error", "No source selected.\n\nNothing to export!")
            return
    else:
        ExportOnlySource = False
        name = ""

    # Ask the user for where to save the output and as what?
    output_path = filedialog.asksaveasfilename(
        title="Save YTT File As",
        defaultextension=".ytt",
        filetypes=[("YouTube TimedText files", "*.ytt"), ("All files", "*.*")],
        initialfile=f"chat-to-subtitles{name}.ytt"
    )

    if not output_path:
        return

    #get subtitle settings
    comment_font = fontOption.get()
    try: 
        font_size = int(fontSize.get() or "10")
        comment_opacity = opacityOptions.get() / 100
        comment_duration = float(durationOptions.get() or "10")
        comment_height = int(heightOptions.get() or "6")

        if font_size <= 0 or comment_duration <= 0:
            raise ValueError

    except ValueError:
        messagebox.showwarning(
            "Invalid Settings",
            "Please use a non-negative font size and comment duration."
        )
        return

    # Prepare space to load sections or source into.
    output = []

    if ExportOnlySource:
        # Assemble only current source data if exporting without sources.
        file_path = jsonData[currentJson]["path"]
        output.append({
                "path": file_path,
                "start": 0,
                "end": jsonData[currentJson]["endTime"]
            })
    else:
        # Assemble the data for the backend in the exact order of sectionList
        for section in sections:
            json_index = section["jsonIndex"]
            file_path = jsonData[json_index]["path"]
            
            output.append({
                "path": file_path,
                "start": section["start"],
                "end": section["end"]
            })

    chat_anchor = screenGetAnchor("chat")
    transcript_data = screenGetTranscript()
    transcript_track = None
    if transcript_data and transcript_data.get("cues"):
        transcript_track = {
            "cues": transcript_data["cues"],
            "anchor": screenGetAnchor("transcript"),
            "settings": screenGetTranscriptSettings(),
        }

    # Hand the ordered list directly to Berrin's module
    try:
        yttconverter.generate_ytt(
            output,
            output_path,
            comment_font=comment_font,
            font_size=font_size,
            comment_opacity=comment_opacity,
            comment_duration=comment_duration,
            comment_height=comment_height,
            chat_anchor=chat_anchor,
            transcript_track=transcript_track,
        )
        messagebox.showinfo("Success", f"YTT file generated successfully!\nSaved to: {output_path}")
    except Exception as error:
        messagebox.showerror("Export Failed", f"An error occurred during conversion:\n{error}")

# --------------------------------------------------------------------------
# CHATLOG SOURCE MANAGEMENT
# --------------------------------------------------------------------------

def jsonHighlight():
    for i, entry in enumerate(jsonData):
        if entry.get("button") is None: #skip the invisible spacer entry
            continue
        if i == currentJson:
            entry["button"].configure(border_width=3, border_color="#ff8181")
        else:
            entry["button"].configure(border_width=0)

#Change 11/8/26: SelectJson now also tells the viewer which chatlog to show.
#Renamed to jsonSelect
def jsonSelect(index):
    global currentJson, currentSection, viewerSection

    # Take current range slider handles to tuples and assign to dict with currentJson as key before reassignment
    rangeManagement(index)

    # Assign new current JSON
    currentJson = index
    jsonHighlight()

    # Wipe current section selection, 
    # prevents user from updating sections to new sources; while not a bug muddies sectionUpdate's purposes
    currentSection = -1
    sectionHighlight()
    
    rangeSourceTitle.configure(text="Current Source: " + jsonData[currentJson]["name"])

    # Update timeline to reflect selected JSON
    # Update timeline playheads to match current state
    tracksRedraw()
    viewerRender(scrollTo="playhead")
    print("jsonSelect")
    sectionCheckEmptyShelf()


# --------------------------------------------------------------------------
# CHAT VIEWER
# --------------------------------------------------------------------------
# A scrollable list: timestamp on the left, 
# then the colored name and the message. 
# Section text is highlighted as a block.

#Used to sort messages by their time. 
# "message" is 
    # (seconds, name, body, name color), 
def viewerGetMessageTime(message):
    # so time in "seconds" is the [0]th item.
    return message[0]

#Reads one comment and returns (seconds, name, body, color), or None if it can't be read.
#Twitch json files use content_offset_seconds / commenter / message.body / message.user_color.
#Chat-downloader style files use time_in_seconds / author / message (plain text) / author.colour.
    # Note from Kai: the ImportURL function automatically converts to the first style, 
    # though it doens't hurt to be thorough...
def viewerParseComment(comment):
    # Change: Shrunk assignments to one line
    # Feel free to revert if prefer speed bump design, should behave more or less the same
    # (Except for the random color rule, that's new)

    seconds = comment.get("content_offset_seconds", comment.get("time_in_seconds"))       
    # Timeless messages are useless, give up 
    if seconds is None:
        return None
    
    message = comment.get("message", "")
    body = message.get("body", "") if isinstance(message, dict) else message
    name = comment.get("commenter", {}).get("display_name", comment.get("author", {}).get("display_name", ""))
    color = (message.get("user_color") if isinstance(message, dict) else None) or comment.get("author", {}).get("colour")

    #A valid color looks like #1E90FF. Anything else (missing, null, odd text) gets the default color.
    if color is None or re.fullmatch(r"#[0-9a-fA-F]{6}", str(color)) is None:
        color = random.choice(TwitchUserColors) #take a random color from Twitch defaults global string list
    return (seconds, str(name), str(body).replace("\n", " "), color)

# Returns a sorted list of (seconds, name, body, name color) for one imported chatlog.
def viewerLoadMessages(index):
    jsonEntry = jsonData[index]
    if "cached_messages" in jsonEntry:
        return jsonEntry["cached_messages"] #Prevent re-loading an already parsed JSON file
    
    comments = jsonEntry.get("comments") #URL imports already hold their comments in memory (for some reason. why don't we do this with file imports?)
    if comments is None:
        try:
            with open(jsonEntry["path"], "r", encoding="utf-8") as json_file:
                data = json.load(json_file)
        except (OSError, json.JSONDecodeError) as error:
            messagebox.showerror("Viewer error", f"Could not read this chatlog:\n{error}")
            return []
        if isinstance(data, list):
            comments = data #some files are only a list of comments
        else:
            comments = data.get("comments", [])

    messages = []
    for comment in comments:
        try:
            parsed = viewerParseComment(comment) #seconds, name, body, color
        except (TypeError, AttributeError):
            continue #skip comments that aren't shaped like we expect
        if parsed is not None:
            messages.append(parsed)

    messages.sort(key=viewerGetMessageTime)
    jsonEntry["cached_messages"] = messages #Prevent re-loading an already parsed JSON file
    return messages


#Turns rows into the text to insert and the character ranges to tag.
#Returns (text, ranges, stampWidth). ranges maps tag -> list of (line, startColumn, endColumn), lines start at 1.
def viewerBuildText(rows):
    #Find the longest timestamp so the timestamp column lines up.
    stampWidth = 0
    for row in rows:
        if len(row[0]) > stampWidth:
            stampWidth = len(row[0])

    lines = []
    ranges = {}

    #Adds one (line, startColumn, endColumn) range to a tag's list, creating the list the first time.
    def AddRange(tag, row, startColumn, endColumn):
        if tag not in ranges:
            ranges[tag] = []
        ranges[tag].append((row, startColumn, endColumn))
    
    for row, (stamp, name, color, body, tag) in enumerate(rows, start=1): # iterate across rows, start at 1
        head = stamp.ljust(stampWidth) + "  "
        label = (name + ":") if name else ""
        content = (label + " " + body) if label else body
        is_header = name.startswith("===")
        if not is_header:
            content = viewerSmallCapsPass(content)
        line = head + content #in case the Small Caps font is used, reformat the preview text accordingly
        nameStart = len(head)
        nameEnd = nameStart + len(label)
        lines.append(line)
        AddRange("timestamp", row, 0, stampWidth)
        if is_header:
            AddRange("header", row, nameStart, len(line))
        AddRange("name" + color[1:], row, nameStart, nameEnd) #one tag per name color, like nm1E90FF
        if tag == "out":
            AddRange(tag, row, nameEnd, len(line)) #only the message text is gray
        else:
            AddRange(tag, row, 0, None) #the whole line, so the section is highlighted as a block

    # Concatenate every line with \n, return as (all rows, ranges, widths)
    return "\n".join(lines), ranges, stampWidth

#Sections is a list of (position in sectionList, section dict) for this chatlog.
#Returns (rows, firstRow). rows is a list of (timestamp, name, name color, body, tag), tag is "out" or "sec<position>".
#firstRow maps position -> index of that section's first row.
def viewerBuildSourceRows(messages, sections, selected):
    rows = []
    firstRow = {}
    timeList = [] # let's not throw time away
    for time, name, body, darkerColor in messages:
        #Collect every section that contains this message.
        #print(t)
        matchingSections = []
        for position, section in sections:
            if section["start"] <= time <= section["end"]:
                matchingSections.append(position)

        if len(matchingSections) > 0: #Find AT LEAST one section that overlaps this message
            #In cases of a selected section already having a color, the color will not change
            chosenPosition = matchingSections[0]
            for position in matchingSections:
                if position == selected:
                    chosenPosition = position
            tag = "sec" + str(chosenPosition)
            if chosenPosition not in firstRow: #don't rewrite firstRow for every single row, just the first one?
                firstRow[chosenPosition] = len(rows) #remember where this section first shows up, and NEVER do it again?
        else: #Message is outside ALL cuts, label accordingly
            tag = "out"

        rows.append((helpSecToString(int(time)), name, darkerColor, body, tag))
        timeList.append(int(time)) # keep the time values to inform the highlighted message mechanic #changed float to int

    return rows, firstRow, timeList # !!! catch time values to put into viewerMessageTimes

# Output preview related functions
def viewerBuildOutputRows():
    global outputText, outputRanges, outputStampWidth
    global outputTimes, outputUseCache

    print(f"len of sections is {len(getSectionsOrSource())}")
    
    if outputUseCache:
        return # Don't update output cache variables
    
    starts = getSectionStarts() # Get list of starts
    outputTimes = []            # Reset output times
    #outputFirstRows = {}        # Reset dict of each section's first row index
    rows = []                   # Init rows
    
    for i, section in enumerate(getSectionsOrSource()):
        messages = viewerLoadMessages(section["jsonIndex"])
        sectionType = "SECTION" if messages else "SPACER"

        # Header stuff
        header_t = starts[i]
        header_color = "#FFFFFF"

        if sections:
            # visual indicator of sections moved around
            ogIndex = (section.get("ogIndex", -1) + 1)
            shiftedIndication = ""
            if (i) != ogIndex:
                shiftedIndication = f"({ogIndex + 1})"

            header_name = f"====== {sectionType} {i + 1}{shiftedIndication}"
            header_body = f"START ======"
        else:
            header_name = "=== FULL SOURCE"
            header_body = "(NO SECTIONS) ==="
        
        #outputCache.append((header_t, header_name, header_color, header_body))
        outputTimes.append(float(header_t))
        rows.append((helpSecToString(int(header_t)), header_name, header_color, header_body, f"sec{i}"))

        if sectionType == "SPACER":
            outputTimes.append(float(header_t))
            rows.append(("", "", "#FFFFFF", "...", f"sec{i}"))
            #header_body += "\n" + text.rjust(outputStampWidth) + "\n"
        
        sectStart = section["start"] #wait, isn't this redundant...?
        sectEnd = section["end"]
        
        # Fast bisect slicing to find endpoints of sections
        # instead of parsing every message directly
        # O(N) -> O(log N)
        left_idx = bisect.bisect_left(messages, (sectStart,))
        right_idx = bisect.bisect_right(messages, (sectEnd,))
        time_offset = starts[i] - sectStart
        
        for msg in messages[left_idx:right_idx]:
            t, name, body, color = msg
            #name = name
            #body = body
            shifted_t = t + time_offset
            #outputCache.append((shifted_t, name, color, body))
            outputTimes.append(int(shifted_t))
            rows.append((helpSecToString(int(shifted_t)), name, color, body, f"sec{i}")) #tags each message with corresponding section index
        
    if not rows:
        rows = [("", "", "#bbbbbb", "No sections in output timeline.", "out")]

    # Update output global variables
    outputText, outputRanges, outputStampWidth = viewerBuildText(rows)

    # Next time, use this cache unless otherwise stated.
    #print(f"[{outputText}]")
    if outputText != "  : No sections in output timeline.":
        print("yay")
        outputUseCache = True

def viewerRender(scrollTo="top", isEmpty=False):
    # NOTE: Tag meanings:
    # "secN" = message section of section N
    # "headerN" = section header row for section N
    # "timestamp" = self explanatory
    # "out" = message is not in a section
    # "hang" = a message is indented, remainder pushed onto additional lines
    # "nm123456" = color tags, where 123456 are hex code values
    # "active_highlight" = message is scrolled onto and highlighted

    # == GLOBALS ==
    global viewerSection, viewerOutputSection, viewerTimes, outputPlayheadValue

    # == IF SCREEN MODE ==
    if viewerModeButtons.get() == "Screen Preview":
        if scrollTo == "section":
            if 0 > viewerSection:
                viewerSection = viewerOutputSection
            if 0 <= viewerSection < len(sections):
                targetTime = getSectionStarts()[viewerSection]
                timelinesOutputSlider.set(targetTime)
                outputPlayheadValue = targetTime
                tracksRefreshPlayheads()
        screenRender(outputPlayheadValue)
        return

    isOutput = (viewerModeButtons.get() == "Output Preview")
    if not isOutput and isEmpty:
        print("LMAO ITS EMPTY")
        return
    
    # Store preview view position. Unsure if this is used?
    previous = viewer.yview()[0]

    # == IF OUTPUT MODE ==
    if isOutput:
        if not getSectionsOrSource():    # Prevent viewer from printing "No sections in output timeline" by just switching modes
            viewer.configure(state="normal")
            viewer.delete("1.0", "end")
            if len(jsonData) > 1:
                viewer.insert("1.0", "No source selected.")

                # Something here? Your job is done, cat.
                if viewerPlaceholder:
                    viewerPlaceholder.place_forget()

            # Nothing here? Place the funny cat.
            elif viewerPlaceholder:
                viewerPlaceholder.place(relx=0.5, rely=0.5, anchor="center")
            
            viewer.configure(state="disabled")
            return
        viewerBuildOutputRows()  # Does nothing if outputUseCache is True, otherwise BUILD ROWS.
        text = outputText
        ranges = outputRanges
        stampWidth = outputStampWidth
        firstRows = outputFirstRows
        viewerTimes = outputTimes
        renderSections = list(enumerate(getSectionsOrSource()))

    # == IF SOURCE MODE ==
    else:  # Any other viewer mode.
        if currentJson < 0 or currentJson >= len(jsonData): # Give up if currentJson has invalid index
            return
        if ((viewerSection < 0 or viewerSection >= len(sections)) 
                    or (sections[viewerSection]["jsonIndex"] != currentJson)):
                        if viewerSection != -1:
                            viewerOutputSection = viewerSection #oh boy another global
                        viewerSection = -1

        renderSections = []
        for sectionListIndex, section in enumerate(sections):
            if section["jsonIndex"] == currentJson:
                renderSections.append((sectionListIndex, section))
        
        # == BUILD ROWS == From current source
        rows, firstRows, viewerTimes = viewerBuildSourceRows(viewerLoadMessages(currentJson), renderSections, viewerSection)
        
        # Account for no rows. Applies only to non-output modes.
        if not rows:
            rows = [("", "", "#bbbbbb", "This chatlog has no messages.", "out")]

        # == BUILD TEXT == From current rows
        text, ranges, stampWidth = viewerBuildText(rows)

    # == START RENDER ==
    viewer.configure(state="normal") # enable editing to change the text
    viewer.delete("1.0", "end") # DELETES THE ENTIRE VIEWER'S CONTENTS LOL
    viewer.tag_config("hang", lmargin2=viewerFont.measure("0") * (stampWidth + 2)) #this needs to update
    
    for sectionListIndex, section in renderSections:
        viewer.tag_config("sec" + str(sectionListIndex), background=section["darkerColor"], foreground="#ffffff")

    # == INSERT TEXT INTO VIEWER ==
    # Cat please go.
    if viewerPlaceholder:
        viewerPlaceholder.place_forget()
    viewer.insert("1.0", text)
    viewer.tag_add("hang", "1.0", "end") # Apply hang tag to everything?

    # == FORMATTER ==
    for tag, spans in ranges.items():
        if tag.startswith("name"):
            viewer.tag_config(tag, foreground="#" + tag[4:]) # 4 now because not using 2 letter tag names
            viewer.tag_raise(tag) #name color must win over the block's white text #//does this really need to be done line by line?
        indexes = []
        for line, startColumn, endColumn in spans:
            indexes.append(f"{line}.{startColumn}")
            if endColumn is None:
                indexes.append(f"{line + 1}.0") #start of the next line, so the line break is included
            else:
                indexes.append(f"{line}.{endColumn}")
        for i in range(0, len(indexes), 2000): #tag many ranges per call, much faster than one by one
            viewer.tag_add(tag, *indexes[i:i + 2000])

    # == STOP RENDER ==
    viewer.tag_raise("timestamp")
    viewer.tag_raise("active_highlight")
    viewer.configure(state="disabled")

    print(f"viewerRender: viewerSection is {viewerSection}")

    if scrollTo == "keep":
        viewer.yview_moveto(previous)
        
    elif scrollTo == "top":
        viewer.yview_moveto(0)

    elif scrollTo == "playhead":
        viewerScroll(outputPlayheadValue if isOutput else chatlogPlayheadValue)

    elif scrollTo == "section":
        if isOutput and (0 > viewerSection):
            viewerSection = viewerOutputSection

        if isOutput and (0 <= viewerSection < len(sections)):
            firstRows = getSectionStarts()
            print(f"viewerRender: firstRows is {firstRows}")
            targetTime = firstRows[viewerSection]
            timelinesOutputSlider.set(targetTime)
            outputPlayheadValue = targetTime
            tracksRefreshPlayheads()
            viewerScroll(targetTime)

        elif not isOutput and (viewerSection in firstRows):
            viewerScroll(viewerTimes[firstRows[viewerSection]])

# Scrolls viewer to a given time position
def viewerScroll(timelineSeconds, rowIndex=None):
    if rowIndex is not None and viewerTimes:
        target_index = max(0, min(len(viewerTimes) - 1, rowIndex))  # Jump straight to the clicked row
    else:
        # Find the closest message index
        #target_index = bisect.bisect_left(viewerTimes, timelineSeconds)

        # truncated version of timelineSeconds without decimal value
            # that chopped decimal is gonna be used for precision scrolling
        intSeconds = int(timelineSeconds)

            # The index of first message of a particular second
        secStart = bisect.bisect_left(viewerTimes, intSeconds)

            # The index of first message, if any, one second (or after) later
        secEnd = bisect.bisect_left(viewerTimes, intSeconds + 1)

        # If a ton of messages across 2 seconds,
        if secEnd > secStart:
            # secFrac is decimal part of timelineSeconds
            secFrac = max(0.0, timelineSeconds - intSeconds)

            # (secEnd - secStart) gives how many messages shared by this second
                # secFrac * (secEnd - secStart) gives # of messages into burst
                    # secStart + etc etc sets the "# messages into burst" at appropriate index
                        # min(secEnd - 1 etc etc covers floating point rounding errors
            # and that gives a more precise viewer message index
            target_index = min(secEnd - 1, secStart + int(secFrac * (secEnd - secStart)))
        else:
            target_index = secStart

    # Remove highlight from last highlighted message.
    viewer.tag_remove("active_highlight", "1.0", "end")
    
    # Jump to last possible chat message in visualizer (if timecode past last message)
    if target_index >= len(viewerTimes):
        viewer.yview("end")
    else:
        # Create line index usable by viewer
        line_index = f"{target_index + 1}.0"

        # Jump to the found message
        viewer.yview(line_index)

        # Check if viewer's lines are readable information
        info = viewer.dlineinfo(line_index)
        if info:
            line_height = info[3]
            visible_height = viewer.winfo_height() - (2 * int(viewer.cget("pady")))
            half_screen = max(1, (visible_height // line_height) // 2)
        else:
            half_screen = 7

        # Keep track of how close to the end the message is to the end
        timeLeft = (len(viewerTimes) - 1) - target_index
        if timeLeft > half_screen:
            viewer.yview_scroll(-half_screen, "units")
        else:
            viewer.yview_scroll(-timeLeft, "units")

        # Highlight the found message
        viewer.tag_add("active_highlight", line_index, f"{line_index} lineend")

# Scrolls onto the active playhead whenever 
# the app window is being resized.
# Called by viewer.bind("<Configure>")
def viewerScrollOnResize(event=None):
    if viewerModeButtons.get() == "Screen Preview" or not viewerTimes:
        return

    if viewerModeButtons.get() == "Output Preview": # When the window is being resized
        viewerScroll(outputPlayheadValue)   # Scroll to the playhead
    else:
        viewerScroll(chatlogPlayheadValue)  # of the currently active timeline

# Allows the user to click on a timestamp to jump the playhead to that timestamp
def viewerScrollOnTimestampClick(event):
    global outputJumppoint

    # Convert mouse x/y pixel coordinates into text index
    index = viewer.index(f"@{event.x},{event.y}")

    # Look back 1 character past the click to find start end indices of the timestamp tag
    # +1 character to ensure clicking the first character gets caught
    tagRange = viewer.tag_prevrange("timestamp", f"{index}+1c")

    # Bail if no tagged timestamp was found where clicked
    if not tagRange:
        return

    # Removes existing click-drag selected text
    viewer.tag_remove("sel", "1.0", "end")

    clickedRow = int(tagRange[0].split(".")[0]) - 1  # Exact 0-based row matching viewerTimes

    # Grab tagged timestamp text
    # Strip surrounding whitespace
    # Convert to hours, minutes, seconds
    timestampString = viewer.get(*tagRange).strip()
    hours, minutes, seconds = timestampString.split(":")
    timestamp = helpStampToSec(int(hours), int(minutes), float(seconds))

    if viewerModeButtons.get() == "Output Preview":
        timelinesOutputSlider.set(timestamp)
        outputJumppoint = "playhead"
        tracksOutputDragged()
    else:
        endTime = jsonData[currentJson].get("endTime", 0) if currentJson != -1 else 0
        percent = (timestamp / endTime * 100) if endTime > 0 else 0
        timelinesChatlogSlider.set(percent)
        tracksChatlogDragged()

    if viewerTimes:
        viewerScroll(timestamp, rowIndex=clickedRow)  # Re-apply exact row scroll after slider drag

    # Tells TKinter to not let clicks create click-and-drag
    return "break"

# For choosing chat viewer modes
def viewerModeSelect(mode):

    # Preview uninterrupted original chatlog
    if mode == "Source Preview":
        if viewerModeButtons.get() != "Source Preview":
            viewerModeButtons.set("Source Preview")
        if screenFrame:
            screenFrame.grid_remove()
        viewer.grid()
        viewerScrollbar.grid()
        viewerModeButtons.configure(selected_color="#1f538d")
        viewerRender(scrollTo="playhead")
        tracksEmphasizeMode(isOutput=False)

    # Preview output
    elif mode == "Output Preview":
        if viewerModeButtons.get() != "Output Preview":
            viewerModeButtons.set("Output Preview")
        print(outputJumppoint)
        if screenFrame:
            screenFrame.grid_remove()
        viewer.grid()
        viewerScrollbar.grid()
        viewerModeButtons.configure(selected_color="#2b7a3d")
        viewerRender(scrollTo=outputJumppoint)
        tracksEmphasizeMode(isOutput=True)

    # Visual screen preview
    elif mode == "Screen Preview" and SCREEN_PREVIEW_IMPORTED:
        if viewerModeButtons.get() != "Screen Preview":
            viewerModeButtons.set("Screen Preview")
        viewer.grid_remove()
        viewerScrollbar.grid_remove()
        screenFrame.grid(row=1, column=0, columnspan=2, padx=5, pady=(0, 5), sticky="nsew")
        viewerModeButtons.configure(selected_color="#6a3d8a")
        tracksEmphasizeMode(isOutput=True)
        viewerRender(scrollTo=outputJumppoint)
    
# Render the current chat row into "small caps" format
# using funny unicode characters
# can't really be covered by simple font changes
def viewerSmallCapsPass(text):
    if settingsSmallCaps:
        lowercase = "abcdefghijklmnopqrstuvwxyz"
        small_caps = "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢ" 
        caps_map = str.maketrans(lowercase, small_caps)
        return text.translate(caps_map)
    else:
        return text

#NOTE: The following fixed the font glitching issue.
    # Instead of directly mutating the same viewerFont object, the program
    # is now (as-needed) passing in new font objects to the viewer before any now rebuild
# CustomTkinter updates scaling instantly when it sees a NEW font reference BEFORE text changes
    # Before, CustomTkinter was not noticing changes due to how the program was mutating font, so tkinter.Text was freaking out.

# Create new font object whenever necessary.
def viewerGetFont(family, size):
    key = (family, size)
    if key not in viewerFontCache:
        viewerFontCache[key] = tkfont.Font(family=family, size=size)
    return viewerFontCache[key]

# Goes to the viewer object and changes its font
# based on what is chosen in settings
def viewerUpdateFont(font):
    global settingsSmallCaps, viewerTimes, outputUseCache

    if fontPreview.get() == 1:
        if(font == "Small Caps"):
            settingsSmallCaps = True
            #print("TRUE")
        else:
            settingsSmallCaps = False

        fontDict = {    # All associated fonts
            "Sans-serif": ("Roboto", 11),
            "Serif": ("Times New Roman", 12),
            "Monospace": ("Lucida Console", 11),
            "Casual": ("Comic Sans MS", 11),
            "Cursive": ("Monotype Corsiva", 14),
            "Small Caps": ("Arial", 11),
            "Defaults": ("Courier New", 11)
        }

        if sys.platform == "darwin": # Is this Mac?
            fontDict.update({
                "Sans-serif": ("Helvetica", 11),
                "Monospace": ("Monaco", 10),
                "Cursive": ("Apple Chancery", 13)
            })

        family, size = fontDict.get(font, fontDict["Defaults"])
        #viewerFont.configure(family=family, size=size)

        viewerFont = viewerGetFont(family, size)
        viewer.configure(font=viewerFont)

        outputUseCache = False
        viewerBuildOutputRows() #need to rebuild the output to force small caps on/off

        if(viewerModeButtons.get() == "Output Preview"):
            viewerTimes = outputTimes # Assign output times list to viewerTimes
        
        viewerRender(scrollTo="playhead")
    
    # Always refresh Screen Preview when Font changes, regardless of Preview Font switch
    screenRefreshFromSettings()

# Every time you touch the "PREVIEW FONTS" toggle
# it needs to initiate a few things
# such as resetting the font to Courier New,
# or switching to the just-selected font
def viewerFontReset():
    global settingsSmallCaps, viewerTimes, outputUseCache
    # If set OFF, then reset visualizer to default font.
    if fontPreview.get() == 0:
        #print("TURN OFF FONTS")
        #viewerFont.configure(family="Courier New", size=11)
        viewerFont = viewerGetFont("Courier New", 11)
        viewer.configure(font=viewerFont)
        settingsSmallCaps = False

        outputUseCache = False
        #viewerBuildOutput() #need to rebuild the output to force small caps on/off

        # ONLY FOR IF SWITCHED OFF, clone of this in UpdateViewerFont
        # Rebuild the correct viewer based on active mode
        if viewerModeButtons.get() == "Output Preview":
            viewerTimes = outputTimes

        viewerRender(scrollTo="playhead")

    else:
        viewerUpdateFont(fontOption.get())

# --------------------------------------------------------------------------
# SCREEN PREVIEW
# --------------------------------------------------------------------------

def screenReadSettings():
    return {
        "font": fontOption.get(),
        "size": fontSize.get(),
        "opacity": opacityOptions.get(),
        "duration": durationOptions.get(),
        "height": heightOptions.get(),
    }

# --------------------------------------------------------------------------
# SECTIONS
# --------------------------------------------------------------------------

def sectionCheckEmptyShelf():
    if not sections and 0 < currentJson < len(jsonData):
        sectionEmptyLabel.place(relx=0.5, rely=0.55, anchor="center")
    else:
        sectionEmptyLabel.place_forget()

def sectionIsSpacer():
    if currentJson > -1 and jsonData[currentJson].get("path") == None:
        return True 

def sectionHighlight():
    for i, section in enumerate(sections):
        if i == currentSection:
            section["button"].configure(border_width=3, border_color="#B2FFB8")
        elif currentSection == -1 and currentJson > 0 and section["jsonIndex"] == currentJson:
            section["button"].configure(border_width=3, border_color="#ff8181")
        else:
            section["button"].configure(border_width=0)

# Ensures section colors aren't repeated in sequence.
def sectionColorID():
    global lastColors
    colorID = random.randint(0, 7)
    while brightColors[colorID] in lastColors:
        colorID = random.randint(0, 7)
    lastColors.pop(0)
    lastColors.append(brightColors[colorID])
    return colorID

# Checks whether the section timestamps make sense, and updates the end accordingly.
# Seems to be a less friction-inducing implementation.
def sectionValidEnds(start, end, maxEnd):
    if(maxEnd) <= 0 or (start >= maxEnd):
        messagebox.showwarning("Invalid Section", "Specified time can only create section of zero seconds, please try again.")
        return 0
    if start > end or start < 0 or end < 0:
        if sectionIsSpacer():
                messagebox.showwarning("Invalid Spacer", "Why are you making a negative size spacer?\n\nPlease try again.")
                return 0
        messagebox.showwarning("Section Warning", "Please make sure your start is not before your end.\n\nSetting end to maximum length.")
        return maxEnd
    elif(end > maxEnd):
        if sectionIsSpacer():
            messagebox.showwarning("Invalid Spacer", "Cannot make individual spacers longer than 12 hours.\n\nPlease try again.")
            return 0
        messagebox.showwarning("Section Warning", "Specified time longer than chatlog.\n\nSetting end to maximum length.")
        return maxEnd
    elif start == end:
        if sectionIsSpacer():
            messagebox.showwarning("Invalid Spacer", "Specified spacer has no time.\n\nPlease try again.")
            return 0
        messagebox.showwarning("Section Warning", "Section is zero seconds long!\n\nSetting end to maximum length.")
        return maxEnd

    # Leave end unchanged if valid.
    return end 

def tracksSetHighlight(target, index):
    timelines.delete("section_highlight")
    if target not in ("source", "output") or not (0 <= index < len(sections)):
        return

    section = sections[index]
    timelineLength = timelineMaxx - timelineMinx

    if target == "output":
        duration = getYTTDuration()
        if duration <= 0:
            return
        starts = getSectionStarts()
        xS = ((starts[index] / duration) * timelineLength) + timelineMinx + 1
        xE = ((starts[index + 1] / duration) * timelineLength) + timelineMinx - 1
        y = yttLine
    else:
        if not (0 <= currentJson < len(jsonData)):
            return
        jsonLength = jsonData[currentJson]["endTime"]
        if jsonLength <= 0:
            return
        xS = (section["start"] / jsonLength * timelineLength) + timelineMinx + 1
        xE = (section["end"] / jsonLength * timelineLength) + timelineMinx - 1
        y = jsonLine

    timelines.create_rectangle(
        xS, y - timelineMark, xE, y + timelineMark,
        fill="",
        outline=helpBrightenHex(section["color"]),
        width=2,
        tags="section_highlight"
    )
    timelines.tag_raise(rangeMinMarker)
    timelines.tag_raise(rangeMaxMarker)
    timelines.tag_raise(chatlogPlayheadLine)
    timelines.tag_raise(outputPlayheadLine)

# Returns the section index under (x, y) on a timeline bar, or -1 if none
def tracksGetSection(target, x, y):
    trackWidth = timelineMaxx - timelineMinx
    if not sections or trackWidth <= 0 or not (timelineMinx <= x <= timelineMaxx):
        return -1

    lineY = yttLine if target == "output" else jsonLine
    if abs(y - lineY) > timelineMark + 3:
        return -1

    percent = (x - timelineMinx) / trackWidth

    if target == "output":
        duration = getYTTDuration()
        if duration <= 0:
            return -1
        clickTime = percent * duration
        starts = getSectionStarts()
        idx = bisect.bisect_right(starts, clickTime) - 1
        return max(0, min(len(sections) - 1, idx))

    if target == "source":
        if not (0 <= currentJson < len(jsonData)):
            return -1
        jsonLength = jsonData[currentJson]["endTime"]
        if jsonLength <= 0:
            return -1
        clickTime = percent * jsonLength
        matches = [
            i for i, sec in enumerate(sections)
            if sec["jsonIndex"] == currentJson and sec["start"] <= clickTime <= sec["end"]
        ]
        if not matches:
            return -1
        # If overlapping sections share this spot, cycle to the next one on repeat clicks
        if currentSection in matches:
            return matches[(matches.index(currentSection) + 1) % len(matches)]
        return matches[0]

    return -1

def sectionCreate(isEmpty=False):
    global currentJson
    #print(f"whats the current json {currentJson}")
    #print(f"HEY IS ISEMPTY TRUE??? {isEmpty}")

    if isEmpty: #tempCurrentJson stores the last value of currentJson so that it can be restored after the empty section is created.
        tempCurrentJson = currentJson
        currentJson = 0
    else:
        tempCurrentJson = currentJson

    if currentJson == -1:
        print("NO JSONS")
        return

    try:
        if not isEmpty:
            hourS = int(hourStart.get() or "0") #or "0" for when text entry is left empty
            minS = int(minStart.get() or "0")
            secS = float(secStart.get() or "0")
            hourE = int(hourEnd.get() or "0")
            minE = int(minEnd.get() or "0")
            secE = float(secEnd.get() or "0")
        else:
            hourS = 0
            minS = 0
            secS = 0.0
            hourE = int(hourSpacer.get() or "0")
            minE = int(minSpacer.get() or "0")
            secE = float(secSpacer.get() or "0")

    except ValueError:
        messagebox.showwarning("Invalid Input", "Please enter valid numbers for the timestamp.")
        return

    start = helpStampToSec(hourS,minS,secS)
    end = helpStampToSec(hourE,minE,secE)
    maxEnd = jsonData[currentJson]["endTime"]

    #Update endpoint depending on validity of inputs.
    end = sectionValidEnds(start, end, maxEnd)
    if(end == 0):
        currentJson = tempCurrentJson
        return

    print(f"current json is {currentJson}")
    print(f"sectionIsSpacer is {sectionIsSpacer()}")

    colorID = sectionColorID() #gotta synchronize the random colors
    sectionColor, highlightColor = ("#6B6B6B", "#3A3A3A") if sectionIsSpacer() else (brightColors[colorID], yetDarkerColors[colorID])
    rangeCreateButton.configure(fg_color = sectionColor) if not sectionIsSpacer() else None
    sectionButton = customtkinter.CTkButton(
        master=sectionShelf,
        text=str(len(sections) + 1) + " - " + jsonData[currentJson]["name"] + "\n" + helpSecToString(start) + " - " + helpSecToString(end),
        command=lambda index=len(sections): sectionSelect(index)
    )
    sectionButton.configure(fg_color = sectionColor, hover = False) #note: ogIndex does not seem to do anything yet
    sections.append({"jsonIndex":currentJson, "start":start, "end":end, "button":sectionButton, "ogIndex":(len(sections) - 1), "color":sectionColor, "darkerColor":highlightColor})
    sectionButton.grid(row=len(sections), column=0, padx=5, pady=5, sticky="nsew")

    currentJson = tempCurrentJson

    global outputUseCache
    outputUseCache = False

    # "Select" the newly created section, handle internally which viewer is open
    print(f"gonna select {len(sections) - 1}")
    sectionSelect(len(sections) - 1, isEmpty=isEmpty) #if not isEmpty else None #Note: Len makes a list of 1 object have a len value of 1

    # Makes it so that we jump to wherever the playhead is instead of just the section start
    # Occurred to me as it seemed annoying that I would move the right range playhead, create, and it forces the viewer back to the beginning of the section
    # TODO: Possible edge case to consider: Changing entry boxes does not update rangePlayheadValue. Could cause issues.
    if viewerModeButtons.get() == "Source Preview":
        viewerScroll(rangePlayheadValue)

    sectionCheckEmptyShelf()

def sectionSelect(index, isEmpty=False, jumpToSection=True):
    global currentSection, currentJson, viewerSection
    global outputUseCache, outputJumppoint

    print(f"sectionSelect: isEmpty is {isEmpty}")
    print(f"index is {index}")

    # == UPDATE CURRENT SECTION ==
    # Update currentSection. if index starts at 0, len of sectionList should be 1
    # ALSO updates viewerSection
    if -1 < index < len(sections):
        if not isEmpty: #don't auto-select spacers
            currentSection = index
        viewerSection = index #update viewerSection even if a spacer
    else: # invalid section
        sectionHighlight()
        tracksRedraw()
        viewerRender(scrollTo="top")
        return

    print(f"len(sections) is {len(sections)}")

    # == UPDATE CURRENT JSON ==
    #selected section might be on a different chatlog
    #update timeline to reflect this
    jsonIndex = sections[index]["jsonIndex"]
    if(currentJson != jsonIndex) and not isEmpty: #don't auto-select spacers
        rangeManagement(jsonIndex)
        currentJson = jsonIndex
        jsonHighlight()
        rangeSourceTitle.configure(text="Current Source: " + jsonData[currentJson]["name"])


    if not isEmpty:
        sectionHighlight()

    # added this block for handling update buttons
    #if not isEmpty:
    selected = sections[index] #this didn't need to be in a conditional
    if selected["jsonIndex"] == 0:
        # Load spacer duration into the spacer boxes
        rangeUpdateBoxes(hourSpacer, minSpacer, secSpacer, selected["end"] - selected["start"])
    else:
        # Load section start/end into the range slider and start/end boxes
        rangeSlider.set((selected["start"], selected["end"]))
        rangeMoveMarker(selected["start"], "left")
        rangeMoveMarker(selected["end"], "right")
        rangeUpdateBoxes(hourStart, minStart, secStart, selected["start"])
        rangeUpdateBoxes(hourEnd, minEnd, secEnd, selected["end"])
    #sectionSyncUpdateButtons()

    # == UPDATE TIMELINE, WHICH UPDATES VIEWER ==
    tracksRedraw()
    outputUseCache = False

    if jumpToSection:
        outputJumppoint = "section" # next switch to output will emphasize "section"
        viewerRender(scrollTo="section", isEmpty=isEmpty) #scrolls to section even if a spacer
    else:
        viewerRender(scrollTo="playhead", isEmpty=isEmpty)

def sectionSwap(index1, index2):
    global sections, outputUseCache, viewerSection, currentSection
    outputUseCache = False

    # Swap button commands and grid positions
    sections[index1]["button"].configure(command=lambda index=index2: sectionSelect(index)) #swapping lamda commands
    sections[index2]["button"].configure(command=lambda index=index1: sectionSelect(index))
    sections[index1]["button"].grid(row=index2 + 1) #swapping location in sectionEditor
    sections[index2]["button"].grid(row=index1 + 1) #+1 to account for title label

    # Swap list elements
    sections[index1], sections[index2] = sections[index2], sections[index1] #swapping sectionList elements using tuple unpacking

    currentSection = index2
    viewerSection = index2
    sectionHighlight()
    tracksRedraw()
    viewerRender(scrollTo="section")
    return

def sectionDelete(index):
    global sections, currentSection, viewerSection, outputUseCache
    if not sections or not (0 <= index < len(sections)):
        return

    sections[index]["button"].destroy() # eliminate section visual
    sections.pop(index)                 # eliminate section data

    for i, section in enumerate(sections):
        section["button"].configure(command=lambda target=i: sectionSelect(target))
        section["button"].grid(row=i + 1)

    if not sections:
        currentSection = -1
        viewerSection = -1
        sectionHighlight()
        sectionCheckEmptyShelf()
        tracksRedraw()
        viewerRender(scrollTo="top")
    else:
        currentSection = min(index, len(sections) - 1)
        viewerSection = currentSection
        sectionSelect(currentSection)

def sectionUpdate(isSpacer=False):
    global currentJson, outputUseCache

    if not sections or not (-1 < currentSection < len(sections)):
        return

    if sectionIsSpacer():
        isSpacer= True

    # Previous guard means currentSection MUST be in sections bound
    targetSection = sections[currentSection]

    # Hold onto current source if a spacer is selected
    tempCurrentJson = currentJson
    if isSpacer:
        currentJson = 0
        targetJson = 0
    else:
        # Use the currently active chatlog, or keep the section's original chatlog if on Spacer/none
        targetJson = currentJson if currentJson > 0 else targetSection["jsonIndex"]
        currentJson = targetJson

    try:
        if not isSpacer:
            hourS = int(hourStart.get() or "0")
            minS = int(minStart.get() or "0")
            secS = float(secStart.get() or "0")
            hourE = int(hourEnd.get() or "0")
            minE = int(minEnd.get() or "0")
            secE = float(secEnd.get() or "0")
        else:
            hourS, minS, secS = 0, 0, 0.0
            hourE = int(hourSpacer.get() or "0")
            minE = int(minSpacer.get() or "0")
            secE = float(secSpacer.get() or "0")
    except ValueError:
        currentJson = tempCurrentJson
        messagebox.showwarning("Invalid Input", "Please enter valid numbers for the timestamp.")
        return

    start = helpStampToSec(hourS, minS, secS)
    end = helpStampToSec(hourE, minE, secE)
    maxEnd = jsonData[targetJson]["endTime"]

    end = sectionValidEnds(start, end, maxEnd)
    currentJson = tempCurrentJson
    if end == 0:
        return

    # Update the section dictionary and its button label in sectionShelf
    targetSection["jsonIndex"] = targetJson
    targetSection["start"] = start
    targetSection["end"] = end
    targetSection["button"].configure(
        text=f"{currentSection + 1} - {jsonData[targetJson]['name']}\n{helpSecToString(start)} - {helpSecToString(end)}"
    )

    # Invalidate output cache and refresh timelines + viewer
    outputUseCache = False
    tracksRedraw()
    viewerRender(scrollTo="section")

    # Makes it so that we jump to wherever the playhead is instead of just the section start
    # Occurred to me as it seemed annoying that I would move the right range playhead, update, and it forces the viewer back to the beginning of the section
    # TODO: Possible edge case to consider: Changing entry boxes does not update rangePlayheadValue. Could cause issues.
    if viewerModeButtons.get() == "Source Preview":
        viewerScroll(rangePlayheadValue)

# --------------------------------------------------------------------------
# RANGE EDITOR SLIDER FUNCTIONS
# --------------------------------------------------------------------------

def rangeStore(rangeSlider, index):
    values = rangeSlider.get() or [0, 100] #default to [0, 100] if range isn't stored
    rangeSliderValues[index] = (values[0], values[1], rangeSlider.cget("to")) #add positions and endpoint

# Look up slider state for source connected to chosen section 
# and return left handle, right handle, slider max as a triple
def rangePull(index):
    print("range pull")
    rangeTriple = (0, 100, 100) #Default values

    if index in rangeSliderValues and jsonData[index].get("path") is not None:
        rangeTriple = rangeSliderValues.get(index)      # Take STORED ranges if available

    elif -1 < index < len(jsonData):                    # Unstored?
        endTime = jsonData[index].get("endTime", 100)   # get normal souce's endpoint, fallback to 100 if none exist

        if jsonData[index].get("path") is None:         # check if pulled source is a spacer
            spacerDelta = (sections[currentSection]["end"] - sections[currentSection]["start"]) if (sections and 0 <= currentSection < len(sections)) else 0
            spacerLimit = min(43200, spacerDelta + rangeSpacerDefaults) #12 hours vs current spacer
            endTime = min(endTime, spacerLimit) # spacer ranges visualize to only 30 minutes

        rangeTriple = (0, endTime, endTime)
    else:
        print("...There's no sources. How did you even get here?") # currentJson == -1, No sources.
        print("...Well, I guess you didn't import anything. Weirdo.") # Wait, this should be impossible.
        print("Warning: No Range Values Available")                     # The only call can't reach this...

    return rangeTriple

def rangeManagement(index):
    print("AAAAAAAAAAAAAAA1")
    isEmpty = False
    if jsonData[index].get("path") is None:  # check if pulled source is a spacer
        print("AAAAAAAAAAAAAAA2")
        isEmpty = True                       # spacer ranges visualize to only 30 minutes
    
    if(currentJson > -1): #Shouldn't have to check for this, but whatever
        print("currentJson > -1")
        if(currentJson != index): # are we not clicking a JSON we are already looking at?
            #1. store current slider state
            rangeStore(rangeSlider, currentJson) # adds a triple to rangeSliderValues: (left, right, and length) from CURRENT json

            #2. pull state for new json key 
            rangeLeft, rangeRight, rangeLimit = rangePull(index) # PULLS a triple, left, rights, lenght; defaults to (0, 100, 100)
            
            if isEmpty:
                print("it's empty!!!!")
                #rangeLimit = rangeSpacerDefaults  #rangeLimit now changed within rangePull to reflect spacer related information
                rangeRight = rangeLimit

            #3. set the sliders in the right place. and markers
            rangeSlider.configure(to=rangeLimit)      # set limit
            rangeSlider.set((rangeLeft, rangeRight))  # set handles
            rangeMoveMarker(rangeLeft, "left")
            rangeMoveMarker(rangeRight, "right")

            #4. update boxes
            rangeUpdateBoxes(hourStart, minStart, secStart, rangeLeft)
            rangeUpdateBoxes(hourEnd, minEnd, secEnd, rangeRight)
        else:
            print("Warning: Clicking Already Open JSON, what are you doing?") # currentJson == index
            print(f"RangePull LOG CurrentJson: {currentJson}")
            print(f"RangePull LOG Index: {index}")

    else:
        print("rangemanagement here, hey your current json is -1")
        if index < len(jsonData):
            print("rangemanagement here, hey your index is less than jsonData length")
            if jsonData[index].get("path") == None: # is it a spacer?
                spacerDelta = (sections[currentSection]["end"] - sections[currentSection]["start"]) if (sections and 0 <= currentSection < len(sections) and sections[currentSection]["jsonIndex"] == 0) else 0
                endTime = min(43200, spacerDelta + rangeSpacerDefaults) #Take whatever the spacer section's length is and add 10 minutes
            else:
                endTime = jsonData[index].get("endTime", 100) #first JSON is a special case
        else:
            return
    
        #1. move sliders and markers
        rangeSlider.configure(to=endTime)
        rangeSlider.set((0, endTime)) # Reset knobs to start and end
        rangeMoveMarker(0, "left")
        rangeMoveMarker(endTime, "right")
        #2. update boxes
        rangeUpdateBoxes(hourStart, minStart, secStart, 0)
        rangeUpdateBoxes(hourEnd, minEnd, secEnd, endTime)

    # i don't even remember what this is for
    for key, (val1, val2, val3) in rangeSliderValues.items():
        print(f"{key}: {val1}, {val2}, {val3}")

# Moves red chatlog timeline markers representing section editor
def rangeMoveMarker(sliderValue, side):
    # Maybe less optimized to init a dictionary every slider move but it looks nice
    offset        = {"left": -11, "right": -1}.get(side, 0)
    rangePlayhead = {"left": rangeMinMarker, "right": rangeMaxMarker}.get(side, None)

    trackWidth = timelineMaxx - timelineMinx
    rangeSliderMax = rangeSlider.cget("to")
    sliderPercent = (sliderValue / rangeSliderMax) if rangeSliderMax != 0 else 0
    
    new_x = (timelineMinx + (trackWidth * sliderPercent) + offset) if sliderPercent != 0 else 40
    current_x = timelines.bbox(rangePlayhead)[0] #why did I write this
    current_y = timelines.bbox(rangePlayhead)[1]

    #print(f"{createSectionRangeSlider.cget("to")} / {sliderPercent} = {new_x}")

    timelines.moveto(rangePlayhead, new_x, current_y)

def rangeUpdateBoxes(hr_box, min_box, sec_box, sliderValue):
    total_sec = max(0, int(sliderValue))
    h, rem = divmod(total_sec, 3600)
    m, s = divmod(rem, 60)
    
    hr_box.delete(0, "end"), hr_box.insert(0, str(h))
    min_box.delete(0, "end"), min_box.insert(0, str(m))
    sec_box.delete(0, "end"), sec_box.insert(0, str(s))

# Special function for when user has selected the spacer "source"
# Updates spacer entry boxes to be the maximum handle minus the minimum handle
def rangeUpdateSpacer():
    start_sec, end_sec = rangeSlider.get()
    total_sec = max(0, int(end_sec) - int(start_sec))
    rangeUpdateBoxes(hourSpacer, minSpacer, secSpacer, total_sec)

# Initiates changes to the entry boxes
# depending on range slider positions
def rangeSliderDragged(sliderValue, side):
    global chatlogPlayheadValue, rangePlayheadValue

    # If in output, activate last used chatlog mode
    if viewerModeButtons.get() != "Source Preview":
        viewerModeButtons.set("Source Preview")
        viewerModeSelect("Source Preview")

    #sliderMin, sliderMax = values

    # Move red markers on the main timeline
    #moveRangeMarker(sliderMin, side)
    rangeMoveMarker(sliderValue, side)
    
    chatlogPlayheadValue = sliderValue
    rangePlayheadValue = sliderValue

    if currentJson == -1: #or sliderMax == 0:
        return

    if(side == "left"):
        rangeUpdateBoxes(hourStart, minStart, secStart, sliderValue) #update starts
    elif(side == "right"):
        rangeUpdateBoxes(hourEnd, minEnd, secEnd, sliderValue) #update ends

    if sectionIsSpacer():
        rangeUpdateSpacer()

    viewerScroll(sliderValue)
    
# Entry boxes: make sure they update the
# the positions of the sectioner range handles
def rangeUpdateHandles(event=None):
    # Leave if there is no selected JSON.
    if currentJson == -1:
        return

    try:
        # Get start entries.
        hS = int(hourStart.get() or "0")
        mS = int(minStart.get() or "0")
        sS = float(secStart.get() or "0")

        # Get end entries.
        hE = int(hourEnd.get() or "0")
        mE = int(minEnd.get() or "0")
        sE = float(secEnd.get() or "0")

        # Identify length of current chatlog 
        # and specified points.
        maxEnd = jsonData[currentJson]["endTime"]
        start_sec = helpStampToSec(hS, mS, sS)
        end_sec = helpStampToSec(hE, mE, sE)

        # Ensure start isn't below 0 or above max length.
        start_sec = max(start_sec, 0)
        start_sec = min(start_sec, maxEnd)

        # Ensure end isn't above max.
        end_sec = min(end_sec, maxEnd)

        # Ignore logically invalid entries.
        if start_sec >= end_sec or start_sec < 0:
            return
        
        # Force slider knobs to new positions from entry.
        rangeSlider.set((start_sec, end_sec))
        rangeMoveMarker(start_sec, "left")
        rangeMoveMarker(end_sec, "right")
    except ValueError:
        pass # Ignore incomplete/invalid typing.

# --------------------------------------------------------------------------
# TIMELINES
# --------------------------------------------------------------------------

def tracksDrawBase():
    timelines.delete("base")
    timelines.create_line(timelineMinx, jsonLine, timelineMaxx, jsonLine, fill="white", tags="base")
    timelines.create_line(timelineMinx, jsonLine + timelineMark + 5, timelineMinx, jsonLine - timelineMark - 5, fill="white", tags="base")
    timelines.create_line(timelineMaxx, jsonLine + timelineMark + 5, timelineMaxx, jsonLine - timelineMark - 5, fill="white", tags="base")

    timelines.create_line(timelineMinx, yttLine, timelineMaxx, yttLine, fill="white", tags="base")
    timelines.create_line(timelineMinx, yttLine + timelineMark + 5, timelineMinx, yttLine - timelineMark - 5, fill="white", tags="base")
    timelines.create_line(timelineMaxx, yttLine + timelineMark + 5, timelineMaxx, yttLine - timelineMark - 5, fill="white", tags="base")
    timelines.tag_lower("base")  # Keep timeline base behind section bars and playheads

def tracksOnResize(event):
    global timelineMaxx # gotta update this if we're changing the window.

    # Find the new width
    newX = event.width - timelineMinx

    # Don't change if it's smaller than the minimum size or completely the same
    if newX <= timelineMinx or newX == timelineMaxx:
        return

    timelineMaxx = newX
    trackWidth = timelineMaxx - timelineMinx

    # Find the center of the window
    centerX = event.width // 2

    # Resize sliders and re-center title buttons
    timelinesChatlogSlider.configure(width=trackWidth + 16)
    timelinesOutputSlider.configure(width=trackWidth + 16)
    timelinesChatlogTitle.place(x=centerX, y=jsonLine - 60, anchor="center")
    timelinesOutputTitle.place(x=centerX, y=yttLine - 60, anchor="center")

    # Redraw everything
    tracksDrawBase()
    tracksRedraw()

    # Get range slider handle positions and reset markers    
    left, right = rangeSlider.get()
    rangeMoveMarker(left, "left")
    rangeMoveMarker(right, "right")

# Section timeline slider functions
def tracksEmphasizeMode(isOutput=False):
    if isOutput:
        timelinesChatlogTitle.configure(
            fg_color="#3D3D3D",
            border_color="#242424"
        )
        timelinesOutputTitle.configure(
            fg_color="#163d1f",
            border_color="#2b7a3d"
        )
    else:
        timelinesChatlogTitle.configure(
            fg_color="#112e4d",
            border_color="#1f538d"
        )
        timelinesOutputTitle.configure(
            fg_color="#3D3D3D",
            border_color="#242424"
        )

# Update both timeline playhead lines and number values.
def tracksRefreshPlayheads():
    #print(f"TRP: current json is {currentJson}")
    #print(f"TRP: jsonData len is {len(jsonData)}")
    tracksUpdatePlayhead(timelinesChatlogSlider, chatlogPlayheadLine, jsonLine, chatlogPlayheadText, 
                           (jsonData[currentJson].get('endTime', 0) if currentJson != -1 else 0))
    tracksUpdatePlayhead(timelinesOutputSlider, outputPlayheadLine, yttLine, outputPlayheadText, getYTTDuration())

# Function for updating the position of the slider handle line.
def tracksUpdatePlayhead(slider, tracking_line, base_y, tracking_value, seconds_value):

    # Calculate percentage of timeline width.
    sliderRange = slider.cget("to") - slider.cget("from_")
    if sliderRange <= 0:
        # No slider? No service. I honestly don't know why I am checking for this.
        # It's to prevent division by zero, but I don't think we'll ever get to this point?
        return

    # Calculate current slider value, turn into seconds.
    sliderPercent = (slider.get() - slider.cget("from_")) / sliderRange
    trackWidth = timelineMaxx - timelineMinx
    new_x = timelineMinx + (sliderPercent * trackWidth) + 1
    timelineSeconds = round(seconds_value * sliderPercent, 3) #changing timeline seconds to floats for more precise viewer scrolls

    # Move tracking line and value around timeline
    timelines.coords(tracking_line, new_x, base_y - 25, new_x, base_y + 15)
    timelines.coords(tracking_value, new_x, base_y - 35)
    timelines.itemconfig(tracking_value, text=str(helpSecToString(int(timelineSeconds))))

    # Make sure the line is on top.
    timelines.tag_raise(tracking_line)

    return timelineSeconds

def tracksChatlogDragged():
    global chatlogPlayheadValue

    #Reassign chatlogPlayheadValue for the sake of updating the playhead objects.
    endTime = jsonData[currentJson].get('endTime', 0) if currentJson != -1 else 0
    chatlogPlayheadValue = tracksUpdatePlayhead(timelinesChatlogSlider, chatlogPlayheadLine, jsonLine, chatlogPlayheadText, endTime)

    # Return to chatlog viewer.
    if viewerModeButtons.get() != "Source Preview":
        viewerModeButtons.set("Source Preview")
        viewerModeSelect("Source Preview")

    # If ANY messages exist IN THE VIEWER, 
    # scroll to playhead value. Should match chatlog slider at this point.
    if viewerTimes:
        viewerScroll(chatlogPlayheadValue)

def tracksOutputDragged():
    global outputPlayheadValue, outputJumppoint

    #Reassign outputPlayheadValue for the sake of updating the playhead objects.
    outputPlayheadValue = tracksUpdatePlayhead(timelinesOutputSlider, outputPlayheadLine, yttLine, outputPlayheadText, getYTTDuration())
    outputJumppoint = "playhead" # switching modes will emphasize playhead
    
    if viewerModeButtons.get() not in ("Output Preview", "Screen Preview"):
        viewerModeButtons.set("Output Preview")
        viewerModeSelect("Output Preview")

    # Update the 16:9 stage in Screen Preview; otherwise scroll the text viewer.
    if viewerModeButtons.get() == "Screen Preview":
        screenRender(outputPlayheadValue)

    # If ANY messages exist IN THE VIEWER, 
    # scroll to playhead value. Should match output slider at this point.
    elif viewerTimes:
        viewerScroll(outputPlayheadValue)

# Paints blended fill colors over any overlapping regions on the source timeline
def tracksBlendOverlaps():
    if currentJson == -1:
        return

    jsonLength = jsonData[currentJson]["endTime"]
    timelineLength = timelineMaxx - timelineMinx
    blocks = []

    for section in sections:
        if section["jsonIndex"] == currentJson:
            xS = (section["start"] / jsonLength * timelineLength) + timelineMinx + 1
            xE = (section["end"] / jsonLength * timelineLength) + timelineMinx - 1
            blocks.append((xS, xE, section["darkerColor"], section["color"]))

    # Nothing can overlap with fewer than 2 sections
    if len(blocks) < 2:
        return

    # Only paint over slices where 2 or more sections overlap
    edges = sorted({x for xS, xE, _, _ in blocks for x in (xS, xE)})
    hasOverlap = False
    for x1, x2 in zip(edges, edges[1:]):
        mid = (x1 + x2) / 2
        activeColors = [fill for xS, xE, fill, _ in blocks if xS <= mid <= xE]
        if len(activeColors) >= 2:
            hasOverlap = True
            r = sum(int(c[1:3], 16) for c in activeColors) // len(activeColors)
            g = sum(int(c[3:5], 16) for c in activeColors) // len(activeColors)
            b = sum(int(c[5:7], 16) for c in activeColors) // len(activeColors)
            timelines.create_rectangle(x1, jsonLine - timelineMark, x2, jsonLine + timelineMark, fill=f"#{r:02x}{g:02x}{b:02x}", outline="", tags="sections")

    # Re-draw borders on top of the blended patches so section edges stay visible
    if hasOverlap:
        for xS, xE, _, outline in blocks:
            timelines.create_rectangle(xS, jsonLine - timelineMark, xE, jsonLine + timelineMark, fill="", outline=outline, tags="sections")

def tracksRedraw():
    global viewerTimes, outputTimes, outputUseCache, outputPlayheadValue
    outputUseCache = False
    timelines.delete("sections")

    outputSections = getSectionsOrSource()
    duration = getYTTDuration()
    starts = getSectionStarts()
    timelineLength = timelineMaxx - timelineMinx
    showSourceNums = len(jsonData) > 2  # Track whether to number sources by parent. >2 because index 0 is the hidden spacer source

    def drawSourceNum(xS, xE, y, sourceIndex):
        if showSourceNums and sourceIndex > 0 and (xE - xS) >= 12:
            timelines.create_text(
                (xS + xE) / 2, y,
                text=str(sourceIndex),
                fill="white",
                font=("Roboto", 9, "bold"),
                tags=("sections", "section_labels")
            )
    
    # Top track (Current Source)
    for section in sections:
        if section["jsonIndex"] == currentJson:
            jsonLength = jsonData[currentJson]["endTime"]
            if jsonLength > 0:
                jsonxS = (section["start"] / jsonLength * timelineLength) + timelineMinx + 1
                jsonxE = (section["end"] / jsonLength * timelineLength) + timelineMinx - 1
                timelines.create_rectangle(
                    jsonxS, jsonLine - timelineMark, jsonxE, jsonLine + timelineMark,
                    fill=section["darkerColor"], outline=section["color"], tags="sections"
                )

    # Bottom track (Output): sections, or a dashed source-colored fallback
    if duration > 0:
        # Clamp playhead value to prevent out of bounds
        outputPlayheadValue = min(outputPlayheadValue, duration)
        timelinesOutputSlider.configure(to=duration)
        timelinesOutputSlider.set(outputPlayheadValue)

        dashStyle = (4, 3) if not sections else ()
        for i, section in enumerate(outputSections):
            yttxS = ((starts[i] / duration) * timelineLength) + timelineMinx + 1
            yttxE = ((starts[i + 1] / duration) * timelineLength) + timelineMinx - 1
            timelines.create_rectangle(
                yttxS, yttLine - timelineMark, yttxE, yttLine + timelineMark,
                fill=section["darkerColor"], outline=section["color"],
                dash=dashStyle, tags="sections"
            )
            drawSourceNum(yttxS, yttxE, yttLine, section["jsonIndex"])
    else:
        outputPlayheadValue = 0
        timelinesOutputSlider.set(0)

    # Paint "transparent" blend on overlappping sections
    tracksBlendOverlaps()

    # Keep the slider tracking lines on top!
    # Also keep the range markers on top
    timelines.tag_raise(rangeMinMarker)
    timelines.tag_raise(rangeMaxMarker)
    timelines.tag_raise(chatlogPlayheadLine)
    timelines.tag_raise(outputPlayheadLine)

    tracksRefreshPlayheads()

    # Update displayed time in the Section Editor. 
        # Maybe this call flow should be moved somewhere else, alas.
    sectionTotalTime.configure(text=f"Total Time: {helpSecToString(duration)}")


# Tests (x,y) position to determine what is being clicked on timelines
    # returns "left", "right" for range handle markers, 
            # "source", "output" for timeline bases
def tracksClickedTarget(x, y):
    # Check red range markers first (5px grab cushion around the triangles)
    nearby = timelines.find_overlapping(x - 5, y - 5, x + 5, y + 5)

    # If both triangles hit "nearby", split the difference
    # and pick the closer one
    if rangeMinMarker in nearby and rangeMaxMarker in nearby:
        midpoint = (timelines.bbox(rangeMinMarker)[2] + timelines.bbox(rangeMaxMarker)[0]) / 2
        return "left" if x <= midpoint else "right"
    if rangeMinMarker in nearby:
        return "left"
    if rangeMaxMarker in nearby:
        return "right"

    # Otherwise check the two main timeline tracks
    if timelineMinx - 15 <= x <= timelineMaxx + 15:
        if abs(y - jsonLine) <= 35:
            return "source"
        if abs(y - yttLine) <= 35:
            return "output"
    return None

# Converts canvas x-coordinate into timeline position
    # then moves appropriate slider/marker to match
def tracksClickScrub(target, x):
    trackWidth = timelineMaxx - timelineMinx
    if not target or trackWidth <= 0:
        return

    # Get % of timeline bounds, min/max clamps for clicking past ends
    percent = max(0.0, min(1.0, (x - timelineMinx) / trackWidth))

    # Case 1, markers
    if target in ("left", "right"):
        leftVal, rightVal = rangeSlider.get()
        newVal = percent * rangeSlider.cget("to")

        # Prevent range handles from crossing each other
        if target == "left":
            newVal = min(newVal, rightVal)
            rangeSlider.set((newVal, rightVal))
        else:
            newVal = max(newVal, leftVal)
            rangeSlider.set((leftVal, newVal))

        # Update targeted side
        rangeSliderDragged(newVal, target)
        return

    # Case 2, source or output timelines
    if target == "output":
        slider = timelinesOutputSlider
        sliderDragged = tracksOutputDragged
    else:
        slider = timelinesChatlogSlider
        sliderDragged = tracksChatlogDragged

    # Move the appropriate slider values
    startVal, endVal = slider.cget("from_"), slider.cget("to")
    slider.set(startVal + percent * (endVal - startVal))

    # Move the appropriate slider elements
    sliderDragged()

# Attaches timeline mouse actions to tracksScrubTo functions
def tracksBindings():
    clickTarget = None
    clickStart = None
    clickDragged = False
    highlight = (None, -1)

    def clearHighlight():
        nonlocal highlight
        if highlight != (None, -1):
            highlight = (None, -1)
            timelines.delete("section_highlight")

    def onMouseClick(event):
        nonlocal clickTarget, clickStart, clickDragged
        clickTarget = tracksClickedTarget(event.x, event.y) # keep clickTarget tracked for drags
        clickStart = (event.x, event.y)
        clickDragged = False
        tracksClickScrub(clickTarget, event.x)

    def onMouseDrag(event):
        nonlocal clickDragged
        if clickStart and (abs(event.x - clickStart[0]) > 5 or abs(event.y - clickStart[1]) > 5):
            clickDragged = True
            clearHighlight()
        # Mouse drifting vertically keeps target grabbed
        tracksClickScrub(clickTarget, event.x)

    def onMouseRelease(event):
        nonlocal clickTarget, clickStart, clickDragged, highlight
        if clickTarget in ("source", "output") and not clickDragged and clickStart:
            hitSection = tracksGetSection(clickTarget, clickStart[0], clickStart[1])
            if hitSection != -1:
                sectionSelect(hitSection, jumpToSection=False)
                highlight = (None, -1)
        clickTarget = None # update clickTarget on release
        clickStart = None
        clickDragged = False
    
    def onMouseMotion(event):
        nonlocal highlight
        if clickTarget: # Prevents cursor flickering
            return
        target = tracksClickedTarget(event.x, event.y)

        # Use double arrow for markers, pointing hand for timeline tracks
        cursor = "sb_h_double_arrow" if target in ("left", "right") else ("hand2" if target else "")
        timelines.configure(cursor=cursor)

        hitIndex = tracksGetSection(target, event.x, event.y) if target in ("source", "output") else -1
        newHighlight = (target, hitIndex) if hitIndex != -1 else (None, -1)
        if newHighlight != highlight:
            highlight = newHighlight
            tracksSetHighlight(highlight[0], highlight[1])

    # Bind timelines canvas to mouse events
    timelines.bind("<Button-1>", onMouseClick)
    timelines.bind("<B1-Motion>", onMouseDrag)
    timelines.bind("<ButtonRelease-1>", onMouseRelease)
    timelines.bind("<Motion>", onMouseMotion)


# --------------------------------------------------------------------------
# SETTINGS
# --------------------------------------------------------------------------

def settingsOpen():
    # Force Tkinter to finish what it's doing
    app.update_idletasks()

    # Tells OS that this popup belongs to TwitchSubtitleGUI
    settingsWindow.transient(app)

    # Let Windows finish rebuilding outer window before grabbing the handle
    settingsWindow.update_idletasks()

    # Get rid of weird bug where the window bar will flash to white first
    if sys.platform == "win32":
        windowHandle = ctypes.windll.user32.GetParent(settingsWindow.winfo_id())
        value = ctypes.c_int(1)
        for attr in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(windowHandle, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break

    # move popup somewhere relevant

    x = settingsButton.winfo_rootx() + -25
    y = settingsButton.winfo_rooty() + 35
    settingsWindow.geometry(f"+{x}+{y}")

    # Reveal the window
    settingsWindow.deiconify()

    # Just wait
    settingsWindow.after(50, settingsWindow.lift)
    settingsWindow.after(50, settingsWindow.focus_force)

# --------------------------------------------------------------------------
#----------------------------- INITIALIZE UI ------------------------------
# --------------------------------------------------------------------------
#Defining general App sections. leftSide, sectionEditor
app.grid_rowconfigure(0, weight=0)
app.grid_rowconfigure(1, weight=1)
app.grid_columnconfigure(1, weight=1)

leftSide = customtkinter.CTkFrame(master=app, width=200)
leftSide.grid(row=0, column=0, rowspan=2, padx=10, pady=10, sticky="nsew")
leftSide.grid_propagate(False)

rangeBox = customtkinter.CTkFrame(master=app)
rangeBox.grid(row=0, column=1, padx=10, pady=10, sticky="new")

rightSide = customtkinter.CTkFrame(master=app, width=275)
rightSide.grid(row=0, column=2, rowspan=2, padx=10, pady=10, sticky="nsew")
rightSide.grid_propagate(False)

# --------------------------------------------------------------------------
# leftSide. Importing and JSON visualizer.
# leftSide = customtkinter.CTkFrame(master=app)
# leftSide.grid(row=0, column=0, padx=10, pady=10, sticky="nsew")
leftSide.grid_columnconfigure(0, weight=1)
leftSide.grid_rowconfigure(2, weight=1)

# importJSON. Prompts user to import JSON files.
importJSONButton = customtkinter.CTkButton(master=leftSide, text="File Import Chats", font = ("Roboto", 13), command=importFileJSON)
importJSONButton.grid(row=0, column=0, padx=5, pady=5, sticky="new")

# importURL. Prompts user to enter a URL to download directly from a Twitch VOD link.
importURLButton = customtkinter.CTkButton(master=leftSide, text=f"Download Chats" if MEDIA_SEARCH_IMPORTED else "Import by URL", font = ("Roboto", 13), command=importDownloadURL, fg_color="#7a2b2b", hover_color="#5c1e1e")
importURLButton.grid(row=1, column=0, padx=5, pady=5, sticky="new")

# Contains list of all the chatlogs
# Change: renamed this to "shelf" because visualizer too confusingly similar to viewer
jsonShelf = customtkinter.CTkScrollableFrame(master=leftSide)
jsonShelf.grid_columnconfigure(0, weight=1)
jsonShelf.grid_rowconfigure(1, weight=1)
jsonShelfTitle = customtkinter.CTkLabel(master = jsonShelf, text="Imported Sources") # renamed to "Sources" for consistency
jsonShelfTitle.grid(row=0, column=0, padx=1, pady=(1, 10), sticky="ew")
jsonShelfTitle.configure(font = ("Roboto", 15))
jsonShelf.grid(row=2, column=0, rowspan=2, padx=5, pady=5, sticky="nsew")

# --------------------------------------------------------------------------
#rightSide. Export and section editor.
#rightSide = customtkinter.CTkFrame(master=app)
#rightSide.grid(row=0, column=2, padx=10, pady=10, sticky="nsew")
rightSide.grid_columnconfigure(0, weight=1)
rightSide.grid_rowconfigure(2, weight=1)

#exportButton. Sends the ordered list of JSONs to the YTT subtitles converter.
exportButton = customtkinter.CTkButton(master=rightSide, text="Export Subtitles", font = ("Roboto", 14), command=exportYTT, fg_color="#2b7a3d", hover_color="#1e5c2d")
exportButton.grid(row=0, column=0, padx=5, pady=5, sticky="new")

#sectionShelf. Where the user reorganizes the order of JSON sections.
# Change: renamed this to "shelf" to match json list on the left
sectionShelf = customtkinter.CTkScrollableFrame(master=rightSide)
sectionShelf.grid(row=2, column=0, rowspan=1, padx=10, pady=(10, 0), sticky="nsew")

sectionShelf.grid_columnconfigure(0, weight=1)
sectionShelf.grid_rowconfigure(1, weight=1)

sectionShelfTitle = customtkinter.CTkLabel(master = sectionShelf, text=f"Section Editor")
sectionShelfTitle.grid(row=0, column=0, padx=0, pady=(1, 1), sticky="ew")
sectionShelfTitle.configure(font = ("Roboto", 15))

sectionTotalTime = customtkinter.CTkLabel(master = sectionShelfTitle, text=f"Total Time: {helpSecToString(getYTTDuration())}")
sectionTotalTime.grid_rowconfigure(1, weight=0)
sectionTotalTime.grid(row=1, column=0, padx=0, pady=0, sticky="ew")

sectionEmptyLabel = tkinter.Label(
    sectionShelf._parent_canvas,
    text="No sections specified.\nExport output is selected source.",
    bg=sectionShelf._parent_canvas.cget("bg"),
    fg="#888888",
    font=("Roboto", 11),
    justify="center",
    wraplength=200
)

#Shifter Buttons. Section shift, delete, and update buttons
sectionShifterFrame = customtkinter.CTkFrame(master=rightSide)
sectionShifterFrame.grid(row=3, column=0, padx=10, pady=(2, 10), sticky="ew")
sectionShifterFrame.grid_rowconfigure(0, weight=1)

shiftUpButton = customtkinter.CTkButton(master=sectionShifterFrame, text="▲", font = ("Roboto", 18), command=callUp, width=40)
shiftUpButton.grid(row=0, column=0, padx=(38, 3), pady=5, sticky="ns")
shiftDownButton = customtkinter.CTkButton(master=sectionShifterFrame, text="▼", font = ("Roboto", 18), command=callDown, width=40)
shiftDownButton.grid(row=0, column=1, padx=3, pady=5, sticky="ns")
shiftDeleteButton = customtkinter.CTkButton(master=sectionShifterFrame, text="⌫", font = ("Roboto", 14), command=callDelete, width=40)
shiftDeleteButton.grid(row=0, column=2, padx=3, pady=5, sticky="ns")
shiftUpdateButton = customtkinter.CTkButton(master=sectionShifterFrame, text="✎", font = ("Roboto", 14), command=sectionUpdate, width=40)
shiftUpdateButton.grid(row=0, column=3, padx=3, pady=5, sticky="ns")

# Tooltips (differences to account for bugginess on mac)
tipFollow = False if sys.platform == "darwin" else True
tipDelay = 0.1 if sys.platform == "darwin" else 0
tipRadius = 0 if sys.platform == "darwin" else 10

toolTips = {shiftUpButton : "Move Section Up",
                   shiftDownButton : "Move Section Down",
                   shiftDeleteButton : "Delete Section",
                   shiftUpdateButton : "Update Section"}

# Map tooltips
for button, tip in toolTips.items():
    CTkToolTip(button, 
               corner_radius=tipRadius, 
               follow=tipFollow, 
               delay=tipDelay, 
               alpha=0.8, x_offset=-50, 
               y_offset=-40, 
               message=tip)
    
# ----------------------------------------------------------------------------------------------
#subtitle settings

SETTINGS_WIDTH = 272
SETTINGS_HEIGHT = 220

settingsWindow = customtkinter.CTkToplevel(app)
settingsWindow.title("Subtitle Settings")
settingsWindow.withdraw()
settingsWindow.resizable(False, False)
settingsWindow.protocol("WM_DELETE_WINDOW", settingsWindow.withdraw)

settingsBox = customtkinter.CTkFrame(master=settingsWindow, width=272, height=SETTINGS_HEIGHT)
settingsBox.pack(fill="both", expand=True, padx=10, pady=10)
settingsBox.grid_columnconfigure(1, weight=1)
settingsBox.grid_propagate(False)

settingsButton = customtkinter.CTkButton(master=rightSide, text="Settings", font = ("Roboto", 14), fg_color="#7a5e2b", hover_color="#5c481e", command=settingsOpen)
settingsButton.grid(row=1, column=0, padx=5, pady=5, sticky="new")

# independent fixed column frames so control redraws cannot shift labels

# COLUMN 1
settingsLabels = customtkinter.CTkFrame(master=settingsBox, fg_color="transparent", width=SETTINGS_WIDTH/2, height=SETTINGS_HEIGHT)
settingsLabels.grid(row=0, column=0, padx=(2, 6), pady=6, sticky="ns")
settingsLabels.grid_propagate(False)
settingsLabels.grid_columnconfigure(0, weight=1)

# COLUMN 2
settingsControls = customtkinter.CTkFrame(master=settingsBox, fg_color="transparent", width=SETTINGS_WIDTH/2, height=SETTINGS_HEIGHT)
settingsControls.grid(row=0, column=1, padx=(0, 8), pady=6, sticky="ns")
settingsControls.grid_propagate(False)
settingsControls.grid_columnconfigure(0, weight=1)

for r in range(6):
    settingsLabels.grid_rowconfigure(r, minsize=34)
    settingsControls.grid_rowconfigure(r, minsize=34)

#font and size options
customtkinter.CTkLabel(master=settingsLabels, text="Preview Font:").grid(row=0, column=0, padx=(8, 4), pady=2, sticky="w")
fontPreview = customtkinter.CTkSwitch(master=settingsControls, text="", command=viewerFontReset)
fontPreview.grid(row=0, column=0, padx=0, pady=2, sticky="w")

customtkinter.CTkLabel(master=settingsLabels, text="Font:").grid(row=1, column=0, padx=(8, 4), pady=2, sticky="w")
fontOption = customtkinter.CTkOptionMenu(master=settingsControls, values=["Sans-serif", "Serif", "Monospace", "Casual", "Cursive", "Small Caps"], height=24, command=viewerUpdateFont)
fontOption.grid(row=1, column=0, padx=(0, 8), pady=2, sticky="w")
fontOption.set("Sans-serif")

customtkinter.CTkLabel(master=settingsLabels, width=25, height=25, text="Text Size:").grid(row=2, column=0, padx=(8, 4), pady=2, sticky="w")
fontSize = customtkinter.CTkEntry(master=settingsControls, placeholder_text="10", height=24)
fontSize.insert(0, "10")
fontSize.grid(row=2, column=0, padx=(0, 8), pady=2, sticky="w")

#duration and opacity options
customtkinter.CTkLabel(master=settingsLabels, text="Opacity:").grid(row=3, column=0, padx=(8, 4), pady=2, sticky="w")
opacityOptions = customtkinter.CTkSlider(
    master=settingsControls, from_=0, to=100, number_of_steps=100, height=14,
    command=lambda val: screenRefreshFromSettings())
opacityOptions.set(100)
opacityOptions.grid(row=3, column=0, padx=(0, 8), pady=2, sticky="w")

customtkinter.CTkLabel(master=settingsLabels, text="Message Lifetime:").grid(row=4, column=0, padx=(8, 4), pady=(2, 6), sticky="w")
durationOptions = customtkinter.CTkEntry(master=settingsControls, placeholder_text="10", height=24)
durationOptions.insert(0, "10")
durationOptions.grid(row=4, column=0, padx=(0, 8), pady=(2, 6), sticky="w")

customtkinter.CTkLabel(master=settingsLabels, text="Max Chat Lines:").grid(row=5, column=0, padx=(8, 4), pady=(2, 6), sticky="w")
heightOptions = customtkinter.CTkEntry(master=settingsControls, placeholder_text="6", height=24)
heightOptions.insert(0, "6")
heightOptions.grid(row=5, column=0, padx=(0, 8), pady=(2, 6), sticky="w")

settingsWindow.resizable(False, False)

# --------------------------------------------------------------------------
#rangeBox. Where the user adds a new JSON section to the sectionEditor.
#Change: sectionAdder to rangeBox
rangeBox.grid_columnconfigure(0, weight=1)
rangeBox.grid_propagate(False)

rangeTitle = customtkinter.CTkLabel(master = rangeBox, text="➜  ➜  ➜     Create Subtitle Section     ➜  ➜  ➜")
rangeTitle.grid(row=0, column=0, padx=0, pady=(5, 0), sticky="nsew")
rangeTitle.configure(font = ("Roboto", 15))

rangeSourceTitle = customtkinter.CTkLabel(master = rangeBox, text="No Chat Source Selected")
rangeSourceTitle.grid(row=1, column=0, padx=1, pady=(5, 1), sticky="ew")

timeEntry = customtkinter.CTkFrame(master=rangeBox)
timeEntry.grid(row=2, column=0, padx=1, pady=1, sticky="n")
timeEntry.grid_columnconfigure(0, weight=1)
timeEntry.grid_rowconfigure(0, weight=1)

hourStart = customtkinter.CTkEntry(timeEntry, placeholder_text="h")
hourStart.grid(row=0, column=0, padx=(5, 0), pady=5, sticky="n")
hourStart.configure(width=30, justify="center")
hmsColon = customtkinter.CTkLabel(master = timeEntry, text=":")
hmsColon.grid(row=0, column=1, padx=(2, 2.1), pady=5)
minStart = customtkinter.CTkEntry(timeEntry, placeholder_text="m")
minStart.grid(row=0, column=2, pady=5, sticky="n")
minStart.configure(width=30, justify="center")
mssColon = customtkinter.CTkLabel(master = timeEntry, text=":")
mssColon.grid(row=0, column=3, padx=(2, 2.1), pady=5)
secStart = customtkinter.CTkEntry(timeEntry, placeholder_text="s")
secStart.grid(row=0, column=4, pady=5, sticky="n")
secStart.configure(width=30, justify="center")

hyphen = customtkinter.CTkLabel(master = timeEntry, text="-")
hyphen.grid(row=0, column=5, padx=(10,10.5), pady=5)

hourEnd = customtkinter.CTkEntry(timeEntry, placeholder_text="h")
hourEnd.grid(row=0, column=6, pady=5, sticky="n")
hourEnd.configure(width=30, justify="center")
hmeColon = customtkinter.CTkLabel(master = timeEntry, text=":")
hmeColon.grid(row=0, column=7, padx=(2, 2.1), pady=5)
minEnd = customtkinter.CTkEntry(timeEntry, placeholder_text="m")
minEnd.grid(row=0, column=8, pady=5, sticky="n")
minEnd.configure(width=30, justify="center")
mseColon = customtkinter.CTkLabel(master = timeEntry, text=":")
mseColon.grid(row=0, column=9, padx=(2, 2.1), pady=5)
secEnd = customtkinter.CTkEntry(timeEntry, placeholder_text="s")
secEnd.grid(row=0, column=10, padx=(0, 5), pady=5, sticky="n")
secEnd.configure(width=30, justify="center")

rangeSlider = CTkRangeSlider(master=rangeBox, from_=0, to=100, width=900, progress_color="#785F65", button_color="#9e0800", button_hover_color="#610500", command=(lambda values: rangeSliderDragged(values, "left"), lambda values: rangeSliderDragged(values, "right")))
rangeSlider.grid(row=3, column=0, padx=5, pady=2, sticky="ew")

rangeCreateButton = customtkinter.CTkButton(master=timeEntry, text="Create Section", command=lambda: sectionCreate())
rangeCreateButton.grid(row=0, column=11, padx=5, pady=(5,3), sticky="n")

spacerCreator = customtkinter.CTkFrame(master=rangeBox)
spacerCreator.grid(row=5, column=0, padx=1, pady=1, sticky="n")
spacerCreator.grid_rowconfigure(0, weight=1)

hourSpacer = customtkinter.CTkEntry(spacerCreator, placeholder_text="h")
hourSpacer.grid(row=0, column=1, padx=(5, 0), pady=5, sticky="n")
hourSpacer.configure(width=30, justify="center")
hmemSpacer = customtkinter.CTkLabel(master = spacerCreator, text=":")
hmemSpacer.grid(row=0, column=2, padx=(2, 2.1), pady=5)
minSpacer = customtkinter.CTkEntry(spacerCreator, placeholder_text="m")
minSpacer.grid(row=0, column=3, pady=5, sticky="n")
minSpacer.configure(width=30, justify="center")
msemSpacer = customtkinter.CTkLabel(master = spacerCreator, text=":")
msemSpacer.grid(row=0, column=4, padx=(2, 2.1), pady=5)
secSpacer = customtkinter.CTkEntry(spacerCreator, placeholder_text="s")
secSpacer.grid(row=0, column=5, pady=5, sticky="n")
secSpacer.configure(width=30, justify="center")
secSpacer.insert(0, "7")

spacerCreateButton = customtkinter.CTkButton(master=spacerCreator, width=50, text="Create Spacer", command=lambda: sectionCreate(isEmpty=True))
spacerCreateButton.grid(row=0, column=6, padx=5, pady=5)

cutoffToggle = customtkinter.CTkSwitch(master=rangeBox, text="End Cutoff")
cutoffToggle.grid(row=6, padx=15, pady=(0,10), sticky="w")
CTkToolTip(cutoffToggle, corner_radius=tipRadius, follow=tipFollow, delay=tipDelay, alpha=0.8, x_offset=-50, y_offset=-40, message="Clears subtitles visible on screen\nbefore next section starts.")

# --------------------------------------------------------------------------
#Middle Section Scroller. The chatlog viewer. Its scrollbar is its own and is NOT connected to any slider as of right now.
viewerFrame = customtkinter.CTkFrame(master=app)
viewerFrame.grid(row=1, column=1, padx=10, pady=(0, 10), sticky="nsew")
viewerFrame.grid_columnconfigure(0, weight=1)
viewerFrame.grid_rowconfigure(1, weight=1)

viewerFrame.grid_propagate(False)
viewerFrame.grid_columnconfigure(0, weight=1)
viewerFrame.grid_rowconfigure(1, weight=1)

viewerModeBar = customtkinter.CTkFrame(master=viewerFrame, fg_color="transparent")
viewerModeBar.grid(row=0, column=0, columnspan=2, padx=5, pady=0, sticky="ew")
viewerModeBar.grid_columnconfigure(0, weight=1)

viewerModeButtons = customtkinter.CTkSegmentedButton(
    master=viewerModeBar,
    values=["Source Preview", "Output Preview", "Screen Preview"] if SCREEN_PREVIEW_IMPORTED else ["Source Preview", "Output Preview"],
    command=viewerModeSelect
)
viewerModeButtons.grid(row=0, column=0, padx=5, pady=5, sticky="ew")
viewerModeButtons.grid_propagate(False)
viewerModeButtons.set("Source Preview")

# Fonts
viewerTimeFont = tkfont.Font(family="Courier New", size=11) # This never changes: font for the timecodes (and section headers).
viewerFont = tkfont.Font(family="Courier New", size=11)     # Monospace so the timestamp column lines up

#The text box is created first, so the scrollbar can be connected to it directly.
viewer = tkinter.Text(
    viewerFrame,
    height=1,
    width=1,
    wrap="word",
    font=viewerFont,
    bg="#202020",
    fg="#ffffff",
    selectbackground="#232841",
    borderwidth=0,
    highlightthickness=0,
    padx=8,
    pady=6,
    state="disabled"
)
viewer.grid(row=1, column=0, padx=(5, 0), pady=(0, 5), sticky="nsew")
viewer.grid_propagate(False)

viewerScrollbar = customtkinter.CTkScrollbar(master=viewerFrame, orientation="vertical", command=viewer.yview)
viewerScrollbar.grid(row=1, column=1, padx=(0, 5), pady=(0, 5), sticky="ns")
viewer.configure(yscrollcommand=viewerScrollbar.set)

# Define tag definitions. Short for optimization reasons?
viewer.tag_config("timestamp", foreground="#6fa8dc", font=viewerTimeFont)           # Tag for time in seconds.
viewer.tag_config("out", foreground="#8a8a8a")                                      # Tag for messages outside of any section.
viewer.tag_config("hang", lmargin2=viewerFont.measure("0") * (outputStampWidth + 2))  # Tag to define distance from the left side
viewer.tag_config("active_highlight", background="#0a0a0a")                         # Tag for highlighted messages under scroll
viewer.tag_config("header", foreground="#ffffff", font=viewerTimeFont)              # Tag for output mode "section start" headers

viewerPlaceholder = None
viewerPlaceholderTooltip = None
if viewerIcon is not None:
    viewerPlaceholder = tkinter.Label(
        viewer,
        image=viewerIcon,
        text=f"Import something!\n\n{f"Try downloading by channel name!" if MEDIA_SEARCH_IMPORTED else f"Please?"}",
        compound="top",
        pady=8,
        fg="#888888",
        bg="#202020",
        font=("Roboto", 13),
        borderwidth=1,
        highlightthickness=0
    )
    viewerPlaceholder.place(relx=0.5, rely=0.5, anchor="center")
    viewerPlaceholderTooltip = CTkToolTip(
        viewerPlaceholder,
        follow=True,
        corner_radius=0,
        alpha=0.5,
        delay=0.5,
        x_offset=-40,
        y_offset=-45,
        message=f"Hey, buddy, try just \"importing\" a username. Yeah. Trust me. No, like, seriously. Where are you going? Come back." if MEDIA_SEARCH_IMPORTED else "What? Did you expect I'd say something profound or helpful? I'm a cat."
    )

# --------------------------------------------------------------------------
#Screen preview.

screenCanvas = None
screenFrame = None
if SCREEN_PREVIEW_IMPORTED:
    screenFrame = customtkinter.CTkFrame(master=viewerFrame, fg_color="transparent")
# --------------------------------------------------------------------------
#Timelines. Where the currently selected JSON's timeline is displayed, and where the total YTT section view is displayed.
timelines = tkinter.Canvas(
    app,
    height=300,
    bg="#202020", #Matching canvas with customtkinter color
    highlightthickness=0
)
timelines.grid(row=4, column=0, columnspan=3, sticky="ew")

# Build the base timeline graphics at start of runtime (?)
tracksDrawBase()

leftHandTriangle = [(40, 100),(50, 90),(40, 80)] # Top, bottom right, bottom left vertices
rightHandTriangle = [(960, 100),(950, 90),(960, 80)] # Top, bottom right, bottom left vertices

rangeMinMarker = timelines.create_polygon(leftHandTriangle, fill="#e91515", outline="#382E2E", width=0)
rangeMaxMarker = timelines.create_polygon(rightHandTriangle, fill="#e91515", outline="#382E2E", width=0)

# Add line + time value tracked with chatlog slider handle.
chatlogPlayheadLine = timelines.create_line(50, jsonLine - 25, 50, jsonLine + 15, fill="#1f538d", width=2)
chatlogPlayheadText = timelines.create_text(50, 55, text="00:00:00", fill="white")
timelines.tag_raise(chatlogPlayheadLine)

# Add line + time value tracked with output slider handle.
outputPlayheadLine = timelines.create_line(50, yttLine - 25, 50, yttLine + 15, fill="#2b7a3d", width=2)
outputPlayheadText = timelines.create_text(50, 205, text="00:00:00", fill="white")
timelines.tag_raise(outputPlayheadLine)

# Timeline chatlog title
timelinesChatlogTitle = customtkinter.CTkButton(
    master=timelines,
    text=f"Current Source",
    font=("Roboto", 15),
    width=360,
    height=28,
    corner_radius=14,
    text_color="white",
    fg_color="#3D3D3D",
    border_color="#242424",
    border_width=3,
    command=lambda: viewerModeSelect("Source Preview"))
timelinesChatlogTitle.place(x=500, y=jsonLine - 60, anchor="center")

# Timeline output title
timelinesOutputTitle = customtkinter.CTkButton(
    master=timelines,
    text=f"Output Preview",
    font=("Roboto", 15),
    width=360,
    height=28,
    corner_radius=14,
    text_color="white",
    hover_color="#1e5c2d",
    fg_color="#3D3D3D",
    border_color="#242424",
    border_width=3,
    command=lambda: viewerModeSelect("Output Preview"))
timelinesOutputTitle.place(x=500, y=yttLine - 60, anchor="center")

# Slider object for the chatlog timeline.
timelinesChatlogSlider = customtkinter.CTkSlider(
    master=timelines, from_=0, to=100, width=916,
    fg_color = "#1D1D1D",
    bg_color="transparent", progress_color="transparent",
    command=lambda val: tracksChatlogDragged())
timelinesChatlogSlider.place(x=43, y=102), timelinesChatlogSlider.set(0)

# Slider object for the output timeline.
timelinesOutputSlider = customtkinter.CTkSlider(
    master=timelines, from_=0, to=100, width=916,
    fg_color = "#1D1D1D",
    bg_color="transparent", progress_color="transparent",
    button_color="#2b7a3d", button_hover_color="#1e5c2d",
    command=lambda val: tracksOutputDragged())
timelinesOutputSlider.place(x=43, y=252), timelinesOutputSlider.set(0)

# --------------------------------------------------------------------------
# INITIALIZE IMPORTS
# --------------------------------------------------------------------------
#Things to do when the app starts
#importEmptyJSON()
# Create empty jsonData block
jsonData.append({
    "path": None,
    "name": "Spacer",
    "endTime": 43200,
    "button": None,
    "cached_messages": []
})

# Keypress detection across the ENTIRE app for up, down, delete.
app.bind("<KeyPress>", KeyPress)

# Binds
hourStart.bind("<KeyRelease>", rangeUpdateHandles)
minStart.bind("<KeyRelease>", rangeUpdateHandles)
secStart.bind("<KeyRelease>", rangeUpdateHandles)
hourEnd.bind("<KeyRelease>", rangeUpdateHandles)
minEnd.bind("<KeyRelease>", rangeUpdateHandles)
secEnd.bind("<KeyRelease>", rangeUpdateHandles)
timelines.bind("<Configure>", tracksOnResize)
viewer.bind("<Configure>", viewerScrollOnResize)
viewer.tag_bind("timestamp", "<Button-1>", viewerScrollOnTimestampClick)
viewer.tag_bind("timestamp", "<Enter>", lambda e: viewer.configure(cursor="hand2"))
viewer.tag_bind("timestamp", "<Leave>", lambda e: viewer.configure(cursor=""))

if SCREEN_PREVIEW_IMPORTED:
    fontSize.bind("<KeyRelease>", screenRefreshFromSettings)
    durationOptions.bind("<KeyRelease>", screenRefreshFromSettings)
    heightOptions.bind("<KeyRelease>", screenRefreshFromSettings)

# For clickable timeline graphics
timelines.bind("<Configure>", tracksOnResize)
tracksBindings()

# --------------------------------------------------------------------------
# Cleanup
# Manually delete the tempfiles... Not entirely sure if this is necessary.
def cleanup():
    for file_path in tempDownloads:
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
                print(f"Cleaned up temp file: {file_path}")
            except Exception as e:
                print(f"Could not remove {file_path}: {e}")

atexit.register(cleanup)
tracksRedraw()

app.drop_target_register(DND_FILES)
app.dnd_bind("<<Drop>>", importFileDrop)

# --------------------------------------------------------------------------
if MEDIA_SEARCH_IMPORTED:
    initMediaSearch(app, importDownloadURL, helpSecToString)

if SCREEN_PREVIEW_IMPORTED:
    initScreenPreview(
        container=screenFrame,
        getPlayhead=lambda: outputPlayheadValue,
        getSections=getSectionsOrSource,
        isActive=lambda: viewerModeButtons.get() == "Screen Preview",
        loadMessages=viewerLoadMessages,
        getSettings=screenReadSettings,
    )

app.mainloop()  # Called at the end.
