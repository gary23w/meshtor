/* Offline GLX smoke check for the two architectures used by Steam on Linux.
 * Build separately with cc -O2 -m32 or -m64 game_gl.c -ldl -o gamegl32/64.
 * Resolve the system libraries at run time, without needing Mesa headers.
 * Avoid printing the GPU model, driver path, display or account name. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef unsigned long XID;
typedef struct {
    void *visual;
    XID visualid;
    int screen, depth, visual_class;
    unsigned long red, green, blue;
    int bits, entries;
} VisualInfo;

/* XSetWindowAttributes, as defined by Xlib. Only the colormap is selected. */
typedef struct {
    XID background_pixmap, background_pixel, border_pixmap, border_pixel;
    int bit_gravity, win_gravity, backing_store;
    unsigned long backing_planes, backing_pixel;
    int save_under;
    long event_mask, do_not_propagate_mask;
    int override_redirect;
    XID colormap, cursor;
} Attributes;

static void *lookup(void *library, const char *symbol) {
    void *p = dlsym(library, symbol);
    if (!p) {
        fprintf(stderr, "Missing graphics entry point %s\n", symbol);
        exit(2);
    }
    return p;
}
#define API(lib, type, name, ...) type (*name)(__VA_ARGS__) = lookup(lib, #name)

int main(void) {
    const int bits = (int)sizeof(void *) * 8;
    void *x = dlopen("libX11.so.6", RTLD_NOW);
    void *gl = dlopen("libGL.so.1", RTLD_NOW);
    if (!x || !gl) {
        fprintf(stderr, "%d-bit %s could not load\n", bits, !x ? "X11" : "OpenGL");
        return 2;
    }
    API(x, void *, XOpenDisplay, const char *);
    API(x, int, XDefaultScreen, void *);
    API(x, XID, XRootWindow, void *, int);
    API(x, XID, XCreateColormap, void *, XID, void *, int);
    API(x, XID, XCreateWindow, void *, XID, int, int, unsigned int, unsigned int,
        unsigned int, int, unsigned int, void *, unsigned long, Attributes *);
    API(x, int, XMapWindow, void *, XID);
    API(x, int, XSync, void *, int);
    API(x, int, XDestroyWindow, void *, XID);
    API(x, int, XFreeColormap, void *, XID);
    API(x, int, XFree, void *);
    API(x, int, XCloseDisplay, void *);
    API(gl, VisualInfo *, glXChooseVisual, void *, int, int *);
    API(gl, void *, glXCreateContext, void *, VisualInfo *, void *, int);
    API(gl, int, glXMakeCurrent, void *, XID, void *);
    API(gl, int, glXIsDirect, void *, void *);
    API(gl, void, glXSwapBuffers, void *, XID);
    API(gl, void, glXDestroyContext, void *, void *);
    API(gl, const unsigned char *, glGetString, unsigned int);
    API(gl, void, glViewport, int, int, int, int);
    API(gl, void, glClearColor, float, float, float, float);
    API(gl, void, glClear, unsigned int);
    API(gl, void, glBegin, unsigned int);
    API(gl, void, glColor3f, float, float, float);
    API(gl, void, glVertex3f, float, float, float);
    API(gl, void, glEnd, void);
    API(gl, void, glReadPixels, int, int, int, int, unsigned int, unsigned int, void *);
    API(gl, unsigned int, glGetError, void);
    void *d = XOpenDisplay(NULL);
    if (!d) {
        fprintf(stderr, "%d-bit cannot open X display\n", bits);
        return 2;
    }
    const int screen = XDefaultScreen(d);
    int attributes[] = {4, 5, 8, 8, 9, 8, 10, 8, 12, 16, 0}; /* RGBA, double buffer, RGB8, Z16 */
    VisualInfo *v = glXChooseVisual(d, screen, attributes);
    if (!v) {
        fprintf(stderr, "%d-bit no double-buffered GLX visual\n", bits);
        return 2;
    }
    XID root = XRootWindow(d, screen);
    Attributes a = {0};
    a.colormap = XCreateColormap(d, root, v->visual, 0);
    XID window = XCreateWindow(d, root, 0, 0, 96, 96, 0, v->depth, 1, v->visual,
                               1UL << 13, &a);
    void *context = glXCreateContext(d, v, NULL, 1);
    XMapWindow(d, window);
    XSync(d, 0);
    if (!context || !glXMakeCurrent(d, window, context)) {
        fprintf(stderr, "%d-bit could not activate GLX context\n", bits);
        return 2;
    }
    const char *renderer = (const char *)glGetString(0x1f01);
    int direct = glXIsDirect(d, context);
    int software = !renderer || !*renderer || strcasestr(renderer, "llvmpipe") ||
        strcasestr(renderer, "softpipe") || strcasestr(renderer, "software") ||
        strcasestr(renderer, "swrast") || strcasestr(renderer, "swiftshader");
    int virt = renderer && strcasestr(renderer, "virgl");
    int ok = 0;
    glViewport(0, 0, 96, 96);
    for (int i = 0; i < 4; ++i) {
        unsigned char pixel[4] = {0};
        glClearColor(0, 0, 0, 1);
        glClear(0x4000);
        glBegin(4); /* GL_TRIANGLES */
        glColor3f(!(i & 1), i & 1, 0);
        glVertex3f(-1, -1, 0);
        glVertex3f(1, -1, 0);
        glVertex3f(0, 1, 0);
        glEnd();
        glReadPixels(48, 48, 1, 1, 0x1908, 0x1401, pixel);
        glXSwapBuffers(d, window);
        if (!glGetError() && pixel[i & 1] > 240 && pixel[1 - (i & 1)] < 15 && pixel[2] < 15)
            ++ok;
    }
    glXMakeCurrent(d, 0, NULL);
    glXDestroyContext(d, context);
    XDestroyWindow(d, window);
    XFreeColormap(d, a.colormap);
    XFree(v);
    XCloseDisplay(d);
    printf("%d-bit GLX direct=%d path=%s pixels=%d/4\n", bits, direct,
           software ? "software-or-unknown" : virt ? "virgl" : "other", ok);
    if (ok != 4) return 3;
    return (software || !direct) ? 4 : 0;
}
