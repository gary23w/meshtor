"""Orbit catch. Edit SPEED or GRAVITY, then start again with python3 orbit.py."""
import random
import time
import tkinter as tk

W, H = 600, 400
SPEED = 400
GRAVITY = 135


class Orbit:
    def __init__(self, window):
        self.window = window
        window.title("Orbit catch")
        self.screen = tk.Canvas(window, width=W, height=H, bg="#0e0c16", highlightthickness=0)
        self.screen.pack()
        self.keys = set()
        for i in range(62):
            x, y = i * 171 % W, i * i * 11 % H
            self.screen.create_oval(x, y, x + 2, y + 2, fill="#655a62", width=0)
        for x in range(-200, W + 201, 50):
            self.screen.create_line(W / 2, 275, x, H, fill="#382333")
        for j in range(10):
            y = 275 + 1.6 * j * j
            self.screen.create_line(0, y, W, y, fill="#382333")
        window.bind("<KeyPress>", self.press)
        window.bind("<KeyRelease>", lambda e: self.keys.discard(e.keysym))
        window.bind("<FocusOut>", self.pause)
        self.paused = True
        self.reset()
        self.frame()

    def reset(self):
        self.x, self.score, self.lives = W // 2, 0, 3
        self.launch()

    def launch(self):
        self.y = 52
        self.ball = random.randrange(60, W - 60)
        self.dx, self.dy = random.choice([-75, 75]), 75 + min(230, self.score * 9)

    def pause(self, *_):
        self.keys.clear()
        self.paused = True

    def press(self, event):
        if event.keysym == "space" and "space" not in self.keys:
            if not self.lives:
                self.reset()
            self.paused = not self.paused
        if event.keysym == "Escape":
            self.window.destroy()
        self.keys.add(event.keysym)

    def step(self, dt):
        move = ("Right" in self.keys) - ("Left" in self.keys)
        self.x = min(W - 40, max(40, self.x + move * SPEED * dt))
        self.dy += GRAVITY * dt
        self.y += self.dy * dt
        self.ball += self.dx * dt
        if self.ball <= 11 or self.ball >= W - 11:
            self.dx *= -1
            self.ball = max(11, min(W - 11, self.ball))
        if 321 < self.y < 346 and abs(self.x - self.ball) <= 43:
            self.score += 1
            self.launch()
        if self.y > H:
            self.lives -= 1
            if not self.lives:
                self.pause()
            self.launch()

    def frame(self):
        now = time.monotonic()
        if not self.paused:
            self.step(min(.035, now - self.last))
        self.last = now
        c = self.screen
        c.delete("sprite")
        x, y = self.ball, self.y
        for s in (17, 10):
            c.create_oval(x-s, y-s, x+s, y+s, fill="#573127" if s > 10 else "#ffae54",
                          outline="#ff752e", tags="sprite")
        for side in (-1, 1):
            c.create_line(self.x, 342, self.x+side*31, 342, self.x+side*40, 330,
                          fill="#86ffdc", width=6, tags="sprite")
        c.create_text(24, 22, anchor="w", text=f"ORBIT   /   {self.score:03}           LIVES   {self.lives}",
                      font=("DejaVu Sans Mono", 13, "bold"), fill="#fff3d4", tags="sprite")
        if self.paused:
            c.create_text(W/2, 189, justify="center", text=("Round over\n" if not self.lives else "Catch the embers\n")
                          + "Left and Right to move    ·    Space to play or pause",
                          font=("DejaVu Sans", 13), fill="#fff3d4", tags="sprite")
        self.window.after(80 if self.paused else 16, self.frame)


if __name__ == "__main__":
    root = tk.Tk()
    Orbit(root)
    root.mainloop()
