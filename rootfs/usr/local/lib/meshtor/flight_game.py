"""Small offline flight games. Simulation runs independently of the display rate."""
from math import cos, sin
from pathlib import Path
import sys

TITLES = {"rush": "Meridian Rush", "patrol": "Vesper Patrol"}
STEP = 1 / 120
GATES = 36
LANES = (-5., 0., 5.)


def clamp(x, limit):
    return max(-limit, min(limit, x))


def checkpoint(i):
    """A reproducible slalom. The red barrier never occupies the gold lane."""
    lane = (1, 0, 1, 2, 1, 2, 0, 1, 0, 2, 1, 0)[i % 12]
    if i // 12 == 1:
        lane = 2 - lane
    avoid = (lane + 1 + (i // 3 + i) % 2) % 3
    return 77. + 65.*i, LANES[lane], LANES[avoid]


class Flight:
    def __init__(self, mode):
        self.mode = mode
        self.title = TITLES[mode]
        self.patrol = mode == "patrol"
        self.state = "title"
        self.held = set()
        self.t = self.acc = 0.
        self.x = self.vx = self.vy = self.roll = self.distance = 0.
        self.y = 0. if self.patrol else 1.85
        self.score = self.hits = self.combo = self.passed = 0
        self.level, self.lives, self.energy = 1, 4, 1.
        self.burst = self.damage = self.cool = 0.
        self.notice = ""
        self.shots, self.enemy, self.sparks, self.repair = [], [], [], []
        self.speed = 52.
        if self.patrol:
            self.wave()

    def start(self):
        self.__init__(self.mode)
        self.state = "playing"

    def pause(self):
        self.held.clear()
        if self.state == "playing":
            self.state = "paused"

    def press(self, key):
        if key == "r":
            self.start()
        elif key in ("escape", "p") and self.state == "playing":
            self.pause()
        elif key in ("space", "return", "p") and self.state == "paused":
            self.state = "playing"
        elif key in ("space", "return") and self.state != "playing":
            self.start()
        elif key == "escape":
            return "close"
        elif key in ("left", "right", "up", "down", "space") and self.state == "playing":
            self.held.add(key)

    def award(self, points, message):
        self.score += points
        self.notice = message
        self.burst = .68

    def hurt(self):
        if self.damage > 0:
            return
        self.lives -= 1
        self.combo = 0
        self.damage = .84
        self.award(0, "SHIELD HIT")
        if self.lives <= 0:
            self.state = "lost"

    def wave(self):
        self.drones = list(range(3 + 2*self.level))
        self.next_shot, self.turn = self.t + 1.8, 0
        self.enemy.clear()
        self.shots.clear()
        self.repair.clear()

    def drone(self, i):
        # Flyers weave on two distinct depth planes.
        phase = self.t * (.58 + .12*self.level) + i*2.4
        x = ((i+2) % 5-2)*3.8 + 1.35*sin(phase)
        y = (2.7 if i >= 5 else -1.1) + 1.13*cos(phase*1.4)
        return x, y, 17.+i%3*3.+2.*sin(phase*.6), .29*cos(phase)

    def advance(self, delta):
        if self.state == "title":
            self.t += min(.1, delta)
            if not self.patrol:
                self.distance = (self.distance + delta*19) % (65*12)
                self.x = 2.6*sin(self.t*.87)
                self.roll = -.13*cos(self.t*.87)
            return
        if self.state != "playing":
            return
        # Catch up with swept tests at fixed steps. Suspend rather than
        # advancing an unattended player by minutes after a lid close.
        if delta > .75:
            self.pause()
            return
        self.acc += max(0., delta)
        while self.acc >= STEP and self.state == "playing":
            self.acc -= STEP
            self.t += STEP
            self.burst = max(0., self.burst - STEP)
            self.damage = max(0., self.damage - STEP)
            axis = ("right" in self.held) - ("left" in self.held)
            vert = ("up" in self.held) - ("down" in self.held)
            self.vx += (axis*14.-self.vx)*.105
            self.roll = -.024*self.vx
            self.x = clamp(self.x + STEP*self.vx, 10. if self.patrol else 6.8)
            if self.patrol:
                self.vy += (vert*10.-self.vy)*.13
                self.y = clamp(self.y+self.vy*STEP, 5.)
                self.combat()
            else:
                self.race(vert)

    def race(self, throttle):
        boost = "space" in self.held and self.energy > .005
        self.energy = max(0., self.energy - (STEP*.32 if boost else 0.))
        self.speed = 48. + 7.*self.level + 15.*throttle + 26.*boost
        self.distance += self.speed*STEP
        self.y = 1.85 + .06*sin(self.t*5.)
        z, gold, red = checkpoint(self.passed)
        if self.distance < z:
            return
        self.passed += 1
        if abs(self.x-gold) < 2.05:
            self.combo += 1
            self.hits += 1
            self.energy = min(1., self.energy+.19)
            points = int(self.speed)*2 + 50*min(self.combo, 8)
            self.award(points, f"+{points}  CHAIN {self.combo}")
        elif abs(self.x-red) < 2.15:
            self.hurt()
        else:
            self.combo = 0
            self.award(0, "RING MISSED")
        if self.passed == GATES and self.lives:
            self.state = "won" if self.hits >= 12 else "lost"
        self.level = min(3, self.passed//12 + 1)

    def combat(self):
        self.cool -= STEP
        if self.cool <= 0 and "space" in self.held:
            self.shots.append([self.x, self.y, .9])
            self.cool = .145
        # Both cannons cover one narrow corridor. Hit testing is in world
        # space and includes the full distance covered by this step.
        targets = [(i, self.drone(i)) for i in self.drones]
        for shot in self.shots[:]:
            shot[2] += STEP*52
            for i, (x, y, z, _) in targets:
                if (i in self.drones and abs(shot[2]-z) < 1. and
                        abs(shot[0]-x) < 1.42 and abs(shot[1]-y) < 1.02):
                    self.drones.remove(i)
                    self.shots.remove(shot)
                    self.hits += 1
                    self.award(200*self.level, "INTERCEPT +" + str(200*self.level))
                    self.sparks.append((x, y, z, self.t))
                    if self.hits % 4 == 0:
                        self.repair.append([x,y,z])
                    break
            else:
                if shot[2] > 32:
                    self.shots.remove(shot)
        if not self.drones:
            if self.level == 3:
                self.state = "won"
            else:
                self.level += 1
                self.wave()
                self.award(500, f"WAVE {self.level}  +500")
            return
        if self.t >= self.next_shot:
            x, y, z, _ = self.drone(self.drones[self.turn % len(self.drones)])
            self.turn += 1
            self.next_shot = self.t + 1.45 - self.level*.23
            # Ballistic shots. Sidestepping after launch always evades them.
            speed = 9.+self.level*2
            self.enemy.append([x, y, z, (self.x-x)*speed/z, (self.y-y)*speed/z, speed])
        for bolt in self.enemy[:]:
            bolt[0] += bolt[3]*STEP
            bolt[1] += bolt[4]*STEP
            bolt[2] -= bolt[5]*STEP
            if bolt[2] <= 0:
                self.enemy.remove(bolt)
                if abs(self.x-bolt[0]) < 1.2 and abs(self.y-bolt[1]) < .79:
                    self.hurt()
                    if not self.lives:
                        return
        for pack in self.repair[:]:
            pack[2] -= 8*STEP
            if pack[2] <= 0:
                self.repair.remove(pack)
                if abs(self.x-pack[0]) < 1.5 and abs(self.y-pack[1]) < 1.5:
                    self.lives = min(4, self.lives+1)
                    self.award(100, "REPAIR +100")
        self.sparks = [s for s in self.sparks if self.t-s[3] < .42]


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Play a local 3D flight game")
    parser.add_argument("game", choices=TITLES)
    game = Flight(parser.parse_args().game)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from flight_view import play
    return play(game)


if __name__ == "__main__":
    raise SystemExit(main())
