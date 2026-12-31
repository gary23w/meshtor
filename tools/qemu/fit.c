/*
 * QEMU's GTK 3 EGL scanout fills the drawing area. Allocate that area
 * inside the notebook so GTK also translates tablet events into the
 * visible guest rectangle. No renderer, frame timer or input hook.
 */
#include <glib-object.h>

/* Only the GTK 3 module ABI is needed on hosts with the GTK runtime. */
typedef struct _GtkWidget GtkWidget;
typedef struct { gint x, y, width, height; } Allocation;
extern GType gtk_drawing_area_get_type(void);
extern GType gtk_notebook_get_type(void);
extern GType gtk_container_get_type(void);
extern GtkWidget *gtk_widget_get_parent(GtkWidget *);
extern void gtk_widget_get_size_request(GtkWidget *, gint *, gint *);
extern void gtk_widget_get_allocation(GtkWidget *, Allocation *);
extern void gtk_widget_size_allocate(GtkWidget *, const Allocation *);
extern GList *gtk_window_list_toplevels(void);
extern GList *gtk_container_get_children(GtkWidget *);
extern void gtk_window_resize(GtkWidget *, gint, gint);
extern gpointer gtk_widget_get_screen(GtkWidget *);
extern gpointer gtk_widget_get_style_context(GtkWidget *);
extern void gtk_style_context_add_class(gpointer, const gchar *);
extern gpointer gtk_css_provider_new(void);
extern gboolean gtk_css_provider_load_from_data(gpointer, const gchar *, gssize, GError **);
extern void gtk_style_context_add_provider_for_screen(gpointer, gpointer, guint);

static void fit(GtkWidget *parent, Allocation *bounds, gpointer opaque)
{
    GtkWidget *area = opaque;
    gint width, height;
    Allocation child;
    (void)parent;

    /* With zoom-to-fit on, QEMU requests one quarter of the framebuffer
     * on each axis. The hidden serial terminal has its own drawing area. */
    gtk_widget_get_size_request(area, &width, &height);
    if (width < 1 || height < 1 || bounds->width < 1 || bounds->height < 1)
        return;

    gint w = MIN(bounds->width, ((gint64)bounds->height * width + height / 2) / height);
    gint h = MIN(bounds->height, ((gint64)bounds->width * height + width / 2) / width);
    gtk_widget_get_allocation(area, &child);
    if (w < 1 || h < 1 || (child.width == w && child.height == h))
        return;
    child.x += (child.width - w) / 2;
    child.y += (child.height - h) / 2;
    child.width = w;
    child.height = h;
    gtk_widget_size_allocate(area, &child);
}

static gboolean attach(GtkWidget *widget)
{
    if (G_TYPE_CHECK_INSTANCE_TYPE(widget, gtk_drawing_area_get_type())) {
        GtkWidget *parent = gtk_widget_get_parent(widget);
        if (G_TYPE_CHECK_INSTANCE_TYPE(parent, gtk_notebook_get_type())) {
            g_signal_connect_object(parent, "size-allocate", G_CALLBACK(fit), widget, G_CONNECT_AFTER);
            return TRUE;
        }
    }
    if (!G_TYPE_CHECK_INSTANCE_TYPE(widget, gtk_container_get_type()))
        return FALSE;
    GList *children = gtk_container_get_children(widget);
    gboolean found = FALSE;
    for (GList *i = children; i; i = i->next)
        found |= attach(i->data);
    g_list_free(children);
    return found;
}

static gboolean setup(gpointer data)
{
    static guint count;
    GList *windows = gtk_window_list_toplevels();
    gboolean found = FALSE;
    (void)data;
    for (GList *i = windows; i; i = i->next) {
        if (attach(i->data)) {
            /* Keep the unused margins dark even with a light host theme. */
            gpointer css = gtk_css_provider_new();
            gtk_style_context_add_class(gtk_widget_get_style_context(i->data), "meshtor-view");
            gtk_css_provider_load_from_data(css,
                ".meshtor-view, .meshtor-view notebook, .meshtor-view notebook > stack "
                "{ background: #0f0d16; }", -1, NULL);
            gtk_style_context_add_provider_for_screen(gtk_widget_get_screen(i->data), css, 600);
            g_object_unref(css);
            gtk_window_resize(i->data, 1280, 825);
            found = TRUE;
        }
    }
    g_list_free(windows);
    return !found && ++count < 24;
}

void gtk_module_init(gint *argc, gchar ***argv)
{
    (void)argc;
    (void)argv;
    g_timeout_add(50, setup, NULL);
}
