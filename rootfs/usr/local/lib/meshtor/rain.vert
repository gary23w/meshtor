#version 330 core
// Four indexed corners per glyph or streak. The buffers never change.
layout(location=0) in vec4 stream;  // horizontal origin, depth, speed, phase
layout(location=1) in vec3 shape;   // vertical offset, height, glyph rate
layout(location=2) in vec3 tint;
uniform float seconds;
uniform vec2 size;
out vec2 uv;
flat out vec2 halfSize;
flat out float cell;
flat out vec3 ink;

float hash(uint x) {
    x ^= x >> 16u;
    x *= 0x7feb352du;
    x ^= x >> 15u;
    x *= 0x846ca68bu;
    x ^= x >> 16u;
    return float(x >> 8u) / 16777216.0;
}

void main() {
    uint id = uint(gl_VertexID) >> 2u;
    bool drop = shape.z == 0.;
    float head = 24. - mod(seconds * stream.z + stream.w, drop ? 40. : 42.);
    float y = head + shape.x - 1.;
    float depth = (31. * stream.y - y) / 31.016;
    float scale = .5 * size.y / (.44523 * depth);
    // A whole quad takes the same branch. Reject it before the drift,
    // glyph hash and atlas lookup. Keep a full pixel for streak AA.
    float cy = (31. * y + stream.y) / 31.016 * scale;
    if (abs(cy) > .5 * (size.y + shape.y * scale) + 1.) {
        gl_Position = vec4(0., 2., 0., 1.);
        return;
    }
    float x = stream.x * size.x / size.y;
    x += (head - 15.) * (.035 + .0175 * sin(seconds * .17));
    x += .25 * sin(seconds * .22 + stream.w);
    vec2 center = vec2(x * scale, cy);
    vec2 corner = vec2(gl_VertexID & 1, (gl_VertexID >> 1) & 1);
    vec2 extent = vec2(drop ? max(.8, .014 * scale) : shape.y * scale, shape.y * scale);
    halfSize = .5 * extent;
    // Include the neighboring pixel centers that the streak partly covers.
    vec2 delta = (corner - .5) * (extent + (drop ? vec2(1.) : vec2(0.)));
    vec2 pos = (center + delta) * 2. / size;
    gl_Position = vec4(pos, 0., 1.);
    ink = tint;
    if (drop) {
        cell = -1.;
        uv = delta;
    } else {
        uint stepID = uint(seconds * shape.z);
        cell = floor(64. * hash(id * 601u + stepID));
        uv = (vec2(mod(cell, 16.), floor(cell / 16.)) + vec2(corner.x, 1. - corner.y)) / vec2(16., 4.);
    }
}
