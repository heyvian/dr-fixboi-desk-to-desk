"""Windows notification area icon and single-instance activation."""

from collections import deque
import ctypes as c
from ctypes import wintypes as w


user32 = c.WinDLL("user32", use_last_error=True)
shell32 = c.WinDLL("shell32", use_last_error=True)
kernel32 = c.WinDLL("kernel32", use_last_error=True)
WindowProc = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
WINDOW_CLASS = "DrFixBoiDeskToDeskTray"
TRAY_EVENT = 0x8001  # WM_APP + 1


class WindowClass(c.Structure):
    _fields_ = [
        ("style", w.UINT), ("proc", WindowProc), ("class_extra", c.c_int), ("window_extra", c.c_int),
        ("instance", w.HINSTANCE), ("icon", w.HICON), ("cursor", w.HANDLE), ("background", w.HBRUSH),
        ("menu_name", w.LPCWSTR), ("class_name", w.LPCWSTR),
    ]


class NotifyIcon(c.Structure):
    _fields_ = [
        ("size", w.DWORD), ("window", w.HWND), ("id", w.UINT), ("flags", w.UINT),
        ("message", w.UINT), ("icon", w.HICON), ("tip", w.WCHAR * 128),
        ("info_state", w.DWORD), ("info_mask", w.DWORD), ("info", w.WCHAR * 256),
        ("version", w.UINT), ("info_title", w.WCHAR * 64), ("info_flags", w.DWORD),
        ("guid", c.c_byte * 16), ("balloon_icon", w.HICON),
    ]


def bind(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments
    return function


module_handle = bind(kernel32, "GetModuleHandleW", w.HMODULE, w.LPCWSTR)
register_message = bind(user32, "RegisterWindowMessageW", w.UINT, w.LPCWSTR)
register_class = bind(user32, "RegisterClassW", w.ATOM, c.POINTER(WindowClass))
unregister_class = bind(user32, "UnregisterClassW", w.BOOL, w.LPCWSTR, w.HINSTANCE)
create_window = bind(user32, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
                     c.c_int, c.c_int, c.c_int, c.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
find_window = bind(user32, "FindWindowW", w.HWND, w.LPCWSTR, w.LPCWSTR)
default_proc = bind(user32, "DefWindowProcW", c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
post_message = bind(user32, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
destroy_window = bind(user32, "DestroyWindow", w.BOOL, w.HWND)
load_image = bind(user32, "LoadImageW", w.HANDLE, w.HINSTANCE, w.LPCWSTR, w.UINT, c.c_int, c.c_int, w.UINT)
destroy_icon = bind(user32, "DestroyIcon", w.BOOL, w.HICON)
notify = bind(shell32, "Shell_NotifyIconW", w.BOOL, w.DWORD, c.POINTER(NotifyIcon))
create_menu = bind(user32, "CreatePopupMenu", w.HMENU)
append_menu = bind(user32, "AppendMenuW", w.BOOL, w.HMENU, w.UINT, c.c_size_t, w.LPCWSTR)
track_menu = bind(user32, "TrackPopupMenu", w.UINT, w.HMENU, w.UINT,
                  c.c_int, c.c_int, c.c_int, w.HWND, c.POINTER(w.RECT))
destroy_menu = bind(user32, "DestroyMenu", w.BOOL, w.HMENU)
cursor_position = bind(user32, "GetCursorPos", w.BOOL, c.POINTER(w.POINT))
foreground = bind(user32, "SetForegroundWindow", w.BOOL, w.HWND)
window_pid = bind(user32, "GetWindowThreadProcessId", w.DWORD, w.HWND, c.POINTER(w.DWORD))
allow_foreground = bind(user32, "AllowSetForegroundWindow", w.BOOL, w.DWORD)

RESTORE = register_message("DrFixBoi.DeskToDesk.Open")
TASKBAR_CREATED = register_message("TaskbarCreated")


def activate_existing():
    window = find_window(WINDOW_CLASS, None)
    if not window:
        return False
    pid = w.DWORD()
    if window_pid(window, c.byref(pid)):
        allow_foreground(pid.value)
    return bool(post_message(window, RESTORE, 0, 0))


class Tray:
    def __init__(self, window, icon, open_window, exit_app, icon_lost):
        self.window = window
        self.open_window = open_window
        self.exit_app = exit_app
        self.icon_lost = icon_lost
        self.instance = module_handle(None)
        self.proc = WindowProc(self.handle_message)
        self.handle = self.icon = None
        self.visible = False
        self.actions = deque()
        self.timer = None
        definition = WindowClass(proc=self.proc, instance=self.instance, class_name=WINDOW_CLASS)
        if not register_class(c.byref(definition)):
            raise c.WinError(c.get_last_error())
        try:
            self.handle = create_window(0, WINDOW_CLASS, "", 0, 0, 0, 0, 0, None, None, self.instance, None)
            if not self.handle:
                raise c.WinError(c.get_last_error())
            self.icon = load_image(None, str(icon), 1, 0, 0, 0x10 | 0x40)  # IMAGE_ICON, LR_LOADFROMFILE | LR_DEFAULTSIZE
            self.data = NotifyIcon(size=c.sizeof(NotifyIcon), window=self.handle, id=1, flags=0x07,
                                   message=TRAY_EVENT, icon=self.icon, tip="Desk to Desk")
            self.show()
            self.timer = self.window.after(75, self.dispatch)
        except BaseException:
            self.close()
            raise

    def show(self):
        if not self.visible and self.icon:
            self.visible = bool(notify(0, c.byref(self.data)))  # NIM_ADD
            if self.visible:
                self.data.version = 4
                notify(4, c.byref(self.data))  # NIM_SETVERSION
        return self.visible

    def handle_message(self, handle, message, wp, lp):
        # Tcl can dispatch this window procedure while it is already inside Tk.
        if message == RESTORE:
            self.actions.append(self.open_window)
        elif message == TASKBAR_CREATED:
            self.actions.append(self.restore_icon)
        elif message == TRAY_EVENT:
            event = lp & 0xFFFF
            if event in (0x0203, 0x0400, 0x0401):  # double-click, NIN_SELECT, NIN_KEYSELECT
                self.actions.append(self.open_window)
            elif event in (0x007B, 0x0205):  # WM_CONTEXTMENU, legacy WM_RBUTTONUP
                self.actions.append(self.menu)
        else:
            return default_proc(handle, message, wp, lp)
        return 0

    def dispatch(self):
        self.timer = self.window.after(75, self.dispatch)
        while self.actions and self.handle:
            self.actions.popleft()()

    def restore_icon(self):
        self.visible = False
        if not self.show():
            self.icon_lost()

    def menu(self):
        menu = create_menu()
        if not menu:
            return
        try:
            append_menu(menu, 0, 1, "Open Desk to Desk")
            append_menu(menu, 0, 2, "Exit Desk to Desk")
            point = w.POINT()
            cursor_position(c.byref(point))
            foreground(self.handle)
            choice = track_menu(menu, 0x0102, point.x, point.y, 0, self.handle, None)
            post_message(self.handle, 0, 0, 0)
        finally:
            destroy_menu(menu)
        if choice == 1:
            self.open_window()
        elif choice == 2:
            self.exit_app()

    def close(self):
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None
        if self.visible:
            notify(2, c.byref(self.data))  # NIM_DELETE
            self.visible = False
        if self.handle:
            destroy_window(self.handle)
            self.handle = None
        if self.icon:
            destroy_icon(self.icon)
            self.icon = None
        if self.instance:
            unregister_class(WINDOW_CLASS, self.instance)
            self.instance = None
