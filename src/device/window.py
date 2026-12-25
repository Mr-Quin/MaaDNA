"""游戏窗口：查找、切到前台和相对移动鼠标。只在 Windows 上能用。"""

import ctypes
import time

VK_MENU, KEY_UP, MOUSE_MOVE = 0x12, 2, 1
LEFT_DOWN, LEFT_UP = 2, 4
QUERY = 0x1000


class Window:
    def __init__(self, hwnd):
        self.hwnd, self.user = hwnd, ctypes.windll.user32

    def exe_path(self):
        return exe_of(self.hwnd)

    def in_front(self):
        return self.user.GetForegroundWindow() == self.hwnd

    def is_open(self):
        return bool(self.user.IsWindow(ctypes.c_void_p(self.hwnd)))

    def holding(self, code):
        """用户是不是正按着这个键或鼠标按钮。PostMessage 发的按键不算在内。"""
        return bool(self.user.GetAsyncKeyState(code) & 0x8000)

    def bring_to_front(self):
        """返回是否已在前台。"""
        if self.in_front():
            return True
        # Windows 只让刚收到过按键的程序切换前台
        self.user.keybd_event(VK_MENU, 0, 0, 0)
        self.user.keybd_event(VK_MENU, 0, KEY_UP, 0)
        self.user.SetForegroundWindow(ctypes.c_void_p(self.hwnd))
        time.sleep(0.5)
        return self.in_front()

    def move_mouse(self, dx, dy):
        self.user.mouse_event(MOUSE_MOVE, dx, dy, 0, 0)

    def left_button(self, down):
        self.user.mouse_event(LEFT_DOWN if down else LEFT_UP, 0, 0, 0, 0)

    def cursor(self):
        spot = (ctypes.c_long * 2)()
        self.user.GetCursorPos(spot)
        return tuple(spot)

    def put_cursor(self, spot):
        self.user.SetCursorPos(*spot)

    def on_screen(self, x, y):
        size = (ctypes.c_long * 4)()
        self.user.GetClientRect(ctypes.c_void_p(self.hwnd), size)
        spot = (ctypes.c_long * 2)(round(x * (size[2] - 1)), round(y * (size[3] - 1)))
        self.user.ClientToScreen(ctypes.c_void_p(self.hwnd), spot)
        return spot

    def rest_mouse(self, x, y):
        """后台点击以后光标会回到原处，原处刚好在某个按钮上时只能真的挪开。"""
        self.user.SetCursorPos(*self.on_screen(x, y))


def exe_of(hwnd):
    """窗口所属程序的完整路径，读不到时是空字符串。"""
    user, kernel = ctypes.windll.user32, ctypes.windll.kernel32
    kernel.OpenProcess.restype = ctypes.c_void_p
    pid = ctypes.c_ulong()
    user.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
    process = ctypes.c_void_p(kernel.OpenProcess(QUERY, False, pid))
    path, size = ctypes.create_unicode_buffer(1024), ctypes.c_ulong(1024)
    kernel.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size))
    kernel.CloseHandle(process)
    return path.value
