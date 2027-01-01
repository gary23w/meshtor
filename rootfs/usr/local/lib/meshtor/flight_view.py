"""Presentation for the two flight games. The benchmark uses its own fixed scene."""
from array import array
from ctypes import c_void_p, c_float
from math import cos, pi, sin
from pathlib import Path
import os
import time

from flight_game import GATES, checkpoint
from meridian import Flythrough, Mesh, district, interceptor, BLUE, PINK, STEEL, DARK


def hoop():
    m = Mesh()
    for step in range(36):
        a, b = step*pi/18, (step+1)*pi/18
        def v(t, r, z=0.):
            return r*cos(t), r*sin(t), z
        m.face(v(a,2), v(a,2.24), v(b,2.24), v(b,2), (1.,.65,.06), 2)
        m.face(v(a,2), v(b,2), v(b,2,.32), v(a,2,.32), (.98,.23,.04), 2)
        if step % 3:
            m.face(v(a,2.31), v(a,2.39), v(b,2.39), v(b,2.31), (1.,.92,.45), 2)
    return m


def barrier():
    m = Mesh()
    for side in (-1,1):
        m.box(side*1.84,0,0,.24,3.8,.9,DARK)
        m.box(side*1.84,0,-.46,.15,3.75,.05,PINK,2)
        for y in (-1.1, 0., 1.1):
            m.face((side*1.65,y+.3,-.2), (0,y-.36,-.2), (0,y-.04,-.2),
                   (side*1.65,y+.62,-.2), (1.,.025,.05), 2)
    return m


def drone():
    m = Mesh()
    m.box(0,0,0,1.54,.92,1.06,STEEL)
    m.box(0,0,-.58,1.18,.6,.24,DARK)
    m.box(0,0,-.72,.65,.38,.1,(1.,.12,.04),2)
    for s in (-1,1):
        m.face((s*.46,.4,-.3),(s*2.15,1.14,.4),(s*1.16,-.05,0),
               (s*.48,-.33,-.38),(.63,.46,.77))
        m.box(s*1.14,0,0,.36,1.36,.46,DARK)
        m.box(s*1.14,0,-.25,.12,1.18,.04,PINK,2)
        m.box(s*.56,-.54,0,.19,.32,.22,(1.,.52,.11),2)
    return m


def beam():
    m = Mesh()
    for s in (-1,1):
        m.box(s*.48,0,0,.092,.078,1.76,BLUE,2)
    return m


def flare():
    m = Mesh()
    m.box(0,0,0,.58,.58,.58,(1.,.15,.025),2)
    m.box(0,0,-.31,.29,.29,.04,(1.,1.,.58),2)
    return m


def cross():
    m = Mesh()
    for w, h in ((.48,1.66),(1.66,.48)):
        m.box(0,0,0,w,h,.32,(.1,1.,.55),2)
    return m


class Arena(Flythrough):
    def __init__(self, g, scale, game):
        self.game = game
        super().__init__(g, scale)
        self.private = True
        self.pilot = g.glGetUniformLocation(self.city, "pilot")
        self.locations = g.glGetUniformLocation(self.city, "objects[0]")
        self.parallax = g.glGetUniformLocation(self.post, "pilot")

    def shader_config(self):
        return "#define ARCADE\n" + ("#define PATROL\n" if self.game.patrol else "")

    def models(self):
        if self.game.patrol:
            return ((Mesh(), 0), (interceptor(), 1), (drone(), 0), (beam(), 0),
                    (flare(), 0), (cross(), 0))
        return ((district(), 16), (interceptor(), 1), (hoop(), 0), (barrier(), 0))

    def instances(self):
        s = self.game
        if not s.patrol:
            rings, barriers = [], []
            first = s.passed if s.state != "title" else int(s.distance//65)
            for i in range(first, min(GATES, first+7)):
                z, gold, red = checkpoint(i)
                rings.append((gold, 1.96, z-s.distance, s.t*.86))
                barriers.append((red, 1.9, z-s.distance, 0.))
            return rings, barriers
        balls = [(b[0],b[1],b[2],s.t*6) for b in s.enemy]
        for x,y,z,birth in s.sparks:
            age = (s.t-birth)*8
            balls.extend((x+age*cos(j), y+age*sin(j), z+age*(j-3), j+age)
                         for j in range(6))
        return ([s.drone(i) for i in s.drones], [(*b,0.) for b in s.shots],
                balls, [(*b,0.) for b in s.repair])

    def draw_models(self):
        g, s = self.gl, self.game
        g.glUniform4f(self.pilot, s.x, s.y, s.roll, s.distance)
        dynamic = self.instances()
        for group, (start, count, copies) in enumerate(self.runs):
            if group >= 2:
                objects = dynamic[group-2]
                copies = len(objects)
                if copies:
                    buf = (c_float * (4*copies))(*(v for obj in objects for v in obj))
                    g.glUniform4fv(self.locations, copies, buf)
            if copies:
                g.glUniform1i(self.group, group)
                g.glDrawElementsInstanced(g.GL_TRIANGLES, count, g.GL_UNSIGNED_SHORT,
                                          c_void_p(start*2), copies)

    def draw(self, w, h, elapsed):
        if self.parallax >= 0:
            self.gl.glUseProgram(self.post)
            self.gl.glUniform4f(self.parallax, self.game.x, self.game.y, 0, 0)
        super().draw(w, h, elapsed)


WHITE = (.97,.985,1.,1.)
DIM = (.69,.79,.92,1.)
NAVY = (.017,.032,.078,.9)
MINT = (.21,.99,.86,1.)
RED = (1.,.29,.35,1.)
GOLD = (1.,.76,.22,1.)


class Overlay:
    """One static alpha atlas, one short list of quads, one HUD draw call."""
    def __init__(self, gl):
        import cairo
        from OpenGL.GL import shaders
        self.g = gl
        self.program = shaders.compileProgram(shaders.compileShader("""#version 330 core
            layout(location=0) in vec4 rect;
            layout(location=1) in vec4 ink;
            layout(location=2) in float glyph;
            out vec2 uv;
            flat out vec4 tint;
            uniform vec2 size;
            void main() {
                vec2 corner=vec2(gl_VertexID&1,gl_VertexID>>1);
                vec2 p=(rect.xy+rect.zw*corner)/size;
                gl_Position=vec4(p.x*2.-1.,1.-2.*p.y,0.,1.);
                uv=(vec2(mod(glyph,16.),floor(glyph/16.))+.03+.94*corner)/vec2(16.,8.);
                tint=ink;
            }""", gl.GL_VERTEX_SHADER), shaders.compileShader("""#version 330 core
            in vec2 uv;
            flat in vec4 tint;
            uniform sampler2D atlas;
            out vec4 color;
            void main() { color=vec4(tint.rgb,tint.a*texture(atlas,uv).r); }
            """, gl.GL_FRAGMENT_SHADER))
        self.size = gl.glGetUniformLocation(self.program, "size")
        image = cairo.ImageSurface(cairo.FORMAT_A8, 512,384)
        pen = cairo.Context(image)
        pen.select_font_face("DejaVu Sans Mono", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        pen.set_font_size(40)
        pen.rectangle(0,0,32,48)
        pen.fill()
        for i in range(33,127):
            pen.move_to((i%16)*32+4, (i//16)*48+38)
            pen.show_text(chr(i))
        image.flush()
        self.texture = gl.glGenTextures(1)
        gl.glBindTexture(gl.GL_TEXTURE_2D, self.texture)
        gl.glTexImage2D(gl.GL_TEXTURE_2D, 0, gl.GL_R8, 512,384,0,gl.GL_RED,
                        gl.GL_UNSIGNED_BYTE,bytes(image.get_data()))
        gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MAX_LEVEL, 3)
        gl.glGenerateMipmap(gl.GL_TEXTURE_2D)
        gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MIN_FILTER, gl.GL_LINEAR_MIPMAP_LINEAR)
        gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MAG_FILTER, gl.GL_LINEAR)
        self.vao = gl.glGenVertexArrays(1)
        gl.glBindVertexArray(self.vao)
        self.buffer = gl.glGenBuffers(1)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, self.buffer)
        for i,n,offset in ((0,4,0),(1,4,16),(2,1,32)):
            gl.glEnableVertexAttribArray(i)
            gl.glVertexAttribPointer(i,n,gl.GL_FLOAT,False,36,c_void_p(offset))
            gl.glVertexAttribDivisor(i,1)

    def box(self, x,y,w,h,color, glyph=0):
        self.quads.extend((x,y,w,h,*color,glyph))

    def line(self, x,y,text,h,color=WHITE,align=0):
        step = h*.57
        x -= align*len(text)*step
        for ch in text:
            if ch != " ":
                self.box(x-.05*h,y,h*2/3,h,color,ord(ch))
            x += step

    def paint(self, w,h,s,best,scale):
        g = self.g
        self.quads = array("f")
        k = min(w/1024, h/570)
        W,H = w/k,h/k
        accent = MINT if s.patrol else GOLD
        box, line = self.box, self.line
        if s.state == "playing":
            box(22,20,230,64,NAVY)
            box(22,20,4,64,accent)
            line(40,25,"WAVE" if s.patrol else "SECTOR",18,accent)
            line(40,44,f"0{s.level} / 03",28)
            for i in range(4):
                box(168+i*17,39,12,26,accent if i < s.lives else (.25,.29,.37,1.))
            box(W-250,20,228,64,NAVY)
            line(W-38,24,"SCORE",18,accent,1)
            line(W-38,44,f"{s.score:08d}",30,WHITE,1)
            if s.patrol:
                # Project the center of the shot corridor at the drones' mean depth.
                x, y = W*.5,H*(.4675+.84*1.85/29.)
                for side in (-1,1):
                    box(x+side*17-5,y,10,2,MINT)
                    box(x,y+side*17-5,2,10,MINT)
                box(x-1,y-1,3,3,WHITE)
                note = f"{len(s.drones):02d} HOSTILES     |     MOVE  WASD     FIRE  SPACE"
            else:
                note = f"{s.hits:02d} RINGS    {int(s.speed*3.6):03d} KM/H    BOOST  SPACE"
                box(W/2-200,H-29,400,5,NAVY)
                box(W/2-200,H-29,400*s.energy,5,accent)
            box(W/2-267,H-70,534,38,NAVY)
            line(W/2,H-63,note,20,WHITE,.5)
            if s.burst:
                box(W/2-122,38,244,38,NAVY)
                line(W/2,44,s.notice,22,RED if s.damage else accent,.5)
            if s.damage:
                for edge in (0,H-7):
                    box(0,edge,W,7,(1.,.1,.16,s.damage))
        else:
            y, x = H*.17, W*.07
            box(x,y,556,246,NAVY)
            box(x,y,5,246,accent)
            line(x+28,y+19,("02   /   ORBITAL DEFENSE" if s.patrol else "01   /   SKYLINE CIRCUIT"),19,accent)
            title = {"won":"MISSION CLEAR", "lost":"RUN ENDED", "paused":"PAUSED"}.get(s.state,s.title.upper())
            line(x+26,y+47,title,61)
            goal = ("Clear 3 drone waves. Dodge red fire." if s.patrol else
                    "Collect 12 gold rings. Avoid red gates.")
            if s.state != "title":
                goal = f"Score {s.score:06d}   {s.hits} " + ("drones" if s.patrol else "rings / 36")
            line(x+29,y+119,goal,22,DIM)
            action = {"title":"START", "paused":"RESUME"}.get(s.state,"RETRY")
            box(x+28,y+172,218,48,accent)
            line(x+137,y+183,"ENTER  /  "+action,22,NAVY,.5)
            line(x+522,y+184,f"BEST {best:06d}",22,WHITE,1)
            box(0,H-61,W,61,NAVY)
            controls = ("WASD / ARROWS  MOVE     SPACE  FIRE" if s.patrol else
                        "A D  STEER    W S  SPEED    SPACE  BOOST")
            line(24,H-43,controls,19)
            line(W-24,H-43,f"P PAUSE   F FULLSCREEN   F2 {scale}%   ESC EXIT",18,DIM,1)
        g.glBindVertexArray(self.vao)
        g.glBindBuffer(g.GL_ARRAY_BUFFER,self.buffer)
        g.glBufferData(g.GL_ARRAY_BUFFER,len(self.quads)*4,self.quads.tobytes(),g.GL_STREAM_DRAW)
        g.glUseProgram(self.program)
        g.glUniform2f(self.size,W,H)
        g.glBindTexture(g.GL_TEXTURE_2D,self.texture)
        g.glEnable(g.GL_BLEND)
        g.glBlendFunc(g.GL_SRC_ALPHA, g.GL_ONE_MINUS_SRC_ALPHA)
        g.glDrawArraysInstanced(g.GL_TRIANGLE_STRIP,0,4,len(self.quads)//9)
        g.glDisable(g.GL_BLEND)


def play(game):
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
    import appearance
    import rendering
    from rain import Canvas
    from durable import save_preference
    forced = rendering.software()
    if forced:
        os.environ["LIBGL_ALWAYS_SOFTWARE"] = "1"
    workers = rendering.rain_threads()
    if workers == "auto":
        workers = str(max(1, min(4, (os.cpu_count() or 2)//2)))
    os.environ.setdefault("LP_NUM_THREADS", workers)
    from OpenGL import GL
    from OpenGL.arrays import ArrayDatatype
    ArrayDatatype.getRegistry().registerReturn("ctypesarrays")
    score_path = Path.home()/".config"/"meshtor"/("best-"+game.mode)
    try:
        with score_path.open("rb") as f:
            best = max(0, int(f.read(9)))
    except (OSError, ValueError):
        best = 0

    icon = appearance.THEMES[appearance.read()].app_icon(game.mode)
    win = Gtk.Window(title=game.title, role=game.mode)
    win.set_icon_from_file(icon)
    display = win.get_display()
    screen = (display.get_primary_monitor() or display.get_monitor(0)).get_workarea()
    win.set_default_size(min(1080,screen.width-36),min(620,screen.height-70))
    win.set_position(Gtk.WindowPosition.CENTER)
    area = Gtk.DrawingArea()
    area.set_app_paintable(True)
    area.set_double_buffered(False)
    area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK)
    win.add(area)
    canvas = timer = source = None
    previous = time.monotonic()
    fullscreen = False
    held = set()
    error = None
    dirty = True

    def schedule():
        nonlocal source
        hz = (60 if software else 120) if game.state == "playing" else 24
        if timer is not None:
            os.timerfd_settime_ns(timer, initial=1, interval=round(1e9/hz))
        else:
            if source is not None:
                GLib.source_remove(source)
            source = GLib.timeout_add(round(1000/hz), tick)

    def change_state(before):
        nonlocal best, dirty, previous
        dirty = True
        if game.state == before:
            return
        previous = time.monotonic()
        if game.state in ("won","lost") and game.score > best:
            best = game.score
            try:
                save_preference(score_path, str(best).encode())
            except OSError:
                pass  # A read-only home still supports a session best.
        schedule()

    def tick(*_):
        nonlocal previous, dirty, error
        try:
            if timer is not None:
                os.read(timer, 8)
            if not area.get_mapped() or (not dirty and game.state not in ("playing","title")):
                return True
            now = time.monotonic()
            before = game.state
            game.advance(now-previous)
            previous = now
            if before != game.state:
                change_state(before)
            factor = area.get_scale_factor()
            w = max(1, area.get_allocated_width()*factor)
            h = max(1, area.get_allocated_height()*factor)
            while w*h*(scene.scale/100)**2 > 8388608:
                scene.scale = max(1, scene.scale//2)
            scene.draw(w,h,game.t)
            overlay.paint(w,h,game,best,scene.scale)
            canvas.swap()
            dirty = False
        except Exception as exc:
            error = exc
            Gtk.main_quit()
        return True

    def press(key):
        nonlocal previous, fullscreen, dirty
        if key == "f":
            fullscreen = not fullscreen
            (win.fullscreen if fullscreen else win.unfullscreen)()
        elif key == "f2":
            scene.scale = {100:75,75:50}.get(scene.scale,100)
            dirty = True
        else:
            before = game.state
            if game.press(key) == "close":
                win.destroy()
            else:
                if key == "r":
                    previous = time.monotonic()
                change_state(before)

    def keyboard(_, event):
        key = (Gdk.keyval_name(event.keyval) or "").lower()
        key = {"w":"up", "s":"down", "d":"right", "a":"left", "kp_enter":"return"}.get(key,key)
        if event.type == Gdk.EventType.KEY_RELEASE:
            held.discard(key)
            game.held.discard(key)
        elif key not in held:
            held.add(key)
            press(key)
        return True

    def deactivate(*_):
        before = game.state
        game.pause()
        held.clear()
        change_state(before)

    def refresh(*_):
        nonlocal dirty
        dirty = True
        return False

    win.connect("destroy", lambda *_: Gtk.main_quit() if Gtk.main_level() else None)
    win.connect("key-press-event", keyboard)
    win.connect("key-release-event", keyboard)
    win.connect("focus-out-event", deactivate)
    area.connect("button-press-event", lambda _, e: press("space") if e.button == 1 else None)
    area.connect("button-release-event", lambda *_: game.held.discard("space"))
    area.connect("draw", refresh)
    win.show_all()
    try:
        canvas = Canvas(area)
        scene = Arena(GL,100,game)
        software = forced or scene.kind == "Software"
        if software:
            scene.scale = 50
        overlay = Overlay(GL)
        if hasattr(os,"timerfd_create"):
            try:
                timer = os.timerfd_create(time.CLOCK_MONOTONIC,flags=os.TFD_NONBLOCK)
                source = GLib.io_add_watch(timer,GLib.PRIORITY_DEFAULT,GLib.IO_IN,tick)
            except OSError:
                timer = None
        schedule()
        Gtk.main()
    except Exception as exc:
        error = exc
    finally:
        if source is not None:
            GLib.source_remove(source)
        if timer is not None:
            os.close(timer)
        if canvas:
            canvas.close()
    if error:
        print(repr(error), flush=True)
        dialog = Gtk.MessageDialog(title=game.title, message_type=Gtk.MessageType.ERROR, buttons=Gtk.ButtonsType.CLOSE,
                                   text=game.title+" could not draw this scene.")
        dialog.set_icon_from_file(icon)
        dialog.format_secondary_text("Check OpenGL 3.3 in Graphics settings or try software rendering.")
        dialog.run()
        dialog.destroy()
        return 1
    return 0
