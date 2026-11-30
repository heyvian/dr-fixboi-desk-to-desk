"""Desk to Desk's Windows window chrome and Tk styles."""

import ctypes
from ctypes import wintypes
import os
import tkinter as tk
from tkinter import ttk


SHELL = "#241139"
SHELL_HOVER = "#342047"
SHELL_SELECTED = "#452c58"
SHELL_TEXT = "#f8eef9"
SHELL_MUTED = "#cbbad4"
GOLD = "#ffca72"
PAPER = "#fcf6eb"
CARD = "#fffdf8"
INK = "#26183c"
MUTED = "#665771"
LINE = "#e4d9e4"
LAVENDER = "#eee4f2"

ICONS = {
    "desktop": (((2, 3), (15, 3), (15, 12), (2, 12), (2, 3)), ((8, 12), (8, 15)), ((5, 15), (11, 15))),
    "drives": (((2, 5), (7, 5), (9, 7), (15, 7), (15, 14), (2, 14), (2, 5)),),
    "sync": (((14, 7), (13, 4), (10, 2), (6, 2), (3, 5)), ((10, 7), (14, 7), (14, 3)),
             ((3, 10), (4, 13), (7, 15), (11, 15), (14, 12)), ((7, 10), (3, 10), (3, 14))),
    "live": (((7, 5), (10, 2), (13, 2), (15, 4), (15, 7), (12, 10)),
             ((10, 12), (7, 15), (4, 15), (2, 13), (2, 10), (5, 7)), ((6, 11), (11, 6))),
    "setup": (((2, 5), (15, 5)), ((2, 9), (15, 9)), ((2, 13), (15, 13)),
              ((6, 3), (6, 7)), ((11, 7), (11, 11)), ((7, 11), (7, 15))),
    "startup": (((8, 2), (8, 8)), ((5, 4), (3, 6), (2, 9), (3, 12), (5, 14), (8, 15),
                                  (11, 14), (13, 12), (14, 9), (13, 6), (11, 4))),
    "recovery": (((8, 2), (3, 4), (3, 9), (5, 13), (8, 15), (11, 13), (13, 9), (13, 4), (8, 2)),
                 ((6, 8), (8, 10), (11, 6))),
    "drive": (((2, 8), (4, 4), (13, 4), (15, 8), (15, 13), (2, 13), (2, 8), (15, 8)),
              ((11, 11), (12, 11))),
    "file": (((4, 2), (10, 2), (14, 6), (14, 15), (4, 15), (4, 2)),
             ((10, 2), (10, 6), (14, 6)), ((7, 9), (11, 9)), ((7, 12), (11, 12))),
}


def icon_image(window, name, colour):
    image = tk.PhotoImage(master=window, width=18, height=18)
    for path in ICONS[name]:
        for (x1, y1), (x2, y2) in zip(path, path[1:]):
            steps = max(abs(x2 - x1), abs(y2 - y1), 1)
            for step in range(steps + 1):
                x = round(x1 + (x2 - x1) * step / steps)
                y = round(y1 + (y2 - y1) * step / steps)
                image.put(colour, to=(x, y))
    return image


def rounded_surface(window, colour, border, backdrop):
    size, radius = 21, 6
    image = tk.PhotoImage(master=window, width=size, height=size)
    if backdrop is not None:
        image.put(backdrop, to=(0, 0, size, size))
    for y in range(size):
        for x in range(size):
            dx = max(radius - x - .5, x + .5 - (size - radius), 0)
            dy = max(radius - y - .5, y + .5 - (size - radius), 0)
            if dx * dx + dy * dy <= radius * radius:
                edge = dx * dx + dy * dy > (radius - 1) ** 2 or x in (0, size - 1) or y in (0, size - 1)
                image.put(border if edge else colour, to=(x, y))
    return image


def button_style(window, style, name, colours, *, foreground=INK, padding=(12, 7), bold=False, anchor="center",
                 backdrop=None):
    normal, hover, pressed, disabled, border, focus = colours
    element = name.removesuffix(".TButton").replace(".", "") + ".surface"
    images = [rounded_surface(window, fill, edge, backdrop) for fill, edge in (
        (normal, border), (disabled, disabled), (pressed, border), (hover, focus), (normal, focus), (hover, border),
    )]
    window.style_images.extend(images)
    style.element_create(element, "image", images[0], ("disabled", images[1]), ("pressed", images[2]),
                         (("focus", "active"), images[3]), ("focus", images[4]), ("active", images[5]),
                         border=7, sticky="nsew")
    style.layout(name, [(element, {"sticky": "nsew", "children": [
        ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})
    ]})])
    style.configure(name, foreground=foreground, padding=padding, anchor=anchor,
                    font=("Segoe UI", 10, "bold" if bold else "normal"))
    style.map(name, foreground=[("disabled", "#887d8b")])


def theme(window):
    window.configure(background=SHELL)
    window.style_images = []
    style = ttk.Style(window)
    style.theme_use("clam")
    style.configure(".", font=("Segoe UI", 10), background=PAPER, foreground=INK)
    style.configure("Title.TLabel", font=("Segoe UI Semibold", 23))
    style.configure("Section.TLabel", font=("Segoe UI Semibold", 12))
    style.configure("Quiet.TLabel", foreground=MUTED)
    style.configure("Card.TFrame", background=CARD)
    style.configure("Card.TLabel", background=CARD)
    style.configure("Section.Card.TLabel", font=("Segoe UI Semibold", 13))
    style.configure("Quiet.Card.TLabel", foreground=MUTED)
    style.configure("Card.TCheckbutton", background=CARD)
    style.map("Card.TCheckbutton", background=[("active", CARD)])
    style.configure("CardBorder.TFrame", background=LINE)
    style.configure("Rail.TFrame", background=SHELL)
    style.configure("Rail.TLabel", background=SHELL, foreground=SHELL_TEXT)
    style.configure("Quiet.Rail.TLabel", foreground=SHELL_MUTED, font=("Segoe UI Semibold", 9))
    style.configure("Device.Rail.TLabel", foreground=SHELL_TEXT, font=("Segoe UI Semibold", 13))
    style.configure("Footer.TFrame", background="#f3ebdf")
    style.configure("Footer.TLabel", background="#f3ebdf", foreground=MUTED, font=("Segoe UI", 9))
    style.configure("TSeparator", background=LINE)
    style.configure("Rail.TSeparator", background="#493555")
    style.configure("TNotebook", bordercolor=LINE, lightcolor=LINE, darkcolor=LINE)
    style.configure("TNotebook.Tab", padding=(12, 6), background="#f3ebdf", foreground=MUTED)
    style.map("TNotebook.Tab", background=[("selected", LAVENDER)], foreground=[("selected", INK)])
    style.configure("Rail.TMenubutton", background=SHELL, arrowcolor=SHELL_MUTED, foreground=SHELL_TEXT,
                    bordercolor=SHELL, lightcolor=SHELL, darkcolor=SHELL, relief="flat", padding=(10, 7))
    style.map("Rail.TMenubutton", background=[("active", SHELL_HOVER), ("pressed", SHELL_SELECTED)],
              bordercolor=[("focus", GOLD)])

    button_style(window, style, "TButton", (CARD, "#f6edf5", "#eadeec", "#eee8e6", LINE, "#8b6b9e"))
    button_style(window, style, "Action.TButton", (GOLD, "#ffda97", "#f0b957", "#eee2d2", "#e8ab51", "#7c5b8b"),
                 bold=True)
    button_style(window, style, "Rail.TButton", (SHELL, SHELL_HOVER, SHELL_SELECTED, SHELL, SHELL, "#a281af"),
                 foreground=SHELL_MUTED, padding=(12, 9), anchor="w", backdrop=SHELL)
    button_style(window, style, "Selected.Rail.TButton",
                 (SHELL_SELECTED, "#503361", "#563861", SHELL, SHELL_SELECTED, GOLD),
                 foreground=SHELL_TEXT, padding=(12, 9), bold=True, anchor="w", backdrop=SHELL)

    for field in ("TEntry", "TCombobox"):
        style.configure(field, fieldbackground=CARD, background=CARD, bordercolor=LINE, lightcolor=CARD,
                        darkcolor=CARD, padding=(9, 6), insertcolor=INK, selectbackground="#674779",
                        selectforeground="white", arrowcolor="#553f64")
        style.map(field, bordercolor=[("focus", "#8b6b9e")], fieldbackground=[("readonly", CARD)])
    style.configure("TCheckbutton", indicatorcolor=CARD, indicatormargin=(0, 0, 7, 0), padding=(3, 4))
    style.map("TCheckbutton", indicatorcolor=[("selected", GOLD)], background=[("active", PAPER)])
    style.configure("Treeview", rowheight=32, background=CARD, fieldbackground=CARD, bordercolor=LINE,
                    lightcolor=CARD, darkcolor=CARD, foreground=INK)
    style.configure("Treeview.Heading", background=LAVENDER, foreground=INK, bordercolor=LINE,
                    font=("Segoe UI Semibold", 10), padding=(9, 8), relief="flat")
    style.map("Treeview", background=[("selected", "#5b3c6e")], foreground=[("selected", "white")])
    style.map("Treeview.Heading", background=[("active", "#e5d9ee")])
    style.configure("Vertical.TScrollbar", background="#d3c1d7", troughcolor=PAPER, bordercolor=PAPER,
                    arrowcolor="#6e5a79", lightcolor="#d3c1d7", darkcolor="#d3c1d7", arrowsize=12, width=12)
    for pattern, colour in (("background", CARD), ("foreground", INK), ("selectBackground", "#674779"),
                            ("selectForeground", "white")):
        window.option_add(f"*TCombobox*Listbox.{pattern}", colour)
    window.option_add("*Toplevel.background", PAPER)


def set_titlebar(window, *, background=SHELL, foreground=SHELL_TEXT):
    if os.name != "nt":
        return

    class HighContrast(ctypes.Structure):
        _fields_ = [("size", wintypes.UINT), ("flags", wintypes.DWORD), ("scheme", wintypes.LPWSTR)]

    user32 = ctypes.WinDLL("user32")
    contrast = HighContrast(size=ctypes.sizeof(HighContrast))
    if user32.SystemParametersInfoW(0x42, contrast.size, ctypes.byref(contrast), 0) and contrast.flags & 1:
        return
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    window.update_idletasks()
    handle = user32.GetAncestor(window.winfo_id(), 2)
    if not handle:
        return
    attribute = ctypes.WinDLL("dwmapi").DwmSetWindowAttribute
    attribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    attribute.restype = ctypes.c_long

    def set_colour(key, rgb):
        value = wintypes.DWORD(int.from_bytes(bytes.fromhex(rgb[1:]), "little"))
        attribute(handle, key, ctypes.byref(value), ctypes.sizeof(value))

    dark = wintypes.BOOL(True)
    if attribute(handle, 20, ctypes.byref(dark), ctypes.sizeof(dark)):
        attribute(handle, 19, ctypes.byref(dark), ctypes.sizeof(dark))
    set_colour(34, background)
    set_colour(35, background)
    set_colour(36, foreground)


class ActionRow(ttk.Frame):
    """Arrange controls on additional lines when their labels exceed the available width."""

    def __init__(self, parent, *, card=False):
        super().__init__(parent, style="Card.TFrame" if card else "TFrame")
        self.controls = []
        self.positions = ()
        self.bind("<Configure>", self.reflow)

    def add(self, widget):
        self.controls.append(widget)
        widget.bind("<Configure>", self.reflow, add="+")
        self.after_idle(self.reflow)
        return widget

    def button(self, text, command, *, primary=False):
        return self.add(ttk.Button(self, text=text, command=command,
                                   style="Action.TButton" if primary else "TButton"))

    def reflow(self, _=None):
        rows = []
        row = []
        used = 0
        for widget in self.controls:
            width = widget.winfo_reqwidth() + 7
            if row and used + width > self.winfo_width():
                rows.append(row)
                row, used = [], 0
            row.append((used, widget.winfo_reqheight()))
            used += width
        if row:
            rows.append(row)
        positions = []
        y = 0
        for row in rows:
            height = max(height for _, height in row)
            positions.extend((x, y + (height - content_height) // 2) for x, content_height in row)
            y += height + 6
        if tuple(positions) != self.positions:
            for widget, (x, y_position) in zip(self.controls, positions):
                widget.place(x=x, y=y_position)
            self.positions = tuple(positions)
        height = max(y, 1)
        if height != int(self.cget("height")):
            self.configure(height=height)


class ScrollPage(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, background=PAPER, borderwidth=0, highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.content = ttk.Frame(self.canvas)
        content_id = self.canvas.create_window((0, 0), window=self.content, anchor="nw")

        def resize(event):
            self.canvas.itemconfigure(content_id, width=event.width)
            self.after_idle(self.update_scroll)

        self.canvas.bind("<Configure>", resize)
        self.content.bind("<Configure>", self.update_scroll)

    def update_scroll(self, _=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        if self.content.winfo_reqheight() > self.canvas.winfo_height():
            self.scrollbar.grid(row=0, column=1, sticky="ns")
        else:
            self.scrollbar.grid_remove()

    def wheel(self, event):
        widget = event.widget
        while widget is not None and widget is not self:
            widget = getattr(widget, "master", None)
        if widget is self and self.scrollbar.winfo_ismapped():
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")


def card(parent, title):
    border = ttk.Frame(parent, style="CardBorder.TFrame", padding=1)
    border.pack(fill="x", pady=(0, 12))
    panel = ttk.Frame(border, style="Card.TFrame", padding=(16, 13))
    panel.pack(fill="both", expand=True)
    ttk.Label(panel, text=title, style="Section.Card.TLabel").pack(anchor="w", pady=(0, 5))
    return panel
