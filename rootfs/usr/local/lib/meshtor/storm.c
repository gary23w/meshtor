/* Fixed, repeatable 3D weather field for Meridian Storm. No threads or I/O. */
#include <stdint.h>
#include <math.h>

#define CELLS (1u << 24)
#define DROPS 24576

/* Keep all storage with the caller so stopping a run returns its working set. */
int storm_seed(uint32_t *wind, unsigned cells) {
    if (!wind || cells != CELLS) return 0;
    uint32_t x = 747796405u;
    for (unsigned i = 0; i < cells; i++) {
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        wind[i] = x;
    }
    return 1;
}

/* Evaluate the same weather at the same scene time, even after a missed
 * frame. Blend two layers at different scales along the flight path. */
int storm_sample(const uint32_t *wind, unsigned cells, float *out, unsigned count, float t) {
    if (!wind || cells != CELLS || !out || count != DROPS || !(t >= 0 && t < 3600)) return 0;
    float distance = 54.f*t + 44.f*sinf(t*.23f);
    float squall = 1.1f + 1.35f*sinf(t*.55f);
    /* Prefetch scattered field samples in small groups before blending.
     * The field, reads and output order stay identical. */
    enum { BATCH = 16 };
    _Static_assert(DROPS % BATCH == 0, "whole weather batches required");
    struct Weather {
        float x, y, z, f;
        const uint32_t *a, *b, *c;
    } batch[BATCH];
    for (unsigned base = 0; base < count; base += BATCH) {
        for (unsigned j = 0; j < BATCH; j++) {
            unsigned i = base + j;
            uint32_t seed = wind[i];
            float z = (seed & 65535u)*(.001f) - distance;
            z = 1.f + z - floorf(z/65.536f)*65.536f;
            float x = ((int)((seed >> 16) & 255u)-127.5f)*.36f;
            float fall = (seed >> 24)*.18f - t*(19.f + (i & 7));
            float y = fall - floorf(fall/46.08f)*46.08f - 23.04f;
            unsigned vx = (unsigned)((x+48.f)*2.6f) & 255u;
            unsigned vy = (unsigned)((y+24.f)*5.3f) & 255u;
            float layer = (z + 70.f*t)*2.28f;
            unsigned k = (unsigned)layer;
            float f = layer - k;
            f = f*f*(3.f-2.f*f);
            unsigned cell = (k << 16) | (vy << 8) | vx;
            struct Weather *w = batch + j;
            w->x = x; w->y = y; w->z = z; w->f = f;
            w->a = wind + (cell & (CELLS-1));
            w->b = wind + ((cell+65536u) & (CELLS-1));
            w->c = wind + (((cell >> 2) + (i * 1009u)) & (CELLS-1));
#if defined(__GNUC__) || defined(__clang__)
            __builtin_prefetch(w->a, 0, 1);
            __builtin_prefetch(w->b, 0, 1);
            __builtin_prefetch(w->c, 0, 1);
#endif
        }
        for (unsigned j = 0; j < BATCH; j++, out += 8) {
            const struct Weather *w = batch + j;
            float x = w->x, y = w->y, z = w->z, f = w->f;
            uint32_t a = *w->a, b = *w->b, c = *w->c;
            float gust = (1.f-f)*(a & 255u) + f*(b & 255u) - 127.5f;
            out[0] = x + squall*(y*.15f) + .002f*gust;
            out[1] = y;
            out[2] = z;
            out[3] = .11f + .0011f*((c >> 8) & 255u);
            out[4] = .25f*squall + .0009f*gust;
            out[5] = .25f + .0026f*(c & 255u);
            out[6] = ((a >> 8)&255u) * (1.f/255.f);
            out[7] = (c >> 24) * (1.f/255.f);
        }
    }
    return DROPS;
}
