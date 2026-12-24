import math, os, subprocess, threading
import chess
from kivy.app import App
from kivy.clock import mainthread
from kivy.core.window import Window
from kivy.graphics import Color, Rectangle, Ellipse, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.slider import Slider
from kivy.uix.widget import Widget
from kivy.utils import get_color_from_hex as hexc

FONT = "cjk.ttf"
BG, CARD, KEY, FG = "#1e1e2e", "#282a36", "#44475a", "#f8f8f2"


class Engine:
    def __init__(self):
        from jnius import autoclass
        act = autoclass("org.kivy.android.PythonActivity").mActivity
        path = os.path.join(act.getApplicationInfo().nativeLibraryDir, "libstockfish.so")
        self.p = subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, bufsize=1)
        self.lock = threading.Lock()
        self.send("uci"); self.read("uciok")

    def send(self, s):
        self.p.stdin.write(s + "\n"); self.p.stdin.flush()

    def read(self, key):
        cp = 0
        for line in self.p.stdout:
            t = line.split()
            if "score" in t:
                i = t.index("score")
                v = int(t[i + 2])
                cp = v if t[i + 1] == "cp" else (10000 if v > 0 else -10000)
            if line.startswith(key):
                return t, cp
        raise RuntimeError("引擎已結束")

    def search(self, fen, skill, ms):
        with self.lock:
            self.send(f"setoption name Skill Level value {skill}")
            self.send(f"position fen {fen}")
            self.send(f"go movetime {ms}")
            t, cp = self.read("bestmove")
            return t[1], cp


def card(widget, color, radius=10):
    with widget.canvas.before:
        Color(*hexc(color))
        r = RoundedRectangle(radius=[dp(radius)])
    widget.bind(pos=lambda w, v: setattr(r, "pos", v), size=lambda w, v: setattr(r, "size", v))


def button(text, fn, color=KEY, fg=FG):
    b = Button(text=text, font_name=FONT, background_normal="", background_down="",
               background_color=(0, 0, 0, 0), color=hexc(fg))
    card(b, color)
    b.bind(on_release=lambda _: fn())
    return b


def label(text="", color=FG, **kw):
    return Label(text=text, font_name=FONT, color=hexc(color), **kw)


class Board(Widget):
    def __init__(self, game, **kw):
        super().__init__(**kw)
        self.game = game
        self.bind(pos=lambda *_: self.draw(), size=lambda *_: self.draw())

    def geometry(self):
        s = min(self.width, self.height) / 8
        return s, self.center_x - 4 * s, self.center_y - 4 * s

    def draw(self):
        g, board = self.game, self.game.board
        s, x0, y0 = self.geometry()
        last = board.peek() if board.move_stack else None
        targets = {m.to_square for m in board.legal_moves if m.from_square == g.sel}
        self.canvas.clear()
        with self.canvas:
            for sq in chess.SQUARES:
                f, r = chess.square_file(sq), chess.square_rank(sq)
                x = x0 + s * (7 - f if g.flipped else f)
                y = y0 + s * (7 - r if g.flipped else r)
                color = "#eae9d2" if (f + r) % 2 else "#4b7399"
                if last and sq in (last.from_square, last.to_square):
                    color = "#cdd26a"
                if g.hint and sq in (g.hint.from_square, g.hint.to_square):
                    color = "#bd93f9"
                if sq == g.sel:
                    color = "#769656"
                Color(*hexc(color)); Rectangle(pos=(x, y), size=(s, s))
                p = board.piece_at(sq)
                if p:
                    name = ("w" if p.color else "b") + p.symbol().upper()
                    Color(1, 1, 1, 1)
                    Rectangle(source=f"pieces/{name}.png", pos=(x, y), size=(s, s))
                if sq in targets:
                    Color(0, 0, 0, .28)
                    Ellipse(pos=(x + s * .36, y + s * .36), size=(s * .28, s * .28))

    def on_touch_down(self, touch):
        s, x0, y0 = self.geometry()
        f, r = int((touch.x - x0) // s), int((touch.y - y0) // s)
        if 0 <= f < 8 and 0 <= r < 8:
            if self.game.flipped:
                f, r = 7 - f, 7 - r
            self.game.tap(chess.square(f, r))
            return True
        return False


class Root(BoxLayout):
    def __init__(self, **kw):
        super().__init__(orientation="vertical", padding=[dp(8), dp(36), dp(8), dp(16)],
                         spacing=dp(8), **kw)
        self.board, self.sel, self.hint, self.best = chess.Board(), None, None, None
        self.engine, self.gid, self.flipped, self.error = None, 0, False, ""
        self.status = label(size_hint_y=None, height=dp(44), font_size="18sp", bold=True)
        card(self.status, CARD)
        self.score = label("評分 0.0", "#8be9fd", size_hint_y=None, height=dp(22))
        self.bar = Widget(size_hint_y=None, height=dp(8))
        self.bar.bind(pos=lambda *_: self.draw_bar(), size=lambda *_: self.draw_bar())
        self.white = .5
        self.view = Board(self, size_hint_y=None)
        self.view.bind(width=lambda w, v: setattr(w, "height", v))
        self.moves = label(color="#bfc3d9", halign="left", valign="top", padding=(dp(10), dp(8)))
        self.moves.bind(size=lambda w, v: setattr(w, "text_size", v))
        card(self.moves, CARD)
        level = BoxLayout(size_hint_y=None, height=dp(40))
        self.lv = label("等級 0", size_hint_x=.3)
        self.level = Slider(min=0, max=20, value=0, step=1)
        self.level.bind(value=lambda _, v: setattr(self.lv, "text", f"等級 {int(v)}"))
        level.add_widget(self.lv); level.add_widget(self.level)
        row = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(6))
        for args in (("悔棋", self.undo, "#ffb86c", BG), ("提示", self.show_hint, "#bd93f9", BG),
                     ("翻轉", self.flip, "#8be9fd", BG), ("新局", self.new, "#ff5555")):
            row.add_widget(button(*args))
        for w in (self.status, self.score, self.bar, self.view, self.moves, level, row):
            self.add_widget(w)
        try:
            self.engine = Engine()
        except Exception as e:
            self.error = f"引擎啟動失敗：{e}"
        self.draw()

    def draw_bar(self):
        self.bar.canvas.clear()
        with self.bar.canvas:
            Color(*hexc(KEY)); Rectangle(pos=self.bar.pos, size=self.bar.size)
            Color(1, 1, 1, 1); Rectangle(pos=self.bar.pos, size=(self.bar.width * self.white, self.bar.height))

    def draw(self):
        b = self.board
        if self.error:
            self.status.text = self.error
        elif b.is_game_over():
            self.status.text = "對局結束 " + b.result()
        else:
            text = "請走棋（白方）" if b.turn else "引擎思考中…"
            self.status.text = text + ("　將軍" if b.is_check() else "")
        self.moves.text = chess.Board().variation_san(b.move_stack[-16:]) if len(b.move_stack) <= 16 \
            else "…　" + self.recent()
        self.view.draw()

    def recent(self):
        old = self.board.copy()
        tail = [old.pop() for _ in range(16)][::-1]
        return old.variation_san(tail)

    def tap(self, sq):
        b = self.board
        if not b.turn or b.is_game_over():
            return
        p = b.piece_at(sq)
        if p and p.color == b.turn:
            self.sel = sq
        elif self.sel is not None:
            try:
                b.push(b.find_move(self.sel, sq))
            except ValueError:
                return
            self.sel = self.hint = self.best = None
            self.think()
        self.draw()

    def think(self):
        self.gid += 1
        if self.engine and not self.board.is_game_over():
            threading.Thread(target=self.run, daemon=True,
                             args=(self.board.fen(), int(self.level.value), self.gid)).start()

    def run(self, fen, skill, gid):
        try:
            self.done(self.engine.search(fen, skill, 500)[0], gid)
        except Exception as e:
            self.fail(str(e))

    @mainthread
    def done(self, uci, gid):
        if gid != self.gid:
            return
        self.board.push_uci(uci); self.draw()
        if not self.board.is_game_over():
            threading.Thread(target=self.analyse, args=(self.board.fen(), gid), daemon=True).start()

    def analyse(self, fen, gid):
        try:
            self.evaluated(*self.engine.search(fen, 20, 400), gid)
        except Exception as e:
            self.fail(str(e))

    @mainthread
    def evaluated(self, uci, cp, gid):
        if gid == self.gid:
            self.best = chess.Move.from_uci(uci)
            self.white = 1 / (1 + math.exp(-.00368 * cp))
            self.score.text = f"評分 {cp / 100:+.1f}" if abs(cp) < 10000 else "將殺在即"
            self.draw_bar()

    @mainthread
    def fail(self, msg):
        self.error = "引擎錯誤：" + msg
        self.draw()

    def show_hint(self):
        self.hint = self.best or self.hint
        if not self.best:
            self.score.text = "走一步之後才有提示"
        self.draw()

    def flip(self):
        self.flipped = not self.flipped
        self.draw()

    def reset_marks(self):
        self.gid += 1
        self.sel = self.hint = self.best = None
        self.white, self.score.text = .5, "評分 --"
        self.draw_bar(); self.draw()

    def undo(self):
        if self.board.move_stack:
            self.board.pop()
        if not self.board.turn and self.board.move_stack:
            self.board.pop()
        self.reset_marks()

    def new(self):
        self.board.reset()
        self.reset_marks()


class ChessApp(App):
    def build(self):
        Window.clearcolor = hexc(BG)
        return Root()


ChessApp().run()
