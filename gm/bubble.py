"""The speech bubble: dark glass, a hairline edge and a soft shadow. Pictures only; the overlay places them."""
import functools, math

PAD, GAP = 40, 20  # room for the shadow, and between the edge and the words
FONTS = {False: ("SegUIVar.ttf", "segoeui.ttf", "DejaVuSans.ttf"), True: ("seguisb.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf")}


@functools.cache
def font(size, bold=False):
    from PIL import ImageFont
    from . import appstate
    own = appstate.home() / "fonts" / ("sfmono-bold.otf" if bold else "sfmono.otf")
    for name in (str(own), *FONTS[bold]):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def wrap(text, face, width):
    lines = []
    for paragraph in text.splitlines():
        line = ""
        for word in paragraph.split():
            while face.getlength(word) > width:  # a long path or link
                cut = next(i for i in range(len(word), 0, -1) if i == 1 or face.getlength(word[:i]) <= width)
                lines += [line] if line else []
                lines.append(word[:cut])
                line, word = "", word[cut:]
            joined = f"{line} {word}".strip()
            if face.getlength(joined) > width:
                lines.append(line)
                joined = word
            line = joined
        lines += [line] if line else []
    return lines


def tail(text, limit=260):
    """The end of a long reply, starting at a whole word."""
    return text if len(text) <= limit else "… " + text[-limit:].split(" ", 1)[-1]


@functools.lru_cache(8)
def glass(width, height, scale):
    """The empty bubble, drawn large and shrunk so its curves are smooth."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    pad, r, s = round(PAD * scale), round(21 * scale), 3
    w, h = width + 2 * pad, height + 2 * pad
    shape = Image.new("L", (w * s, h * s))
    d = ImageDraw.Draw(shape)
    d.rounded_rectangle((pad * s, pad * s, (w - pad) * s, (h - pad) * s), min(r, height // 2) * s, fill=255)
    # a small curved tail, down towards the yak
    x, y, u = (w - pad - round(58 * scale)) * s, (h - pad) * s, scale * s
    curve = lambda t, p: tuple((1 - t) ** 2 * p[0][n] + 2 * t * (1 - t) * p[1][n] + t * t * p[2][n] for n in (0, 1))
    steps = [n / 12 for n in range(13)]
    points = [curve(t, ((0, -2), (7, 2), (17, 12))) for t in steps] + [curve(t, ((17, 12), (19, 6), (26, -2))) for t in steps]
    d.polygon([(x + u * px, y + u * py) for px, py in points], fill=255)
    inner = shape.copy()  # the same shape, one pixel smaller all round: what is left over is the hairline edge
    ImageDraw.Draw(inner).rounded_rectangle((pad * s, pad * s, (w - pad) * s, (h - pad) * s), min(r, height // 2) * s, outline=0, width=s)
    ImageDraw.Draw(inner).polygon([(x + u * px, y - 2 * s + u * py) for px, py in points], fill=255)
    small = shape.resize((w, h), Image.Resampling.LANCZOS)
    inner = inner.resize((w, h), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (w, h))
    for blur, down, dark in ((11 * scale, 8 * scale, 100), (3 * scale, 1.5 * scale, 60)):
        low = Image.new("L", (w, h))
        low.paste(small, (0, round(down)))
        shade = Image.new("RGBA", (w, h))
        shade.putalpha(low.filter(ImageFilter.GaussianBlur(blur)).point(lambda v, k=dark: v * k // 255))
        out.alpha_composite(shade)
    edge = Image.new("RGBA", (w, h), (112, 112, 122, 255))
    fill = Image.new("RGBA", (1, h))
    for row in range(h):  # a touch lighter at the top, as if lit from above
        k = max(0, min(1, (row - pad) / max(1, height)))
        fill.putpixel((0, row), tuple(round(a + (b - a) * k) for a, b in zip((50, 50, 57), (31, 31, 36))) + (255,))
    out.paste(edge, (0, 0), small)
    out.paste(fill.resize((w, h)), (0, 0), inner)
    solid = small.point(lambda v: v * 238 // 255)  # a little of the desktop shows through
    outside = ImageChops.multiply(out.getchannel("A"), small.point(lambda v: 255 - v))
    out.putalpha(ImageChops.add(solid, outside))
    return out


def draw(kind, text="", heard="", now=0.0, scale=1.0):
    """kind: listening, thinking or reply. A premultiplied RGBa picture. Only the first two move."""
    return paint(kind, text, heard, 0.0 if kind == "reply" else now, scale)


@functools.lru_cache(2)
def paint(kind, text, heard, now, scale):
    from PIL import ImageDraw, Image
    size = lambda n: round(n * scale)
    body, small, top = font(size(15)), font(size(12)), []
    limit, gap, line, note = size(320), size(GAP), size(22), size(18)
    if heard and kind != "listening":
        top = wrap(tail(heard, 110), small, limit)[:2]
    lines = wrap(tail(text), body, limit) if kind == "reply" else []
    if kind == "listening":
        width, height = size(140), size(46)
    else:
        words = [small.getlength(x) for x in top] + [body.getlength(x) for x in lines] + [size(54)]
        width = round(max(words)) + 2 * gap
        height = size(30) + len(top) * note + (size(5) if top else 0) + (len(lines) * line if lines else size(14))
    out = glass(width, height, scale).copy()
    d, pad = ImageDraw.Draw(out), size(PAD)
    x, y = pad + gap, pad + size(14)
    if kind == "listening":
        big = Image.new("RGBA", (size(26) * 4, size(20) * 4))  # five bars that follow a voice-like rhythm
        bars = ImageDraw.Draw(big)
        for i in range(5):
            tall = (.2 + .8 * abs(math.sin(now * (4.1 + i * .7) + i * 1.9))) * size(20) * 2
            mid, left = size(10) * 4, round(i * size(26) * 4 / 5)
            bars.rounded_rectangle((left, mid - tall, left + size(3) * 4, mid + tall), size(3) * 2, fill=(255, 159, 104, 255))
        out.alpha_composite(big.resize((size(26), size(20)), Image.Resampling.BOX), (x - size(4), pad + size(13)))
        d.text((x + size(30), pad + height / 2), "Listening", font=font(size(14), True), fill=(255, 255, 255, 245), anchor="lm")
        return out.convert("RGBa")
    for words in top:
        d.text((x, y), words, font=small, fill=(168, 168, 178, 255))
        y += note
    y += size(5) if top else 0
    for words in lines:
        d.text((x, y), words, font=body, fill=(250, 250, 252, 255))
        y += line
    if not lines:
        dots = Image.new("RGBA", (size(46) * 4, size(14) * 4))
        dd = ImageDraw.Draw(dots)
        for i in range(3):
            up = max(0, math.sin(now * 5 - i * .8))
            cx, cy, r = (size(5) + i * size(14)) * 4, (size(8) - size(3) * up) * 4, size(4) * 4
            dd.ellipse((cx - r + 4, cy - r + 4, cx + r - 4, cy + r - 4), fill=(255, 255, 255, round(110 + 140 * up)))
        out.alpha_composite(dots.resize((size(46), size(14)), Image.Resampling.BOX), (x, y))
    return out.convert("RGBa")
