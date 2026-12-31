"""Bounded static asset envelopes. Only sandboxed WebKit decodes pixels."""
import re


def check(ok):
    if not ok:
        raise ValueError("Choose a supported static image or a .mt- class stylesheet.")


def dimensions(w, h):
    check(0 < w <= 2048 and 0 < h <= 2048)


def big(data):
    return int.from_bytes(data, "big")


def little(data):
    return int.from_bytes(data, "little")


def jpeg(data):
    check(data.endswith(b"\xff\xd9"))
    pos, frame = 2, False
    for _ in range(256):
        check(pos + 4 <= len(data) and data[pos] == 255)
        marker, size = data[pos+1], big(data[pos+2:pos+4])
        check(size >= 2 and pos + 2 + size < len(data))
        if marker in (0xc0, 0xc2):
            check(not frame and size >= 11 and data[pos+4] == 8)
            dimensions(big(data[pos+7:pos+9]), big(data[pos+5:pos+7]))
            frame = True
        elif marker == 0xda:
            check(frame and size >= 8 and pos + 2 + size < len(data)-2)
            return
        else:
            check(0xe0 <= marker <= 0xef or marker in (0xc4, 0xdb, 0xdd, 0xfe))
        pos += 2 + size
    raise ValueError("Invalid JPEG.")


def webp(data):
    check(len(data) == little(data[4:8]) + 8 and data[8:12] == b"WEBP")
    pos, canvas, frame = 12, None, None
    for _ in range(32):
        if pos == len(data):
            check(frame and (not canvas or canvas == frame))
            return
        check(pos+8 <= len(data))
        name, size = data[pos:pos+4], little(data[pos+4:pos+8])
        chunk = data[pos+8:pos+8+size]
        check(len(chunk) == size)
        if name == b"VP8X":
            check(pos == 12 and size == 10 and not chunk[0] & 2)
            canvas = 1 + little(chunk[4:7]), 1 + little(chunk[7:10])
            dimensions(*canvas)
        elif name in (b"VP8 ", b"VP8L"):
            check(frame is None)
            if name == b"VP8 ":
                check(size > 10 and not chunk[0] & 1 and chunk[3:6] == b"\x9d\x01\x2a")
                frame = little(chunk[6:8]) & 16383, little(chunk[8:10]) & 16383
            else:
                check(size > 5 and chunk[0] == 47)
                bits = little(chunk[1:5])
                frame = 1 + (bits & 16383), 1 + ((bits >> 14) & 16383)
            dimensions(*frame)
        else:
            check(name in (b"ALPH", b"ICCP", b"EXIF", b"XMP "))
        pos += 8 + size + (size & 1)
    raise ValueError("Too many WebP chunks.")


def boxes(data):
    pos, result = 0, {}
    for _ in range(64):
        if pos == len(data):
            return result
        check(pos + 8 <= len(data))
        size, kind = big(data[pos:pos+4]), data[pos+4:pos+8]
        check(8 <= size <= len(data)-pos and kind not in result)
        result[kind] = data[pos+8:pos+size]
        pos += size
    raise ValueError("Too many AVIF boxes.")


def avif(data):
    root = boxes(data)
    check(set(root) == {b"ftyp", b"meta", b"mdat"} and root[b"mdat"])
    brands = root[b"ftyp"]
    check(brands[:4] == b"avif" and b"avis" not in brands)
    meta = boxes(root[b"meta"][4:])
    info = meta.get(b"iinf", b"")
    check(info[:6] == b"\0\0\0\0\0\1" and b"av01" in info)
    props = boxes(meta.get(b"iprp", b""))
    image = boxes(props.get(b"ipco", b""))
    size = image.get(b"ispe", b"")
    check(len(size) == 12 and b"av1C" in image)
    dimensions(big(size[4:8]), big(size[8:12]))


# Regenerate every output token. No escaped CSS, URL, custom properties,
# selectors based on DOM state, font loads, positioning or hidden elements.
VALUES = {"color": r"#[0-9a-fA-F]{6}", "background-color": r"#[0-9a-fA-F]{6}",
          "border-color": r"#[0-9a-fA-F]{6}", "font-weight": r"[1-9]00",
          "text-align": r"left|right|center|start|end"}


def style(data):
    check(0 < len(data) <= 8192)
    s, rules = data.decode("ascii").strip(), []
    while s:
        match = re.match(r"(\.mt-[a-z][a-z0-9-]{0,47})\s*\{([^{}]{1,256})\}", s)
        check(match and len(rules) < 64)
        fields = {}
        for part in match[2].strip().removesuffix(";").split(";"):
            name, _, value = part.partition(":")
            name, value = name.strip(), value.strip()
            check(name in VALUES and name not in fields and re.fullmatch(VALUES[name], value))
            fields[name] = value
        rules.append(match[1] + "{" + ";".join(k+":"+v for k, v in fields.items()) + "}")
        s = s[match.end():].lstrip()
    check(rules)
    return "".join(rules)


def kind(data):
    if data.startswith(b"\x89PNG"):
        from library import check as validate
        validate("image.png", data)
        return "png"
    if data.startswith(b"\xff\xd8"):
        jpeg(data)
        return "jpeg"
    if data.startswith(b"RIFF"):
        webp(data)
        return "webp"
    if data[4:8] == b"ftyp":
        avif(data)
        return "avif"
    style(data)
    return "css"
