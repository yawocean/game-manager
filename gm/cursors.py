"""The cursors of Yak and its agents: a smooth arrow with a name tag, one colour each. They are
pictures of their own and never follow or move the owner's pointer."""
import math
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .bubble import font

COLORS = ("#4c9dff", "#35d07f", "#c084fc", "#22d3ee", "#f472b6", "#facc15")
YAK = "#ff7a45"
ARROW = ((0, 0), (0, 23), (6.2, 17.6), (10.4, 26.4), (15.4, 24), (11.2, 15.6), (19.4, 15.2))
PAD = 14  # room for the glow; the arrow's tip sits at (PAD, PAD) before scaling


@lru_cache(maxsize=64)
def picture(label, color, scale=1.0):
    """Premultiplied RGBa and the tip's offset inside it. Drawn large and shrunk, for clean edges."""
    k = 3 * scale
    face = font(round(12.5 * k), True)
    text = label[:30]
    width = face.getlength(text)
    w, h = round((PAD * 2 + 26) * k + width), round((PAD * 2 + 48) * k)
    tip = PAD * k
    shape = Image.new("L", (w, h))
    d = ImageDraw.Draw(shape)
    points = [(tip + x * k, tip + y * k) for x, y in ARROW]
    d.polygon(points, fill=255)
    pill = (tip + 16 * k, tip + 23 * k, tip + 34 * k + width, tip + 45 * k)
    tag = Image.new("L", (w, h))
    ImageDraw.Draw(tag).rounded_rectangle(pill, radius=11 * k, fill=255)
    rim = ImageChops.lighter(shape, tag).filter(ImageFilter.MaxFilter(2 * round(1.6 * k) + 1))
    out = Image.new("RGBA", (w, h))

    def layer(mask, fill, opacity=1.0):
        part = Image.new("RGBA", (w, h), fill)
        part.putalpha(mask.point(lambda a: round(a * opacity)))
        out.alpha_composite(part)
    layer(ImageChops.offset(rim, 0, round(3 * k)).filter(ImageFilter.GaussianBlur(4 * k)), "black", 0.38)
    layer(rim.filter(ImageFilter.GaussianBlur(5 * k)), color, 0.55)  # glow in its own colour
    layer(rim, "white")
    top, bottom = Image.new("RGB", (1, 2), "white").getpixel((0, 0)), None
    shade = Image.linear_gradient("L").resize((w, h))
    base = Image.new("RGB", (w, h), color)
    light = Image.blend(base, Image.new("RGB", (w, h), top), 0.28)
    fill = Image.composite(base, light, shade).convert("RGBA")
    fill.putalpha(ImageChops.lighter(shape, tag))
    out.alpha_composite(fill)
    ImageDraw.Draw(out).text(((pill[0] + pill[2]) / 2, (pill[1] + pill[3]) / 2), text, font=face,
                             fill="white", anchor="mm")
    size = (max(1, w // 3), max(1, h // 3))
    return out.resize(size, Image.LANCZOS).convert("RGBa"), tip / 3


class Flight:
    """Where a cursor is, gliding to where it is going along a slight arc."""

    def __init__(self, x, y):
        self.x, self.y = self.start = self.end = (x, y)
        self.began, self.took = 0.0, 0.0

    def to(self, x, y, now):
        if (x, y) != self.end:
            self.start, self.end, self.began = (self.x, self.y), (x, y), now
            self.took = 0.12 + min(0.22, math.dist(self.start, self.end) / 6000)

    def at(self, now):
        t = min(1.0, (now - self.began) / self.took) if self.took else 1.0
        e = 1 - (1 - t) ** 3
        (ax, ay), (bx, by) = self.start, self.end
        bend = math.sin(math.pi * e) * 0.09
        self.x, self.y = ax + (bx - ax) * e - (by - ay) * bend, ay + (by - ay) * e + (bx - ax) * bend
        return self.x, self.y
