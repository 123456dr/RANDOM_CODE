from datetime import datetime, timedelta
import os
import json                      # ★ 新增：懸浮畫筆用來把線條轉成文字存檔
import sqlite3
import tkinter as tk
from tkinter import messagebox, ttk, simpledialog
import copy
import threading                 # ★v7：另外開一條執行緒等快捷鍵
import queue                     # ★v7：執行緒跟主程式之間傳訊息的信箱

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_FILE = os.path.join(BASE_DIR, 'cp_tracker.db')
ICON_FILE = os.path.join(BASE_DIR, 'AWARD', 'mess', 'CheckIn_py', 'rc_icon.png')

# ============================================================
# ★ 新增：懸浮畫筆（共用主程式的 root，資料存在同一個資料庫）
# ============================================================
DRAW_KEY = "#010203"   # 這個顏色會被當成「透明」
DRAW_COLORS = ["#ff3b30", "#007aff", "#ffcc00", "#34c759", "#ffffff"]
DRAW_FONT = ("Microsoft JhengHei", 11)
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x0001, 0x0002, 0x0004, 0x4000   # ★v8：第一個原本打成 MOD_SHIFT，改正名字
HOTKEY_MODS = MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT   # Ctrl + Shift，按住不放不會一直觸發
HOTKEY_VK = ord('Z')                                  # 字母鍵直接用 ord('大寫字母')
HOTKEY_TEXT = "Ctrl+Shift+Z"                            # 顯示在說明裡的文字

VK_ESCAPE = 0x1B
PANEL_HOTKEYS = [
    (MOD_SHIFT | MOD_NOREPEAT, VK_ESCAPE, "Shift+Esc"),
    (MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, ord('X'), "Ctrl+Shift+X"),   # 備案
]


class FloatDraw:
    # ★v5：三種工具 → (按鈕文字, 滑鼠游標樣式)
    TOOLS = {"pen": ("筆", "pencil"),
             "select": ("框", "crosshair"),
             "erase": ("擦", "circle")}
    ERASE_R = 8          # 橡皮擦的半徑（像素）
    HISTORY_MAX = 50     # 最多記住幾步可以復原

    # ★v9：縮放把手
    HANDLE_R = 5         # 把手小方塊的半徑
    MIN_BOX = 10         # 選取框最小只能壓到 10 像素
    HANDLE_CURSORS = {"nw": "size_nw_se", "se": "size_nw_se",
                      "ne": "size_ne_sw", "sw": "size_ne_sw",
                      "n": "sb_v_double_arrow", "s": "sb_v_double_arrow",
                      "e": "sb_h_double_arrow", "w": "sb_h_double_arrow"}

    def __init__(self, root, db_file, show=True):
        self.root = root
        self.db_file = db_file
        self.strokes = []          # 每一筆畫的資料
        self.items = []            # 畫布上對應的線條編號（跟 strokes 一一對應）
        self.current = None
        self.color_i = 0
        self.width = 4
        self.drawing_mode = False
        self.panel_visible = False
        self.btn_pos = (100, 100)
        self._closed = False
        self._poll_job = None
        self._hotkey_tid = None

        # ★v5：新工具需要的狀態
        self.tool = "pen"          # 目前工具：pen / select / erase
        self.history = []          # 存檔點（復原用）
        self.future = [] 
        self.selected = []         # 被框選的筆畫「索引」
        self.sel_mode = None       # None / "box"（拉框）/ "move"（拖移）/ "resize"（拉伸）
        self.box_start = (0, 0)
        self.last_xy = (0, 0)
        self.move_total = [0, 0]
        self.erased_any = False

        # ★v9：拉伸 & 右鍵換色需要的狀態
        self.resize_handle = None  # 正在拖哪個把手（"nw"、"e"…）
        self.resize_box = None     # 開始拉伸時的框 (x1, y1, x2, y2)
        self.resize_orig = {}      # 開始拉伸時每一筆的原始座標
        self.resize_new = None     # 拉伸中算出來的新座標（放開才寫回資料）
        self._hint_job = None      # 換色小圓點的計時器
        self.panel_hotkey_text = PANEL_HOTKEYS[0][2]   # 實際生效的工具列快捷鍵

        self.init_table()
        self.load()

        # 第 1 層：墨水層（顯示畫的線，背景透明）
        self.ink = tk.Toplevel(root)
        self.ink.overrideredirect(True)
        self.ink.attributes("-topmost", True)
        self.ink.attributes("-transparentcolor", DRAW_KEY)
        self.canvas = tk.Canvas(self.ink, bg=DRAW_KEY, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.ink.withdraw()

        # 第 2 層：接滑鼠層（幾乎看不見，但能收到滑鼠動作）
        self.cap = tk.Toplevel(root)
        self.cap.overrideredirect(True)
        self.cap.attributes("-topmost", True)
        self.cap.attributes("-alpha", 0.01)
        self.cap.configure(bg="black", cursor="pencil")
        # ★v5：滑鼠事件先進「總機」，再依工具分給不同函式
        self.cap.bind("<ButtonPress-1>", self.on_press)
        self.cap.bind("<B1-Motion>", self.on_drag)
        self.cap.bind("<ButtonRelease-1>", self.on_release)
        self.cap.bind("<ButtonPress-3>", self.on_right_click)   # ★v9：右鍵換色
        self.cap.bind("<Motion>", self.on_hover)                # ★v9：滑到把手上換游標
        self.bind_shortcuts(self.cap)
        self.cap.withdraw()

        self.fit_to_work_area()

        self.build_panel()
        self.redraw()
        if show:
            self.show_panel()
        self.start_global_hotkey()  

    # ---------- 取得工作區（螢幕扣掉工作列） ----------
    def get_work_area(self):
        try:
            import ctypes
            from ctypes import wintypes
            rect = wintypes.RECT()
            SPI_GETWORKAREA = 0x0030
            ctypes.windll.user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0)
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            if w > 0 and h > 0:
                return rect.left, rect.top, w, h
        except Exception:
            pass
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def fit_to_work_area(self):
        x, y, w, h = self.get_work_area()
        geo = f"{w}x{h}+{x}+{y}"
        self.ink.geometry(geo)
        self.cap.geometry(geo)

    # ---------- 資料庫 ----------
    def init_table(self):
        conn = sqlite3.connect(self.db_file)
        conn.execute("CREATE TABLE IF NOT EXISTS float_draw (key TEXT PRIMARY KEY, value TEXT)")
        conn.commit()
        conn.close()

    def save(self):
        data = json.dumps({"strokes": self.strokes,
                           "pos": self.btn_pos,
                           "color": self.color_i})
        conn = sqlite3.connect(self.db_file)
        conn.execute("INSERT OR REPLACE INTO float_draw (key, value) VALUES ('state', ?)", (data,))
        conn.commit()
        conn.close()

    def load(self):
        conn = sqlite3.connect(self.db_file)
        row = conn.execute("SELECT value FROM float_draw WHERE key='state'").fetchone()
        conn.close()
        if not row:
            return
        try:
            d = json.loads(row[0])
            self.strokes = d.get("strokes", [])
            self.btn_pos = tuple(d.get("pos", (100, 100)))
            self.color_i = d.get("color", 0) % len(DRAW_COLORS)
        except (json.JSONDecodeError, TypeError):
            pass

    def start_global_hotkey(self):
        if os.name != 'nt':
            return
        self.hotkey_q = queue.Queue()
        threading.Thread(target=self._hotkey_thread, daemon=True).start()
        self._poll_job = self.root.after(100, self._poll_hotkey)

    def _hotkey_thread(self):
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        self._hotkey_tid = ctypes.windll.kernel32.GetCurrentThreadId()

        ok_draw = user32.RegisterHotKey(None, 1, HOTKEY_MODS, HOTKEY_VK)
        if not ok_draw:
            self.hotkey_q.put("fail")

        self.panel_hotkey_text = None
        for mods, vk, text in PANEL_HOTKEYS:
            if user32.RegisterHotKey(None, 2, mods, vk):
                self.panel_hotkey_text = text
                break

        if not ok_draw and self.panel_hotkey_text is None:
            return

        msg = wintypes.MSG()
        WM_HOTKEY = 0x0312
        try:
            while not self._closed and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    if msg.wParam == 1:
                        self.hotkey_q.put("toggle")
                    elif msg.wParam == 2:
                        self.hotkey_q.put("panel")
        finally:
            user32.UnregisterHotKey(None, 1)
            user32.UnregisterHotKey(None, 2)

    def _poll_hotkey(self):
        if self._closed:
            return
        try:
            while True:
                cmd = self.hotkey_q.get_nowait()
                if cmd == "toggle":
                    self.hotkey_toggle()
                elif cmd == "panel":
                    self.toggle_panel_only()
        except queue.Empty:
            pass
        if not self._closed:
            self._poll_job = self.root.after(100, self._poll_hotkey)

    def hotkey_toggle(self):
        if not self.panel_visible:     # 懸浮列收起來了 → 先叫出來
            self.show_panel()
        self.toggle_draw()             # 開始畫 / 停止畫

    def close(self):
        if self._closed:
            return
        self._closed = True

        if self._poll_job:
            try:
                self.root.after_cancel(self._poll_job)
            except Exception:
                pass
            self._poll_job = None

        if self._hint_job:
            try:
                self.root.after_cancel(self._hint_job)
            except Exception:
                pass
            self._hint_job = None

        if self.drawing_mode:
            self.drawing_mode = False
        self.clear_selection()

        try:
            self.save()
        except Exception:
            pass

        if os.name == 'nt' and self._hotkey_tid:
            try:
                import ctypes
                WM_QUIT = 0x0012
                ctypes.windll.user32.PostThreadMessageW(self._hotkey_tid, WM_QUIT, 0, 0)
            except Exception:
                pass

        for win in (getattr(self, "panel", None),
                    getattr(self, "cap", None),
                    getattr(self, "ink", None)):
            if win is not None:
                try:
                    win.destroy()
                except Exception:
                    pass

    def bind_shortcuts(self, w):
        # 小寫 z = 一般情況；大寫 Z = 開了 Caps Lock
        w.bind("<Control-z>", lambda e: self.undo())
        w.bind("<Control-Z>", lambda e: self.undo())
        # 下一步：Ctrl+Y，也支援很多軟體用的 Ctrl+Shift+Z
        w.bind("<Control-y>", lambda e: self.redo())
        w.bind("<Control-Y>", lambda e: self.redo())
        w.bind("<Control-Shift-Z>", lambda e: self.redo())
        # ★v9：Ctrl+A 全選
        w.bind("<Control-a>", lambda e: self.select_all())
        w.bind("<Control-A>", lambda e: self.select_all())
        # 刪除框選的東西
        w.bind("<Delete>", lambda e: self.delete_selected())
        w.bind("<BackSpace>", lambda e: self.delete_selected())
        w.bind("<Escape>", self.on_escape)
        w.bind("<Shift-Escape>", lambda e: "break")
        w.bind("<Tab>", lambda e: self.cycle_tool(1))
        w.bind("<Shift-Tab>", lambda e: self.cycle_tool(-1))
        w.bind("<ISO_Left_Tab>", lambda e: self.cycle_tool(-1))   # Linux 的 Shift+Tab 叫這個名字

    # ---------- 浮動按鈕列 ----------
    def build_panel(self):
        p = self.panel = tk.Toplevel(self.root)
        p.overrideredirect(True)
        p.attributes("-topmost", True)
        p.geometry(f"+{self.btn_pos[0]}+{self.btn_pos[1]}")
        p.configure(bg="#333")
        style = dict(bg="#333", fg="white", font=DRAW_FONT, bd=0, padx=8, pady=4,
                     activebackground="#555", activeforeground="white")

        grip = tk.Label(p, text="≡", bg="#333", fg="#aaa", font=DRAW_FONT,
                        cursor="fleur", padx=6)
        grip.pack(side="left")
        grip.bind("<ButtonPress-1>", self.drag_start)
        grip.bind("<B1-Motion>", self.drag_move)

        self.pen_btn = tk.Button(p, text="✎ 畫", command=self.toggle_draw, **style)
        self.pen_btn.pack(side="left")

        # ★v5：三個工具按鈕
        self.tool_btns = {}
        for name, (label, _) in self.TOOLS.items():
            b = tk.Button(p, text=label, command=lambda n=name: self.set_tool(n), **style)
            b.pack(side="left")
            self.tool_btns[name] = b

        self.color_btn = tk.Button(p, text="●", command=self.next_color,
                                   **{**style, "fg": DRAW_COLORS[self.color_i]})
        self.color_btn.pack(side="left")
        tk.Button(p, text="↶", command=self.undo, **style).pack(side="left")
        tk.Button(p, text="↷", command=self.redo, **style).pack(side="left")
        tk.Button(p, text="清除", command=self.clear, **style).pack(side="left")
        tk.Button(p, text="✕", command=self.hide_panel, **style).pack(side="left")
        self.update_tool_buttons()
        self.bind_shortcuts(p)
        # ★v9：在工具列上按右鍵也能換色（綁在視窗上，裡面的按鈕都會收到）
        p.bind("<ButtonPress-3>", lambda e: self.next_color())
        p.withdraw()

    def update_tool_buttons(self):
        for name, b in self.tool_btns.items():
            b.config(bg="#2980b9" if name == self.tool else "#333")

    def set_tool(self, name):
        if name != "select":
            self.clear_selection()
        self.tool = name
        self.cap.config(cursor=self.TOOLS[name][1])
        self.update_tool_buttons()
        if not self.drawing_mode:
            self.toggle_draw()          # 選了工具就自動進入畫畫模式
        else:
            self.cap.focus_force()      # 讓 Delete / Ctrl+Z 鍵盤能收到
            self.root.after_idle(self.raise_panel)

    def cycle_tool(self, step=1):
        names = list(self.TOOLS)                 # ['pen', 'select', 'erase']
        i = names.index(self.tool)               # 現在是第幾個
        self.set_tool(names[(i + step) % len(names)])
        return "break"                           # 告訴 Tkinter：這個 Tab 我處理完了，別再傳下去

    def show_panel(self):
        self.panel.deiconify()
        self.panel.lift()
        self.panel_visible = True

    def hide_panel(self):
        if self.drawing_mode:
            self.drawing_mode = False
            self.clear_selection()
            self.cap.withdraw()
            self.ink.withdraw()
            self.pen_btn.config(text="✎ 畫", bg="#333")
        self.panel.withdraw()
        self.panel_visible = False
        self.save()


    def toggle_panel(self):
        if self.panel_visible:
            self.hide_panel()
        else:
            self.show_panel()

    # ★v9：只藏 / 顯示工具列，畫畫模式維持原樣
    def toggle_panel_only(self):
        if self.panel_visible:
            self.panel.withdraw()
            self.panel_visible = False
            self.save()                 # 順便存一下工具列位置
        else:
            self.show_panel()
            if self.drawing_mode:
                self.root.after_idle(self.raise_panel)

    def drag_start(self, e):
        self.dx = e.x_root - self.panel.winfo_x()
        self.dy = e.y_root - self.panel.winfo_y()

    def drag_move(self, e):
        x, y = e.x_root - self.dx, e.y_root - self.dy
        self.panel.geometry(f"+{x}+{y}")
        self.btn_pos = (x, y)

    def raise_panel(self):
        if not self.panel_visible:      # ★v9：工具列藏起來時就別動它
            return
        self.panel.attributes("-topmost", False)
        self.panel.attributes("-topmost", True)
        self.panel.lift()

    def toggle_draw(self):
        self.drawing_mode = not self.drawing_mode
        if self.drawing_mode:
            self.fit_to_work_area()
            self.ink.deiconify()
            self.cap.deiconify()
            self.ink.lift()
            self.cap.lift()
            self.cap.focus_force()
            self.root.after_idle(self.raise_panel)
            self.pen_btn.config(text="✎ 停", bg="#c0392b")
        else:
            self.clear_selection()
            self.cap.withdraw()
            self.ink.withdraw()
            self.pen_btn.config(text="✎ 畫", bg="#333")
            self.root.focus_force()


    def next_color(self):
        self.color_i = (self.color_i + 1) % len(DRAW_COLORS)
        self.color_btn.config(fg=DRAW_COLORS[self.color_i])

    # ★v9：右鍵換色，並在滑鼠位置閃一下新顏色（工具列藏起來時也看得到現在是什麼色）
    def on_right_click(self, e):
        self.next_color()
        c = DRAW_COLORS[self.color_i]
        r = 10
        self.canvas.delete("colorhint")
        self.canvas.create_oval(e.x - r, e.y - r, e.x + r, e.y + r,
                                fill=c, outline="white", width=2, tags="colorhint")
        if self._hint_job:
            self.root.after_cancel(self._hint_job)
        self._hint_job = self.root.after(500, lambda: self.canvas.delete("colorhint"))

    def on_escape(self, e=None):
        if self.selected:           # 有選東西 → 先取消選取
            self.clear_selection()
        else:                       # 沒選東西 → 離開畫畫模式
            self.toggle_draw()

    # ---------- ★v5：滑鼠總機（依工具分派） ----------
    def on_press(self, e):
        self.cap.focus_force()
        self.root.after_idle(self.raise_panel)
        getattr(self, f"{self.tool}_start")(e)   # 例：tool="erase" → 呼叫 self.erase_start(e)

    def on_drag(self, e):
        getattr(self, f"{self.tool}_move")(e)

    def on_release(self, e):
        getattr(self, f"{self.tool}_end")(e)

    # ★v9：滑鼠沒按住、只是移動時 → 依位置換游標，提示「這裡可以拉 / 可以拖」
    def on_hover(self, e):
        if self.tool != "select" or self.sel_mode:
            return
        h = self.handle_at(e.x, e.y) if self.selected else None
        if h:
            cur = self.HANDLE_CURSORS[h]
        elif self.selected and self.point_in_selection(e.x, e.y):
            cur = "fleur"                       # 十字箭頭 = 可以拖移
        else:
            cur = self.TOOLS["select"][1]
        if str(self.cap.cget("cursor")) != cur:
            try:
                self.cap.config(cursor=cur)
            except tk.TclError:                 # 某些系統沒有這種游標
                self.cap.config(cursor="crosshair")

    # ---------- 工具 1：筆 ----------
    def pen_start(self, e):
        c = DRAW_COLORS[self.color_i]
        self.current = {"color": c, "width": self.width,
                        "points": [e.x, e.y, e.x, e.y]}
        self.cur_item = self.canvas.create_line(
            *self.current["points"], fill=c, width=self.width,
            capstyle="round", joinstyle="round", smooth=True)

    def pen_move(self, e):
        if self.current:
            self.current["points"] += [e.x, e.y]
            self.canvas.coords(self.cur_item, *self.current["points"])

    def pen_end(self, e):
        if self.current:
            self.push_history()            # 加線之前先存檔
            self.strokes.append(self.current)
            self.items.append(self.cur_item)
            self.current = None
            self.save()

    # ---------- 共用：碰撞偵測 & 刪除 ----------
    def hit_strokes(self, x1, y1, x2, y2):
        """回傳『碰到這個方框』的筆畫索引"""
        x1, x2 = min(x1, x2), max(x1, x2)
        y1, y2 = min(y1, y2), max(y1, y2)
        hits = set(self.canvas.find_overlapping(x1, y1, x2, y2))
        # 畫布上還有選取框之類的東西，只留下真正是筆畫的
        return [i for i, item in enumerate(self.items) if item in hits]

    def remove_strokes(self, idxs):
        # 一定要從後面刪回來，不然前面刪掉後，後面的索引會往前跑
        for i in sorted(idxs, reverse=True):
            self.canvas.delete(self.items.pop(i))
            self.strokes.pop(i)

    # ---------- 工具 2：框選 ----------
    def select_all(self):
        """★v9：Ctrl+A 全選"""
        if not self.strokes:
            return "break"
        if self.tool != "select":
            self.set_tool("select")
        self.selected = list(range(len(self.items)))
        self.draw_selbox()
        return "break"

    def handle_at(self, x, y):
        """★v9：(x, y) 底下是哪個把手？回傳 'nw'、'e'… 或 None"""
        for item in self.canvas.find_overlapping(x - 2, y - 2, x + 2, y + 2):
            for t in self.canvas.gettags(item):
                if t.startswith("h_"):
                    return t[2:]            # "h_ne" → "ne"
        return None

    def select_start(self, e):
        h = self.handle_at(e.x, e.y) if self.selected else None
        if h:
            # ★v9：點在把手上 → 準備拉伸
            self.sel_mode = "resize"
            self.resize_handle = h
            self.resize_box = tuple(self.canvas.coords("selbox"))
            # 記下「開始拉之前」每一筆的座標，之後都從這份原始資料重新算，誤差不會累積
            self.resize_orig = {i: list(self.strokes[i]["points"]) for i in self.selected}
            self.resize_new = None
        elif self.selected and self.point_in_selection(e.x, e.y):
            # 點在選取框裡面 → 準備拖移
            self.sel_mode = "move"
            self.last_xy = (e.x, e.y)
            self.move_total = [0, 0]
        else:
            # 點在外面 → 重新拉一個框
            self.clear_selection()
            self.sel_mode = "box"
            self.box_start = (e.x, e.y)
            self.canvas.create_rectangle(e.x, e.y, e.x, e.y, outline="#00bfff",
                                         dash=(4, 2), tags="rubber")

    def select_move(self, e):
        if self.sel_mode == "box":
            x0, y0 = self.box_start
            self.canvas.coords("rubber", x0, y0, e.x, e.y)
        elif self.sel_mode == "move":
            dx, dy = e.x - self.last_xy[0], e.y - self.last_xy[1]
            for i in self.selected:
                self.canvas.move(self.items[i], dx, dy)   # 先只動畫面
            self.canvas.move("selui", dx, dy)             # ★v9：框和把手一起移
            self.last_xy = (e.x, e.y)
            self.move_total[0] += dx
            self.move_total[1] += dy
        elif self.sel_mode == "resize":
            # ★v9：依拖的把手決定要動哪幾條邊
            ox1, oy1, ox2, oy2 = self.resize_box
            nx1, ny1, nx2, ny2 = ox1, oy1, ox2, oy2
            h, m = self.resize_handle, self.MIN_BOX
            if "w" in h: nx1 = min(e.x, nx2 - m)   # 不能拉過右邊
            if "e" in h: nx2 = max(e.x, nx1 + m)   # 不能拉過左邊
            if "n" in h: ny1 = min(e.y, ny2 - m)
            if "s" in h: ny2 = max(e.y, ny1 + m)

            sx = (nx2 - nx1) / (ox2 - ox1)          # x 方向倍率
            sy = (ny2 - ny1) / (oy2 - oy1)          # y 方向倍率（兩個分開 → 不按比例）

            self.resize_new = {}
            for i, pts in self.resize_orig.items():
                new = []
                for k in range(0, len(pts), 2):
                    new.append(nx1 + (pts[k] - ox1) * sx)        # 新 x
                    new.append(ny1 + (pts[k + 1] - oy1) * sy)    # 新 y
                self.resize_new[i] = new
                self.canvas.coords(self.items[i], *new)          # 先只改畫面
            self.draw_selbox((nx1, ny1, nx2, ny2))

    def select_end(self, e):
        if self.sel_mode == "box":
            x0, y0 = self.box_start
            self.canvas.delete("rubber")
            self.selected = self.hit_strokes(x0, y0, e.x, e.y)
            self.draw_selbox()
        elif self.sel_mode == "move":
            dx, dy = self.move_total
            if dx or dy:
                self.push_history()        # 這時資料還是「移動前」→ 剛好存成存檔點
                for i in self.selected:    # 放開滑鼠才一次更新資料
                    pts = self.strokes[i]["points"]
                    for k in range(0, len(pts), 2):
                        pts[k] += dx       # 偶數位置是 x
                        pts[k + 1] += dy   # 奇數位置是 y
                self.save()
        elif self.sel_mode == "resize":
            # ★v9：跟拖移一樣，放開才寫回資料，所以存檔點剛好是「拉伸前」
            if self.resize_new:
                self.push_history()
                for i, pts in self.resize_new.items():
                    self.strokes[i]["points"] = [round(v, 1) for v in pts]   # 留一位小數，存檔比較小
                self.save()
            self.resize_orig = {}
            self.resize_new = None
            self.draw_selbox()             # 依線條實際位置重新畫框
        self.sel_mode = None

    def draw_selbox(self, box=None):
        """★v9：畫選取框 + 8 個把手。box 沒給就自動算出包住所有選取線條的框"""
        self.canvas.delete("selui")
        if not self.selected:
            return
        if box is None:
            ids = [self.items[i] for i in self.selected]
            x1, y1, x2, y2 = self.canvas.bbox(*ids)    # 算出把這些線全部包住的最小方框
            box = (x1 - 4, y1 - 4, x2 + 4, y2 + 4)
        x1, y1, x2, y2 = box
        self.canvas.create_rectangle(x1, y1, x2, y2, outline="#00bfff",
                                     dash=(4, 2), tags=("selbox", "selui"))
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        spots = {"nw": (x1, y1), "n": (mx, y1), "ne": (x2, y1), "e": (x2, my),
                 "se": (x2, y2), "s": (mx, y2), "sw": (x1, y2), "w": (x1, my)}
        r = self.HANDLE_R
        for name, (hx, hy) in spots.items():
            self.canvas.create_rectangle(hx - r, hy - r, hx + r, hy + r,
                                         fill="#00bfff", outline="white",
                                         tags=("selui", f"h_{name}"))

    def point_in_selection(self, x, y):
        box = self.canvas.coords("selbox")
        if not box:
            return False
        x1, y1, x2, y2 = box
        return x1 <= x <= x2 and y1 <= y <= y2

    def clear_selection(self):
        self.selected = []
        self.sel_mode = None
        self.canvas.delete("selui")        # ★v9：框和把手一起清掉
        self.canvas.delete("rubber")

    def delete_selected(self):
        if not self.selected:
            return
        self.push_history()
        self.remove_strokes(self.selected)
        self.clear_selection()
        self.save()

    # ---------- 工具 3：物件橡皮擦 ----------
    def erase_start(self, e):
        self.erased_any = False
        self.erase_at(e.x, e.y)

    def erase_move(self, e):
        self.erase_at(e.x, e.y)

    def erase_end(self, e):
        if self.erased_any:
            self.save()

    def erase_at(self, x, y):
        r = self.ERASE_R
        hits = self.hit_strokes(x - r, y - r, x + r, y + r)
        if not hits:
            return
        if not self.erased_any:         # 一整次擦拭只存一個存檔點
            self.push_history()
            self.erased_any = True
        self.remove_strokes(hits)

    # ---------- 畫面重建 / 復原 / 清除 ----------
    def redraw(self):
        self.canvas.delete("all")
        self.items = []
        self.selected = []
        for s in self.strokes:
            self.items.append(self.canvas.create_line(
                *s["points"], fill=s["color"], width=s["width"],
                capstyle="round", joinstyle="round", smooth=True))

    def push_history(self):
        self.history.append(copy.deepcopy(self.strokes))
        if len(self.history) > self.HISTORY_MAX:
            self.history.pop(0)
        self.future.clear()          # ★v6：做了新動作，「下一步」就作廢

    def undo(self):
        self.clear_selection()
        if self.history:
            self.future.append(copy.deepcopy(self.strokes))   # 現在的樣子先存到「下一步」
            self.strokes = self.history.pop()
        elif self.strokes:
            # 重開程式後沒有存檔點 → 退回舊做法，但一樣記進「下一步」
            self.future.append(copy.deepcopy(self.strokes))
            self.strokes.pop()
        else:
            return
        self.redraw()
        self.save()

    def redo(self):
        if not self.future:
            return
        self.clear_selection()
        self.history.append(copy.deepcopy(self.strokes))      # 現在的樣子存回「上一步」
        self.strokes = self.future.pop()
        self.redraw()
        self.save()

    def clear(self):
        if self.selected:          # 有選取 → 只刪選取的
            self.delete_selected()
            return
        if not self.strokes:
            return
        self.push_history()        # 全清也能 Ctrl+Z 救回來
        self.strokes = []
        self.redraw()
        self.save()


class CPTrackerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("RC Tracker")
        
        try:
            if os.name == 'nt':
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("my_cp_tracker_app")
            
            self.icon_image = tk.PhotoImage(file=ICON_FILE)
            self.root.iconphoto(True, self.icon_image)
        except Exception:
            pass

        window_width = 460
        window_height = 430
        screen_width = root.winfo_screenwidth()
        screen_height = root.winfo_screenheight()
        x = screen_width - window_width - 10
        y = screen_height - window_height - 80 
        self.root.geometry(f"{window_width}x{window_height}+{x}+{y}")
        
        self.plat_map = {'C++': 'cpp', '課業': 'school', '資安': 'sec', '專案': 'project', '英文': 'eng', '躲水裡': 'water'}
        self.task_order = ['英文', 'C++', '專案', '課業', '資安']   # 每日打卡順序
        self.red_palette = ["#e74c3c", "#e67e22", "#f1c40f", "#2ecc71", "#1abc9c",
                            "#3498db", "#9b59b6", "#e84393", "#16a085", "#d35400",
                            "#27ae60", "#8e44ad", "#2980b9", "#c0392b"]
        
        self.init_db()
        self.ensure_daily_study_items()   # ★v13：啟動時先補上今天的每日安排項目

        # ===== 計時器狀態 =====
        self.WARMUP_SEC = 300        # 開始時先倒數 5 分鐘
        self.FOCUS_CYCLE_SEC = 1500  # 碼表每 25 分鐘提醒休息
        self.BREAK_SEC = 300         # 休息 5 分鐘
        self.timer_phase = 'idle'    # idle / warmup / focus / break
        self.timer_running = False
        self.phase_remaining = self.WARMUP_SEC
        self.focus_elapsed = 0       # 碼表顯示的總時間
        self.cycle_elapsed = 0       # 這一輪番茄已經數了多久
        self.pomodoro_count = 0
        self.session_work_sec = 0    # 這次總共專注幾秒（不含休息）
        self.unrecorded = 0          # 還沒寫進資料庫的秒數
        self.session_log = {}        # ★v8：帳本 {(項目, 日期): 這次寫進去的秒數}，放棄時照著扣回來
        self.current_timer_target = None
        self._timer_job = None
        self.timer_popup = None
        
        self.cpp_done = tk.BooleanVar(value=False)
        self.school_done = tk.BooleanVar(value=False)
        self.sec_done = tk.BooleanVar(value=False) 
        self.project_done = tk.BooleanVar(value=False)
        self.eng_done = tk.BooleanVar(value=False)
        self.water_done = tk.BooleanVar(value=False)

        self.task_labels = {}        # 目前畫面上的打卡標籤
        self.show_others = False     # 是否展開其他項目
        self.plan_entries = {}       # (day_type, slot) -> Entry
        
        self.week_offset = 0
        self.study_week_offset = 0
        self.upd_win = None
        self.checkin_popup = None
        self.popup_timer = None
        self.ignore_next_click = False 
        
        # ===== 時間軸 =====
        self.DAY_START_HOUR = 6      # 一天從早上 6 點開始
        self.DAY_LAST_DEFAULT = 22   # 預設只顯示到 22 點
        # 深夜時段：23, 0, 1, 2, 3, 4, 5（要從「＋時段」勾選才顯示）
        self.NIGHT_HOURS = [h % 24 for h in range(self.DAY_LAST_DEFAULT + 1, self.DAY_START_HOUR + 24)]
        self.timeline_labels = {}
        self.last_rendered_hour = None
        self.editable_hours = set()
        self.cur_idx = 0             # 現在是一天中的第幾個小時（6點=0）
        self._extra_vars = {}        # 「＋時段」選單的勾選狀態
        
        # 赤榜拖曳管理變數
        self.drag_item = None
        self.is_dragging = False

        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(expand=True, fill='both', padx=5, pady=2)
        
        self.build_tab_daily()
        self.build_tab_calendar()
        self.build_tab_study()  
        self.build_tab_stats()
        self.build_tab_redlist() # 猛的赤榜

        self.check_cross_day()
        self.load_daily_status()
        self.poll_timeline_update()
        self.update_today_accum_label()
        
        self.root.bind_all("<Button-1>", self.close_popup_on_click, add="+")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        # ★ 新增：建立懸浮畫筆（★v18：要不要自動跳出，看右下角「自動開啟畫筆」的設定）
        self.float_draw = FloatDraw(self.root, DB_FILE, show=self.auto_draw_var.get())

    def _contest_display_name(self, ctype, cdiv, cnum):
        cdiv = (cdiv or "").strip()
        cnum = (cnum or "").strip()
        if ctype == "LC":
            return f"LC {cnum} ({cdiv})" if cnum and cdiv else f"LC {cnum or cdiv}".strip()
        elif ctype == "Other":
            return cdiv if cdiv else "Other"
        elif ctype == "CPE":
            return f"CPE {cnum}".strip()
        else:
            return f"CF {cnum} ({cdiv})" if cnum and cdiv else f"CF {cnum or cdiv}".strip()

    def _tw_date_to_iso(self, tw_date):
        """將民國日期 (例 '115-07-18' 或 '07-18') 轉為西元 'YYYY-MM-DD'"""
        if not tw_date:
            return ""
        parts = tw_date.strip().split("-")
        try:
            if len(parts) == 3:
                y = int(parts[0])
                if y < 1911:
                    y += 1911
                return datetime(y, int(parts[1]), int(parts[2])).strftime("%Y-%m-%d")
            elif len(parts) == 2:
                y = datetime.now().year
                return datetime(y, int(parts[0]), int(parts[1])).strftime("%Y-%m-%d")
        except ValueError:      # ★v16：2/31 這種不存在的日期也會走到這裡
            pass
        return ""

    # ★v16：所有「輸入日期」共用這個函式，年份自動判斷，不再固定用今年
    def _parse_date_input(self, raw, ref=None):
        """把 MMDD / MM-DD / 民國年-MM-DD 轉成 '116-01-05'；不存在的日期回傳 None。
        只有月日時：選「60 天前」之後最早的那一天（12 月輸入 0105 → 明年 1/5）。
        ref 是這筆資料原本的日期；如果它是很久以前的舊紀錄，就選離它最近的年份。"""
        raw = (raw or "").strip()
        if raw.count("-") == 2:                     # 有寫年份 → 直接用
            iso = self._tw_date_to_iso(raw)
            if not iso:
                return None
            d = datetime.strptime(iso, "%Y-%m-%d").date()
            return f"{d.year - 1911}-{d.strftime('%m-%d')}"

        md = raw.replace("-", "")
        if len(md) != 4 or not md.isdigit():
            return None
        limit = datetime.now().date() - timedelta(days=60)
        ref_iso = self._tw_date_to_iso(ref)
        ref_d = datetime.strptime(ref_iso, "%Y-%m-%d").date() if ref_iso else None
        is_old = ref_d is not None and ref_d < limit
        base = ref_d.year if is_old else datetime.now().year

        days = []
        for y in (base - 1, base, base + 1):
            try:
                days.append(datetime(y, int(md[:2]), int(md[2:])).date())
            except ValueError:                      # 這一年沒有這天（例：2/29）
                pass
        if is_old:
            d = min(days, key=lambda x: abs((x - ref_d).days), default=None)
        else:
            d = min((x for x in days if x >= limit), default=None)
        return f"{d.year - 1911}-{d.strftime('%m-%d')}" if d else None

    def _parse_time_input(self, raw):
        """★v16：HHMM 或 HH:MM → 'HH:MM'；空白 → '00:00'；格式不對 → None（24:00 可以用）"""
        raw = (raw or "").strip()
        if not raw:
            return "00:00"
        t = raw.replace(":", "")
        if len(t) != 4 or not t.isdigit() or int(t[2:]) > 59 or int(t) > 2400:
            return None
        return f"{t[:2]}:{t[2:]}"

    def init_db(self):
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        
        cursor.execute('''CREATE TABLE IF NOT EXISTS streaks 
                          (platform TEXT PRIMARY KEY, current_streak INTEGER, last_checkin DATE)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS time_stats 
                          (platform TEXT PRIMARY KEY, daily_time INTEGER, total_time INTEGER, last_date DATE)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS contests 
                          (id INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT, date TEXT, time TEXT, 
                           div TEXT, solved TEXT, upsolved TEXT)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS activity_log 
                          (date TEXT PRIMARY KEY)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS app_config 
                          (key TEXT PRIMARY KEY, value TEXT)''')
        cursor.execute("INSERT OR IGNORE INTO app_config VALUES ('last_startup', '2000-01-01')")
        cursor.execute("INSERT OR IGNORE INTO app_config VALUES ('timeline_shift_date', '2000-01-01')")
        
        cursor.execute('''CREATE TABLE IF NOT EXISTS study_plan
                          (id INTEGER PRIMARY KEY AUTOINCREMENT, subject TEXT, date TEXT, content TEXT, urgency TEXT, status INTEGER DEFAULT 0)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS subjects (name TEXT PRIMARY KEY)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS other_categories (name TEXT PRIMARY KEY)''')

        cursor.execute('''CREATE TABLE IF NOT EXISTS hourly_schedule (
                          day_type TEXT, 
                          hour INTEGER, 
                          merge_id INTEGER, 
                          text TEXT, 
                          PRIMARY KEY(day_type, hour))''')

        # 赤榜資料表
        cursor.execute('''CREATE TABLE IF NOT EXISTS red_list (
                          id INTEGER PRIMARY KEY AUTOINCREMENT,
                          dream TEXT,
                          difficulty TEXT,
                          time_cost TEXT,
                          status INTEGER DEFAULT 0,
                          sort_order INTEGER DEFAULT 0)''')

        # 赤榜單項目每日打卡紀錄表
        cursor.execute('''CREATE TABLE IF NOT EXISTS red_item_checkins (
                          item_id INTEGER,
                          checkin_date TEXT,
                          PRIMARY KEY(item_id, checkin_date))''')

        # 大日曆打卡表
        cursor.execute('''CREATE TABLE IF NOT EXISTS calendar_days (date TEXT PRIMARY KEY)''')

        # 今日 / 明日計畫（各 4 格）
        cursor.execute('''CREATE TABLE IF NOT EXISTS plan_slots (
                          day_type TEXT,
                          slot INTEGER,
                          text TEXT,
                          PRIMARY KEY(day_type, slot))''')

        # 手動加入「今日剩餘」的深夜時段，date 存的是「邏輯日」（6 點換日）
        cursor.execute('''CREATE TABLE IF NOT EXISTS extra_hours (
                          date TEXT,
                          hour INTEGER,
                          PRIMARY KEY(date, hour))''')

        try: cursor.execute("ALTER TABLE red_list ADD COLUMN sort_order INTEGER DEFAULT 0")
        except: pass
        try: cursor.execute("ALTER TABLE red_list ADD COLUMN due_date TEXT DEFAULT ''")
        except: pass
        try: cursor.execute("ALTER TABLE red_list ADD COLUMN color TEXT DEFAULT ''")
        except: pass
        try: cursor.execute("ALTER TABLE red_list ADD COLUMN skill_level INTEGER DEFAULT 0")
        except: pass
        try: cursor.execute("ALTER TABLE red_list ADD COLUMN value_level INTEGER DEFAULT 0")
        except: pass
        try: cursor.execute("ALTER TABLE red_list ADD COLUMN contest_id INTEGER DEFAULT NULL")
        except: pass
        try: cursor.execute("ALTER TABLE red_list ADD COLUMN target_days INTEGER DEFAULT 0")
        except: pass
        try: cursor.execute("ALTER TABLE red_list ADD COLUMN checkin_count INTEGER DEFAULT 0")
        except: pass
        try: cursor.execute("ALTER TABLE streaks ADD COLUMN prev_checkin DATE DEFAULT '2000-01-01'")
        except: pass
        try: cursor.execute("ALTER TABLE streaks ADD COLUMN manually_unchecked_date DATE DEFAULT '2000-01-01'")
        except: pass
        try: cursor.execute("ALTER TABLE contests ADD COLUMN probs TEXT DEFAULT ''")
        except: pass
        try: cursor.execute("ALTER TABLE contests ADD COLUMN up_done TEXT DEFAULT ''")
        except: pass
        try: cursor.execute("ALTER TABLE contests ADD COLUMN c_num TEXT DEFAULT ''")
        except: pass
        # ★v11：既定事項在「課業安排」頁的灰色狀態（0 = 原本，1 = 灰色），會是 c[10]
        try: cursor.execute("ALTER TABLE contests ADD COLUMN study_done INTEGER DEFAULT 0")
        except: pass
        try: cursor.execute("ALTER TABLE study_plan ADD COLUMN status INTEGER DEFAULT 0")
        except: pass
        # ★v13：每日安排自我精進項目（1 = 每天自動產生的刷題/聽英文）
        try: cursor.execute("ALTER TABLE study_plan ADD COLUMN is_daily INTEGER DEFAULT 0")
        except: pass
        
        try: cursor.execute("UPDATE study_plan SET urgency='可以放棄的白色' WHERE urgency='可以放棄的灰色'")
        except: pass
        
        tw_year = datetime.now().year - 1911
        try: cursor.execute(f"UPDATE contests SET date = '{tw_year}-' || date WHERE length(date) = 5")
        except: pass
            
        cursor.execute("SELECT count(*) FROM streaks WHERE platform='CF'")
        if cursor.fetchone()[0] > 0:
            cursor.execute("SELECT current_streak, last_checkin, prev_checkin FROM streaks WHERE platform='CF'")
            cf_s = cursor.fetchone() or (0, '2000-01-01', '2000-01-01')
            cursor.execute("SELECT current_streak, last_checkin, prev_checkin FROM streaks WHERE platform='CSES'")
            cses_s = cursor.fetchone() or (0, '2000-01-01', '2000-01-01')
            
            cpp_streak = max(cf_s[0], cses_s[0])
            cpp_last = max(cf_s[1], cses_s[1])
            cpp_prev = max(cf_s[2], cses_s[2])
            
            cursor.execute("SELECT current_streak, last_checkin, prev_checkin FROM streaks WHERE platform='picoCTF'")
            pico_s = cursor.fetchone() or (0, '2000-01-01', '2000-01-01')
            cursor.execute("SELECT current_streak, last_checkin, prev_checkin FROM streaks WHERE platform='Project'")
            proj_s = cursor.fetchone() or (0, '2000-01-01', '2000-01-01')

            cursor.execute("INSERT OR REPLACE INTO streaks (platform, current_streak, last_checkin, prev_checkin) VALUES (?, ?, ?, ?)", ('C++', cpp_streak, cpp_last, cpp_prev))
            cursor.execute("INSERT OR REPLACE INTO streaks (platform, current_streak, last_checkin, prev_checkin) VALUES (?, ?, ?, ?)", ('資安', pico_s[0], pico_s[1], pico_s[2]))
            cursor.execute("INSERT OR REPLACE INTO streaks (platform, current_streak, last_checkin, prev_checkin) VALUES (?, ?, ?, ?)", ('專案', proj_s[0], proj_s[1], proj_s[2]))
            cursor.execute("DELETE FROM streaks WHERE platform IN ('CF', 'CSES', 'picoCTF', 'Project')")

            cursor.execute("SELECT daily_time, total_time, last_date FROM time_stats WHERE platform='CF'")
            cf_t = cursor.fetchone() or (0, 0, '2000-01-01')
            cursor.execute("SELECT daily_time, total_time, last_date FROM time_stats WHERE platform='CSES'")
            cses_t = cursor.fetchone() or (0, 0, '2000-01-01')

            cpp_t_daily = cf_t[0] + cses_t[0]
            cpp_t_total = cf_t[1] + cses_t[1]
            cpp_t_last = max(cf_t[2], cses_t[2])

            cursor.execute("INSERT OR REPLACE INTO time_stats VALUES (?, ?, ?, ?)", ('C++', cpp_t_daily, cpp_t_total, cpp_t_last))
            cursor.execute("DELETE FROM time_stats WHERE platform IN ('CF', 'CSES', 'picoCTF', 'Project')")

        cursor.execute("SELECT current_streak FROM streaks WHERE platform='課業'")
        school_s_val = cursor.fetchone()
        cursor.execute("SELECT total_time FROM time_stats WHERE platform='課業'")
        school_t_val = cursor.fetchone()
        
        if (school_s_val and school_s_val[0] > 0) or (school_t_val and school_t_val[0] > 0):
            cursor.execute("SELECT current_streak, last_checkin, prev_checkin FROM streaks WHERE platform='課業'")
            sch_s = cursor.fetchone() or (0, '2000-01-01', '2000-01-01')
            cursor.execute("SELECT daily_time, total_time, last_date FROM time_stats WHERE platform='課業'")
            sch_t = cursor.fetchone() or (0, 0, '2000-01-01')
            
            cursor.execute("SELECT current_streak, last_checkin, prev_checkin FROM streaks WHERE platform='C++'")
            cpp_s = cursor.fetchone() or (0, '2000-01-01', '2000-01-01')
            cursor.execute("SELECT daily_time, total_time, last_date FROM time_stats WHERE platform='C++'")
            cpp_t = cursor.fetchone() or (0, 0, '2000-01-01')
            
            if sch_s[0] > cpp_s[0]:
                cursor.execute("UPDATE streaks SET current_streak=?, last_checkin=?, prev_checkin=? WHERE platform='C++'", 
                               (max(cpp_s[0], sch_s[0]), max(cpp_s[1], sch_s[1]), max(cpp_s[2], sch_s[2])))
                cursor.execute("UPDATE time_stats SET daily_time=?, total_time=?, last_date=? WHERE platform='C++'", 
                               (max(cpp_t[0], sch_t[0]), cpp_t[1] + sch_t[1], max(cpp_t[2], sch_t[2])))
                cursor.execute("UPDATE streaks SET current_streak=0, last_checkin='2000-01-01', prev_checkin='2000-01-01' WHERE platform='課業'")
                cursor.execute("UPDATE time_stats SET daily_time=0, total_time=0, last_date='2000-01-01' WHERE platform='課業'")

        for plat in ['C++', '課業', '資安', '專案', '英文', '躲水裡']:
            cursor.execute("INSERT OR IGNORE INTO streaks (platform, current_streak, last_checkin, prev_checkin, manually_unchecked_date) VALUES (?, 0, '2000-01-01', '2000-01-01', '2000-01-01')", (plat,))
            cursor.execute("INSERT OR IGNORE INTO time_stats VALUES (?, 0, 0, '2000-01-01')", (plat,))

        # ★ 一次性匯入既有既定行事曆至猛的赤榜（後續不再重複匯入）
        cursor.execute("SELECT value FROM app_config WHERE key='contests_imported_to_redlist'")
        imp_row = cursor.fetchone()
        if not imp_row or imp_row[0] != '1':
            today_str = datetime.now().date().strftime("%Y-%m-%d")
            cursor.execute("SELECT id, type, date, div, c_num FROM contests ORDER BY date ASC, id ASC")
            existing_contests = cursor.fetchall()
            cursor.execute("SELECT COUNT(*) FROM red_list")
            base_idx = cursor.fetchone()[0]
            cursor.execute("SELECT MAX(sort_order) FROM red_list")
            mx = cursor.fetchone()[0]
            next_order = (mx + 1) if mx is not None else 0

            added_cnt = 0
            for cid, ctype, cdate, cdiv, cnum in existing_contests:
                iso_due = self._tw_date_to_iso(cdate)
                if iso_due and iso_due < today_str:
                    continue
                name = self._contest_display_name(ctype, cdiv, cnum)
                color = self.red_palette[(base_idx + added_cnt) % len(self.red_palette)]
                cursor.execute(
                    "INSERT INTO red_list (dream, difficulty, time_cost, status, sort_order, due_date, color, skill_level, value_level, contest_id, target_days, checkin_count) "
                    "VALUES (?, '', '', 0, ?, ?, ?, 0, 0, ?, 0, 0)",
                    (name, next_order + added_cnt, iso_due, color, cid)
                )
                added_cnt += 1

            cursor.execute("INSERT OR REPLACE INTO app_config (key, value) VALUES ('contests_imported_to_redlist', '1')")
                
        conn.commit()
        conn.close()

    def get_today_total_study_seconds(self):
        today = datetime.now().strftime('%Y-%m-%d')
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT SUM(daily_time) FROM time_stats WHERE last_date=?", (today,))
        row = cursor.fetchone()
        conn.close()
        return row[0] if row and row[0] else 0

    def update_today_accum_label(self):
        if not hasattr(self, 'lbl_today_accum'):
            return
        total_sec = self.get_today_total_study_seconds()
        hrs = total_sec // 3600
        mins = (total_sec % 3600) // 60
        self.lbl_today_accum.config(text=f"今日累積: {hrs}h {mins}m")

    def build_tab_daily(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="日常打卡")

        timer_container = tk.Frame(tab)
        timer_container.pack(pady=(1, 0), fill="x")

        self.time_label = tk.Label(timer_container, text="00:05:00", font=("Helvetica", 28, "bold"), fg="#e74c3c")
        self.time_label.pack()

        self.lbl_today_accum = tk.Label(timer_container, text="今日累積: 0h 0m", font=("Arial", 8), fg="#7f8c8d")
        self.lbl_today_accum.place(relx=1.0, rely=1.0, anchor="se", x=-18, y=-2)

        self.lbl_phase = tk.Label(timer_container, text="", font=("Arial", 8), fg="#7f8c8d")
        self.lbl_phase.place(relx=0.0, rely=1.0, anchor="sw", x=18, y=-2)
        
        ctrl_frame = tk.Frame(tab)
        ctrl_frame.pack(pady=0)
        
        tk.Label(ctrl_frame, text=" ", font=("Arial", 9)).pack(side=tk.LEFT, padx=2)
        self.combo_target = ttk.Combobox(ctrl_frame, values=self.task_order, width=5, state="readonly")
        self.combo_target.pack(side=tk.LEFT, padx=2)
        self.combo_target.bind("<<ComboboxSelected>>", self.on_target_changed)
        
        self.btn_start_pause = tk.Button(ctrl_frame, text="開始", command=self.toggle_timer, bg="#2ecc71", fg="white", width=4)
        self.btn_start_pause.pack(side=tk.LEFT, padx=2)
        tk.Button(ctrl_frame, text="結束", command=self.end_timer, bg="#34495e", fg="white", width=4).pack(side=tk.LEFT, padx=2)

        main_content = tk.Frame(tab)
        main_content.pack(fill="both", expand=True, padx=10, pady=2)

        self.check_frame = tk.LabelFrame(main_content, text="今日任務", font=("Arial", 9))
        self.check_frame.pack(side=tk.LEFT, fill="y", padx=(0, 10), pady=2)
        self.check_frame.columnconfigure(0, minsize=140)

        self.timeline_frame = tk.LabelFrame(main_content, text="當下與今明計畫 (單擊編輯當前兩小時)", font=("Arial", 8))
        self.timeline_frame.pack(side=tk.LEFT, fill="both", expand=True, pady=2)

        self.timeline_grid_frame = tk.Frame(self.timeline_frame)
        self.timeline_grid_frame.pack(fill="both", expand=True, padx=2, pady=1)

        # 右：今日 / 明日計畫；左：今日剩餘時程
        self.plan_area = tk.Frame(self.timeline_grid_frame)
        self.plan_area.pack(side=tk.RIGHT, fill="y", padx=(0, 2))
        ttk.Separator(self.timeline_grid_frame, orient='vertical').pack(side=tk.RIGHT, fill='y', padx=6)
        self.hours_area = tk.Frame(self.timeline_grid_frame)
        self.hours_area.pack(side=tk.LEFT, fill="both", expand=True)

        bottom_frame = tk.Frame(tab)
        bottom_frame.pack(fill="x", side=tk.BOTTOM, pady=2, padx=10)
        
        self.lbl_total_days = tk.Label(bottom_frame, text="🔥 總累積修煉: 0 天", font=("Arial", 10, "bold"), fg="#2980b9")
        self.lbl_total_days.pack(side=tk.LEFT)
        
        btn_info = tk.Button(bottom_frame, text=" ℹ ", font=("Arial", 10, "bold"), relief="flat", fg="gray", cursor="hand2", command=self.show_guide)
        btn_info.pack(side=tk.RIGHT)

        # ★ 新增：叫出 / 收起懸浮畫筆（用 lambda 是因為這時 float_draw 還沒建立）
        tk.Button(bottom_frame, text=" ✎ ", font=("Arial", 10, "bold"), relief="flat", fg="gray",
                  cursor="hand2", command=lambda: self.float_draw.toggle_panel()).pack(side=tk.RIGHT)

        # ★v18：切換「開啟程式時要不要自動跳出畫筆」，存進資料庫，下次開啟生效
        self.auto_draw_var = tk.BooleanVar(value=self.get_auto_draw())
        tk.Checkbutton(bottom_frame, text="auto open pen tool", variable=self.auto_draw_var,
                       font=("Arial", 8), fg="gray", cursor="hand2",
                       command=self.save_auto_draw).pack(side=tk.RIGHT)

        self.build_plan_area()
        self.render_hourly_timeline()
        self.render_checkin_panel()
        self._show_time()

    # --- ★v18：畫筆自動開啟的設定（app_config 的 auto_open_draw：'1' 開、'0' 關） ---
    def get_auto_draw(self):
        conn = sqlite3.connect(DB_FILE)
        row = conn.execute("SELECT value FROM app_config WHERE key='auto_open_draw'").fetchone()
        conn.close()
        return row is None or row[0] != '0'      # 還沒設定過 → 維持原本的「自動開啟」

    def save_auto_draw(self):
        value = '1' if self.auto_draw_var.get() else '0'
        conn = sqlite3.connect(DB_FILE)
        conn.execute("INSERT OR REPLACE INTO app_config (key, value) VALUES ('auto_open_draw', ?)", (value,))
        conn.commit()
        conn.close()

    # --- 每日打卡（一次一項） ---
    def done_var(self, plat):
        return getattr(self, f"{self.plat_map[plat]}_done")

    def task_label_text(self, plat):
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT current_streak FROM streaks WHERE platform=?", (plat,))
        s_row = cursor.fetchone()
        cursor.execute("SELECT total_time FROM time_stats WHERE platform=?", (plat,))
        t_row = cursor.fetchone()
        conn.close()
        streak = s_row[0] if s_row else 0
        hours = (t_row[0] / 3600) if t_row else 0
        return f"{plat} D-{streak} | {hours:.1f} hr"

    def render_checkin_panel(self):
        for w in self.check_frame.winfo_children():
            w.destroy()
        self.task_labels.clear()

        current = next((p for p in self.task_order if not self.done_var(p).get()), None)
        row = 0

        if current:
            tk.Label(self.check_frame, text="現在輪到：", font=("Arial", 8), fg="gray").grid(row=row, column=0, columnspan=2, sticky="w", padx=5, pady=(2, 0))
            row += 1
            self._make_task_row(current, row, big=True)
            row += 1
        else:
            tk.Label(self.check_frame, text="🎉 今日任務全部完成！", font=("Arial", 9, "bold"), fg="#27ae60").grid(row=row, column=0, columnspan=2, sticky="w", padx=5, pady=6)
            row += 1

        arrow = "▲ 收起" if self.show_others else "▼ 其他項目"
        tk.Button(self.check_frame, text=arrow, relief="flat", font=("Arial", 8), fg="gray", cursor="hand2",
                  command=self.toggle_others).grid(row=row, column=0, columnspan=2, sticky="w", padx=2)
        row += 1

        if self.show_others:
            for p in self.task_order:
                if p != current:
                    self._make_task_row(p, row)
                    row += 1

    def _make_task_row(self, plat, row, big=False):
        done = self.done_var(plat).get()
        font = ("Arial", 10, "bold") if big else ("Arial", 9)
        lbl = tk.Label(self.check_frame, text=self.task_label_text(plat), font=font,
                       fg="#95a5a6" if done else "#2c3e50")
        lbl.grid(row=row, column=0, sticky="w", padx=5, pady=4 if big else 2)
        lbl.bind('<Double-1>', lambda e, p=plat: self.show_last_checkin(e, p))
        tk.Checkbutton(self.check_frame, text="", variable=self.done_var(plat),
                       command=lambda p=plat: self.handle_checkin(p)).grid(row=row, column=1, sticky="w")
        self.task_labels[plat] = lbl

    def toggle_others(self):
        self.show_others = not self.show_others
        self.render_checkin_panel()

    # --- 今日 / 明日計畫（各 4 格） ---
    def build_plan_area(self):
        for w in self.plan_area.winfo_children():
            w.destroy()
        self.plan_entries.clear()

        row = 0
        for day_type, title in (('today', '今日計畫'), ('tomorrow', '明日計畫')):
            if day_type == 'tomorrow':
                ttk.Separator(self.plan_area, orient='horizontal').grid(row=row, column=0, sticky='ew', pady=6)
                row += 1
            tk.Label(self.plan_area, text=title, font=("Arial", 9, "bold"), fg="#2c3e50").grid(row=row, column=0, pady=(0, 4))
            row += 1
            for slot in range(4):
                key = (day_type, slot)
                ent = tk.Entry(self.plan_area, font=("Arial", 8), width=16, bg="#e0e0e0", relief="flat")
                ent.grid(row=row, column=0, sticky="ew", pady=1, ipady=1)
                ent.bind("<FocusOut>", lambda e, k=key: self.save_plan_slot(k))
                ent.bind("<Return>", lambda e, k=key: self._on_plan_return(k))
                self.plan_entries[key] = ent
                row += 1

        self.load_plan_entries()

    def _on_plan_return(self, key):
        self.save_plan_slot(key)
        self.root.focus_set()   # 按 Enter 後離開輸入框

    def load_plan_entries(self):
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT day_type, slot, text FROM plan_slots")
        data = {(dt, s): (t or "") for dt, s, t in cursor.fetchall()}
        conn.close()
        for key, ent in self.plan_entries.items():
            ent.delete(0, 'end')
            ent.insert(0, data.get(key, ""))

    def save_plan_slot(self, key):
        ent = self.plan_entries.get(key)
        if not ent:
            return
        text = ent.get().strip()
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("INSERT OR REPLACE INTO plan_slots (day_type, slot, text) VALUES (?, ?, ?)",
                       (key[0], key[1], text))
        conn.commit()
        conn.close()

    # --- 時間軸機制（以早上 6 點為一天的開始） ---
    def logical_today(self):
        """6 點前都算前一天：把現在往回推 6 小時再取日期"""
        return (datetime.now() - timedelta(hours=self.DAY_START_HOUR)).strftime('%Y-%m-%d')

    def _day_idx(self, h):
        """小時在『一天』裡的順序：6點=0、22點=16、23點=17、0點=18 … 5點=23"""
        return (h - self.DAY_START_HOUR) % 24

    def shift_timeline_if_needed(self):
        """到了早上 6 點：明日時程/計畫 → 今日，舊的今日清掉"""
        day = self.logical_today()
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT value FROM app_config WHERE key='timeline_shift_date'")
        row = cursor.fetchone()
        last_shift = row[0] if row else '2000-01-01'
        shifted = False
        if last_shift != day:
            cursor.execute("DELETE FROM hourly_schedule WHERE day_type='today'")
            cursor.execute("UPDATE hourly_schedule SET day_type='today' WHERE day_type='tomorrow'")
            cursor.execute("DELETE FROM plan_slots WHERE day_type='today'")
            cursor.execute("UPDATE plan_slots SET day_type='today' WHERE day_type='tomorrow'")
            cursor.execute("INSERT OR REPLACE INTO app_config (key, value) VALUES ('timeline_shift_date', ?)", (day,))
            conn.commit()
            shifted = True
        conn.close()
        if shifted and self.plan_entries:
            self.load_plan_entries()
        return shifted

    def get_extra_hours(self):
        """撈出這個邏輯日手動加入、而且還沒過去的深夜時段"""
        day = self.logical_today()
        cur_idx = self._day_idx(datetime.now().hour)
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM extra_hours WHERE date<>?", (day,))   # 順手清掉舊日期
        cursor.execute("SELECT hour FROM extra_hours WHERE date=?", (day,))
        hours = {r[0] for r in cursor.fetchall() if self._day_idx(r[0]) >= cur_idx}
        conn.commit()
        conn.close()
        return hours

    def toggle_extra_hour(self, hour, var):
        day = self.logical_today()
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        if var.get():
            cursor.execute("INSERT OR IGNORE INTO extra_hours (date, hour) VALUES (?, ?)", (day, hour))
        else:
            cursor.execute("DELETE FROM extra_hours WHERE date=? AND hour=?", (day, hour))
        conn.commit()
        conn.close()
        self.render_hourly_timeline()

    def show_extra_hours_menu(self, btn):
        cur_idx = self._day_idx(datetime.now().hour)
        # 候選 = 深夜時段中還沒過去的
        candidates = [h for h in self.NIGHT_HOURS if self._day_idx(h) >= cur_idx]
        shown = self.get_extra_hours()

        menu = tk.Menu(self.root, tearoff=0)
        self._extra_vars = {}   # 存起來，避免 BooleanVar 被回收導致勾勾消失
        if not candidates:
            menu.add_command(label="今晚沒有可加入的時段", state="disabled")
        for h in candidates:
            var = tk.BooleanVar(value=(h in shown))
            self._extra_vars[h] = var
            menu.add_checkbutton(label=f"{h:02d}:00", variable=var,
                                 command=lambda h=h, v=var: self.toggle_extra_hour(h, v))
        menu.tk_popup(btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height())

    def poll_timeline_update(self):
        now_h = datetime.now().hour
        if self.last_rendered_hour != now_h:
            self.render_hourly_timeline()
        self.root.after(30000, self.poll_timeline_update)

    def render_hourly_timeline(self):
        self.shift_timeline_if_needed()   # 畫之前先確認要不要換日

        for widget in self.hours_area.winfo_children():
            widget.destroy()
        self.timeline_labels.clear()

        cur_h = datetime.now().hour
        self.last_rendered_hour = cur_h
        self.cur_idx = self._day_idx(cur_h)
        self.editable_hours = {cur_h, (cur_h + 1) % 24}

        # 今日：預設 6~22 加上勾選的深夜時段，只留還沒過去的，再依「一天中的順序」排序
        pool = set(range(self.DAY_START_HOUR, self.DAY_LAST_DEFAULT + 1)) | self.get_extra_hours()
        today_hours = sorted((h for h in pool if self._day_idx(h) >= self.cur_idx), key=self._day_idx)
        # 明日：6~22（預覽用）
        tomorrow_hours = list(range(self.DAY_START_HOUR, self.DAY_LAST_DEFAULT + 1))

        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT day_type, hour, merge_id, text FROM hourly_schedule")
        sched = {'today': {}, 'tomorrow': {}}
        for dt, h, mid, txt in cursor.fetchall():
            if dt in sched:
                sched[dt][h] = (mid if mid is not None else h, txt or "")
        conn.close()

        # 左下角小按鈕：一定要比 canvas 先 pack，才會固定在底部
        bar = tk.Frame(self.hours_area)
        bar.pack(side=tk.BOTTOM, fill="x")
        btn_more = tk.Button(bar, text="＋時段", font=("Arial", 7), relief="flat",
                             fg="gray", cursor="hand2", padx=1, pady=0)
        btn_more.config(command=lambda: self.show_extra_hours_menu(btn_more))
        btn_more.pack(side=tk.LEFT)

        canvas = tk.Canvas(self.hours_area, highlightthickness=0, height=190)
        scrollbar = ttk.Scrollbar(self.hours_area, orient="vertical", command=canvas.yview)
        scrollable_frame = tk.Frame(canvas)

        def _on_frame_configure(e):
            canvas.configure(scrollregion=canvas.bbox("all"))

        scrollable_frame.bind("<Configure>", _on_frame_configure)
        canvas_window = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")

        def _on_canvas_configure(e):
            canvas.itemconfig(canvas_window, width=e.width)

        canvas.bind("<Configure>", _on_canvas_configure)
        canvas.configure(yscrollcommand=scrollbar.set)

        def _on_mousewheel(event):
            if getattr(event, 'delta', 0) != 0:
                direction = -1 if event.delta > 0 else 1
                canvas.yview_scroll(direction, "units")
            elif getattr(event, 'num', 0) in (4, 5):
                direction = -1 if event.num == 4 else 1
                canvas.yview_scroll(direction, "units")

        def _bind_mouse(event):
            canvas.bind_all("<MouseWheel>", _on_mousewheel)
            canvas.bind_all("<Button-4>", _on_mousewheel)
            canvas.bind_all("<Button-5>", _on_mousewheel)

        def _unbind_mouse(event):
            canvas.unbind_all("<MouseWheel>")
            canvas.unbind_all("<Button-4>")
            canvas.unbind_all("<Button-5>")

        canvas.bind("<Enter>", _bind_mouse)
        canvas.bind("<Leave>", _unbind_mouse)

        canvas.pack(side=tk.LEFT, fill="both", expand=True)
        scrollbar.pack(side=tk.RIGHT, fill="y")

        scrollable_frame.columnconfigure(1, weight=1)
        self._build_today_col(scrollable_frame, today_hours, sched['today'],
                              tomorrow_hours, sched['tomorrow'])

    def _group_hours(self, hours, sched_data):
        """把 merge_id 相同、而且時間連續的小時合成一組（23→0 也算連續）"""
        groups = []
        prev_h = None
        for h in hours:
            mid, txt = sched_data.get(h, (h, ""))
            if groups and groups[-1][0] == mid and prev_h is not None and h == (prev_h + 1) % 24:
                groups[-1][1].append((h, txt))
            else:
                groups.append((mid, [(h, txt)]))
            prev_h = h
        return groups

    def _render_groups(self, parent, day_type, groups, row_idx, offset):
        """offset：今日 = 0，明日 = 24（明日 6 點 = 第 24 個小時）"""
        for mid, grp in groups:
            grp_hours = [h for h, _ in grp]
            h_start, h_end = grp_hours[0], grp_hours[-1]
            txt = grp[0][1]
            # 只有「當前兩小時」可以編輯（凌晨 5 點時，明日 6 點也算）
            editable = any((offset + self._day_idx(h)) in (self.cur_idx, self.cur_idx + 1) for h in grp_hours)

            label_str = f"{h_start:02d}:00" if h_start == h_end else f"{h_start:02d}~{(h_end + 1) % 24:02d}"

            time_lbl = tk.Label(parent, text=label_str, font=("Arial", 8), width=6, anchor="e", padx=2,
                                fg="#2c3e50" if editable else "#bdc3c7")
            time_lbl.grid(row=row_idx, column=0, sticky="ns", pady=1)

            content_lbl = tk.Label(parent, text=txt, font=("Arial", 8),
                                   bg="#e0e0e0" if editable else "#f4f4f4",
                                   fg="#2c3e50" if editable else "#bdc3c7",
                                   relief="solid", borderwidth=0, anchor="w", padx=3, height=1, width=14,
                                   cursor="hand2" if editable else "")
            content_lbl.grid(row=row_idx, column=1, sticky="w", pady=1, padx=(0, 4))

            if editable:
                content_lbl.bind("<Button-1>", lambda e, d=day_type, m=mid, l=content_lbl, p=parent, r=row_idx:
                                 self.start_edit_cell(e, d, m, l, p, r, 1))

            self.timeline_labels[(day_type, mid)] = content_lbl
            row_idx += 1
        return row_idx

    def _build_today_col(self, parent, today_hours, today_sched, tomorrow_hours, tomorrow_sched):
        tk.Label(parent, text="今日剩餘", font=("Arial", 9, "bold"), fg="#2c3e50").grid(row=0, column=0, columnspan=2, pady=(0, 4))
        row_idx = 1

        if today_hours:
            row_idx = self._render_groups(parent, 'today', self._group_hours(today_hours, today_sched), row_idx, 0)
        else:
            tk.Label(parent, text="今日時段已過完", font=("Arial", 8), fg="gray").grid(row=row_idx, column=0, columnspan=2)
            row_idx += 1

        tk.Label(parent, text="── 明日 ──", font=("Arial", 8, "bold"), fg="#2980b9").grid(row=row_idx, column=0, columnspan=2, pady=(6, 2))
        row_idx += 1
        self._render_groups(parent, 'tomorrow', self._group_hours(tomorrow_hours, tomorrow_sched), row_idx, 24)

    def start_edit_cell(self, event, day_type, merge_id, label_widget, parent, row, col):
        current_text = label_widget.cget("text")
        label_widget.grid_remove()

        entry = tk.Entry(parent, font=("Arial", 8), width=14, bg="#ffffff")
        entry.insert(0, current_text)
        entry.grid(row=row, column=col, sticky="w", pady=1, padx=(0, 4))
        entry.focus_set()

        finished = False

        def _finish_edit(e=None):
            nonlocal finished
            if finished:   # Enter 和 FocusOut 可能都觸發，只存一次
                return
            finished = True
            val = entry.get().strip()
            entry.destroy()
            label_widget.config(text=val)
            label_widget.grid()
            
            conn = sqlite3.connect(DB_FILE)
            cursor = conn.cursor()
            cursor.execute("SELECT hour FROM hourly_schedule WHERE day_type=? AND merge_id=?", (day_type, merge_id))
            rows = cursor.fetchall()

            if rows:
                cursor.execute("UPDATE hourly_schedule SET text=? WHERE day_type=? AND merge_id=?", (val, day_type, merge_id))
            else:
                cursor.execute('''INSERT INTO hourly_schedule (day_type, hour, merge_id, text)
                                  VALUES (?, ?, ?, ?)
                                  ON CONFLICT(day_type, hour) DO UPDATE SET text=excluded.text, merge_id=excluded.merge_id''',
                               (day_type, merge_id, merge_id, val))
                
            conn.commit()
            conn.close()

        entry.bind("<FocusOut>", _finish_edit)
        entry.bind("<Return>", _finish_edit)

    # --- 輔助選單/分類管理 ---
    def load_other_categories(self):
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM other_categories")
        cats = [r[0] for r in cursor.fetchall()]
        conn.close()
        self.combo_other['values'] = cats

    def delete_other_category(self):
        cat = self.combo_other.get().strip()
        if not cat: return
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM other_categories WHERE name=?", (cat,))
        conn.commit()
        conn.close()
        self.combo_other.set('')
        self.load_other_categories()

    def load_subjects(self):
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM subjects")
        subs = [r[0] for r in cursor.fetchall()]
        conn.close()
        self.combo_subject['values'] = subs

    def delete_subject_from_menu(self):
        subj = self.combo_subject.get().strip()
        if not subj: return
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM subjects WHERE name=?", (subj,))
        conn.commit()
        conn.close()
        self.combo_subject.set('')
        self.load_subjects()

    # --- 賽事行事曆 ---
    def build_tab_calendar(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="既定行事曆")

        self.input_frame = tk.Frame(tab)
        self.input_frame.pack(fill="x", padx=2, pady=0)
        
        tk.Label(self.input_frame, text="賽事:", font=("Arial", 8)).grid(row=0, column=0, sticky="e")
        self.entry_type = ttk.Combobox(self.input_frame, values=["CF", "LC", "CPE", "Other"], width=4, state="readonly")
        self.entry_type.grid(row=0, column=1, padx=2, pady=2)
        self.entry_type.set("CF")
        
        tk.Label(self.input_frame, text="日期(MMDD):", font=("Arial", 8)).grid(row=0, column=2, sticky="e")
        self.entry_date = tk.Entry(self.input_frame, width=5)
        self.entry_date.grid(row=0, column=3, padx=2)
        
        tk.Label(self.input_frame, text="時間(HHMM):", font=("Arial", 8)).grid(row=0, column=4, sticky="e")
        self.entry_time = tk.Entry(self.input_frame, width=5)
        self.entry_time.grid(row=0, column=5, padx=2)
        
        self.lbl_div_type = tk.Label(self.input_frame, text="Div:", font=("Arial", 8))
        self.entry_div = tk.Entry(self.input_frame, width=6)
        
        self.combo_lc_type = ttk.Combobox(self.input_frame, values=["Weekly", "Biweekly"], width=6, state="readonly")
        self.combo_lc_type.set("Weekly")
        
        self.lbl_other = tk.Label(self.input_frame, text="自訂:", font=("Arial", 8))
        self.combo_other = ttk.Combobox(self.input_frame, width=8)
        self.btn_del_other = tk.Button(self.input_frame, text="x", command=self.delete_other_category, fg="red", relief="flat", font=("Arial", 8, "bold"))
        self.load_other_categories()

        self.lbl_cnum = tk.Label(self.input_frame, text="編號(4碼):", font=("Arial", 8))
        self.entry_cnum = tk.Entry(self.input_frame, width=5)

        self.entry_type.bind("<<ComboboxSelected>>", self.on_type_change)
        
        self.lbl_div_type.grid(row=1, column=0, sticky="e")
        self.entry_div.grid(row=1, column=1, padx=2, pady=2)
        self.lbl_cnum.grid(row=1, column=2, sticky="e")
        self.entry_cnum.grid(row=1, column=3, padx=2)

        # ★ 新增：是否一併新增到猛的赤榜勾選框
        self.add_to_redlist_var = tk.BooleanVar(value=False)
        tk.Checkbutton(self.input_frame, text="同步赤榜", variable=self.add_to_redlist_var,
                       font=("Arial", 8), fg="#c0392b").grid(row=0, column=6, padx=2, sticky="w")

        tk.Button(self.input_frame, text="新增", command=self.add_contest, bg="#3498db", fg="white", height=1).grid(row=1, column=4, columnspan=3, padx=5, sticky="we")

        nav_frame = tk.Frame(tab)
        nav_frame.pack(fill="x", pady=0)
        tk.Button(nav_frame, text="◀", command=lambda: self.change_week(-1)).pack(side=tk.LEFT, padx=10)
        self.lbl_week = tk.Label(nav_frame, text="本週", font=("Arial", 9, "bold"), cursor="hand2")
        self.lbl_week.pack(side=tk.LEFT, expand=True)
        self.lbl_week.bind("<Button-1>", self.reset_week_view)
        tk.Button(nav_frame, text="▶", command=lambda: self.change_week(1)).pack(side=tk.RIGHT, padx=10)

        paned_window = ttk.PanedWindow(tab, orient=tk.VERTICAL)
        paned_window.pack(fill="both", expand=True, padx=5, pady=2)

        canvas_frame = tk.Frame(paned_window)
        
        self.canvas_scrollbar = ttk.Scrollbar(canvas_frame, orient="vertical")
        self.canvas_scrollbar.pack(side=tk.RIGHT, fill="y")
        self.canvas = tk.Canvas(canvas_frame, height=90, bg="#1e1e1e", highlightthickness=0, yscrollcommand=self.canvas_scrollbar.set)
        self.canvas.pack(side=tk.LEFT, fill="both", expand=True)
        self.canvas_scrollbar.config(command=self.canvas.yview)

        def _on_mousewheel(event):
            first, last = self.canvas.yview()
            if first <= 0 and last >= 1:   # 內容沒超出畫面，不用捲
                return
            if getattr(event, 'delta', 0) != 0:
                direction = -1 if event.delta > 0 else 1
                self.canvas.yview_scroll(direction, "units")
            elif getattr(event, 'num', 0) in (4, 5):
                direction = -1 if event.num == 4 else 1
                self.canvas.yview_scroll(direction, "units")

        def _bind_mouse(event):
            self.canvas.bind_all("<MouseWheel>", _on_mousewheel)
            self.canvas.bind_all("<Button-4>", _on_mousewheel)
            self.canvas.bind_all("<Button-5>", _on_mousewheel)

        def _unbind_mouse(event):
            self.canvas.unbind_all("<MouseWheel>")
            self.canvas.unbind_all("<Button-4>")
            self.canvas.unbind_all("<Button-5>")

        self.canvas.bind("<Enter>", _bind_mouse)
        self.canvas.bind("<Leave>", _unbind_mouse)
        self.canvas.bind("<Configure>", lambda e: self._fit_scrollregion(self.canvas))
        
        paned_window.add(canvas_frame, weight=3)

        del_frame = tk.Frame(paned_window)

        contest_cols = ('ID', '日期', '時間', '賽事', '編號', '分類')
        contest_disp = ('日期', '時間', '賽事', '編號', '分類')
        self.tree_contests = ttk.Treeview(del_frame, columns=contest_cols, displaycolumns=contest_disp, show='headings', height=2)

        c_widths = {'日期': 50, '時間': 50, '賽事': 45, '編號': 55, '分類': 100}
        for c in contest_disp:
            self.tree_contests.heading(c, text=c)
            self.tree_contests.column(c, width=c_widths.get(c, 50), anchor='center' if c != '分類' else 'w')

        c_scroll = ttk.Scrollbar(del_frame, orient="vertical", command=self.tree_contests.yview)
        self.tree_contests.configure(yscrollcommand=c_scroll.set)

        self.tree_contests.pack(side=tk.LEFT, fill="both", expand=True)
        c_scroll.pack(side=tk.LEFT, fill="y")
        self.show_expired = tk.BooleanVar(value=False)    # 預設不顯示過期
        side = tk.Frame(del_frame)
        side.pack(side=tk.RIGHT, fill='y', padx=3)
        tk.Button(side, text="刪除", command=self.delete_contest, bg="#e74c3c",
                  fg="white", width=4).pack(fill='both', expand=True)
        tk.Checkbutton(side, text="過期", variable=self.show_expired,
                       font=("Arial", 7), command=self.draw_calendar).pack()

        self.tree_contests.bind('<Double-1>', self.on_contest_tree_double_click)

        paned_window.add(del_frame, weight=1)

        self.draw_calendar()

    def on_contest_tree_double_click(self, event):
        region = self.tree_contests.identify_region(event.x, event.y)
        if region != "cell":
            return
            
        row_id = self.tree_contests.identify_row(event.y)
        col_id = self.tree_contests.identify_column(event.x)
        if not row_id or not col_id:
            return

        col_idx = int(col_id.replace('#', '')) - 1
        disp_cols = ('日期', '時間', '賽事', '編號', '分類')
        if col_idx >= len(disp_cols):
            return
        field_name = disp_cols[col_idx]

        item_vals = self.tree_contests.item(row_id, 'values')
        if not item_vals:
            return

        cid = item_vals[0]
        cur_val = item_vals[col_idx + 1]

        x, y, w, h = self.tree_contests.bbox(row_id, col_id)

        if field_name == "賽事":
            edit_widget = ttk.Combobox(self.tree_contests, values=["CF", "LC", "CPE", "Other"], state="readonly", font=("Arial", 8))
            edit_widget.set(cur_val)
        else:
            edit_widget = tk.Entry(self.tree_contests, font=("Arial", 8))
            edit_widget.insert(0, cur_val)

        edit_widget.place(x=x, y=y, width=w, height=h)
        edit_widget.focus_set()

        def _save_contest_cell(e=None):
            new_val = edit_widget.get().strip()
            edit_widget.destroy()

            if new_val == cur_val:
                return

            conn = sqlite3.connect(DB_FILE)
            cursor = conn.cursor()

            if field_name == '日期':
                old = cursor.execute("SELECT date FROM contests WHERE id=?", (cid,)).fetchone()
                cdate = self._parse_date_input(new_val, old[0] if old else None)
                if not cdate:
                    messagebox.showerror("錯誤", "日期格式錯誤 (請輸入 MMDD，例: 0718)")
                    conn.close()
                    return
                cursor.execute("UPDATE contests SET date=? WHERE id=?", (cdate, cid))
                iso_due = self._tw_date_to_iso(cdate)
                if iso_due:
                    cursor.execute("UPDATE red_list SET due_date=? WHERE contest_id=?", (iso_due, cid))
            elif field_name == '時間':
                ctime = self._parse_time_input(new_val)
                if not ctime:
                    messagebox.showerror("錯誤", "時間格式錯誤 (請輸入 HHMM，例: 2235)")
                    conn.close()
                    return
                cursor.execute("UPDATE contests SET time=? WHERE id=?", (ctime, cid))
            elif field_name == '賽事':
                cursor.execute("UPDATE contests SET type=? WHERE id=?", (new_val, cid))
            elif field_name == '編號':
                cursor.execute("UPDATE contests SET c_num=? WHERE id=?", (new_val, cid))
            elif field_name == '分類':
                cursor.execute("UPDATE contests SET div=? WHERE id=?", (new_val, cid))
                cursor.execute("SELECT type FROM contests WHERE id=?", (cid,))
                ctype_row = cursor.fetchone()
                if ctype_row and ctype_row[0] == "Other" and new_val:
                    cursor.execute("INSERT OR IGNORE INTO other_categories (name) VALUES (?)", (new_val,))
                    self.load_other_categories()

            conn.commit()
            conn.close()
            self.draw_calendar()
            self.draw_study_calendar()      # ★v16：每日安排頁也有畫既定事項，要一起更新
            self.refresh_stats()
            if hasattr(self, 'red_chip_frame'):
                self.render_red_chips()
                self.render_red_grid()

        edit_widget.bind("<Return>", _save_contest_cell)
        edit_widget.bind("<FocusOut>", _save_contest_cell)
        if field_name == "賽事":
            edit_widget.bind("<<ComboboxSelected>>", _save_contest_cell)

    def on_type_change(self, event=None):
        self.lbl_div_type.grid_remove()
        self.entry_div.grid_remove()
        self.combo_lc_type.grid_remove()
        self.lbl_other.grid_remove()
        self.combo_other.grid_remove()
        self.btn_del_other.grid_remove()
        self.lbl_cnum.grid_remove()
        self.entry_cnum.grid_remove()
        self.entry_time.config(state="normal") 
        ctype = self.entry_type.get()
        
        if ctype == "LC":
            self.lbl_div_type.config(text="類型:")
            self.lbl_div_type.grid(row=1, column=0, sticky="e")
            self.combo_lc_type.grid(row=1, column=1, padx=2, pady=2)
            self.lbl_cnum.config(text="編號(4碼):")
            self.lbl_cnum.grid(row=1, column=2, sticky="e")
            self.entry_cnum.config(state="normal")
            self.entry_cnum.grid(row=1, column=3, padx=2)
        elif ctype == "Other":
            self.lbl_other.grid(row=1, column=0, sticky="e")
            self.combo_other.grid(row=1, column=1, padx=2, pady=2)
            self.btn_del_other.grid(row=1, column=2, sticky="w")
        elif ctype == "CPE":
            self.entry_time.delete(0, 'end')
            self.entry_time.config(state="disabled") 
            self.lbl_cnum.config(text="民國年:")
            self.lbl_cnum.grid(row=1, column=0, sticky="e")
            self.entry_cnum.config(state="normal")
            self.entry_cnum.grid(row=1, column=1, padx=2, pady=2)
        else:
            self.lbl_div_type.config(text="Div:")
            self.lbl_div_type.grid(row=1, column=0, sticky="e")
            self.entry_div.grid(row=1, column=1, padx=2, pady=2)
            self.lbl_cnum.config(text="編號(4碼):")
            self.lbl_cnum.grid(row=1, column=2, sticky="e")
            self.entry_cnum.config(state="normal")
            self.entry_cnum.grid(row=1, column=3, padx=2)

    def _open_sync_redlist_dialog(self, default_name, default_due_iso, contest_id):
        """勾選同步赤榜後，彈出編輯視窗設定名稱、到期日、技能提升、價值感與目標天數"""
        win = tk.Toplevel(self.root)
        win.title("同步新增至猛的赤榜")
        win.attributes("-topmost", True)
        win.resizable(False, False)
        win.geometry(f"310x295+{self.root.winfo_x() + 40}+{self.root.winfo_y() + 60}")
        frm = tk.Frame(win, padx=14, pady=12)
        frm.pack(fill="both", expand=True)

        tk.Label(frm, text="編輯赤榜項目資料", font=("Arial", 10, "bold"), fg="#e74c3c").grid(
            row=0, column=0, columnspan=2, pady=(0, 8))

        tk.Label(frm, text="項目名稱：", font=("Arial", 9)).grid(row=1, column=0, sticky="e", pady=3)
        e_name = tk.Entry(frm, width=16)
        e_name.insert(0, default_name)
        e_name.grid(row=1, column=1, sticky="w", pady=3)

        tk.Label(frm, text="到期日(MMDD)：", font=("Arial", 9)).grid(row=2, column=0, sticky="e", pady=3)
        e_due = tk.Entry(frm, width=8)
        if default_due_iso:
            try:
                dd = datetime.strptime(default_due_iso, "%Y-%m-%d").date()
                e_due.insert(0, f"{dd.month:02d}{dd.day:02d}")
            except Exception:
                pass
        e_due.grid(row=2, column=1, sticky="w", pady=3)

        tk.Label(frm, text="技能提升(1-10)：", font=("Arial", 9)).grid(row=3, column=0, sticky="e", pady=3)
        sp_skill = tk.Spinbox(frm, from_=0, to=10, width=5)
        sp_skill.delete(0, 'end'); sp_skill.insert(0, "0")
        sp_skill.grid(row=3, column=1, sticky="w", pady=3)

        tk.Label(frm, text="價值感(1-5)：", font=("Arial", 9)).grid(row=4, column=0, sticky="e", pady=3)
        sp_value = tk.Spinbox(frm, from_=0, to=5, width=5)
        sp_value.delete(0, 'end'); sp_value.insert(0, "0")
        sp_value.grid(row=4, column=1, sticky="w", pady=3)

        tk.Label(frm, text="目標打卡天數：", font=("Arial", 9)).grid(row=5, column=0, sticky="e", pady=3)
        sp_target = tk.Spinbox(frm, from_=0, to=365, width=5)
        sp_target.delete(0, 'end'); sp_target.insert(0, "0")
        sp_target.grid(row=5, column=1, sticky="w", pady=3)

        def confirm():
            nm = e_name.get().strip()
            if not nm:
                messagebox.showerror("錯誤", "項目名稱不可為空", parent=win)
                return
            raw = e_due.get().strip()
            due = ""
            if raw:
                if len(raw) != 4 or not raw.isdigit():
                    messagebox.showerror("錯誤", "到期日格式 MMDD，例 1225", parent=win)
                    return
                mon, day = int(raw[:2]), int(raw[2:])
                try:
                    today = datetime.now().date()
                    d = datetime(today.year, mon, day).date()
                    if d < today:
                        d = datetime(today.year + 1, mon, day).date()
                    due = d.strftime("%Y-%m-%d")
                except ValueError:
                    messagebox.showerror("錯誤", "沒有這個日期", parent=win)
                    return
            try:
                skill = max(0, min(10, int(sp_skill.get() or 0)))
            except ValueError:
                skill = 0
            try:
                value = max(0, min(5, int(sp_value.get() or 0)))
            except ValueError:
                value = 0
            try:
                target_days = max(0, int(sp_target.get() or 0))
            except ValueError:
                target_days = 0

            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute("SELECT MIN(sort_order) FROM red_list")
            mn = cur.fetchone()[0]
            new_order = (mn - 1) if mn is not None else 0
            cur.execute("SELECT COUNT(*) FROM red_list")
            idx = cur.fetchone()[0]
            color = self.red_palette[idx % len(self.red_palette)]
            cur.execute(
                "INSERT INTO red_list (dream, difficulty, time_cost, status, sort_order, due_date, color, skill_level, value_level, contest_id, target_days, checkin_count) "
                "VALUES (?, '', '', 0, ?, ?, ?, ?, ?, ?, ?, 0)",
                (nm, new_order, due, color, skill, value, contest_id, target_days)
            )
            conn.commit()
            conn.close()
            win.destroy()
            if hasattr(self, 'red_chip_frame'):
                self.render_red_chips()
                self.render_red_grid()

        btns = tk.Frame(frm)
        btns.grid(row=6, column=0, columnspan=2, pady=12)
        tk.Button(btns, text="確認加入", command=confirm, bg="#e74c3c", fg="white", width=8).pack(side=tk.LEFT, padx=4)
        tk.Button(btns, text="略過", command=win.destroy, width=6).pack(side=tk.LEFT, padx=4)

        win.transient(self.root)
        win.grab_set()
        e_name.focus_set()

    def add_contest(self):
        ctype = self.entry_type.get()
        raw_date = self.entry_date.get()
        raw_time = self.entry_time.get()
        cdiv = ""
        cnum = ""
        
        if ctype == "LC":
            cdiv = self.combo_lc_type.get()
            cnum = self.entry_cnum.get().strip()
        elif ctype == "Other":
            cdiv = self.combo_other.get().strip()
        elif ctype == "CF":
            cdiv = self.entry_div.get().strip()
            cnum = self.entry_cnum.get().strip()
        elif ctype == "CPE":
            cnum = self.entry_cnum.get().strip()
            raw_time = "0000"
            
        if ctype not in ["Other", "CPE"]:
            if len(raw_date) != 4 or not raw_date.isdigit() or len(raw_time) != 4 or not raw_time.isdigit():
                messagebox.showerror("錯誤", "格式錯誤，請輸入 4 碼 (例: 0718)")
                return
        elif ctype == "CPE":
            if len(raw_date) != 4 or not raw_date.isdigit():
                messagebox.showerror("錯誤", "日期格式錯誤 (例: 0718)")
                return
        else:
            if len(raw_date) != 4 or not raw_date.isdigit():
                messagebox.showerror("錯誤", "日期格式錯誤 (例: 0718)")
                return

        cdate = self._parse_date_input(raw_date)
        if not cdate:
            messagebox.showerror("錯誤", "沒有這個日期")
            return
        ctime = self._parse_time_input(raw_time)
        if not ctime:
            messagebox.showerror("錯誤", "時間請留空或輸入 4 碼 (例: 2235)")
            return
        
        if ctype == "CF" and cdiv:
            if not cdiv.lower().startswith("div"):
                cdiv = f"Div {cdiv}"
        
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        
        if ctype == "Other" and cdiv:
            cursor.execute("INSERT OR IGNORE INTO other_categories (name) VALUES (?)", (cdiv,))
            self.load_other_categories()

        cursor.execute('''INSERT INTO contests 
                          (type, date, time, div, solved, upsolved, probs, up_done, c_num) 
                          VALUES (?, ?, ?, ?, '', '', '', '', ?)''', 
                       (ctype, cdate, ctime, cdiv, cnum))
        new_cid = cursor.lastrowid
        conn.commit()
        conn.close()

        sync_red = self.add_to_redlist_var.get()
        
        self.entry_date.delete(0, 'end')
        self.entry_time.delete(0, 'end')
        if ctype != "Other":
            self.entry_cnum.delete(0, 'end')
            
        self.draw_calendar()
        self.draw_study_calendar()
        self.refresh_stats()

        if sync_red:
            default_name = self._contest_display_name(ctype, cdiv, cnum)
            default_due_iso = self._tw_date_to_iso(cdate)
            self._open_sync_redlist_dialog(default_name, default_due_iso, new_cid)

    def delete_contest(self):
        selected = self.tree_contests.selection()
        if not selected: return
        item_vals = self.tree_contests.item(selected[0], 'values')
        if not item_vals: return
        cid = item_vals[0]
        
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM contests WHERE id=?", (cid,))
        cursor.execute("DELETE FROM red_item_checkins WHERE item_id IN (SELECT id FROM red_list WHERE contest_id=?)", (cid,))
        cursor.execute("DELETE FROM red_list WHERE contest_id=?", (cid,))
        conn.commit()
        conn.close()
        self.draw_calendar()
        self.draw_study_calendar()
        self.refresh_stats()
        if hasattr(self, 'red_chip_frame'):
            self.render_red_chips()
            self.render_red_grid()

    # ★v11：多一個 use_done 參數（預設 False）
    def _draw_contest_box(self, canvas, c, x_center, col_width, y_offset, use_done=False):
        c_type = c[1]
        c_div = c[4] or ""
        c_num = c[9] if len(c) > 9 else ""

        if c_type == "LC":
            text_disp, box_col = f"LC {c_num}\n{c_div}", "#e67e22"
        elif c_type == "Other":
            text_disp, box_col = f"{c_div[:8]}", "#9b59b6"
        elif c_type == "CPE":
            text_disp, box_col = f"CPE {c_num}", "#27ae60"
        else:
            text_disp, box_col = f"CF {c_num}\n{c_div}", "#3498db"

        tags = ()
        if use_done:
            if len(c) > 10 and c[10] == 1:
                box_col = "#7f8fa6"                      # 跟課業完成的灰色一樣
            tags = ("contest_item", f"cid_{c[0]}")      # c[0] 是這場比賽的 id

        canvas.create_rectangle(x_center - col_width/2 + 2, y_offset,
                                x_center + col_width/2 - 2, y_offset + 25,
                                fill="#2f3542", outline=box_col, tags=tags)
        canvas.create_text(x_center, y_offset + 12, text=text_disp,
                           fill=box_col, font=("Arial", 6), tags=tags)
        return y_offset + 28          # 告訴呼叫的人：下一個方塊要從哪裡開始畫

    def _fit_scrollregion(self, canvas):
        """讓捲動範圍至少跟畫面一樣高，內容不夠高時就固定在最上面"""
        bbox = canvas.bbox("all")
        visible_h = max(canvas.winfo_height(), 1)
        content_h = (bbox[3] + 10) if bbox else 0
        width = bbox[2] if bbox else canvas.winfo_width()
        canvas.config(scrollregion=(0, 0, width, max(visible_h, content_h)))
        if content_h <= visible_h:
            canvas.yview_moveto(0)

    def draw_calendar(self):
        self.canvas.delete("all")
        for r in self.tree_contests.get_children():
            self.tree_contests.delete(r)
        
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM contests ORDER BY date DESC, time DESC")
        contests = cursor.fetchall()
        conn.close()
        
        today = datetime.now().date()
        idx = (today.weekday() + 1) % 7
        sunday = today - timedelta(days=idx)
        start_date = sunday + timedelta(weeks=self.week_offset)
        
        if self.week_offset == 0:
            self.lbl_week.config(text="本週", fg="#f39c12") 
        else:
            mid_week = start_date + timedelta(days=3)
            self.lbl_week.config(text=f"{mid_week.month} 月", fg="#3498db")
        
        days_zh = ["日", "一", "二", "三", "四", "五", "六"]
        col_width = 350 / 7  
        
        # ===== 上半部：畫一週 7 天的日曆 =====
        for i in range(7):
            d = start_date + timedelta(days=i)
            x_center = i * col_width + (col_width / 2) + 5
            is_today = (d == today)
            bg_color = "#ff4757" if is_today else "#1e1e1e"
            
            self.canvas.create_text(x_center, 8, text=days_zh[i], fill="#7f8fa6", font=("Arial", 8))
            if is_today:
                self.canvas.create_oval(x_center-12, 16, x_center+12, 40, fill=bg_color, outline="")
            self.canvas.create_text(x_center, 28, text=d.strftime("%d"), fill="white" if is_today else "gray", font=("Arial", 9, "bold"))
            
            day_str = f"{d.year - 1911}-{d.strftime('%m-%d')}"   # ★v16：連年份一起比，去年的才不會跑出來
            y_offset = 46
            for c in contests:
                if c[2] == day_str:
                    y_offset = self._draw_contest_box(self.canvas, c, x_center, col_width, y_offset)

        # ===== 下半部：清單（已經跳出 7 天的迴圈，只跑一次）=====
        today_tw = f"{today.year - 1911}-{today.strftime('%m-%d')}"
        for c in contests:
            expired = c[2] < today_tw
            if expired and not self.show_expired.get():
                continue                      # 沒勾「過期」→ 跳過這場
            cid = c[0]
            c_type = c[1]
            disp_date = c[2][-5:]
            ctime = c[3] or "00:00"
            c_div = c[4] or ""
            c_num = c[9] if len(c) > 9 else ""
            self.tree_contests.insert("", "end", values=(cid, disp_date, ctime, c_type, c_num, c_div),
                                      tags=('expired',) if expired else ())
        self.tree_contests.tag_configure('expired', foreground='#95a5a6')   # 過期的顯示成灰色
                
        self.canvas.yview_moveto(0)
        self._fit_scrollregion(self.canvas)

    def change_week(self, delta):
        self.week_offset += delta
        self.draw_calendar()
        
    def reset_week_view(self, event=None):
        if self.week_offset != 0:
            self.week_offset = 0
            self.draw_calendar()

    # --- 課業安排 ---
    def build_tab_study(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="每日安排")

        input_frame = tk.Frame(tab)
        input_frame.pack(fill="x", padx=2, pady=2)

        tk.Label(input_frame, text="科目:", font=("Arial", 8)).grid(row=0, column=0, sticky="e")
        self.combo_subject = ttk.Combobox(input_frame, width=9)
        self.combo_subject.grid(row=0, column=1, padx=2, pady=2)
        self.load_subjects()
        
        btn_del_subj = tk.Button(input_frame, text="x", command=self.delete_subject_from_menu, fg="red", relief="flat", font=("Arial", 8, "bold"))
        btn_del_subj.grid(row=0, column=2, padx=0)

        tk.Label(input_frame, text="日期(MMDD):", font=("Arial", 8)).grid(row=0, column=3, sticky="e")
        self.entry_s_date = tk.Entry(input_frame, width=5)
        self.entry_s_date.grid(row=0, column=4, padx=2)
        self.entry_s_date.insert(0, datetime.now().strftime("%m%d"))

        tk.Button(input_frame, text="新增", command=self.add_study_plan, bg="#3498db", fg="white", height=1).grid(row=0, column=5, rowspan=2, padx=5, sticky="nsew")

        tk.Label(input_frame, text="內容:", font=("Arial", 8)).grid(row=1, column=0, sticky="e")
        self.entry_s_content = tk.Entry(input_frame, width=12)
        self.entry_s_content.grid(row=1, column=1, columnspan=2, sticky="w", padx=2)

        tk.Label(input_frame, text="急迫性:", font=("Arial", 8)).grid(row=1, column=3, sticky="e")
        self.combo_urgency = ttk.Combobox(input_frame, values=["紅色緊急", "淺藍色不緊急", "可以放棄的白色"], width=13, state="readonly")
        self.combo_urgency.set("紅色緊急")
        self.combo_urgency.grid(row=1, column=4, padx=2)

        nav_frame = tk.Frame(tab)
        nav_frame.pack(fill="x", pady=0)
        tk.Button(nav_frame, text="◀", command=lambda: self.change_study_week(-1)).pack(side=tk.LEFT, padx=10)
        self.lbl_study_week = tk.Label(nav_frame, text="本週", font=("Arial", 9, "bold"), cursor="hand2")
        self.lbl_study_week.pack(side=tk.LEFT, expand=True)
        self.lbl_study_week.bind("<Button-1>", self.reset_study_week_view)
        tk.Button(nav_frame, text="▶", command=lambda: self.change_study_week(1)).pack(side=tk.RIGHT, padx=10)

        paned_window = ttk.PanedWindow(tab, orient=tk.VERTICAL)
        paned_window.pack(fill="both", expand=True, padx=5, pady=2)

        canvas_frame = tk.Frame(paned_window)
        self.study_canvas_scrollbar = ttk.Scrollbar(canvas_frame, orient="vertical")
        self.study_canvas_scrollbar.pack(side=tk.RIGHT, fill="y")
        self.study_canvas = tk.Canvas(canvas_frame, height=110, bg="#1e1e1e", highlightthickness=0, yscrollcommand=self.study_canvas_scrollbar.set)
        self.study_canvas.pack(side=tk.LEFT, fill="both", expand=True)
        self.study_canvas_scrollbar.config(command=self.study_canvas.yview)

        def _on_s_mousewheel(event):
            if getattr(event, 'delta', 0) != 0:
                direction = -1 if event.delta > 0 else 1
                self.study_canvas.yview_scroll(direction, "units")
            elif getattr(event, 'num', 0) in (4, 5):
                direction = -1 if event.num == 4 else 1
                self.study_canvas.yview_scroll(direction, "units")

        def _s_bind_mouse(event):
            self.study_canvas.bind_all("<MouseWheel>", _on_s_mousewheel)
            self.study_canvas.bind_all("<Button-4>", _on_s_mousewheel)
            self.study_canvas.bind_all("<Button-5>", _on_s_mousewheel)

        def _s_unbind_mouse(event):
            self.study_canvas.unbind_all("<MouseWheel>")
            self.study_canvas.unbind_all("<Button-4>")
            self.study_canvas.unbind_all("<Button-5>")

        self.study_canvas.bind("<Enter>", _s_bind_mouse)
        self.study_canvas.bind("<Leave>", _s_unbind_mouse)
        self.study_canvas.tag_bind("study_item", "<Double-1>", self.on_study_item_double_click)
        # ★v11：既定事項方塊也能雙擊切換灰色
        self.study_canvas.tag_bind("contest_item", "<Double-1>", self.on_study_contest_double_click)
        # ★v13：每日安排項目 —— 單擊完成（變灰）、雙擊直接刪除
        self.study_canvas.tag_bind("daily_item", "<Button-1>", self.on_daily_item_click)
        self.study_canvas.tag_bind("daily_item", "<Double-1>", self.on_daily_item_double)

        paned_window.add(canvas_frame, weight=1)

        tree_container = tk.Frame(paned_window)
        
        study_cols = ('ID', '日期', '科目', '內容', '急迫性')
        study_disp = ('日期', '科目', '內容', '急迫性')
        self.tree_study = ttk.Treeview(tree_container, columns=study_cols, displaycolumns=study_disp, show='headings', height=2)
        
        col_widths = {'日期': 55, '科目': 75, '內容': 160, '急迫性': 90}
        for c in study_disp:
            self.tree_study.heading(c, text=c)
            self.tree_study.column(c, width=col_widths.get(c, 70), anchor='center' if c in ('日期', '急迫性') else 'w')
            
        tree_scroll = ttk.Scrollbar(tree_container, orient="vertical", command=self.tree_study.yview)
        self.tree_study.configure(yscrollcommand=tree_scroll.set)
        
        self.tree_study.pack(side=tk.LEFT, fill="both", expand=True)
        tree_scroll.pack(side=tk.LEFT, fill="y")
        
        tk.Button(tree_container, text="刪除", command=self.delete_study_plan, bg="#e74c3c", fg="white", width=4).pack(side=tk.RIGHT, padx=3, fill='y')
        
        self.tree_study.bind('<Double-1>', self.on_study_tree_double_click)

        paned_window.add(tree_container, weight=1)
        self.draw_study_calendar()

    def on_study_tree_double_click(self, event):
        region = self.tree_study.identify_region(event.x, event.y)
        if region != "cell":
            return
            
        row_id = self.tree_study.identify_row(event.y)
        col_id = self.tree_study.identify_column(event.x)
        if not row_id or not col_id:
            return
            
        col_idx = int(col_id.replace('#', '')) - 1
        disp_cols = ('日期', '科目', '內容', '急迫性')
        if col_idx >= len(disp_cols):
            return
        field_name = disp_cols[col_idx]
        
        item_vals = self.tree_study.item(row_id, 'values')
        if not item_vals:
            return
            
        plan_id = item_vals[0]
        cur_val = item_vals[col_idx + 1]
        
        x, y, w, h = self.tree_study.bbox(row_id, col_id)
        
        if field_name == "急迫性":
            edit_widget = ttk.Combobox(self.tree_study, values=["紅色緊急", "淺藍色不緊急", "可以放棄的白色"], state="readonly", font=("Arial", 8))
            edit_widget.set(cur_val)
        else:
            edit_widget = tk.Entry(self.tree_study, font=("Arial", 8))
            edit_widget.insert(0, cur_val)
            
        edit_widget.place(x=x, y=y, width=w, height=h)
        edit_widget.focus_set()
        
        def _save_study_cell(e=None):
            new_val = edit_widget.get().strip()
            edit_widget.destroy()
            
            if not new_val or new_val == cur_val:
                return
                
            conn = sqlite3.connect(DB_FILE)
            cursor = conn.cursor()
            
            if field_name == '日期':
                old = cursor.execute("SELECT date FROM study_plan WHERE id=?", (plan_id,)).fetchone()
                sdate = self._parse_date_input(new_val, old[0] if old else None)
                if not sdate:
                    messagebox.showerror("錯誤", "日期格式錯誤 (請輸入 MMDD，例: 0718)")
                    conn.close()
                    return
                cursor.execute("UPDATE study_plan SET date=? WHERE id=?", (sdate, plan_id))
            elif field_name == '科目':
                cursor.execute("UPDATE study_plan SET subject=? WHERE id=?", (new_val, plan_id))
                cursor.execute("INSERT OR IGNORE INTO subjects (name) VALUES (?)", (new_val,))
                self.load_subjects()
            elif field_name == '內容':
                cursor.execute("UPDATE study_plan SET content=? WHERE id=?", (new_val, plan_id))
            elif field_name == '急迫性':
                cursor.execute("UPDATE study_plan SET urgency=? WHERE id=?", (new_val, plan_id))
                
            conn.commit()
            conn.close()
            self.draw_study_calendar()
            
        edit_widget.bind("<Return>", _save_study_cell)
        edit_widget.bind("<FocusOut>", _save_study_cell)
        if field_name == "急迫性":
            edit_widget.bind("<<ComboboxSelected>>", _save_study_cell)

    # ★v12：畫一個課業方塊（從 draw_study_calendar 抽出來，跟 _draw_contest_box 對稱）
    def _draw_plan_box(self, p, x_center, col_width, y_offset):
        u = p[4]
        status = p[5] if len(p) > 5 else 0
        is_daily = p[6] if len(p) > 6 else 0
        if status == 1:
            box_col = "#7f8fa6"
        elif is_daily:
            box_col = "#2ecc71"   # ★v13：每日精進項目用綠色，和一般課業區分
        else:
            if u == "紅色緊急": box_col = "#e74c3c"
            elif u == "可以放棄的白色": box_col = "#ffffff"
            else: box_col = "#3498db"

        subj_disp = p[1][:4]
        cont_disp = p[3][:4]
        text_disp = f"{subj_disp}\n{cont_disp}"

        # ★v13：每日項目用虛線框 + 專屬 daily_item tag（單擊完成、雙擊刪除）
        if is_daily:
            tags = ("daily_item", f"plan_{p[0]}")
            dash = (3, 2)
        else:
            tags = ("study_item", f"plan_{p[0]}")
            dash = ()
        self.study_canvas.create_rectangle(x_center-col_width/2+2, y_offset, x_center+col_width/2-2, y_offset+30,
                                           fill="#2f3542", outline=box_col, dash=dash, tags=tags)
        self.study_canvas.create_text(x_center, y_offset+15, text=text_disp, fill=box_col,
                                      font=("", 8, ""), justify="center", tags=tags)
        return y_offset + 32

    # ★v13：每日安排 —— 每天（含跨日）自動補上『刷題』『聽英文』，並清掉前天以上的舊項目
    DAILY_ITEMS = [
        ("💪刷題", "LeetCode/CF 擇一・1 題"),
        ("🎧聽英文", "英文 1 篇・聽力 + 看文本"),
    ]

    def ensure_daily_study_items(self):
        tw_year = datetime.now().year - 1911
        today = datetime.now().date()
        today_md = today.strftime("%m-%d")
        yest_md = (today - timedelta(days=1)).strftime("%m-%d")
        today_full = f"{tw_year}-{today_md}"

        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()

        # 1) 清掉「前天或以上」的每日項目（只留今天 + 昨天，最多補救兩天）
        cursor.execute(
            "DELETE FROM study_plan WHERE is_daily=1 AND substr(date, -5) NOT IN (?, ?)",
            (today_md, yest_md)
        )

        # 2) 今天的兩個項目若還沒長出來就補上（status=0 未完成、淺藍色不緊急）
        # ★v16：一天只產生一次，這樣雙擊刪掉後重開程式也不會又長回來
        cursor.execute("SELECT value FROM app_config WHERE key='daily_items_date'")
        row = cursor.fetchone()
        already = row is not None and row[0] == today_full
        for subj, content in ([] if already else self.DAILY_ITEMS):
            cursor.execute(
                "SELECT COUNT(*) FROM study_plan WHERE is_daily=1 AND date=? AND subject=?",
                (today_full, subj)
            )
            if cursor.fetchone()[0] == 0:
                cursor.execute(
                    "INSERT INTO study_plan (subject, date, content, urgency, status, is_daily) "
                    "VALUES (?, ?, ?, '淺藍色不緊急', 0, 1)",
                    (subj, today_full, content)
                )
        cursor.execute("INSERT OR REPLACE INTO app_config (key, value) VALUES ('daily_items_date', ?)", (today_full,))

        conn.commit()
        conn.close()

    def draw_study_calendar(self):
        self.study_canvas.delete("all")
        for r in self.tree_study.get_children():
            self.tree_study.delete(r)

        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM study_plan ORDER BY date ASC")
        plans = cursor.fetchall()
        cursor.execute("SELECT * FROM contests ORDER BY date DESC, time DESC")
        contests = cursor.fetchall()
        conn.close()

        today = datetime.now().date()
        idx = (today.weekday() + 1) % 7
        sunday = today - timedelta(days=idx)
        start_date = sunday + timedelta(weeks=self.study_week_offset)

        if self.study_week_offset == 0:
            self.lbl_study_week.config(text="本週", fg="#f39c12")
        else:
            mid_week = start_date + timedelta(days=3)
            self.lbl_study_week.config(text=f"{mid_week.month} 月", fg="#3498db")

        days_zh = ["日", "一", "二", "三", "四", "五", "六"]
        col_width = 350 / 7

        def contest_done(c):
            return len(c) > 10 and c[10] == 1

        def plan_done(p):
            return (p[5] if len(p) > 5 else 0) == 1

        def plan_priority(p):
            u = p[4]
            u_score = 0 if u == "紅色緊急" else (2 if u == "可以放棄的白色" else 1)
            return u_score

        for i in range(7):
            d = start_date + timedelta(days=i)
            x_center = i * col_width + (col_width / 2) + 5
            is_today = (d == today)
            bg_color = "#ff4757" if is_today else "#1e1e1e"

            self.study_canvas.create_text(x_center, 8, text=days_zh[i], fill="#7f8fa6", font=("Arial", 8))
            if is_today:
                self.study_canvas.create_oval(x_center-12, 16, x_center+12, 40, fill=bg_color, outline="")
            self.study_canvas.create_text(x_center, 28, text=d.strftime("%d"), fill="white" if is_today else "gray", font=("Arial", 9, "bold"))

            day_str = f"{d.year - 1911}-{d.strftime('%m-%d')}"   # ★v16：連年份一起比，去年的才不會跑出來
            y_offset = 46

            day_contests = [c for c in contests if c[2] == day_str]
            day_plans = sorted((p for p in plans if p[2] == day_str), key=plan_priority)

            for want_done in (False, True):
                for c in day_contests:
                    if contest_done(c) == want_done:
                        y_offset = self._draw_contest_box(self.study_canvas, c, x_center, col_width, y_offset, use_done=True)
                for p in day_plans:
                    if plan_done(p) == want_done:
                        y_offset = self._draw_plan_box(p, x_center, col_width, y_offset)

        for p in plans:
            status = p[5] if len(p) > 5 else 0
            if status != 1:
                disp_date = p[2][-5:]
                self.tree_study.insert("", "end", values=(p[0], disp_date, p[1], p[3], p[4]))

        self.study_canvas.yview_moveto(0)
        bbox = self.study_canvas.bbox("all")
        if bbox:
            self.study_canvas.config(scrollregion=(0, 0, bbox[2], max(90, bbox[3] + 10)))
        
    def on_study_item_double_click(self, event):
        item = self.study_canvas.find_withtag("current")
        if not item: return
        tags = self.study_canvas.gettags(item[0])
        plan_id = None
        for t in tags:
            if t.startswith("plan_"):
                plan_id = t.split("_")[1]
                break
        
        if plan_id:
            conn = sqlite3.connect(DB_FILE)
            cursor = conn.cursor()
            cursor.execute("SELECT status FROM study_plan WHERE id=?", (plan_id,))
            row = cursor.fetchone()
            if row:
                new_status = 1 if row[0] == 0 else 0
                cursor.execute("UPDATE study_plan SET status=? WHERE id=?", (new_status, plan_id))
                conn.commit()
            conn.close()
            self.draw_study_calendar()

    # ★v13：每日安排項目的點擊邏輯
    def _daily_plan_id_from_event(self):
        item = self.study_canvas.find_withtag("current")
        if not item:
            return None
        for t in self.study_canvas.gettags(item[0]):
            if t.startswith("plan_"):
                return t.split("_")[1]
        return None

    def on_daily_item_click(self, event):
        # 單擊：先等一下，若緊接著是雙擊就取消（改走刪除）
        plan_id = self._daily_plan_id_from_event()
        if not plan_id:
            return
        if getattr(self, "_daily_click_job", None):
            try: self.root.after_cancel(self._daily_click_job)
            except Exception: pass
        self._daily_click_job = self.root.after(260, lambda pid=plan_id: self._daily_do_single(pid))

    def _daily_do_single(self, plan_id):
        # 單擊 = 完成打勾（變灰）；再單擊一次可切回未完成
        self._daily_click_job = None
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT status FROM study_plan WHERE id=?", (plan_id,))
        row = cursor.fetchone()
        if row:
            new_status = 1 if row[0] == 0 else 0
            cursor.execute("UPDATE study_plan SET status=? WHERE id=?", (new_status, plan_id))
            conn.commit()
        conn.close()
        self.draw_study_calendar()

    def on_daily_item_double(self, event):
        # 雙擊 = 直接刪掉（不想做就讓它消失，避免內耗）
        if getattr(self, "_daily_click_job", None):
            try: self.root.after_cancel(self._daily_click_job)
            except Exception: pass
            self._daily_click_job = None
        plan_id = self._daily_plan_id_from_event()
        if not plan_id:
            return
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM study_plan WHERE id=?", (plan_id,))
        conn.commit()
        conn.close()
        self.draw_study_calendar()

    # ★v11：雙擊課業頁的既定事項 → 切換灰色 / 原本
    def on_study_contest_double_click(self, event):
        item = self.study_canvas.find_withtag("current")
        if not item:
            return
        cid = None
        for t in self.study_canvas.gettags(item[0]):
            if t.startswith("cid_"):
                cid = t[4:]
                break
        if cid is None:
            return

        conn = sqlite3.connect(DB_FILE)
        conn.execute("UPDATE contests SET study_done = 1 - COALESCE(study_done, 0) WHERE id=?", (cid,))
        conn.commit()
        conn.close()
        self.draw_study_calendar()

    def delete_study_plan(self):
        selected = self.tree_study.selection()
        if not selected: return
        item_vals = self.tree_study.item(selected[0], 'values')
        if not item_vals: return
        sid = item_vals[0]
        
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM study_plan WHERE id=?", (sid,))
        conn.commit()
        conn.close()
        self.draw_study_calendar()

    def change_study_week(self, delta):
        self.study_week_offset += delta
        self.draw_study_calendar()
        
    def reset_study_week_view(self, event=None):
        if self.study_week_offset != 0:
            self.study_week_offset = 0
            self.draw_study_calendar()

    def add_study_plan(self):
        subj = self.combo_subject.get().strip()
        raw_date = self.entry_s_date.get().strip()
        content = self.entry_s_content.get().strip()
        urgency = self.combo_urgency.get()

        if not subj or not content:
            messagebox.showerror("錯誤", "科目與內容不可為空")
            return
        if len(raw_date) != 4 or not raw_date.isdigit():
            messagebox.showerror("錯誤", "日期格式錯誤 (例: 0718)")
            return

        sdate = self._parse_date_input(raw_date)
        if not sdate:
            messagebox.showerror("錯誤", "沒有這個日期")
            return

        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("INSERT OR IGNORE INTO subjects (name) VALUES (?)", (subj,))
        cursor.execute("INSERT INTO study_plan (subject, date, content, urgency, status) VALUES (?, ?, ?, ?, 0)", (subj, sdate, content, urgency))
        conn.commit()
        conn.close()

        self.entry_s_date.delete(0, 'end')
        self.entry_s_date.insert(0, datetime.now().strftime("%m%d"))
        self.entry_s_content.delete(0, 'end')
        self.load_subjects()
        self.draw_study_calendar()

    # --- 戰力與補題 ---
    def build_tab_stats(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="戰力與補題")
        
        self.stat_frame = tk.Frame(tab, bg="#f5f6fa")
        self.stat_frame.pack(fill="x", pady=2, padx=5)
        self.lbl_stats = tk.Label(self.stat_frame, text="資料載入中...", justify=tk.LEFT, bg="#f5f6fa", font=("Arial", 9))
        self.lbl_stats.pack(anchor="w", pady=2, padx=5)

        header_frame = tk.Frame(tab)
        header_frame.pack(fill="x", padx=5)
        
        tk.Label(header_frame, text="雙擊下方賽事修改進度", font=("Arial", 8, "bold"), fg="gray").pack(side=tk.LEFT)
        
        self.filter_cf = tk.BooleanVar(value=False)
        self.filter_lc = tk.BooleanVar(value=False)
        self.filter_cpe = tk.BooleanVar(value=True) 
        self.filter_other = tk.BooleanVar(value=False)

        tk.Checkbutton(header_frame, text="Other", variable=self.filter_other, command=self.refresh_stats).pack(side=tk.RIGHT)
        tk.Checkbutton(header_frame, text="CPE", variable=self.filter_cpe, command=self.refresh_stats).pack(side=tk.RIGHT)
        tk.Checkbutton(header_frame, text="LC", variable=self.filter_lc, command=self.refresh_stats).pack(side=tk.RIGHT)
        tk.Checkbutton(header_frame, text="CF", variable=self.filter_cf, command=self.refresh_stats).pack(side=tk.RIGHT)
        tk.Label(header_frame, text="篩選:", font=("Arial", 8, "bold")).pack(side=tk.RIGHT, padx=2)

        cols = ('ID', '賽事', '日期', '題目', '賽中', '未補')
        disp_cols = ('賽事', '日期', '題目', '賽中', '未補')
        
        self.tree = ttk.Treeview(tab, columns=cols, displaycolumns=disp_cols, show='headings', height=5)
        for c, w in zip(disp_cols, [75, 50, 60, 45, 45]):
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, anchor='center')
            
        self.tree.pack(fill='both', expand=True, padx=5, pady=2)
        self.tree.bind('<Double-1>', self.on_tree_double_click)
        self.refresh_stats()

    def refresh_stats(self):
        for plat, lbl in list(self.task_labels.items()):
            try:
                lbl.config(text=self.task_label_text(plat))
            except tk.TclError:
                pass

        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
            
        cursor.execute("SELECT COUNT(*) FROM activity_log")
        total_days = cursor.fetchone()[0]
        self.lbl_total_days.config(text=f"🔥 總累積修煉: {total_days} 天")
            
        for row in self.tree.get_children():
            self.tree.delete(row)
            
        filters = []
        if self.filter_cf.get(): filters.append("'CF'")
        if self.filter_lc.get(): filters.append("'LC'")
        if self.filter_cpe.get(): filters.append("'CPE'")
        if self.filter_other.get(): filters.append("'Other'")
            
        if not filters:
            cursor.execute("SELECT id, type, date, div, probs, solved, up_done, c_num FROM contests WHERE 1=0")
        else:
            query = f"SELECT id, type, date, div, probs, solved, up_done, c_num FROM contests WHERE type IN ({','.join(filters)}) ORDER BY date DESC, time DESC"
            cursor.execute(query)
            
        cf_cnt, lc_cnt, cpe_cnt, other_cnt = 0, 0, 0, 0
        tot_solved, tot_up = 0, 0
        last_month = None
        
        for row in cursor.fetchall():
            c_id, c_type, c_date, c_div, c_probs, c_solved, c_up, c_num = row
            
            current_month = (c_date or "")[-5:-3]
            if not current_month.isdigit():      # ★v16：資料庫裡有壞日期也不要整個當掉
                current_month = "0"
            if current_month != last_month:
                self.tree.insert("", "end", values=('', f'--- {int(current_month)} 月 ---' if current_month != "0" else '--- 日期有誤 ---', '', '', '', ''), tags=('sep',))
                last_month = current_month
            
            c_solved_clean = (c_solved or "").upper().replace(" ", "").replace(",", "")
            c_up_clean = (c_up or "").upper().replace(" ", "").replace(",", "")
            
            sol_cnt = len(c_solved_clean)
            up_cnt = len(c_up_clean)
            
            if c_type == "CF":
                event_str = f"CF {c_num}"
                cf_cnt += 1
            elif c_type == "LC":
                event_str = f"LC {c_num}"
                lc_cnt += 1
            elif c_type == "CPE":
                event_str = f"CPE {c_num}"
                cpe_cnt += 1
            elif c_type == "Other":
                event_str = f"{c_div}"
                other_cnt += 1

            unsolved_str = "-"
            if c_probs:
                p_str = c_probs.upper().replace("~", "-")
                all_probs = []
                if '-' in p_str:
                    parts = p_str.split('-')
                    if len(parts) == 2:
                        start, end = parts[0], parts[1]
                        if start.isdigit() and end.isdigit():
                            all_probs = [str(i) for i in range(int(start), int(end)+1)]
                        elif start.isalpha() and end.isalpha():
                            all_probs = [chr(i) for i in range(ord(start), ord(end)+1)]
                
                if not all_probs:
                    all_probs = list(p_str)
                
                done_list = list(c_solved_clean + c_up_clean)
                missing = [p for p in all_probs if p not in done_list]
                
                if missing: unsolved_str = "".join(missing)
                else: unsolved_str = "✔"

            disp_row = (c_id, event_str, c_date[-5:], c_probs or '-', sol_cnt or '-', unsolved_str)
            self.tree.insert("", "end", values=disp_row)
            
            tot_solved += sol_cnt
            tot_up += up_cnt
            
        self.tree.tag_configure('sep', background='#dcdde1')
        self.lbl_stats.config(text=f"🏆 CF {cf_cnt} | LC {lc_cnt} | CPE {cpe_cnt} | 另 {other_cnt}\n🔥 解出: {tot_solved} 項 | 🛠️ 賽後補題: {tot_up} 題")
        conn.close()

    # --- 猛的赤榜（連續格子日曆 + 項目到期日顏色 + 單項目累積打卡）---
    def build_tab_redlist(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="猛的赤榜")

        add = tk.Frame(tab)
        add.pack(fill="x", padx=4, pady=3)
        tk.Label(add, text="項目:", font=("Arial", 10)).pack(side=tk.LEFT)
        self.entry_red_dream = tk.Entry(add, width=16)
        self.entry_red_dream.pack(side=tk.LEFT, padx=3)
        self.entry_red_dream.bind("<Return>", lambda e: self.add_red_item())
        tk.Button(add, text="新增", command=self.add_red_item, bg="#e74c3c", fg="white",
                  font=("Arial", 8, "bold"), width=5).pack(side=tk.LEFT, padx=2)
        tk.Button(add, text=" ℹ ", font=("Arial", 9, "bold"), relief="flat", fg="gray",
                  cursor="hand2", command=self.show_red_guide).pack(side=tk.RIGHT)

        tk.Label(tab, text="項目（點色塊開啟詳情 / 打卡 / 目標；今日已打卡暫排最後）：",
                 font=("Arial", 9), fg="#333333").pack(anchor="w", padx=6)
        chip_wrap = tk.Frame(tab)
        chip_wrap.pack(fill="x", padx=4, pady=(0, 1))
        self.chip_canvas = tk.Canvas(chip_wrap, height=26, highlightthickness=0, bg="#f0f0f0")
        chip_hsb = ttk.Scrollbar(chip_wrap, orient="horizontal", command=self.chip_canvas.xview)
        self.chip_canvas.configure(xscrollcommand=chip_hsb.set)
        self.red_chip_frame = tk.Frame(self.chip_canvas, bg="#f0f0f0")
        self.chip_canvas.create_window((0, 0), window=self.red_chip_frame, anchor="nw")
        self.red_chip_frame.bind("<Configure>", lambda e: self.chip_canvas.configure(scrollregion=self.chip_canvas.bbox("all")))
        self.chip_canvas.pack(side=tk.TOP, fill="x")
        chip_hsb.pack(side=tk.TOP, fill="x")
        def _chip_wheel(ev):
            d = -1 if (getattr(ev, "delta", 0) > 0 or getattr(ev, "num", 0) == 4) else 1
            self.chip_canvas.xview_scroll(d, "units")
        self.chip_canvas.bind("<Enter>", lambda e: self.chip_canvas.bind_all("<Shift-MouseWheel>", _chip_wheel))
        self.chip_canvas.bind("<Leave>", lambda e: self.chip_canvas.unbind_all("<Shift-MouseWheel>"))

        self.cal_ranges = self._calc_cal_ranges()
        self.cal_range_key = list(self.cal_ranges.keys())[0]
        rb = tk.Frame(tab)
        rb.pack(fill="x", padx=4, pady=2)
        tk.Label(rb, text="顯示到:", font=("Arial", 10)).pack(side=tk.LEFT)
        self.cal_range_btns = {}
        for key in self.cal_ranges:
            b = tk.Button(rb, text=key, font=("Arial", 9), relief="flat",
                          command=lambda k=key: self.set_cal_range(k))
            b.pack(side=tk.LEFT, padx=1)
            self.cal_range_btns[key] = b
        self.cal_info = tk.Label(tab, text="", font=("Arial", 9), fg="#444444")
        self.cal_info.pack(anchor="w", padx=6)

        gf = tk.Frame(tab)
        gf.pack(fill="both", expand=True, padx=4, pady=2)
        self.red_canvas = tk.Canvas(gf, bg="#1e1e1e", highlightthickness=0)
        rs = ttk.Scrollbar(gf, orient="vertical", command=self.red_canvas.yview)
        self.red_canvas.configure(yscrollcommand=rs.set)
        self.red_canvas.pack(side=tk.LEFT, fill="both", expand=True)
        rs.pack(side=tk.RIGHT, fill="y")
        self.red_tip = None
        self._red_tip_ds = None
        self.red_canvas.bind("<Motion>", self.on_red_grid_hover)
        self.red_canvas.bind("<Configure>", lambda e: self.render_red_grid())

        def _rw(event):
            if getattr(event, 'delta', 0) != 0:
                self.red_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
            elif getattr(event, 'num', 0) in (4, 5):
                self.red_canvas.yview_scroll(-1 if event.num == 4 else 1, "units")

        def _rbind(e):
            self.red_canvas.bind_all("<MouseWheel>", _rw)
            self.red_canvas.bind_all("<Button-4>", _rw)
            self.red_canvas.bind_all("<Button-5>", _rw)

        def _runbind(e):
            self.red_canvas.unbind_all("<MouseWheel>")
            self.red_canvas.unbind_all("<Button-4>")
            self.red_canvas.unbind_all("<Button-5>")
            self._hide_red_tip()

        self.red_canvas.bind("<Enter>", _rbind)
        self.red_canvas.bind("<Leave>", _runbind)

        self.render_red_chips()
        self.render_red_grid()
        self._red_prompted = set()   # 本次開啟期間，使用者已選「取消改期」的過期項目，不再重複追問
        self.root.after(700, self.check_expired_red_safe)

    # ★v14：過期提示共用的「修改 / 放棄」對話框，回傳 'modify' / 'abandon' / None（關掉視窗）
    def _ask_modify_or_abandon(self, title, message):
        choice = None
        win = tk.Toplevel(self.root)
        win.title(title)
        win.attributes("-topmost", True)
        win.resizable(False, False)

        frame = tk.Frame(win, padx=18, pady=12)
        frame.pack(expand=True, fill="both")
        tk.Label(frame, text=message, font=("Microsoft JhengHei", 10),
                 justify="center", wraplength=280).pack(pady=(4, 12))

        def pick(value):
            nonlocal choice
            choice = value
            win.destroy()

        btns = tk.Frame(frame)
        btns.pack()
        tk.Button(btns, text="修改", width=8, bg="#3498db", fg="white",
                  command=lambda: pick('modify')).pack(side=tk.LEFT, padx=6)
        tk.Button(btns, text="放棄", width=8, bg="#e74c3c", fg="white",
                  command=lambda: pick('abandon')).pack(side=tk.LEFT, padx=6)

        win.protocol("WM_DELETE_WINDOW", lambda: pick(None))
        win.bind("<Escape>", lambda e: pick(None))
        win.update_idletasks()
        w, h = win.winfo_reqwidth(), win.winfo_reqheight()
        win.geometry(f"+{(win.winfo_screenwidth() - w) // 2}+{(win.winfo_screenheight() - h) // 2}")
        # ★v17：主視窗沒顯示（例如最小化）時不能綁 transient，否則對話框會跟著隱形，
        #        卻又用 grab 鎖住滑鼠，整個程式就點不動了
        if self.root.winfo_viewable():
            win.transient(self.root)
        win.deiconify()
        win.lift()
        win.update_idletasks()     # 先讓視窗真的畫出來，才鎖定滑鼠
        win.grab_set()
        win.focus_force()
        self.root.wait_window(win)
        return choice

    # ★v15：兩個頁面的過期檢查各自獨立 —— 各有自己的「檢查中」旗標，
    #        一邊的對話框開著，不會擋住另一邊，也不會讓同一邊重複跳
    def check_expired_red_safe(self):
        if getattr(self, "_red_checking", False) or not hasattr(self, 'red_chip_frame'):
            return
        self._red_checking = True
        try:
            self.check_expired_red_items()
        except Exception:
            pass
        finally:
            self._red_checking = False

    def check_expired_study_safe(self):
        if getattr(self, "_study_checking", False) or not hasattr(self, 'study_canvas'):
            return
        self._study_checking = True
        try:
            self.check_expired_study_items()
        except Exception:
            pass
        finally:
            self._study_checking = False

    # ★v15：既定事項只要過期就自動變灰，不跳提示
    def auto_gray_expired_contests(self):
        today = datetime.now().date()
        today_tw = f"{today.year - 1911}-{today.strftime('%m-%d')}"
        conn = sqlite3.connect(DB_FILE)
        cur = conn.execute(
            "UPDATE contests SET study_done=1 "
            "WHERE COALESCE(study_done, 0)=0 AND date < ?", (today_tw,))
        changed = cur.rowcount > 0
        conn.commit()
        conn.close()
        return changed

    # ★v14：每日安排 —— 日期已過、還沒完成的一般項目（不含每日自動項目）
    def check_expired_study_items(self):
        contests_changed = self.auto_gray_expired_contests()

        today_iso = datetime.now().date().strftime("%Y-%m-%d")
        prompted = getattr(self, "_study_prompted", set())
        conn = sqlite3.connect(DB_FILE)
        rows = conn.execute(
            "SELECT id, subject, content, date FROM study_plan "
            "WHERE COALESCE(status, 0)=0 AND COALESCE(is_daily, 0)=0").fetchall()
        conn.close()

        expired = []
        for pid, subj, content, sdate in rows:
            iso = self._tw_date_to_iso(sdate)
            if iso and iso < today_iso and pid not in prompted:
                expired.append((pid, subj, content, iso))
        if not expired:
            if contests_changed:
                self.draw_study_calendar()
            return

        changed = False
        for pid, subj, content, iso in expired:
            dd = datetime.strptime(iso, "%Y-%m-%d").date()
            name = f"{subj}｜{content}"
            choice = self._ask_modify_or_abandon(
                "安排過期",
                f"「{name}」的日期 {dd.month}/{dd.day} 已經過了，還沒完成。\n\n"
                f"要修改日期，還是放棄這個項目？\n（放棄會把它標成已完成、變灰）")
            if choice == 'modify':
                newdue = self._ask_new_due({"name": name}, "日期")
                if newdue is not None:
                    nd = datetime.strptime(newdue, "%Y-%m-%d").date()
                    new_tw = f"{nd.year - 1911}-{nd.month:02d}-{nd.day:02d}"
                    conn = sqlite3.connect(DB_FILE)
                    conn.execute("UPDATE study_plan SET date=? WHERE id=?", (new_tw, pid))
                    conn.commit(); conn.close()
                    changed = True
                else:
                    prompted.add(pid)
            elif choice == 'abandon':
                # ★v15：放棄 = 標成已完成（跟雙擊變灰一樣），不刪除
                conn = sqlite3.connect(DB_FILE)
                conn.execute("UPDATE study_plan SET status=1 WHERE id=?", (pid,))
                conn.commit(); conn.close()
                changed = True
            else:
                prompted.add(pid)    # 直接關掉視窗 → 本次開啟期間先不再追問
        self._study_prompted = prompted
        if changed or contests_changed:
            self.draw_study_calendar()

    def check_expired_red_items(self):
        today_str = datetime.now().date().strftime("%Y-%m-%d")
        prompted = getattr(self, "_red_prompted", set())
        expired = [it for it in self._red_items()
                   if it["due"] and it["due"] < today_str and it["id"] not in prompted]
        if not expired:
            return
        changed = False
        for it in expired:
            try:
                dd = datetime.strptime(it["due"], "%Y-%m-%d").date()
                dtxt = f"{dd.month}/{dd.day}"
            except Exception:
                dtxt = it["due"]
            choice = self._ask_modify_or_abandon(
                "項目過期",
                f"「{it['name']}」的到期日 {dtxt} 已經過了。\n\n"
                f"要修改到期日，還是放棄這個項目？\n（放棄會刪除這個項目與它的打卡紀錄）")
            if choice is None:
                prompted.add(it["id"])   # 直接關掉視窗 → 本次開啟期間先不再追問
            elif choice == 'modify':
                newdue = self._ask_new_due(it)
                if newdue is not None:
                    conn = sqlite3.connect(DB_FILE)
                    conn.execute("UPDATE red_list SET due_date=? WHERE id=?", (newdue, it["id"]))
                    conn.commit(); conn.close()
                    changed = True
                else:
                    prompted.add(it["id"])   # 取消改期 → 本次開啟期間先不再追問（重開會再提醒）
            else:
                conn = sqlite3.connect(DB_FILE)
                conn.execute("DELETE FROM red_item_checkins WHERE item_id=?", (it["id"],))
                conn.execute("DELETE FROM red_list WHERE id=?", (it["id"],))
                conn.commit(); conn.close()
                changed = True
        self._red_prompted = prompted
        if changed:
            self.render_red_chips()
            self.render_red_grid()

    def _ask_new_due(self, it, label="到期日"):
        while True:
            raw = simpledialog.askstring(f"變更{label}",
                                         f"「{it['name']}」\n輸入新的{label}（MMDD，例 1225）：",
                                         parent=self.root)
            if raw is None:
                return None
            raw = raw.strip()
            if len(raw) != 4 or not raw.isdigit():
                messagebox.showerror("錯誤", "格式 MMDD，例 1225")
                continue
            mon, day = int(raw[:2]), int(raw[2:])
            try:
                today = datetime.now().date()
                d = datetime(today.year, mon, day).date()
                if d < today:
                    d = datetime(today.year + 1, mon, day).date()
                return d.strftime("%Y-%m-%d")
            except ValueError:
                messagebox.showerror("錯誤", "沒有這個日期")
                continue

    def _calc_cal_ranges(self):
        today = datetime.now().date()
        y = today.year

        def nxt(mon, day):
            d = datetime(y, mon, day).date()
            if d < today:
                d = datetime(y + 1, mon, day).date()
            return d

        ranges = {}
        ey = nxt(12, 31)
        ranges[f"{ey.month}/{ey.day}"] = ey
        for mon, day in [(3, 31), (6, 30), (8, 31)]:
            d = nxt(mon, day)
            ranges[f"{d.month}/{d.day}"] = d
        far = datetime(ey.year + 1, 12, 31).date()
        ranges["明年底"] = far
        return ranges

    def set_cal_range(self, key):
        self.cal_range_key = key
        self.render_red_grid()

    def _red_items(self):
        today_str = datetime.now().date().strftime("%Y-%m-%d")
        conn = sqlite3.connect(DB_FILE)
        cur = conn.cursor()
        cur.execute("SELECT id, dream, due_date, color, skill_level, value_level, target_days, checkin_count FROM red_list ORDER BY sort_order ASC, id ASC")
        rows = cur.fetchall()
        cur.execute("SELECT DISTINCT item_id FROM red_item_checkins WHERE checkin_date=?", (today_str,))
        today_checked_ids = {r[0] for r in cur.fetchall()}

        out, changed = [], False
        for i, (rid, dream, due, color, skill, value, target_days, checkin_count) in enumerate(rows):
            if not color:
                color = self.red_palette[i % len(self.red_palette)]
                cur.execute("UPDATE red_list SET color=? WHERE id=?", (color, rid))
                changed = True
            cur.execute("SELECT COUNT(*) FROM red_item_checkins WHERE item_id=?", (rid,))
            actual_cnt = cur.fetchone()[0]
            if actual_cnt != (checkin_count or 0):
                cur.execute("UPDATE red_list SET checkin_count=? WHERE id=?", (actual_cnt, rid))
                changed = True
            out.append({
                "id": rid,
                "name": dream,
                "due": due or "",
                "color": color,
                "skill": skill or 0,
                "value": value or 0,
                "target": target_days or 0,
                "count": actual_cnt,
                "checked_today": (rid in today_checked_ids)
            })
        if changed:
            conn.commit()
        conn.close()
        return out

    def _fg_for(self, bg):
        try:
            r = int(bg[1:3], 16); g = int(bg[3:5], 16); b = int(bg[5:7], 16)
            return "#111111" if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else "#ffffff"
        except Exception:
            return "#ffffff"

    def render_red_chips(self):
        for w in self.red_chip_frame.winfo_children():
            w.destroy()
        items = self._red_items()
        today_str = datetime.now().date().strftime("%Y-%m-%d")
        items = [it for it in items if (not it["due"]) or it["due"] >= today_str]
        if not items:
            tk.Label(self.red_chip_frame, text="（還沒有項目，用上面新增）",
                     font=("Arial", 9), fg="gray", bg="#f0f0f0").pack(side=tk.LEFT)
            return
        # 當天已打卡的暫時排到最後面；新的一天 checked_today 變為 False，自動恢復原本排序邏輯
        items.sort(key=lambda it: (
            1 if it.get("checked_today") else 0,
            -it.get("value", 0),
            -it.get("skill", 0),
            it["due"] or "9999-99-99"
        ))
        for it in items:
            short_nm = it["name"][:5] + ("…" if len(it["name"]) > 5 else "")
            cnt = it.get("count", 0)
            tgt = it.get("target", 0)
            done_mark = "✓" if it.get("checked_today") else ""
            badge = f" [{cnt}/{tgt}]" if tgt > 0 else (f" [{cnt}d]" if cnt > 0 else "")
            tk.Button(self.red_chip_frame, text=f"{done_mark}{short_nm}{badge}", bg=it["color"], fg=self._fg_for(it["color"]),
                      font=("Arial", 9, "bold"), relief="flat", padx=7, pady=2, cursor="hand2",
                      command=lambda i=it: self.edit_red_item(i)).pack(side=tk.LEFT, padx=2, pady=1)

    def add_red_item(self):
        name = self.entry_red_dream.get().strip()
        if not name:
            messagebox.showerror("錯誤", "項目名稱不可為空！")
            return
        conn = sqlite3.connect(DB_FILE)
        cur = conn.cursor()
        cur.execute("SELECT MIN(sort_order) FROM red_list")
        mn = cur.fetchone()[0]
        new_order = (mn - 1) if mn is not None else 0
        cur.execute("SELECT COUNT(*) FROM red_list")
        idx = cur.fetchone()[0]
        color = self.red_palette[idx % len(self.red_palette)]
        cur.execute("INSERT INTO red_list (dream, difficulty, time_cost, status, sort_order, due_date, color, target_days, checkin_count) "
                    "VALUES (?, '', '', 0, ?, '', ?, 0, 0)", (name, new_order, color))
        conn.commit()
        conn.close()
        self.entry_red_dream.delete(0, 'end')
        self.render_red_chips()
        self.render_red_grid()

    def _show_red_goal_reached_popup(self, parent_win, item_id, item_name, current_count, on_updated_cb):
        """累積打卡等於目標數字時，跳出恭喜並可立即更新目標數字的提示框"""
        self.root.bell()
        pop = tk.Toplevel(parent_win)
        pop.title("🎉 恭喜達成目標！")
        pop.attributes("-topmost", True)
        pop.resizable(False, False)
        pop.configure(bg="#ffffff")
        w, h = 320, 225
        cx = int((pop.winfo_screenwidth() - w) / 2)
        cy = int((pop.winfo_screenheight() - h) / 2)
        pop.geometry(f"{w}x{h}+{cx}+{cy}")

        top_bar = tk.Frame(pop, bg="#2ecc71", height=6)
        top_bar.pack(fill="x")

        body = tk.Frame(pop, bg="#ffffff", padx=18, pady=12)
        body.pack(fill="both", expand=True)

        tk.Label(body, text="🏆 恭喜達成累積打卡目標！", font=("Microsoft JhengHei", 12, "bold"),
                 fg="#27ae60", bg="#ffffff").pack(pady=(2, 4))
        tk.Label(body, text=f"「{item_name}」\n已完成 {current_count} 天累積打卡，太強了！",
                 font=("Microsoft JhengHei", 9), fg="#2c3e50", bg="#ffffff", justify="center").pack(pady=(0, 8))

        upd_frame = tk.Frame(body, bg="#f4f8f6", padx=10, pady=8, highlightbackground="#d5e8de", highlightthickness=1)
        upd_frame.pack(fill="x", pady=(0, 8))
        tk.Label(upd_frame, text="設定下一個目標天數：", font=("Microsoft JhengHei", 9, "bold"),
                 fg="#2c3e50", bg="#f4f8f6").pack(side=tk.LEFT)

        suggested = current_count + 7
        var_new_target = tk.StringVar(value=str(suggested))
        ent_new = tk.Entry(upd_frame, textvariable=var_new_target, width=6, font=("Arial", 10, "bold"), justify="center")
        ent_new.pack(side=tk.LEFT, padx=6)

        quick_frame = tk.Frame(body, bg="#ffffff")
        quick_frame.pack(pady=(0, 8))
        for inc in (7, 14, 30):
            tk.Button(quick_frame, text=f"+{inc}天", font=("Arial", 8), relief="flat", bg="#ecf0f1", fg="#2c3e50",
                      cursor="hand2", padx=6,
                      command=lambda d=inc: var_new_target.set(str(current_count + d))).pack(side=tk.LEFT, padx=3)

        def apply_new_target():
            try:
                val = int(var_new_target.get().strip())
                if val <= 0:
                    raise ValueError
            except ValueError:
                messagebox.showerror("錯誤", "請輸入大於 0 的目標天數", parent=pop)
                return
            conn = sqlite3.connect(DB_FILE)
            conn.execute("UPDATE red_list SET target_days=? WHERE id=?", (val, item_id))
            conn.commit()
            conn.close()
            pop.destroy()
            if on_updated_cb:
                on_updated_cb(val)

        btn_row = tk.Frame(body, bg="#ffffff")
        btn_row.pack()
        tk.Button(btn_row, text="更新目標", command=apply_new_target, bg="#2ecc71", fg="white",
                  font=("Microsoft JhengHei", 9, "bold"), relief="flat", padx=12, pady=3, cursor="hand2").pack(side=tk.LEFT, padx=5)
        tk.Button(btn_row, text="稍後再說", command=pop.destroy, bg="#95a5a6", fg="white",
                  font=("Microsoft JhengHei", 9), relief="flat", padx=10, pady=3, cursor="hand2").pack(side=tk.LEFT, padx=5)

        pop.transient(parent_win)
        pop.grab_set()
        ent_new.focus_set()
        ent_new.select_range(0, 'end')

    def edit_red_item(self, it):
        win = tk.Toplevel(self.root)
        win.title("赤榜項目詳情與打卡")
        win.attributes("-topmost", True)
        win.resizable(False, False)
        win.configure(bg="#f5f6fa")
        w_win, h_win = 355, 465
        win.geometry(f"{w_win}x{h_win}+{self.root.winfo_x() + 30}+{max(20, self.root.winfo_y() - 10)}")

        # 頂部主題色條
        accent = it["color"] or "#e74c3c"
        tk.Frame(win, bg=accent, height=6).pack(fill="x")

        container = tk.Frame(win, bg="#f5f6fa", padx=14, pady=10)
        container.pack(fill="both", expand=True)

        # 頂部列：到期日倒數徽章 + 右上角垃圾桶刪除小圖示
        top_header = tk.Frame(container, bg="#f5f6fa")
        top_header.pack(fill="x", pady=(0, 8))

        cd_txt = "📅 尚未設定到期日"
        cd_bg, cd_fg = "#ecf0f1", "#7f8c8d"
        if it["due"]:
            try:
                dd = datetime.strptime(it["due"], "%Y-%m-%d").date()
                delta = (dd - datetime.now().date()).days
                rel = "就是今天！" if delta == 0 else (f"倒數 {delta} 天" if delta > 0 else f"已過 {-delta} 天")
                cd_txt = f"⏳ 到期日 {dd.month}/{dd.day} ｜ {rel}"
                cd_bg, cd_fg = "#fdecea", "#c0392b"
            except Exception:
                pass
        lbl_cd = tk.Label(top_header, text=cd_txt, font=("Microsoft JhengHei", 10, "bold"),
                          bg=cd_bg, fg=cd_fg, pady=5, padx=8)
        lbl_cd.pack(side=tk.LEFT, fill="x", expand=True)

        def dele():
            if not messagebox.askyesno("刪除確認", f"確定要刪除「{it['name']}」及其所有打卡紀錄嗎？", parent=win):
                return
            _hide_cell_tip()
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute("DELETE FROM red_item_checkins WHERE item_id=?", (it["id"],))
            cur.execute("DELETE FROM red_list WHERE id=?", (it["id"],))
            conn.commit()
            conn.close()
            win.destroy()
            self.render_red_chips()
            self.render_red_grid()

        btn_trash = tk.Canvas(top_header, width=22, height=24, bg="#f5f6fa",
                              highlightthickness=0, bd=0, cursor="hand2")
        btn_trash.pack(side=tk.RIGHT, padx=(6, 0))

        def _draw_trash_icon(color):
            btn_trash.delete("all")
            kw = dict(fill=color, width=2, capstyle="round", joinstyle="round")
            # 蓋子把手
            btn_trash.create_line(8, 6, 9, 4, 13, 4, 14, 6, **kw)
            # 蓋子橫槓
            btn_trash.create_line(4, 6, 18, 6, **kw)
            # 桶身（圓角底部）
            btn_trash.create_line(6, 9, 6, 18, 8, 20, 14, 20, 16, 18, 16, 9, **kw)
            # 桶身內三條直線
            for x in (9, 11, 13):
                btn_trash.create_line(x, 11, x, 17, **kw)

        _draw_trash_icon("#e74c3c")
        btn_trash.bind("<Enter>", lambda e: _draw_trash_icon("#c0392b"))
        btn_trash.bind("<Leave>", lambda e: _draw_trash_icon("#e74c3c"))
        btn_trash.bind("<Button-1>", lambda e: dele())

        # ===== 卡片 1：累積打卡與綠色進度方格 =====
        card_chk = tk.Frame(container, bg="#ffffff", padx=12, pady=10,
                            highlightbackground="#dcdde1", highlightthickness=1)
        card_chk.pack(fill="x", pady=(0, 8))

        stat_top = tk.Frame(card_chk, bg="#ffffff")
        stat_top.pack(fill="x")

        # 左側：累積打卡總數字
        left_stat = tk.Frame(stat_top, bg="#ffffff")
        left_stat.pack(side=tk.LEFT)
        tk.Label(left_stat, text="累積打卡天數", font=("Microsoft JhengHei", 8), fg="#7f8c8d", bg="#ffffff").pack(anchor="w")
        lbl_cum_num = tk.Label(left_stat, text="0", font=("Helvetica", 22, "bold"), fg="#27ae60", bg="#ffffff")
        lbl_cum_num.pack(anchor="w")

        # 右側：可變更的目標數字
        right_stat = tk.Frame(stat_top, bg="#ffffff")
        right_stat.pack(side=tk.RIGHT)
        tk.Label(right_stat, text="目標天數 (0=無上限)", font=("Microsoft JhengHei", 8), fg="#7f8c8d", bg="#ffffff").pack(anchor="e")
        target_ctrl = tk.Frame(right_stat, bg="#ffffff")
        target_ctrl.pack(anchor="e", pady=(2, 0))

        var_target = tk.StringVar(value=str(it.get("target", 0)))
        ent_target = tk.Entry(target_ctrl, textvariable=var_target, width=5, font=("Arial", 11, "bold"),
                              justify="center", bg="#f8f9fa", relief="solid", bd=1)
        ent_target.pack(side=tk.LEFT, padx=(0, 4))

        # 綠色格子進度畫布
        grid_wrap = tk.Frame(card_chk, bg="#ffffff")
        grid_wrap.pack(fill="x", pady=(6, 8))
        chk_canvas = tk.Canvas(grid_wrap, height=64, bg="#1e1e1e", highlightthickness=0)
        chk_sb = ttk.Scrollbar(grid_wrap, orient="vertical", command=chk_canvas.yview)
        chk_canvas.configure(yscrollcommand=chk_sb.set)
        chk_canvas.pack(side=tk.LEFT, fill="x", expand=True)
        chk_sb.pack(side=tk.RIGHT, fill="y")

        lbl_grid_hint = tk.Label(card_chk, text="", font=("Arial", 8), fg="#7f8c8d", bg="#ffffff")
        lbl_grid_hint.pack(anchor="w", pady=(0, 6))

        btn_checkin = tk.Button(card_chk, text="", font=("Microsoft JhengHei", 10, "bold"),
                                relief="flat", pady=5, cursor="hand2")
        btn_checkin.pack(fill="x")

        state = {"dates": [], "target": it.get("target", 0)}
        cell_tip = {"win": None, "idx": None}

        def _hide_cell_tip(e=None):
            if cell_tip["win"] is not None:
                try:
                    cell_tip["win"].destroy()
                except Exception:
                    pass
                cell_tip["win"] = None
            cell_tip["idx"] = None

        def _on_chk_canvas_hover(event):
            cx = chk_canvas.canvasx(event.x)
            cy = chk_canvas.canvasy(event.y)
            found_idx = None
            for obj in chk_canvas.find_overlapping(cx, cy, cx, cy):
                for tag in chk_canvas.gettags(obj):
                    if tag.startswith("gcell_"):
                        try:
                            found_idx = int(tag[6:])
                        except ValueError:
                            found_idx = None
                        break
                if found_idx is not None:
                    break

            if found_idx is not None and 0 <= found_idx < len(state["dates"]):
                if cell_tip["idx"] != found_idx:
                    _hide_cell_tip()
                    d_str = state["dates"][found_idx]
                    today_s = datetime.now().date().strftime("%Y-%m-%d")
                    suffix = "（今日）" if d_str == today_s else ""
                    tip = tk.Toplevel(win)
                    tip.wm_overrideredirect(True)
                    tip.attributes("-topmost", True)
                    tk.Label(
                        tip,
                        text=f"第 {found_idx + 1} 天｜{d_str}{suffix}",
                        bg="#fffbcc",
                        fg="#111111",
                        font=("Microsoft JhengHei", 8, "bold"),
                        relief="solid",
                        bd=1,
                        padx=6,
                        pady=2
                    ).pack()
                    cell_tip["win"] = tip
                    cell_tip["idx"] = found_idx
                if cell_tip["win"] is not None:
                    cell_tip["win"].geometry(f"+{event.x_root + 12}+{event.y_root + 14}")
            else:
                _hide_cell_tip()

        chk_canvas.bind("<Motion>", _on_chk_canvas_hover)
        chk_canvas.bind("<Leave>", _hide_cell_tip)

        def load_checkin_state():
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute("SELECT target_days FROM red_list WHERE id=?", (it["id"],))
            row = cur.fetchone()
            state["target"] = (row[0] if row and row[0] is not None else 0)
            cur.execute("SELECT checkin_date FROM red_item_checkins WHERE item_id=? ORDER BY checkin_date ASC", (it["id"],))
            state["dates"] = [r[0] for r in cur.fetchall()]
            conn.close()
            var_target.set(str(state["target"]))

        def render_checkin_ui():
            _hide_cell_tip()
            dates = state["dates"]
            cnt = len(dates)
            tgt = state["target"]
            today_str = datetime.now().date().strftime("%Y-%m-%d")
            checked_today = (today_str in dates)

            lbl_cum_num.config(text=f"{cnt} 天" if tgt <= 0 else f"{cnt} / {tgt} 天")

            # 繪製綠色格子：最小顯示數量為 max(當前累積已打卡天數, 目標天數)
            chk_canvas.delete("all")
            pad, cell, gap = 6, 15, 3
            cw = 285
            cols = max(10, (cw - pad * 2 + gap) // (cell + gap))
            total_cells = max(cnt, tgt)

            if total_cells == 0:
                chk_canvas.create_text(
                    cw // 2, 32,
                    text="尚無打卡格子（點擊下方打卡或設定目標天數）",
                    fill="#7f8fa6",
                    font=("Microsoft JhengHei", 8)
                )
                chk_canvas.configure(scrollregion=(0, 0, cw, 64))
            else:
                for idx in range(total_cells):
                    r = idx // cols
                    c_idx = idx % cols
                    x = pad + c_idx * (cell + gap)
                    y = pad + r * (cell + gap)
                    if idx < cnt:
                        # 已打卡：翠綠色方格（綁定 gcell_idx 供滑鼠停留顯示日期）
                        d_str = dates[idx]
                        fill = "#2ecc71" if d_str != today_str else "#27ae60"
                        outline = "#a3e4d7" if d_str == today_str else "#1e8449"
                        chk_canvas.create_rectangle(
                            x, y, x + cell, y + cell,
                            fill=fill, outline=outline, width=1,
                            tags=(f"gcell_{idx}",)
                        )
                    else:
                        # 未達成的目標格：暗灰方格
                        chk_canvas.create_rectangle(
                            x, y, x + cell, y + cell,
                            fill="#2f3542", outline="#57606f", width=1
                        )

                rows_cnt = (total_cells + cols - 1) // cols
                chk_canvas.configure(scrollregion=(0, 0, cw, pad * 2 + rows_cnt * (cell + gap)))

            if tgt > 0:
                pct = min(100, int(cnt * 100 / tgt))
                rem = max(0, tgt - cnt)
                lbl_grid_hint.config(text=f"達成率 {pct}%（還差 {rem} 天；滑鼠停在綠格看日期）" if rem > 0 else "🎉 已達成目前設定的目標天數！")
            else:
                lbl_grid_hint.config(text=f"已累積 {cnt} 個綠色格子（滑鼠停在綠格看打卡日期）" if cnt > 0 else "可於上方設定目標天數，或直接開始打卡")

            if checked_today:
                btn_checkin.config(text="↩ 取消今日打卡", bg="#95a5a6", fg="white", activebackground="#7f8c8d")
            else:
                btn_checkin.config(text="✓ 今日打卡 (+1 綠格)", bg="#2ecc71", fg="white", activebackground="#27ae60")

        def save_target(e=None):
            try:
                new_t = max(0, int(var_target.get().strip() or 0))
            except ValueError:
                messagebox.showerror("錯誤", "目標天數請輸入非負整數", parent=win)
                var_target.set(str(state["target"]))
                return
            conn = sqlite3.connect(DB_FILE)
            conn.execute("UPDATE red_list SET target_days=? WHERE id=?", (new_t, it["id"]))
            conn.commit()
            conn.close()
            state["target"] = new_t
            render_checkin_ui()
            self.render_red_chips()

        tk.Button(target_ctrl, text="設定", command=save_target, bg="#3498db", fg="white",
                  font=("Microsoft JhengHei", 8, "bold"), relief="flat", padx=6, cursor="hand2").pack(side=tk.LEFT)
        ent_target.bind("<Return>", save_target)

        def toggle_today_checkin():
            today_str = datetime.now().date().strftime("%Y-%m-%d")
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute("SELECT 1 FROM red_item_checkins WHERE item_id=? AND checkin_date=?", (it["id"], today_str))
            exists = cur.fetchone() is not None

            if exists:
                cur.execute("DELETE FROM red_item_checkins WHERE item_id=? AND checkin_date=?", (it["id"], today_str))
            else:
                cur.execute("INSERT INTO red_item_checkins (item_id, checkin_date) VALUES (?, ?)", (it["id"], today_str))

            cur.execute("SELECT COUNT(*) FROM red_item_checkins WHERE item_id=?", (it["id"],))
            new_cnt = cur.fetchone()[0]
            cur.execute("UPDATE red_list SET checkin_count=? WHERE id=?", (new_cnt, it["id"]))
            conn.commit()
            conn.close()

            load_checkin_state()
            render_checkin_ui()
            self.render_red_chips()

            # 打卡後若累積數量等於目標數字，跳出恭喜並更新目標數字的提示框
            if (not exists) and state["target"] > 0 and new_cnt == state["target"]:
                def _on_goal_updated(updated_val):
                    state["target"] = updated_val
                    var_target.set(str(updated_val))
                    render_checkin_ui()
                    self.render_red_chips()
                self._show_red_goal_reached_popup(win, it["id"], e_name.get().strip() or it["name"], new_cnt, _on_goal_updated)

        btn_checkin.config(command=toggle_today_checkin)

        # ===== 卡片 2：基本屬性編輯 =====
        card_info = tk.Frame(container, bg="#ffffff", padx=12, pady=10,
                             highlightbackground="#dcdde1", highlightthickness=1)
        card_info.pack(fill="x", pady=(0, 8))

        tk.Label(card_info, text="項目名稱：", font=("Microsoft JhengHei", 9), bg="#ffffff", fg="#2c3e50").grid(row=0, column=0, sticky="e", pady=3)
        e_name = tk.Entry(card_info, width=20, font=("Microsoft JhengHei", 9), bg="#f8f9fa", relief="solid", bd=1)
        e_name.insert(0, it["name"])
        e_name.grid(row=0, column=1, columnspan=3, sticky="w", pady=3, padx=(4, 0))

        tk.Label(card_info, text="到期日：", font=("Microsoft JhengHei", 9), bg="#ffffff", fg="#2c3e50").grid(row=1, column=0, sticky="e", pady=3)
        e_due = tk.Entry(card_info, width=7, font=("Arial", 9), bg="#f8f9fa", relief="solid", bd=1)
        if it["due"]:
            try:
                dd = datetime.strptime(it["due"], "%Y-%m-%d").date()
                e_due.insert(0, f"{dd.month:02d}{dd.day:02d}")
            except Exception:
                pass
        e_due.grid(row=1, column=1, sticky="w", pady=3, padx=(4, 0))
        tk.Label(card_info, text="(MMDD，空=無)", font=("Arial", 7), fg="#95a5a6", bg="#ffffff").grid(row=1, column=2, columnspan=2, sticky="w", padx=4)

        tk.Label(card_info, text="技能(1-10)：", font=("Microsoft JhengHei", 9), bg="#ffffff", fg="#2c3e50").grid(row=2, column=0, sticky="e", pady=3)
        sp_skill = tk.Spinbox(card_info, from_=0, to=10, width=4, font=("Arial", 9))
        sp_skill.delete(0, 'end'); sp_skill.insert(0, str(it.get("skill", 0)))
        sp_skill.grid(row=2, column=1, sticky="w", pady=3, padx=(4, 0))

        tk.Label(card_info, text="價值(1-5)：", font=("Microsoft JhengHei", 9), bg="#ffffff", fg="#2c3e50").grid(row=2, column=2, sticky="e", pady=3, padx=(6, 0))
        sp_value = tk.Spinbox(card_info, from_=0, to=5, width=4, font=("Arial", 9))
        sp_value.delete(0, 'end'); sp_value.insert(0, str(it.get("value", 0)))
        sp_value.grid(row=2, column=3, sticky="w", pady=3, padx=(4, 0))

        def save():
            nm = e_name.get().strip()
            if not nm:
                messagebox.showerror("錯誤", "名稱不可為空", parent=win)
                return
            raw = e_due.get().strip()
            due = ""
            if raw:
                if len(raw) != 4 or not raw.isdigit():
                    messagebox.showerror("錯誤", "到期日格式 MMDD，例 1225", parent=win)
                    return
                mon, day = int(raw[:2]), int(raw[2:])
                try:
                    today = datetime.now().date()
                    d = datetime(today.year, mon, day).date()
                    if d < today:
                        d = datetime(today.year + 1, mon, day).date()
                    due = d.strftime("%Y-%m-%d")
                except ValueError:
                    messagebox.showerror("錯誤", "沒有這個日期", parent=win)
                    return
            try:
                skill = max(0, min(10, int(sp_skill.get() or 0)))
            except ValueError:
                skill = 0
            try:
                value = max(0, min(5, int(sp_value.get() or 0)))
            except ValueError:
                value = 0
            try:
                tgt_val = max(0, int(var_target.get().strip() or 0))
            except ValueError:
                tgt_val = state["target"]

            _hide_cell_tip()
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute("UPDATE red_list SET dream=?, due_date=?, skill_level=?, value_level=?, target_days=? WHERE id=?",
                        (nm, due, skill, value, tgt_val, it["id"]))
            conn.commit()
            conn.close()
            win.destroy()
            self.render_red_chips()
            self.render_red_grid()

        btns = tk.Frame(container, bg="#f5f6fa")
        btns.pack(fill="x", pady=2)
        tk.Button(btns, text="💾 儲存變更", command=save, bg="#2ecc71", fg="white",
                  font=("Microsoft JhengHei", 9, "bold"), relief="flat", pady=5, cursor="hand2").pack(fill="x")

        win.protocol("WM_DELETE_WINDOW", lambda: (_hide_cell_tip(), win.destroy()))
        load_checkin_state()
        render_checkin_ui()
        win.transient(self.root)
        win.grab_set()

    def render_red_grid(self):
        c = self.red_canvas
        c.delete("all")
        today = datetime.now().date()
        today_str = today.strftime("%Y-%m-%d")
        end = self.cal_ranges[self.cal_range_key]
        items = self._red_items()
        due_map = {}
        for it in items:
            if it["due"]:
                due_map.setdefault(it["due"], []).append(it)
        self._red_due_map = due_map

        total = (end - today).days + 1
        for key, b in self.cal_range_btns.items():
            b.config(bg="#2980b9" if key == self.cal_range_key else "#333", fg="white")
        self.cal_info.config(text=f"今天 → {end.year}/{end.month}/{end.day} 共 {total} 天 "
                                  f"（彩色格＝有項目到期；滑鼠移到任一格看日期與倒數）")

        pad, cell, gap = 6, 16, 3
        w = max(c.winfo_width(), 200)
        cols = max(7, (w - pad * 2 + gap) // (cell + gap))
        d = today
        i = 0
        while d <= end:
            ds = d.strftime("%Y-%m-%d")
            col = i % cols
            row = i // cols
            x = pad + col * (cell + gap)
            y = pad + row * (cell + gap)
            if ds in due_map:
                fill = due_map[ds][0]["color"]
                oc, ow = "#333333", 1
            elif ds < today_str:
                fill, oc, ow = "#b9bcc2", "#a7aab0", 1
            else:
                fill, oc, ow = "#ffffff", "#c7cad0", 1
            if ds == today_str:
                oc, ow = "#f1c40f", 2
            c.create_rectangle(x, y, x + cell, y + cell, fill=fill, outline=oc, width=ow,
                               tags=(f"day_{ds}",))
            d += timedelta(days=1)
            i += 1
        rows = (i + cols - 1) // cols
        c.configure(scrollregion=(0, 0, w, pad * 2 + rows * (cell + gap)))

    def on_red_grid_hover(self, event):
        c = self.red_canvas
        x, y = c.canvasx(event.x), c.canvasy(event.y)
        ds = None
        for obj in c.find_overlapping(x, y, x, y):
            for t in c.gettags(obj):
                if t.startswith("day_"):
                    ds = t[4:]
                    break
            if ds:
                break
        due = getattr(self, "_red_due_map", {})
        if ds:
            if ds != self._red_tip_ds:
                self._show_red_tip(event, ds, due.get(ds, []))
            else:
                self._move_red_tip(event)
        else:
            self._hide_red_tip()

    def _show_red_tip(self, event, ds, items):
        self._hide_red_tip()
        try:
            dd = datetime.strptime(ds, "%Y-%m-%d").date()
        except Exception:
            return
        wz = ["一", "二", "三", "四", "五", "六", "日"][dd.weekday()]
        delta = (dd - datetime.now().date()).days
        rel = "今天" if delta == 0 else (f"還有 {delta} 天" if delta > 0 else f"已過 {-delta} 天")
        head = f"{dd.month}/{dd.day}（週{wz}） {rel}"
        text = head + ("\n" + "\n".join(f"・{it['name']}" for it in items) if items else "")
        tip = tk.Toplevel(self.root)
        tip.wm_overrideredirect(True)
        tip.attributes("-topmost", True)
        tk.Label(tip, text=text, bg="#fffbcc", fg="#111111", font=("Arial", 9),
                 justify="left", relief="solid", bd=1, padx=6, pady=3).pack()
        self.red_tip = tip
        self._red_tip_ds = ds
        self._move_red_tip(event)

    def _move_red_tip(self, event):
        tip = getattr(self, "red_tip", None)
        if not tip:
            return
        try:
            tip.update_idletasks()
            tw, th = tip.winfo_reqwidth(), tip.winfo_reqheight()
            sw, sh = tip.winfo_screenwidth(), tip.winfo_screenheight()
            x = event.x_root + 14
            y = event.y_root + 16
            if x + tw > sw - 4:
                x = event.x_root - tw - 14
            if x < 4:
                x = 4
            if y + th > sh - 4:
                y = event.y_root - th - 14
            if y < 4:
                y = 4
            tip.geometry(f"+{x}+{y}")
        except Exception:
            pass

    def _hide_red_tip(self):
        if getattr(self, "red_tip", None):
            try:
                self.red_tip.destroy()
            except Exception:
                pass
            self.red_tip = None
        self._red_tip_ds = None

    def show_red_guide(self):
        guide_text = (
            "🚩 【猛的赤榜指南】\n\n"
            "• 上方「項目」用新增建立；點項目色塊可開啟詳情、累積打卡與目標設定。\n"
            "• 在「既定行事曆」新增項目時，勾選「同步赤榜」可一併設定並加入赤榜。\n"
            "• 點開項目每天可打卡一次（多一個綠色格子），滑鼠停在綠格可查看打卡日期。\n"
            "• 當天已打卡的項目會暫時排到最後面，跨入新的一天自動恢復原本排序。\n"
            "• 設定目標天數後，當累積打卡等於目標天數時會跳出恭喜並更新目標視窗。\n"
            "• 每個項目有專屬顏色，會顯示在下方它到期日的那一格。\n"
            "• 下方格子＝從今天到所選日期，一天一格、連續排列。\n"
            "• 黃框＝今天，灰＝已過，白＝未來；滑鼠移到任一格會浮出日期與倒數天數。\n\n"
            "THIS PAGE SINCE 115/07/16 RC"
        )
        messagebox.showinfo("猛的赤榜", guide_text)


    # --- 計時器：暖身 5 分鐘 → 碼表 + 番茄鐘循環 ---
    def _fmt(self, s):
        h, rem = divmod(max(0, s), 3600)
        m, sec = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{sec:02d}"

    def _show_time(self):
        p = self.timer_phase
        if p == 'idle':
            text, color, status = self._fmt(self.WARMUP_SEC), "#e74c3c", "暖身 5 分鐘"
        elif p == 'warmup':
            text, color, status = self._fmt(self.phase_remaining), "#e74c3c", "🔥 暖身倒數"
        elif p == 'focus':
            left = self.FOCUS_CYCLE_SEC - self.cycle_elapsed
            text, color = self._fmt(self.focus_elapsed), "#27ae60"
            status = f"🍅 專注｜{left // 60:02d}:{left % 60:02d}後休息"
        else:
            text, color, status = self._fmt(self.phase_remaining), "#3498db", "☕ 休息倒數"
        if p != 'idle' and not self.timer_running:
            status += "（暫停）"
        self.time_label.config(text=text, fg=color)
        self.lbl_phase.config(text=status)
        if hasattr(self, 'btn_start_pause'):
            if self.timer_running:
                self.btn_start_pause.config(text="暫停", bg="#f39c12")
            elif p != 'idle':
                self.btn_start_pause.config(text="繼續", bg="#2ecc71")
            else:
                self.btn_start_pause.config(text="開始", bg="#2ecc71")

    def show_timer_popup(self, title, message):
        if self.timer_popup is not None and self.timer_popup.winfo_exists():
            self.timer_popup.destroy()
        self.root.bell()

        pop = tk.Toplevel(self.root)
        pop.title(title)
        pop.attributes("-topmost", True)
        w, h = 300, 170
        cx = int((pop.winfo_screenwidth() - w) / 2)
        cy = int((pop.winfo_screenheight() - h) / 2)
        pop.geometry(f"{w}x{h}+{cx}+{cy}")
        pop.resizable(False, False)

        frame = tk.Frame(pop, padx=15, pady=10)
        frame.pack(expand=True, fill="both")
        tk.Label(frame, text=title, font=("Arial", 12, "bold"), fg="#2c3e50").pack(pady=(4, 4))
        tk.Label(frame, text=message, font=("Arial", 10), wraplength=260, justify="center").pack(pady=(0, 10))
        tk.Button(frame, text="好", command=pop.destroy, bg="#3498db", fg="white", width=10, relief="groove").pack()
        self.timer_popup = pop

    def _cancel_timer_job(self):
        if self._timer_job:
            try: self.root.after_cancel(self._timer_job)
            except Exception: pass
            self._timer_job = None

    def toggle_timer(self):
        if self.timer_running:
            self.stop_timer()
        else:
            self.start_timer()

    def start_timer(self):
        target = self.combo_target.get()
        if not target:
            messagebox.showwarning("警告", "請先在下拉選單選擇計時對象！")
            return
        if self.timer_running:
            return

        if target in self.plat_map and not self.done_var(target).get():
            self.done_var(target).set(True)
            self.handle_checkin(target, auto_jump=False)

        if self.timer_phase == 'idle':
            self.current_timer_target = target
            self.timer_phase = 'warmup'
            self.phase_remaining = self.WARMUP_SEC
            self.focus_elapsed = 0
            self.cycle_elapsed = 0
            self.pomodoro_count = 0
            self.session_work_sec = 0
            self.unrecorded = 0
            self.session_log = {}

        self.timer_running = True
        self._show_time()
        self._cancel_timer_job()
        self._timer_job = self.root.after(1000, self._tick)

    def stop_timer(self):
        if not self.timer_running:
            return
        self._cancel_timer_job()
        self.timer_running = False
        self.flush_record()
        self._show_time()

    def ask_end_choice(self):
        choice = None

        win = tk.Toplevel(self.root)
        win.title("結束計時")
        win.attributes("-topmost", True)
        win.resizable(False, False)
        w, h = 300, 170
        cx = int((win.winfo_screenwidth() - w) / 2)
        cy = int((win.winfo_screenheight() - h) / 2)
        win.geometry(f"{w}x{h}+{cx}+{cy}")

        m, s = divmod(self.session_work_sec, 60)
        frame = tk.Frame(win, padx=15, pady=10)
        frame.pack(expand=True, fill="both")
        tk.Label(frame, text="要結束這次計時嗎？", font=("Arial", 12, "bold"), fg="#2c3e50").pack(pady=(4, 4))
        tk.Label(frame, text=f"這次專注了 {m} 分 {s} 秒、{self.pomodoro_count} 顆番茄 🍅\n要把時間存進紀錄嗎？",
                 font=("Arial", 10), justify="center").pack(pady=(0, 10))

        def pick(value):
            nonlocal choice
            choice = value
            win.destroy()

        btns = tk.Frame(frame)
        btns.pack()
        tk.Button(btns, text="存檔", width=6, bg="#2ecc71", fg="white",
                  command=lambda: pick('save')).pack(side=tk.LEFT, padx=4)
        tk.Button(btns, text="放棄", width=6, bg="#e74c3c", fg="white",
                  command=lambda: pick('discard')).pack(side=tk.LEFT, padx=4)
        tk.Button(btns, text="取消", width=6,
                  command=lambda: pick(None)).pack(side=tk.LEFT, padx=4)

        win.protocol("WM_DELETE_WINDOW", lambda: pick(None))
        win.bind("<Escape>", lambda e: pick(None))
        win.transient(self.root)
        win.grab_set()
        win.focus_force()
        self.root.wait_window(win)
        return choice

    def rollback_session(self):
        if not self.session_log:
            return
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        for (target, day), sec in self.session_log.items():
            cursor.execute("SELECT daily_time, total_time, last_date FROM time_stats WHERE platform=?", (target,))
            row = cursor.fetchone()
            if not row:
                continue
            daily, total, last_date = row
            total = max(0, total - sec)
            if last_date == day:
                daily = max(0, daily - sec)
            cursor.execute("UPDATE time_stats SET daily_time=?, total_time=? WHERE platform=?",
                           (daily, total, target))
        conn.commit()
        conn.close()
        self.session_log = {}
        self.refresh_stats()
        self.update_today_accum_label()

    def end_timer(self):
        if self.timer_phase == 'idle':
            return

        was_running = self.timer_running
        self._cancel_timer_job()
        self.timer_running = False
        self.flush_record()
        self._show_time()

        choice = self.ask_end_choice()

        if choice is None:
            if was_running:
                self.timer_running = True
                self._timer_job = self.root.after(1000, self._tick)
            self._show_time()
            return

        work_sec = self.session_work_sec
        tomatoes = self.pomodoro_count
        if choice == 'discard':
            self.rollback_session()
        self.session_log = {}

        self.timer_running = False
        self.timer_phase = 'idle'
        self.phase_remaining = self.WARMUP_SEC
        self.focus_elapsed = 0
        self.cycle_elapsed = 0
        self.pomodoro_count = 0
        self.session_work_sec = 0
        self.unrecorded = 0
        self._show_time()

        if choice == 'save':
            if work_sec >= 60:
                self.show_timer_popup("本次結束", f"這次一共專注了 {work_sec // 60} 分鐘\n完成 {tomatoes} 顆番茄 🍅\n辛苦了！")
        else:
            m, s = divmod(work_sec, 60)
            self.show_timer_popup("已放棄這次紀錄", f"這次的 {m} 分 {s} 秒不會算進統計。")

    def _tick(self):
        if not self.timer_running:
            return

        if self.timer_phase in ('warmup', 'focus'):
            self.session_work_sec += 1
            self.unrecorded += 1
            if self.unrecorded >= 60:
                self.flush_record()

        if self.timer_phase == 'warmup':
            self.phase_remaining -= 1
            if self.phase_remaining <= 0:
                self.timer_phase = 'focus'
                self.focus_elapsed = self.WARMUP_SEC
                self.cycle_elapsed = 0
                self.show_timer_popup("✅ 暖身 5 分鐘完成！", "接下來改成碼表計時，\n每 25 分鐘會提醒你休息 5 分鐘。")

        elif self.timer_phase == 'focus':
            self.focus_elapsed += 1
            self.cycle_elapsed += 1
            if self.cycle_elapsed >= self.FOCUS_CYCLE_SEC:
                self.pomodoro_count += 1
                self.timer_phase = 'break'
                self.phase_remaining = self.BREAK_SEC
                self.show_timer_popup(f"🍅 完成第 {self.pomodoro_count} 顆番茄！", "休息 5 分鐘，\n起來走走、喝口水。")

        elif self.timer_phase == 'break':
            self.phase_remaining -= 1
            if self.phase_remaining <= 0:
                self.timer_phase = 'focus'
                self.cycle_elapsed = 0
                self.show_timer_popup("☀️ 休息結束", "碼表繼續計時，回來吧！")

        self._show_time()
        self._timer_job = self.root.after(1000, self._tick)

    def on_target_changed(self, event=None):
        new = self.combo_target.get()
        if new == self.current_timer_target:
            return
        if self.timer_phase != 'idle':
            self.flush_record()
        self.current_timer_target = new

    def flush_record(self):
        if self.unrecorded > 0:
            self.record_time(self.unrecorded)
        self.unrecorded = 0

    def record_time(self, seconds):
        target = self.current_timer_target or self.combo_target.get()
        if not target or target not in self.plat_map:
            return

        today = datetime.now().strftime('%Y-%m-%d')
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT daily_time, total_time, last_date FROM time_stats WHERE platform=?", (target,))
        row = cursor.fetchone()
        
        if row:
            daily_time, total_time, last_date = row[0], row[1], row[2]
        else:
            daily_time, total_time, last_date = 0, 0, '2000-01-01'
        
        if last_date != today: daily_time = 0 
        cursor.execute("UPDATE time_stats SET daily_time=?, total_time=?, last_date=? WHERE platform=?", 
                       (daily_time + seconds, total_time + seconds, today, target))
        conn.commit()
        conn.close()

        key = (target, today)
        self.session_log[key] = self.session_log.get(key, 0) + seconds

        self.refresh_stats()
        self.update_today_accum_label()

    def on_close(self):
        try:
            self._cancel_timer_job()
        except Exception:
            pass
        try:
            self.flush_record()
        except Exception:
            pass
        try:
            if hasattr(self, "float_draw") and self.float_draw:
                self.float_draw.close()
        except Exception:
            pass
        self.root.destroy()


    # --- 打卡邏輯 ---
    def handle_checkin(self, platform, auto_jump=True):
        is_checked = self.done_var(platform).get()
        today = datetime.now().strftime('%Y-%m-%d')
        
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT current_streak, last_checkin, prev_checkin FROM streaks WHERE platform=?", (platform,))
        streak, last_date, prev_date = cursor.fetchone()
        
        if is_checked:
            if last_date != today:
                streak = streak + 1 
                cursor.execute("UPDATE streaks SET current_streak=?, last_checkin=?, prev_checkin=?, manually_unchecked_date='2000-01-01' WHERE platform=?", (streak, today, last_date, platform))
            else:
                cursor.execute("UPDATE streaks SET manually_unchecked_date='2000-01-01' WHERE platform=?", (platform,))
        else:
            if last_date == today:
                streak = max(0, streak - 1)
                cursor.execute("UPDATE streaks SET current_streak=?, last_checkin=?, manually_unchecked_date=? WHERE platform=?", (streak, prev_date, today, platform))
            else:
                cursor.execute("UPDATE streaks SET manually_unchecked_date=? WHERE platform=?", (today, platform))
                
        any_checked = any(self.done_var(p).get() for p in self.plat_map)
        if any_checked:
            cursor.execute("INSERT OR IGNORE INTO activity_log (date) VALUES (?)", (today,))
        else:
            cursor.execute("DELETE FROM activity_log WHERE date=?", (today,))
            
        conn.commit()
        conn.close()

        self.root.after_idle(self.render_checkin_panel)

        if auto_jump and is_checked and self.combo_target.get() == platform:
            self.update_target_default()
        self.refresh_stats()

    def load_daily_status(self):
        today = datetime.now().strftime('%Y-%m-%d')
        today_md = datetime.now().strftime('%m-%d')
        tw_year = datetime.now().year - 1911
        today_tw = f"{tw_year}-{today_md}"
        
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        for plat in self.plat_map:
            cursor.execute("SELECT last_checkin FROM streaks WHERE platform=?", (plat,))
            row = cursor.fetchone()
            if row and row[0] == today:
                self.done_var(plat).set(True)
                
        cursor.execute("SELECT manually_unchecked_date FROM streaks WHERE platform='C++'")
        cpp_m_row = cursor.fetchone()
        cpp_manually_unchecked = cpp_m_row[0] if cpp_m_row else '2000-01-01'

        cursor.execute("SELECT COUNT(*) FROM contests WHERE type='CF' AND date=?", (today_tw,))
        has_cf_today = cursor.fetchone()[0] > 0
        conn.close()      # ★v16：先關掉連線再打卡，不然會 database is locked

        if cpp_manually_unchecked != today and has_cf_today and not self.cpp_done.get():
            self.cpp_done.set(True)
            self.handle_checkin('C++', auto_jump=False)

        self.render_checkin_panel()
        self.update_target_default()

    def show_guide(self):
        panel_key = self.float_draw.panel_hotkey_text or "（目前沒有可用的快捷鍵）"

        guide_text = (
            "🏆 【每日指南】\n"
            "\n"
            "✅ 今日任務\n"
            "• 一次只顯示一項，打勾後才會出現下一項。\n"
            "• 順序：英文 → C++ → 專案 → 課業 → 資安\n"
            "• 點「▼ 其他項目」可以手動勾選任何一項。\n"
            "• 雙擊項目名稱，可以看上次打卡日期。\n"
            "\n"
            "⏱️ 計時器\n"
            "• 按「開始」：先倒數 5 分鐘暖身，同時自動幫該項目打勾。\n"
            "• 暖身結束 → 改成碼表往上數，每 25 分鐘提醒休息 5 分鐘。\n"
            "• 中途切換項目不會中斷，之後的時間會記到新項目。\n"
            "• 按「結束」會詢問：\n"
            "    存檔 → 保留這次的時間\n"
            "    放棄 → 這次的時間不算進統計\n"
            "    取消 → 回去繼續計時\n"
            "\n"
            "🕐 時程與計畫\n"
            "• 一天從早上 6 點開始，預設顯示到 22 點。\n"
            "• 深夜 23~05 點要從左下「＋時段」勾選才會顯示，過了自動消失。\n"
            "• 不論今日或明日，都只能編輯「現在這兩小時」。\n"
            "• 每天早上 6 點，明日的時程與計畫會自動變成今日。\n"
            "\n"
            "📅 賽事與補題\n"
            "• Other 類別可以自訂分類名稱，並單獨篩選。\n"
            "• 新增時可勾選「同步赤榜」並編輯相關參數。\n"
            "• 在「戰力與補題」雙擊比賽，可以勾選每一題的補題進度。\n"
            "• 在「每日安排」雙擊既定事項，可以切換灰色 / 原本。\n"
            "\n"
            "💪 每日安排（自我精進）\n"
            "• 每天（含跨日）會自動長出『刷題』和『聽英文』兩個項目。\n"
            "• 單擊 = 完成打勾（變灰）；雙擊 = 直接刪掉（不想做就讓它消失，別內耗）。\n"
            "• 昨天沒做完的不會消失，只有前天以上的才會自動清掉（最多補救今天+昨天）。\n"
            "\n"
            "🚩 猛的赤榜\n"
            "• 記錄一直想做、但還沒實現的願望與重要期限。\n"
            "• 點色塊可編輯名稱 / 到期日 / 技能提升 / 價值感 / 累積打卡與目標天數。\n"
            "\n"
            "✎ 懸浮畫筆\n"
            "【開關】\n"
            f"• {HOTKEY_TEXT}（任何地方）：開始 / 停止畫\n"
            f"• {panel_key}（任何地方）：顯示 / 隱藏工具列，不影響畫畫\n"
            "• 右下角 ✎ 按鈕：叫出 / 收起工具列\n"
            "• 右下角「自動開啟畫筆」：取消勾選後，下次開程式不會自動跳出\n"
            "• 按住工具列左邊的 ≡ 可以拖動位置\n"
            "【工具】\n"
            "• 筆：畫線\n"
            "• 框：拉框選取 → 拖框內移動、拖四角或四邊的小方塊自由拉伸\n"
            "• 擦：碰到的整條線直接擦掉\n"
            "• Tab 切換 筆 → 框 → 擦，Shift+Tab 反方向\n"
            "• 滑鼠右鍵：切換顏色\n"
            "【編輯】\n"
            "• Ctrl+A：全選\n"
            "• Delete：刪除框選的線\n"
            "• Ctrl+Z：上一步 Ctrl+Y：下一步\n"
            "• Esc：有選取 → 取消選取；沒選取 → 結束畫畫\n"
            "• 畫的內容會自動保存，下次開啟還在。\n"
            "\n"
            "（本地 db 好耶！）\n"
            "SINCE 115/07/16 RC"
        )
        messagebox.showinfo("每日生存證明", guide_text)

    def update_target_default(self):
        nxt = next((p for p in self.task_order if not self.done_var(p).get()), None)
        if nxt is None:
            if not self.combo_target.get():
                self.combo_target.set(self.task_order[0])
                self.on_target_changed()
            return
        if self.combo_target.get() != nxt:
            self.combo_target.set(nxt)
            self.on_target_changed()

    def check_cross_day(self):
        today = datetime.now().strftime('%Y-%m-%d')
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT value FROM app_config WHERE key='last_startup'")
        last_startup = cursor.fetchone()[0]
        
        if last_startup != today:
            for plat in self.plat_map:
                self.done_var(plat).set(False)
            cursor.execute("UPDATE app_config SET value=? WHERE key='last_startup'", (today,))
            conn.commit()

            self.render_checkin_panel()
            self.update_target_default()
            self.refresh_stats()
            self.update_today_accum_label()
            if hasattr(self, 'red_chip_frame'):
                self.cal_ranges = self._calc_cal_ranges()   # ★v16：跨年後重算範圍，不然格子會變空白
                self.render_red_chips()
                self.render_red_grid()
            self.draw_calendar()                            # ★v16：「今天」的紅圈也要換到新的一天
            # ★v13：跨日 → 補上今天的每日安排項目、清掉前天以上的，並重畫
            self.ensure_daily_study_items()
            if hasattr(self, 'study_canvas'):
                self.draw_study_calendar()

        conn.close()

        if self.shift_timeline_if_needed():
            self.render_hourly_timeline()

        # 即時檢查是否有項目剛過期（不必重啟程式就會跳提醒）；兩頁各自獨立檢查
        # ★v17：不能用 after_idle —— 啟動時它會搶在主視窗顯示「之前」執行，
        #        對話框一等待，主視窗就永遠不出來。改成過一下再檢查
        self.root.after(700, self.check_expired_red_safe)
        self.root.after(700, self.check_expired_study_safe)

        self.root.after(60000, self.check_cross_day)

    def show_last_checkin(self, event, platform):
        self.close_popup()
        self.ignore_next_click = True
        self.root.after(200, lambda: setattr(self, 'ignore_next_click', False))
        
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT last_checkin, current_streak, prev_checkin FROM streaks WHERE platform=?", (platform,))
        row = cursor.fetchone()
        conn.close()
        
        if not row: return
        last_checkin, streak, prev_checkin = row
        today = datetime.now().strftime('%Y-%m-%d')
        prev_date = (prev_checkin if prev_checkin != '2000-01-01' else "無") if last_checkin == today else (last_checkin if last_checkin != '2000-01-01' else "無")
            
        self.checkin_popup = tk.Toplevel(self.root)
        self.checkin_popup.wm_overrideredirect(True) 
        self.checkin_popup.attributes("-topmost", True)
        
        x = event.x_root + 15
        y = event.y_root + 15
        self.checkin_popup.geometry(f"+{x}+{y}")
        
        lbl = tk.Label(self.checkin_popup, text=f"上次打卡: {prev_date}", 
                       bg="#fffae6", fg="#d35400", borderwidth=1, relief="solid", 
                       font=("Arial", 9), padx=5, pady=2)
        lbl.pack()
        self.popup_timer = self.root.after(1000, self.close_popup)

    def close_popup(self, event=None):
        if getattr(self, 'popup_timer', None):
            self.root.after_cancel(self.popup_timer)
            self.popup_timer = None
        if getattr(self, 'checkin_popup', None):
            try: self.checkin_popup.destroy()
            except Exception: pass
            self.checkin_popup = None
            
    def close_popup_on_click(self, event):
        if getattr(self, 'ignore_next_click', False): return
        if getattr(self, 'checkin_popup', None) and self.checkin_popup.winfo_exists():
            try:
                if event.widget == self.checkin_popup or event.widget.master == self.checkin_popup:
                    return
            except Exception: pass
            self.close_popup()

    def on_tree_double_click(self, event):
        selected = self.tree.selection()
        if not selected: return
        item = self.tree.item(selected[0])
        cid = item['values'][0]
        if not str(cid).strip(): return
        
        if self.upd_win and self.upd_win.winfo_exists():
            self.upd_win.lift()
            return
            
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT type, probs, solved, up_done, c_num, div, date FROM contests WHERE id=?", (cid,))
        row = cursor.fetchone()
        conn.close()
        
        ctype, cur_probs, cur_solved, cur_up_done, cur_cnum, cur_div, full_date = row
        is_lc = (ctype == "LC")
        is_cpe = (ctype == "CPE")
        is_cf = (ctype == "CF")
        is_other = (ctype == "Other")
        
        if not cur_probs:
            if is_lc: cur_probs = "1-4"
            elif is_cpe: cur_probs = "1-7"
            elif is_cf: cur_probs = "A-F"
            else: cur_probs = ""
            
        cur_solved = cur_solved if cur_solved else ""
        cur_up_done = cur_up_done if cur_up_done else ""

        self.upd_win = tk.Toplevel(self.root)
        self.upd_win.title("更新進度")
        x = self.root.winfo_x() - 50
        y = self.root.winfo_y() + 50
        self.upd_win.geometry(f"250x260+{x}+{y}")
        self.upd_win.attributes('-topmost', True)
        
        header_frame = tk.Frame(self.upd_win)
        header_frame.pack(pady=5)
        
        tk.Label(header_frame, text=f"{ctype} ", font=("Arial", 10, "bold")).grid(row=0, column=0)
        
        if is_other:
            lbl_cnum = tk.Label(header_frame, text=cur_div if cur_div else "(未填)", font=("Arial", 10, "bold", "underline"), fg="#3498db", cursor="hand2")
            lbl_cnum.grid(row=0, column=1)
            ent_cnum = tk.Entry(header_frame, width=8, font=("Arial", 10))
            ent_cnum.insert(0, cur_div)
        else:
            lbl_cnum = tk.Label(header_frame, text=cur_cnum if cur_cnum else "(未填)", font=("Arial", 10, "bold", "underline"), fg="#3498db", cursor="hand2")
            lbl_cnum.grid(row=0, column=1)
            ent_cnum = tk.Entry(header_frame, width=5, font=("Arial", 10))
            ent_cnum.insert(0, cur_cnum)
        
        tk.Label(header_frame, text=" (", font=("Arial", 10, "bold")).grid(row=0, column=2)
        lbl_date = tk.Label(header_frame, text=full_date, font=("Arial", 10, "bold", "underline"), fg="#3498db", cursor="hand2")
        lbl_date.grid(row=0, column=3)
        tk.Label(header_frame, text=")", font=("Arial", 10, "bold")).grid(row=0, column=4)
        
        ent_date = tk.Entry(header_frame, width=8, font=("Arial", 10))
        ent_date.insert(0, full_date)
        
        def on_date_double_click(e):
            lbl_date.grid_forget()
            ent_date.grid(row=0, column=3)
            ent_date.focus_set()
            
        def on_date_focus_out(e):
            ent_date.grid_forget()
            new_val = ent_date.get().strip()
            lbl_date.config(text=new_val if new_val else full_date)
            lbl_date.grid(row=0, column=3)

        lbl_date.bind("<Double-1>", on_date_double_click)
        ent_date.bind("<FocusOut>", on_date_focus_out)
        ent_date.bind("<Return>", on_date_focus_out)

        def on_cnum_double_click(e):
            lbl_cnum.grid_forget()
            ent_cnum.grid(row=0, column=1)
            ent_cnum.focus_set()
            
        def on_cnum_focus_out(e):
            ent_cnum.grid_forget()
            new_val = ent_cnum.get().strip()
            lbl_cnum.config(text=new_val if new_val else "(未填)")
            lbl_cnum.grid(row=0, column=1)
            
        lbl_cnum.bind("<Double-1>", on_cnum_double_click)
        ent_cnum.bind("<FocusOut>", on_cnum_focus_out)
        ent_cnum.bind("<Return>", on_cnum_focus_out)

        lbl_p_text = "題目範圍 (例 1-7):" if is_cpe else ("題目範圍 (例 1-4):" if is_lc else "題目範圍 (例 A-F):")
        tk.Label(self.upd_win, text=lbl_p_text, font=("Arial", 8)).pack()
        ent_probs = tk.Entry(self.upd_win, width=12)
        ent_probs.insert(0, cur_probs)
        ent_probs.pack()
        
        lbl_s_text = "賽中解出 (例 124):" if (is_lc or is_cpe) else "賽中解出 (例 ACD):"
        tk.Label(self.upd_win, text=lbl_s_text, font=("Arial", 8)).pack()
        ent_solved = tk.Entry(self.upd_win, width=12)
        ent_solved.insert(0, cur_solved)
        ent_solved.pack()
        
        chk_frame = tk.Frame(self.upd_win)
        chk_frame.pack(pady=5)
        chk_vars = {}
        
        def generate_boxes(*args):
            for widget in chk_frame.winfo_children():
                widget.destroy()
            chk_vars.clear()
            
            p_str = ent_probs.get().upper().replace("~", "-")
            s_str = ent_solved.get().upper().replace(" ", "").replace(",", "")
            
            all_probs = []
            if '-' in p_str:
                parts = p_str.split('-')
                if len(parts) == 2:
                    start, end = parts[0], parts[1]
                    if start.isdigit() and end.isdigit():
                        all_probs = [str(i) for i in range(int(start), int(end)+1)]
                    elif start.isalpha() and end.isalpha():
                        all_probs = [chr(i) for i in range(ord(start), ord(end)+1)]
            
            if not all_probs and p_str:
                all_probs = list(p_str)
                
            solved_list = list(s_str)
            missing = [p for p in all_probs if p not in solved_list]
            
            for p in missing:
                var = tk.BooleanVar(value=(p in cur_up_done))
                chk_vars[p] = var
                tk.Checkbutton(chk_frame, text=f"題 {p}", variable=var).pack(anchor="w")

        ent_probs.bind('<KeyRelease>', generate_boxes)
        ent_solved.bind('<KeyRelease>', generate_boxes)
        generate_boxes()
        
        def save_update():
            p_val = ent_probs.get().upper().replace("~", "-")
            s_val = ent_solved.get().upper().replace(" ", "").replace(",", "")
            u_val = "".join([p for p, var in chk_vars.items() if var.get()])
            new_date = self._parse_date_input(ent_date.get(), full_date)
            if not new_date:      # ★v16：擋掉空白或錯誤日期，否則統計頁會壞掉、下次打不開
                messagebox.showerror("錯誤", "日期格式錯誤 (例: 0718 或 115-07-18)", parent=self.upd_win)
                return
            
            conn = sqlite3.connect(DB_FILE)
            cursor = conn.cursor()
            
            if is_other:
                new_div = ent_cnum.get().strip()
                cursor.execute("UPDATE contests SET probs=?, solved=?, up_done=?, div=?, date=? WHERE id=?", 
                               (p_val, s_val, u_val, new_div, new_date, cid))
                if new_div:
                    cursor.execute("INSERT OR IGNORE INTO other_categories (name) VALUES (?)", (new_div,))
            else:
                new_cnum = ent_cnum.get().strip()
                cursor.execute("UPDATE contests SET probs=?, solved=?, up_done=?, c_num=?, date=? WHERE id=?", 
                               (p_val, s_val, u_val, new_cnum, new_date, cid))

            if new_date != full_date:      # 日期有改 → 同步的赤榜項目也跟著改
                cursor.execute("UPDATE red_list SET due_date=? WHERE contest_id=?",
                               (self._tw_date_to_iso(new_date), cid))
                
            conn.commit()
            conn.close()
            self.refresh_stats()
            self.draw_calendar()
            self.draw_study_calendar()
            self.render_red_chips()
            self.render_red_grid()
            self.upd_win.destroy()
            
        tk.Button(self.upd_win, text="儲存", command=save_update, bg="#2ecc71", fg="white").pack(pady=10)

if __name__ == "__main__":
    root = tk.Tk()
    app = CPTrackerApp(root)
    root.mainloop()