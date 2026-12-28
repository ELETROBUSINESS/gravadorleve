# -*- coding: utf-8 -*-
"""Ícones vetoriais anti-aliased (estilo Boxicons) renderizados offline via Pillow."""

import math
from PIL import Image, ImageDraw, ImageTk

_CACHE = {}


def _new_canvas(size, scale=4):
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img), s, scale


def _finalize(img, size):
    return img.resize((size, size), Image.Resampling.LANCZOS)


def _draw_cog(draw, s, k, color):
    cx, cy = s / 2, s / 2
    lw = max(1, int(round(1.9 * k)))
    outer_r = 9.0 * k
    inner_r = 6.7 * k
    hole_r = 3.0 * k
    teeth = 8
    pts = []
    for i in range(teeth * 4):
        ang = (2 * math.pi * i) / (teeth * 4) - math.pi / 2
        mod = i % 4
        r = outer_r if mod in (1, 2) else inner_r
        pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
    draw.polygon(pts, outline=color, width=lw)
    draw.ellipse(
        (cx - hole_r, cy - hole_r, cx + hole_r, cy + hole_r),
        outline=color,
        width=lw,
    )


def _draw_microphone(draw, s, k, color, slashed=False):
    lw = max(1, int(round(1.85 * k)))
    # Cápsula do microfone
    x0, y0, x1, y1 = 8.5 * k, 3.5 * k, 15.5 * k, 13.5 * k
    draw.rounded_rectangle((x0, y0, x1, y1), radius=3.5 * k, outline=color, width=lw)
    # Arco inferior
    draw.arc((5.5 * k, 6.0 * k, 18.5 * k, 17.5 * k), start=0, end=180, fill=color, width=lw)
    # Haste e base
    draw.line((12.0 * k, 17.5 * k, 12.0 * k, 20.5 * k), fill=color, width=lw)
    draw.line((8.5 * k, 20.5 * k, 15.5 * k, 20.5 * k), fill=color, width=lw)
    if slashed:
        draw.line((4.2 * k, 4.2 * k, 19.8 * k, 19.8 * k), fill=color, width=max(1, int(round(2.1 * k))))


def _draw_eye(draw, s, k, color, closed=False):
    lw = max(1, int(round(1.8 * k)))
    if not closed:
        # Arco superior e inferior do olho
        pts_top = []
        pts_bot = []
        for i in range(25):
            t = i / 24.0
            x = (2.8 + t * 18.4) * k
            dy = math.sin(t * math.pi) * 5.6 * k
            pts_top.append((x, 12.0 * k - dy))
            pts_bot.append((x, 12.0 * k + dy))
        draw.line(pts_top, fill=color, width=lw, joint="curve")
        draw.line(pts_bot, fill=color, width=lw, joint="curve")
        r = 2.6 * k
        draw.ellipse((12 * k - r, 12 * k - r, 12 * k + r, 12 * k + r), outline=color, width=lw)
    else:
        # Pálpebra fechada com cílios discretos
        pts = []
        for i in range(25):
            t = i / 24.0
            x = (3.2 + t * 17.6) * k
            dy = math.sin(t * math.pi) * 4.2 * k
            pts.append((x, 9.8 * k + dy))
        draw.line(pts, fill=color, width=lw, joint="curve")
        for x_off, y_off, dx, dy in (
            (7.0, 12.8, -1.6, 2.5),
            (10.2, 13.9, -0.7, 2.8),
            (13.8, 13.9, 0.7, 2.8),
            (17.0, 12.8, 1.6, 2.5),
        ):
            draw.line(
                (x_off * k, y_off * k, (x_off + dx) * k, (y_off + dy) * k),
                fill=color,
                width=max(1, int(round(1.6 * k))),
            )


def _draw_desktop(draw, s, k, color):
    lw = max(1, int(round(1.7 * k)))
    draw.rounded_rectangle((3 * k, 4.5 * k, 21 * k, 16.5 * k), radius=2 * k, outline=color, width=lw)
    draw.line((12 * k, 16.5 * k, 12 * k, 19.5 * k), fill=color, width=lw)
    draw.line((8 * k, 19.5 * k, 16 * k, 19.5 * k), fill=color, width=lw)


def _draw_time(draw, s, k, color):
    lw = max(1, int(round(1.7 * k)))
    draw.ellipse((3.5 * k, 3.5 * k, 20.5 * k, 20.5 * k), outline=color, width=lw)
    draw.line((12 * k, 7.5 * k, 12 * k, 12.3 * k), fill=color, width=lw)
    draw.line((12 * k, 12.3 * k, 15.6 * k, 14.2 * k), fill=color, width=lw)


def _draw_user(draw, s, k, color):
    lw = max(1, int(round(1.7 * k)))
    draw.ellipse((8.2 * k, 4.0 * k, 15.8 * k, 11.6 * k), outline=color, width=lw)
    draw.arc((4.2 * k, 12.8 * k, 19.8 * k, 26.5 * k), start=195, end=345, fill=color, width=lw)


def _draw_menu(draw, s, k, color):
    lw = max(1, int(round(1.9 * k)))
    for y in (6.5, 12.0, 17.5):
        draw.line((4.5 * k, y * k, 19.5 * k, y * k), fill=color, width=lw)


def _draw_volume(draw, s, k, color, muted=False):
    lw = max(1, int(round(1.7 * k)))
    poly = [
        (4.2 * k, 9.2 * k),
        (8.0 * k, 9.2 * k),
        (12.2 * k, 5.5 * k),
        (12.2 * k, 18.5 * k),
        (8.0 * k, 14.8 * k),
        (4.2 * k, 14.8 * k),
    ]
    draw.polygon(poly, outline=color, width=lw)
    if muted:
        draw.line((15.2 * k, 9.2 * k, 20.2 * k, 14.8 * k), fill=color, width=lw)
        draw.line((20.2 * k, 9.2 * k, 15.2 * k, 14.8 * k), fill=color, width=lw)
    else:
        draw.arc((11.5 * k, 8.0 * k, 16.8 * k, 16.0 * k), start=-55, end=55, fill=color, width=lw)
        draw.arc((12.0 * k, 5.0 * k, 20.5 * k, 19.0 * k), start=-55, end=55, fill=color, width=lw)


def render_icon(name, size=18, color="#8E8E98"):
    """Retorna ImageTk.PhotoImage em cache para uso em widgets Tkinter."""
    key = (name, int(size), str(color))
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    img, draw, s, scale = _new_canvas(24, scale=4)
    k = float(scale)

    if name == "cog":
        _draw_cog(draw, s, k, color)
    elif name == "microphone":
        _draw_microphone(draw, s, k, color, slashed=False)
    elif name == "microphone-slash":
        _draw_microphone(draw, s, k, color, slashed=True)
    elif name == "eye":
        _draw_eye(draw, s, k, color, closed=False)
    elif name == "eye-closed":
        _draw_eye(draw, s, k, color, closed=True)
    elif name == "desktop":
        _draw_desktop(draw, s, k, color)
    elif name == "time":
        _draw_time(draw, s, k, color)
    elif name == "user":
        _draw_user(draw, s, k, color)
    elif name == "volume":
        _draw_volume(draw, s, k, color, muted=False)
    elif name == "volume-mute":
        _draw_volume(draw, s, k, color, muted=True)
    elif name == "menu":
        _draw_menu(draw, s, k, color)
    else:
        draw.ellipse((4 * k, 4 * k, 20 * k, 20 * k), outline=color, width=max(1, int(2 * k)))

    final = _finalize(img, int(size))
    photo = ImageTk.PhotoImage(final)
    _CACHE[key] = photo
    return photo


def render_pill_image(width, height, bg_color="#141418", border_color=None, border_width=1):
    """Renderiza pílula perfeitamente arredondada com anti-aliasing (supersampling 4x)."""
    w = max(8, int(round(width)))
    h = max(8, int(round(height)))
    scale = 4
    img = Image.new("RGBA", (w * scale, h * scale), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = scale // 2
    bw = max(1, int(border_width * scale)) if border_color else 0
    draw.rounded_rectangle(
        (pad, pad, w * scale - pad - 1, h * scale - pad - 1),
        radius=(h * scale) // 2,
        fill=bg_color,
        outline=border_color if border_color else None,
        width=bw,
    )
    return img.resize((w, h), Image.Resampling.LANCZOS)


def clear_icon_cache():
    _CACHE.clear()
