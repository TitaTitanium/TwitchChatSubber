import re
import sys
import time # for retrying after service errors
import ctypes
import threading
from datetime import datetime
from tkinter import messagebox

import customtkinter
from chat_downloader import ChatDownloader
from chat_downloader.sites.twitch import TwitchChatDownloader

# References to be populated by initMediaSearch()
app = importDownloadURL = helpSecToString = None

CLIP_PERIOD_MAP = {
    "All Time": "ALL_TIME",
    "Last Month": "LAST_MONTH",
    "Last Week": "LAST_WEEK",
    "Last Day": "LAST_DAY"
}

# ==============================================================================
# 1. ENTRY POINTS (Called directly by TwitchSubtitleGUI.py)
# ==============================================================================

# Stores references to the root Tk app and helper functions from TwitchSubtitleGUI.py.
def initMediaSearch(rootApp, DownloadURL, SecToString):
    global app, importDownloadURL, helpSecToString
    app = rootApp
    importDownloadURL = DownloadURL
    helpSecToString = SecToString

# Validates raw input as a Twitch username or bare channel URL, rejecting Twitch site routes.
def mediaCheckUsername(raw_input):
    cleaned = raw_input.strip()
    reserved_paths = {
        "directory", "videos", "settings", "subscriptions", "following",
        "inventory", "wallet", "drops", "downloads", "jobs", "turbo"
    }

    # Case 1: Plain username (3 to 25 letters, numbers, or underscores).
    if re.fullmatch(r"[a-zA-Z0-9_]{3,25}", cleaned) and cleaned.lower() not in reserved_paths:
        return cleaned

    # Case 2: Bare channel URL such as "twitch.tv/name" or "https://www.twitch.tv/name/".
    channel_match = re.fullmatch(
        r"(?:https?://)?(?:www\.)?twitch\.tv/([a-zA-Z0-9_]{3,25})/?",
        cleaned,
        flags=re.IGNORECASE
    )
    if channel_match and channel_match.group(1).lower() not in reserved_paths:
        return channel_match.group(1)

    return None

# ==============================================================================
# 2. CHANNEL MEDIA WINDOW (Main UI layout and user event handlers)
# ==============================================================================

# Opens the Channel Media popup window
# calls tabs, filters, callbacks
def mediaSearch(username):

    # ------------------------------------------------------ #
    # -- 0: INITIALIZE POPUP -- # -------------------------- #
    # ------------------------------------------------------ #

    vodWindow = customtkinter.CTkToplevel(app)
    vodWindow.title(f"Channel Media — {username}")
    vodWindow.geometry(f"460x595+{max(0, app.winfo_x() + 40)}+{max(0, app.winfo_y() + 80)}")
    vodWindow.transient(app)
    helpDarkWindow(vodWindow)

    # ------------------------------------------------------ #
    # -- I: USER ENTRY ROW -- # ---------------------------- #
    # ------------------------------------------------------ #

    # Top bar: channel username/URL text box + Load button.
    userRow = customtkinter.CTkFrame(vodWindow, fg_color="transparent")
    userRow.pack(fill="x", padx=10, pady=(10, 4))

    # Top bar:
    userEntry = customtkinter.CTkEntry(userRow, placeholder_text="Twitch username or channel URL...")
    userEntry.insert(0, username)
    userEntry.pack(side="left", fill="x", expand=True, padx=(0, 6))

    userLoadButton = customtkinter.CTkButton(
        userRow, text="Load", width=65, fg_color="#7a2b2b", hover_color="#5c1e1e"
    )
    userLoadButton.pack(side="right")

    # ------------------------------------------------------ #
    # -- II: TAB SELECTION ROW -- # ------------------------ #
    # ------------------------------------------------------ #

    # Independent scrollable shelf and fetch/probe state per tab so switching preserves loaded cards.
    tabs = {}
    for tab in ("VODs", "Clips"):
        shelf = customtkinter.CTkScrollableFrame(vodWindow)         # Each tab in the tab dict gets its own vertical shelf of vod buttons
        shelf.grid_columnconfigure(0, weight=1)
        tabs[tab] = {
            "shelf": shelf,
            "baseStatus": f"{username} — Fetching {tab}...",
            "loaded": False,                                        # Tab finished loading cards
            "fetching": False,                                      # Tab is in the process of getting cards
            "fetchTicket": 0,                                       # Increments on each new search so slow threads drop stale results
            "probeTicket": 0,                                       # Increments when empty-chat checking restarts
            "cardCount": 0,                                         # Total cards added to the shelf (used for row index & status count)
            "probeItems": [],                                       # Checkable cards: [{"card", "url", "label", "checked"}, ...]
            "nextPage": None,                                       # Not REALLY a page, an opaque string Twitch sends for the next batch of clips, but this is easier to explain
        }

    # Segmented tab control switching between VODs and Clips.
    tabButtons = customtkinter.CTkSegmentedButton(
        vodWindow, values=["VODs", "Clips"],
        selected_color="#7a2b2b", selected_hover_color="#5c1e1e"
    )

    # Set tab switcher "VOD" mode by default.
    tabButtons.set("VODs")
    tabButtons.pack(fill="x", padx=10, pady=(4, 6)) # Fill horizontally.

    # ------------------------------------------------------ #
    # -- III: (CLIPS) TIME FILTER ROW -- # ----------------- #
    # ------------------------------------------------------ #

    # (CLIPS ONLY)
    #  time range filter bar
    # (hidden/unhidden by switchTab() using .pack/.pack_forget).
        # Defaults: Top Clips of "All Time"
    clipFilterRow = customtkinter.CTkFrame(vodWindow, fg_color="transparent")
    customtkinter.CTkLabel(clipFilterRow, text="Filter Clips:", font=("Roboto", 13)).pack(side="left", padx=(2, 8))

    # Drop down menu
    clipPeriodMenu = customtkinter.CTkOptionMenu(
        clipFilterRow,
        values=list(CLIP_PERIOD_MAP.keys()),
        height=26,
        fg_color="#7a2b2b",
        button_color="#5c1e1e",
        button_hover_color="#471717"
    )
    clipPeriodMenu.set("All Time")
    clipPeriodMenu.pack(side="left", fill="x", expand=True)

    # ------------------------------------------------------ #
    # -- IV: CHAT COUNTER STATUS ROW -- # ------------------ #
    # ------------------------------------------------------ #

    # 1. Counts number of VODs/clips,
    # 2. Counts number of VODs/clips scanned (for empty chats.)
    # 3. On/off for scanning.

    # == Status Bar ==:
    statusRow = customtkinter.CTkFrame(vodWindow, fg_color="transparent")
    statusRow.pack(fill="x", padx=10, pady=(0, 6))

        # Status 1: VOD/clip count on the left,
            # default to VOD count
    statusLabel = customtkinter.CTkLabel(statusRow, text=tabs["VODs"]["baseStatus"], font=("Roboto", 13), anchor="w")
    statusLabel.pack(side="left", fill="x", expand=True)

        # Status 2: opt-in "check-empty-chat" checkbox on the right.
    checkEmptyVar = customtkinter.BooleanVar(value=False)
    checkEmptyBox = customtkinter.CTkCheckBox(
        statusRow,
        text="Check empty chat",
        variable=checkEmptyVar,
        font=("Roboto", 12),
        checkbox_width=18,
        checkbox_height=18,
        fg_color="#7a2b2b",
        hover_color="#5c1e1e"
    )
    checkEmptyBox.pack(side="right")

    # ------------------------------------------------------ #
    # -- V: (CLIPS) LOAD MORE BUTTON AT THE BOTTOM # ------- #
    # ------------------------------------------------------ #

    loadMore = customtkinter.CTkButton(
        vodWindow,
        text="Load More Clips",
        fg_color="#7a2b2b",
        hover_color="#5c1e1e"
    )

    # ------------------------------------------------------ #
    # -- NOW: POPULATE ROWS into UI ELEMENT DICTIONARY # --- #
    # ------------------------------------------------------ #

    # Context Object (god we should have used this type of thing for the rest of the app)
    # Shared UI bundle passed into the background workers and helper functions below.
    mediaDict = {
        "currentUser": username,            # (Input)
        "window": vodWindow,                # POPUP ROOT
        "tabs": tabs,                       # ROW 2
        "activeTab": "VODs",                # ROW 2
        "statusLabel": statusLabel,         # ROW 4
        "checkEmptyVar": checkEmptyVar,     # ROW 4
        "clipPeriodMenu": clipPeriodMenu,   # ROW 3 (CLIPS ONLY)
        "loadMore": loadMore                # Fixed button anchored below the scroll shelf
    }

    # ------------------------------------------------------------------------------------------------------------------------ #
    # To proceed into helpers,

    # ---------------------------------- #
    # -- HELPER 1: Reload User # ------- #
    # ---------------------------------- #

    # Validates a newly entered channel, resets both tabs, and fetches the visible tab.
    def loadNewUser():
        newUser = mediaCheckUsername(userEntry.get())
        if not newUser:
            messagebox.showwarning("Invalid Username", "Please enter a valid Twitch username or channel URL.", parent=vodWindow)
            return
    
        mediaDict["currentUser"] = newUser
        userEntry.delete(0, "end")
        userEntry.insert(0, newUser)
        vodWindow.title(f"Channel Media — {newUser}")

        # Reset both tabs.
        for tabName, info in tabs.items():
            helpResetMediaTab(info, f"{newUser} — Fetching {tabName}...")

            # Scroll back to top.
            info["shelf"]._parent_canvas.yview_moveto(0)


        helpSetMediaStatus(mediaDict, mediaDict["activeTab"], f"{newUser} — Fetching {mediaDict['activeTab']}...", isBase=True)
        mediaLoadTab(mediaDict, mediaDict["activeTab"])

    # Starts empty-chat probing when checked; cancels active probes when unchecked.
    def onCheckEmptyToggle():
        tab = mediaDict["activeTab"]
        if checkEmptyVar.get():
            mediaStartProbe(mediaDict, tab)
        else:
            for info in tabs.values():
                info["probeTicket"] += 1
            statusLabel.configure(text=tabs[tab]["baseStatus"])

    # Clears and re-fetches only the Clips tab when a new time period is chosen.
    def onClipPeriodChange(_choice):
        tabs["Clips"]["shelf"]._parent_canvas.yview_moveto(0) # Scroll back top
        helpResetMediaTab(tabs["Clips"], f"{mediaDict['currentUser']} — Fetching Clips...")
        helpSetMediaStatus(mediaDict, "Clips", f"{mediaDict['currentUser']} — Fetching Clips...", isBase=True)
        mediaLoadTab(mediaDict, "Clips")

    # Swaps visible shelves, toggles the Clips filter bar, and lazy-loads the selected tab.
    def switchTab(selected):
        mediaDict["activeTab"] = selected
        for name, info in tabs.items():
            info["shelf"].pack_forget()
            if name != selected:
                info["probeTicket"] += 1

        if selected == "Clips":
            clipFilterRow.pack(fill="x", padx=10, pady=(0, 6), after=tabButtons)
        else:
            clipFilterRow.pack_forget()

        statusLabel.configure(text=tabs[selected]["baseStatus"])
        wasLoaded = tabs[selected]["loaded"]
        tabs[selected]["shelf"].pack(fill="both", expand=True, padx=10, pady=(0, 10))
        helpSyncLoadMore(mediaDict)
        mediaLoadTab(mediaDict, selected)
        if wasLoaded and checkEmptyVar.get():
            mediaStartProbe(mediaDict, selected)

    userLoadButton.configure(command=loadNewUser)
    userEntry.bind("<Return>", lambda _e: loadNewUser())
    checkEmptyBox.configure(command=onCheckEmptyToggle)
    clipPeriodMenu.configure(command=onClipPeriodChange)
    tabButtons.configure(command=switchTab)
    loadMore.configure(command=lambda: mediaLoadTab(mediaDict, "Clips", append=True))

    switchTab("VODs")
    vodWindow.after(50, lambda: (vodWindow.lift(), vodWindow.focus_force()))


# ==============================================================================
# 3. FETCHING & RENDERING MEDIA CARDS (Background list loading + Twitch APIs)
# ==============================================================================

# Starts a background fetch for a tab (or appends the next batch of clips when append=True).
def mediaLoadTab(ui, tab, append=False):
    info = ui["tabs"][tab]
    if append:
        if info["fetching"] or not info["nextPage"]:
            return
        info["probeTicket"] += 1          # Pause any active probe while fetching the next batch
        nextPage = info["nextPage"]
        info["nextPage"] = None
        helpSetMediaStatus(ui, tab, f"{ui['currentUser']} — Loading more {tab.lower()}...")
    else:
        if info["loaded"]:
            return
        info["loaded"] = True
        info["fetchTicket"] += 1
        info["cardCount"] = 0
        info["probeItems"] = []
        info["nextPage"] = None
        nextPage = None

    info["fetching"] = True
    helpSyncLoadMore(ui)
    selectedPeriod = CLIP_PERIOD_MAP.get(ui["clipPeriodMenu"].get(), "ALL_TIME")
    args = (ui, tab, info["fetchTicket"], ui["currentUser"], selectedPeriod, nextPage, info["cardCount"])
    threading.Thread(target=mediaFetchTabWorker, args=args, daemon=True).start()


# Background thread that streams VODs/Clips and schedules card creation on the main Tk thread.
def mediaFetchTabWorker(ui, tab, myTicket, targetUser, selectedPeriod, nextPage=None, startCount=0):
    info = ui["tabs"][tab]
    count = startCount
    prevNextPage = nextPage
    twitch = None
    try:
        twitch = TwitchChatDownloader()
        if tab == "Clips":
            # Change the status line to indicate service error fetch retries
                # Defined here due to scope limitations of other functions, see next comment.
            def statusAssure():
                if info["fetchTicket"] == myTicket:
                    helpSetMediaStatus(ui, tab, f"{info['baseStatus']} (please wait...)")

            # A call passed into mQUC, as only mFTW can access and update UI.
            indicateRetry = lambda: app.after(0, statusAssure)
            items, nextPage = mediaQueryUserClips(twitch, targetUser, selectedPeriod, nextPage, indicateRetry=indicateRetry)
        else:
            items = mediaQueryUserVODs(twitch, targetUser)
            nextPage = None

        for item in items:
            if not ui["window"].winfo_exists() or info["fetchTicket"] != myTicket:
                return

            def createCard(idx=count, it=item):
                if not ui["window"].winfo_exists() or info["fetchTicket"] != myTicket:
                    return
                card, labelText = mediaBuildCard(info["shelf"], idx, it)
                info["cardCount"] += 1
                if not it[4]:  # Skip cards already disabled ([Sub-Only] / [Empty Chat])
                    info["probeItems"].append({
                        "card": card,
                        "url": it[3],
                        "label": labelText,
                        "checked": False
                    })
                helpSetMediaStatus(ui, tab, f"{targetUser} — {idx + 1} {tab[:-1]}(s) found", isBase=True)

            app.after(0, createCard)
            count += 1

        if info["fetchTicket"] == myTicket:
            doneMsg = f"{targetUser} — {count} {tab[:-1]}(s)" if count else f"No {tab.lower()} found for {targetUser}."

            def finishBatch(msg=doneMsg, np=nextPage):
                if not ui["window"].winfo_exists() or info["fetchTicket"] != myTicket:
                    return
                info["fetching"] = False
                info["nextPage"] = np
                helpSetMediaStatus(ui, tab, msg, isBase=True)
                helpSyncLoadMore(ui)
                mediaStartProbe(ui, tab)  # All cards exist now, so safe to start probing

            app.after(0, finishBatch)

    except Exception as err:
        if info["fetchTicket"] == myTicket:
            def handleError(e=err, prev=prevNextPage):
                if not ui["window"].winfo_exists() or info["fetchTicket"] != myTicket:
                    return
                info["fetching"] = False
                info["nextPage"] = prev
                helpSetMediaStatus(ui, tab, f"Could not fetch {tab.lower()}: {e}", isBase=True)
                helpSyncLoadMore(ui)

            app.after(0, handleError)
    finally:
        if twitch is not None:
            twitch.close()


# Builds a clickable card button for one VOD/clip and adds it to the tab's scrollable shelf.
def mediaBuildCard(shelf, rowIdx, mediaItem):
    title, dateStr, durationSec, mediaUrl, unavailableTag = mediaItem
    labelText = f"{title}\nDate: {dateStr}  •  Duration: {helpSecToString(int(durationSec))}\n{mediaUrl}"

    card = customtkinter.CTkButton(
        master=shelf,
        text=f"{unavailableTag} {labelText}" if unavailableTag else labelText,
        anchor="w",
        fg_color="#22252b" if unavailableTag else "#2b303a",
        hover_color="#7a2b2b",
        state="disabled" if unavailableTag else "normal"
    )
    if hasattr(card, "_text_label"):
        card._text_label.configure(wraplength=395, justify="left")

    def onClick():
        card.configure(text=f"[Queued] {labelText}", fg_color="#3a2525", state="disabled")
        importDownloadURL(mediaUrl)

    card.configure(command=onClick)
    card.grid(row=rowIdx, column=0, padx=4, pady=4, sticky="ew")
    return card, labelText


# Streams a channel's VODs from chat_downloader as standardized 5-tuples.
def mediaQueryUserVODs(twitch, username):
    for v in twitch.get_user_videos(username):
        if not v.get("id"):
            continue
        pub = v.get("published_at")
        ts = (pub / 1_000_000 if pub > 1e12 else pub) if isinstance(pub, (int, float)) and pub > 0 else 0
        dateStr = datetime.fromtimestamp(ts).strftime("%m/%d/%y") if ts else "Unknown Date"
        unavailableTag = "[Sub-Only]" if v.get("resource_restriction") is not None else None
        yield (
            v.get("title") or "Untitled VOD",
            dateStr,
            v.get("duration") or 0,
            f"https://www.twitch.tv/videos/{v['id']}",
            unavailableTag
        )


# Queries Twitch's public GraphQL API for up to 25 clips per page in the chosen time period.
def mediaQueryUserClips(twitch, username, clipPeriod="ALL_TIME", nextPage=None, indicateRetry=None):
    valid_periods = ("ALL_TIME", "LAST_MONTH", "LAST_WEEK", "LAST_DAY")
    safe_period = clipPeriod if clipPeriod in valid_periods else "ALL_TIME"
    variables = {"login": username}
    if nextPage:
        variables["after"] = nextPage
    query = {
        "query": f"""
        query($login: String!, $after: Cursor) {{
          user(login: $login) {{
            clips(first: 25, after: $after, criteria: {{ period: {safe_period} }}) {{
              pageInfo {{ hasNextPage }}
              edges {{
                cursor
                node {{
                  slug
                  title
                  createdAt
                  durationSeconds
                  url
                  video {{ id }}
                }}
              }}
            }}
          }}
        }}
        """,
        "variables": variables
    }
    # Create TwitchChatDownloader sesssion
    session = twitch.session if hasattr(twitch, "session") else twitch.get_session()
    for attempt in range(3): #If it screws up
        resp = session.post(
            "https://gql.twitch.tv/gql",
            json=query,
            headers={"Client-ID": "ue6666qo983tsx6so1t0vnawi233wa"},
            timeout=15
        )
        resp.raise_for_status()
        res = resp.json()
        if isinstance(res, dict) and res.get("errors"):
            msg = res["errors"][0].get("message", "Twitch GraphQL error")
            if "service error" in msg.lower() and attempt < 2:
                if indicateRetry: # Make sure passed in indicateRetry exists.
                    indicateRetry() # "Please wait..."
                time.sleep(0.6 * (attempt + 1))
                continue
            raise RuntimeError(msg)
        break
    
    user = ((res or {}).get("data") or {}).get("user") or {}
    clips = user.get("clips") or {}
    edges = clips.get("edges") or []
    hasNext = (clips.get("pageInfo") or {}).get("hasNextPage", False)
    nextPage = (edges[-1] or {}).get("cursor") if (edges and hasNext) else None

    clipsList = []
    for edge in edges:
        node = (edge or {}).get("node") or {}
        if not node.get("slug"):
            continue
        created = node.get("createdAt") or ""
        try:
            dateStr = datetime.fromisoformat(created.replace("Z", "+00:00")).strftime("%m/%d/%y") if created else "Unknown Date"
        except ValueError:
            dateStr = "Unknown Date"
        unavailableTag = "[Empty Chat]" if node.get("video") is None else None
        clipsList.append((
            node.get("title") or "Untitled Clip",
            dateStr,
            node.get("durationSeconds") or 0,
            node.get("url") or f"https://clips.twitch.tv/{node['slug']}",
            unavailableTag
        ))

    return clipsList, nextPage


# ==============================================================================
# 4. OPTIONAL "CHECK EMPTY CHAT" PROBER (Greys out cards with 0 messages)
# ==============================================================================

# Increments probeTicket (cancelling any prior probe thread) and starts a new background check.
def mediaStartProbe(ui, tab):
    info = ui["tabs"][tab]
    if not ui["checkEmptyVar"].get() or ui["activeTab"] != tab or info["fetching"]:
        return
    info["probeTicket"] += 1
    items = list(info["probeItems"])  # Shallow copy so the worker walks a stable list
    args = (ui, tab, info["fetchTicket"], info["probeTicket"], ui["currentUser"], items)
    threading.Thread(target=mediaProbeTabWorker, args=args, daemon=True).start()

# Walks a tab's cards one by one in the background, disabling any whose chat has 0 messages.
def mediaProbeTabWorker(ui, tab, loadTicket, probeTicket, targetUser, items):
    cd = ChatDownloader()
    info = ui["tabs"][tab]
    total = len(items)
    try:
        for idx, item in enumerate(items, start=1):
            if not helpIsProbeValid(ui, tab, loadTicket, probeTicket):
                return
            if item["checked"]:
                continue

            app.after(0, lambda i=idx, tot=total: helpSetMediaStatus(ui, tab, f"{targetUser} — Checking chat ({i}/{tot})..."))

            isEmpty = mediaProbeEmpty(cd, item["url"])
            if not helpIsProbeValid(ui, tab, loadTicket, probeTicket):
                return

            item["checked"] = True
            if isEmpty:
                def markEmpty(btn=item["card"], txt=item["label"]):
                    if btn.winfo_exists() and info["fetchTicket"] == loadTicket and btn.cget("state") != "disabled":
                        btn.configure(text=f"[Empty Chat] {txt}", fg_color="#22252b", state="disabled")
                app.after(0, markEmpty)

        if ui["window"].winfo_exists() and ui["activeTab"] == tab and info["fetchTicket"] == loadTicket:
            app.after(0, lambda: helpSetMediaStatus(ui, tab, info["baseStatus"]))
    finally:
        cd.close()


# Peeks at the first chat message of a VOD/clip; returns True if chat is empty or unavailable.
def mediaProbeEmpty(cd, mediaUrl):
    try:
        chat = cd.get_chat(mediaUrl)
        if getattr(chat, "status", "") in ("live", "upcoming"):
            return False
        return next(chat, None) is None
    except Exception as probeErr:
        return type(probeErr).__name__ in ("NoChatReplay", "VideoUnavailable")


# Guard checked before and after each blocking chat check so outdated threads exit immediately.
def helpIsProbeValid(ui, tab, loadTicket, probeTicket):
    info = ui["tabs"][tab]
    return (
        ui["window"].winfo_exists()
        and ui["checkEmptyVar"].get()
        and ui["activeTab"] == tab
        and info["fetchTicket"] == loadTicket
        and info["probeTicket"] == probeTicket
    )


# ==============================================================================
# 5. SMALL UI & STATE HELPERS
# ==============================================================================

# Shows, disables, or hides the bottom Load More button based on the active tab's state.
def helpSyncLoadMore(ui):
    if not ui["window"].winfo_exists():
        return
    loadMore = ui["loadMore"]
    loadMore.pack_forget()
    if ui["activeTab"] != "Clips":
        return
    clipsInfo = ui["tabs"]["Clips"]
    if clipsInfo["fetching"] and clipsInfo["cardCount"]:
        loadMore.configure(text="Loading more clips...", state="disabled")
        loadMore.pack(side="bottom", fill="x", padx=10, pady=(0, 10), after=ui["statusLabel"].master)
    elif clipsInfo["nextPage"]:
        loadMore.configure(text="Load More Clips", state="normal")
        loadMore.pack(side="bottom", fill="x", padx=10, pady=(0, 10), after=ui["statusLabel"].master)


# Updates the status label if the target tab is currently visible.
def helpSetMediaStatus(ui, tab, text, isBase=False):
    if isBase:
        ui["tabs"][tab]["baseStatus"] = text
    if ui["window"].winfo_exists() and ui["activeTab"] == tab:
        ui["statusLabel"].configure(text=text)


# Clears a tab's cards and bumps its tickets so any running threads for that tab exit cleanly.
def helpResetMediaTab(tabInfo, baseStatus):
    tabInfo["fetchTicket"] += 1
    tabInfo["probeTicket"] += 1
    tabInfo["loaded"] = False
    tabInfo["fetching"] = False
    tabInfo["cardCount"] = 0
    tabInfo["probeItems"] = []
    tabInfo["baseStatus"] = baseStatus
    tabInfo["nextPage"] = None
    for widget in tabInfo["shelf"].winfo_children():
        widget.destroy()


# Applies Windows DWM dark title bar styling to secondary CTkToplevel windows.
def helpDarkWindow(window):
    window.update_idletasks()
    if sys.platform == "win32":
        handle = ctypes.windll.user32.GetParent(window.winfo_id())
        val = ctypes.c_int(1)
        for attr in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, attr, ctypes.byref(val), ctypes.sizeof(val)) == 0:
                break