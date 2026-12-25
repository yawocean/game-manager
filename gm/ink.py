"""Shapes and words Yak puts on the screen through the click-through overlay."""
LIFE_MS = 12000
STYLE = {"fill": "#ff9457", "width": 4, "tags": "ink"}


def draw(canvas, shape, root):
    """shape None clears everything. Each shape fades from the screen after a while."""
    if shape is None:
        canvas.delete("ink")
        return
    x, y, x2, y2 = (shape[k] for k in ("x", "y", "x2", "y2"))
    kind = shape["shape"]
    if kind == "text":
        item = canvas.create_text(x, y, text=shape["text"], anchor="nw", fill="#ff9457",
                                  font=("Segoe UI", 20, "bold"), tags="ink")
    elif kind == "circle":
        if not (x2 or y2):
            x, y, x2, y2 = x - 40, y - 40, x + 40, y + 40
        item = canvas.create_oval(x, y, x2, y2, outline="#ff9457", width=4, tags="ink")
    elif kind == "rect":
        item = canvas.create_rectangle(x, y, x2, y2, outline="#ff9457", width=4, tags="ink")
    else:
        item = canvas.create_line(x, y, x2, y2, **STYLE, **({"arrow": "last"} if kind == "arrow" else {}))
    root.after(LIFE_MS, lambda: canvas.delete(item))
