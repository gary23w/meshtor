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
    /* The interpolation above each cell needs just one byte of the next
     * layer. Cache it in bits 16..23, unused by the wind channels. Keep
     * the first DROPS complete because they also seed the drop positions.
     * The low byte never changes, including where the field wraps. */
    for (unsigned i = DROPS; i < cells; i++) {
        uint32_t next = wind[(i+65536u) & (CELLS-1)];
        wind[i] = (wind[i] & 0xff00ffffu) | ((next & 255u) << 16);
    }
    return 1;
}

/* Find the first 16-bit seed that reaches a depth boundary, or 65536
 * if none do. Use the same float operations as a per-drop floorf so
 * that rounding on the boundary cannot send a drop to the wrong end. */
static unsigned first_phase(float distance, float boundary) {
    unsigned low = 0, high = 65536;
    while (low < high) {
        unsigned mid = (low + high)/2;
        float z = mid*.001f - distance;
        if (z/65.536f < boundary) low = mid+1;
        else high = mid;
    }
    return low;
}

/* Evaluate the same weather at the same scene time, even after a missed
 * frame. Blend two layers at different scales along the flight path. */
int storm_sample(const uint32_t *wind, unsigned cells, float *out, unsigned count, float t) {
    if (!wind || cells != CELLS || !out || count != DROPS || !(t >= 0 && t < 3600)) return 0;
    float distance = 54.f*t + 44.f*sinf(t*.23f);
    float squall = 1.1f + 1.35f*sinf(t*.55f);
    /* The seeds cover one depth period. At long distances rounding
     * can span a second boundary. Find both just once per frame. */
    float cycle = floorf(-distance/65.536f);
    unsigned first = first_phase(distance, cycle+1.f);
    unsigned second = first_phase(distance, cycle+2.f);
    float wrap[3] = {cycle*65.536f, (cycle+1.f)*65.536f, (cycle+2.f)*65.536f};
    /* The horizontal offset depends on one byte. The vertical offset
     * depends on one byte and one of eight fall speeds. Share the exact
     * wrapped values across particles without changing weather samples. */
    struct Axis { float position; unsigned cell; };
    struct Axis across[256], down[8][256];
    for (unsigned v = 0; v < 256; v++) {
        float x = ((int)v - 127.5f)*.36f;
        across[v] = (struct Axis){x, (unsigned)((x+48.f)*2.6f) & 255u};
    }
    for (unsigned speed = 0; speed < 8; speed++) {
        for (unsigned v = 0; v < 256; v++) {
            float fall = v*.18f - t*(19.f+speed);
            float y = fall - floorf(fall/46.08f)*46.08f - 23.04f;
            down[speed][v] = (struct Axis){y, ((unsigned)((y+24.f)*5.3f) & 255u) << 8};
        }
    }
    /* Give both scattered loads time to arrive before blending. A batch
     * holds 3 KiB of records on 64-bit targets. Keep the field, samples
     * and output order identical, including the last drop. */
    enum { BATCH = 96 };
    _Static_assert(DROPS % BATCH == 0, "whole weather batches required");
    struct Weather {
        float x, y, z, f;
        unsigned index;
        const uint32_t *c;
    } batch[BATCH];
    for (unsigned base = 0; base < count; base += BATCH) {
        for (unsigned j = 0; j < BATCH; j++) {
            unsigned i = base + j;
            uint32_t seed = wind[i];
            unsigned phase = seed & 65535u;
            float z = phase*.001f - distance;
            z = 1.f + z - wrap[(phase >= first) + (phase >= second)];
            struct Axis x = across[(seed >> 16) & 255u];
            struct Axis y = down[i & 7][seed >> 24];
            float layer = (z + 70.f*t)*2.28f;
            unsigned k = (unsigned)layer;
            float f = layer - k;
            f = f*f*(3.f-2.f*f);
            unsigned cell = (k << 16) | y.cell | x.cell;
            struct Weather *w = batch + j;
            w->x = x.position; w->y = y.position; w->z = z; w->f = f;
            w->index = cell & (CELLS-1);
            w->c = wind + (((cell >> 2) + (i * 1009u)) & (CELLS-1));
#if defined(__GNUC__) || defined(__clang__)
            __builtin_prefetch(wind + w->index, 0, 1);
            __builtin_prefetch(w->c, 0, 1);
#endif
        }
        for (unsigned j = 0; j < BATCH; j++, out += 8) {
            const struct Weather *w = batch + j;
            float x = w->x, y = w->y, z = w->z, f = w->f;
            uint32_t a = wind[w->index], c = *w->c;
            uint32_t b = w->index < DROPS ? wind[w->index+65536u] : (a >> 16);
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
