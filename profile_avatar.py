# -*- coding: utf-8 -*-
"""Helpers para foto circular, iniciais e overlay PNG do perfil com anti-aliasing via Pillow."""

import os
import subprocess

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = None
    ImageDraw = None
    ImageFont = None

AVATAR_FILENAME_LG = "profile_avatar_64.png"
AVATAR_FILENAME_SM = "profile_avatar_24.png"
OVERLAY_FILENAME = "profile_overlay.png"

OVERLAY_POSITIONS = (
    "Superior esquerdo",
    "Superior direito",
    "Inferior esquerdo",
    "Inferior direito",
)

# size_key -> (avatar_px, font_px, altura_px, pad_x, gap_px)
OVERLAY_SIZES = {
    "Pequeno": (32, 16, 44, 8, 10),
    "Médio": (42, 20, 56, 10, 12),
    "Grande": (52, 24, 68, 12, 14),
}


def first_word_name(name):
    """Retorna apenas a primeira palavra do nome (ex: 'matheus games' -> 'matheus')."""
    clean = (name or "").strip()
    if not clean:
        return ""
    return clean.split()[0][:18]


def profile_initials(name):
    """Retorna ate 2 iniciais maiusculas ou '?' quando vazio."""
    clean = (name or "").strip()
    if not clean:
        return "?"
    parts = clean.split()
    first = parts[0][0]
    second = parts[1][0] if len(parts) > 1 else ""
    return (first + second).upper()


def _escape_drawtext(text):
    return (
        (text or "")
        .replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("%", "\\%")
    )


def _find_windows_font():
    candidates = (
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    )
    for path in candidates:
        if os.path.isfile(path):
            return path.replace("\\", "/").replace(":", "\\:")
    return ""


def _find_windows_font_path():
    candidates = (
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    )
    for path in candidates:
        if os.path.isfile(path):
            return path
    return ""


def _render_round_png_pil(src_path, dst_path, size):
    scale = 4
    with Image.open(src_path) as raw:
        im = raw.convert("RGBA")
    w, h = im.size
    side = min(w, h)
    left = (w - side) // 2
    top = (h - side) // 2
    im = im.crop((left, top, left + side, top + side))
    hi = size * scale
    im = im.resize((hi, hi), Image.Resampling.LANCZOS)
    mask = Image.new("L", (hi, hi), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, hi - 1, hi - 1), fill=255)
    im.putalpha(mask)
    im = im.resize((size, size), Image.Resampling.LANCZOS)
    im.save(dst_path, "PNG")


def _render_round_png(ffmpeg_bin, src_path, dst_path, size):
    if Image is not None:
        _render_round_png_pil(src_path, dst_path, size)
        return
    r = size / 2.0
    vf = (
        f"crop=min(iw\\,ih):min(iw\\,ih),"
        f"scale={size}:{size}:flags=lanczos,"
        f"format=rgba,"
        f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':"
        f"a='if(lte(hypot(X-{r-0.5:.1f},Y-{r-0.5:.1f}),{r-0.5:.1f}),255,0)'"
    )
    cmd = [
        ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
        "-i", src_path,
        "-frames:v", "1",
        "-vf", vf,
        dst_path,
    ]
    res = subprocess.run(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if res.returncode != 0 or not os.path.isfile(dst_path):
        err = res.stderr.decode("utf-8", errors="ignore").strip()
        raise RuntimeError(err[-240:] or "Falha ao processar imagem do perfil.")


def build_profile_avatars(ffmpeg_bin, src_path, app_data_dir):
    """Gera avatar circular 64x64 e 24x24 em app_data_dir e retorna (lg_path, sm_path)."""
    if not src_path or not os.path.isfile(src_path):
        raise RuntimeError("Arquivo de imagem inválido.")
    if Image is None and (not ffmpeg_bin or not os.path.isfile(ffmpeg_bin)):
        raise RuntimeError("FFmpeg não encontrado para processar a foto do perfil.")
    os.makedirs(app_data_dir, exist_ok=True)
    lg_path = os.path.join(app_data_dir, AVATAR_FILENAME_LG)
    sm_path = os.path.join(app_data_dir, AVATAR_FILENAME_SM)
    _render_round_png(ffmpeg_bin, src_path, lg_path, 64)
    _render_round_png(ffmpeg_bin, src_path, sm_path, 24)
    return lg_path, sm_path


def clear_profile_avatars(app_data_dir):
    """Remove os arquivos de avatar gerados."""
    for fname in (AVATAR_FILENAME_LG, AVATAR_FILENAME_SM):
        path = os.path.join(app_data_dir, fname)
        if os.path.isfile(path):
            try:
                os.remove(path)
            except OSError:
                pass


def clear_profile_overlay(app_data_dir):
    path = os.path.join(app_data_dir, OVERLAY_FILENAME)
    if os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            pass


def _build_overlay_pil(clean_name, avatar_lg, out_path, size_key="Médio"):
    av_px, font_px, h_px, pad_x, gap_px = OVERLAY_SIZES.get(size_key, OVERLAY_SIZES["Médio"])
    scale = 3
    font_path = _find_windows_font_path()
    try:
        font = ImageFont.truetype(font_path, font_px * scale) if font_path else ImageFont.load_default()
    except Exception:
        font = ImageFont.load_default()

    dummy = ImageDraw.Draw(Image.new("RGBA", (10, 10), (0, 0, 0, 0)))
    if clean_name:
        bbox = dummy.textbbox((0, 0), clean_name, font=font)
        text_w = (bbox[2] - bbox[0]) / scale
        w_px = int(pad_x + av_px + gap_px + text_w + (pad_x + 8))
    else:
        w_px = int(pad_x + av_px + pad_x)
    w_px = max(h_px, w_px + (w_px % 2))

    hi_w, hi_h = w_px * scale, h_px * scale
    canvas = Image.new("RGBA", (hi_w, hi_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle(
        (0, 0, hi_w - 1, hi_h - 1),
        radius=hi_h // 2,
        fill=(16, 16, 20, 224),
    )

    hi_av = av_px * scale
    av_x = pad_x * scale
    av_y = (hi_h - hi_av) // 2

    if os.path.isfile(avatar_lg):
        with Image.open(avatar_lg) as av_im:
            av = av_im.convert("RGBA").resize((hi_av, hi_av), Image.Resampling.LANCZOS)
        mask = Image.new("L", (hi_av, hi_av), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, hi_av - 1, hi_av - 1), fill=255)
        canvas.paste(av, (av_x, av_y), mask)
    else:
        draw.ellipse((av_x, av_y, av_x + hi_av - 1, av_y + hi_av - 1), fill=(38, 38, 46, 255))
        initials = profile_initials(clean_name)
        try:
            ini_font = ImageFont.truetype(font_path, max(10, int(av_px * 0.42)) * scale) if font_path else font
        except Exception:
            ini_font = font
        ib = draw.textbbox((0, 0), initials, font=ini_font)
        iw, ih = ib[2] - ib[0], ib[3] - ib[1]
        draw.text(
            (av_x + (hi_av - iw) / 2 - ib[0], av_y + (hi_av - ih) / 2 - ib[1]),
            initials,
            font=ini_font,
            fill=(248, 250, 252, 255),
        )

    if clean_name:
        tb = draw.textbbox((0, 0), clean_name, font=font)
        th = tb[3] - tb[1]
        tx = (pad_x + av_px + gap_px) * scale - tb[0]
        ty = (hi_h - th) / 2 - tb[1]
        draw.text((tx, ty), clean_name, font=font, fill=(248, 250, 252, 255))

    final = canvas.resize((w_px, h_px), Image.Resampling.LANCZOS)
    final.save(out_path, "PNG")
    return out_path


def build_profile_overlay_png(ffmpeg_bin, name, app_data_dir, size_key="Médio"):
    """Gera PNG transparente com pilula escura anti-aliased + foto circular + primeira palavra do nome."""
    clean_name = first_word_name(name)
    avatar_lg = os.path.join(app_data_dir, AVATAR_FILENAME_LG)
    has_avatar = os.path.isfile(avatar_lg)
    if not clean_name and not has_avatar:
        clear_profile_overlay(app_data_dir)
        return None

    os.makedirs(app_data_dir, exist_ok=True)
    out_path = os.path.join(app_data_dir, OVERLAY_FILENAME)

    if Image is not None:
        return _build_overlay_pil(clean_name, avatar_lg, out_path, size_key)

    if not ffmpeg_bin or not os.path.isfile(ffmpeg_bin):
        return None

    av_px, font_px, h_px, pad_x, gap_px = OVERLAY_SIZES.get(size_key, OVERLAY_SIZES["Médio"])
    font_arg = _find_windows_font()

    # Calcula largura fixa proporcional ao nome (sempre multiplo de 2)
    text_w = int(len(clean_name) * (font_px * 0.58)) + 8 if clean_name else 0
    if clean_name:
        w_px = pad_x + av_px + gap_px + text_w + (pad_x + 8)
    else:
        w_px = pad_x + av_px + pad_x
    w_px = max(h_px, w_px + (w_px % 2))
    r_pill = h_px // 2
    av_y = (h_px - av_px) // 2
    text_x = pad_x + av_px + gap_px

    # Mascara de pilula arredondada em RGBA
    bg_expr = (
        f"if("
        f"lte(X,{r_pill}),"
        f"if(lte(hypot(X-{r_pill},Y-{r_pill}),{r_pill}),218,0),"
        f"if(gte(X,{w_px - r_pill}),"
        f"if(lte(hypot(X-{w_px - r_pill},Y-{r_pill}),{r_pill}),218,0),"
        f"218))"
    )
    bg_filter = f"color=c=0x101014@1.0:s={w_px}x{h_px}:d=0.1,format=rgba,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='{bg_expr}'"

    inputs = ["-f", "lavfi", "-i", bg_filter]
    if has_avatar:
        inputs += ["-i", avatar_lg]
        av_chain = f"[1:v]scale={av_px}:{av_px}:flags=lanczos,format=rgba[av]"
    else:
        r_av = av_px / 2.0
        initials = _escape_drawtext(profile_initials(clean_name))
        ini_font = max(10, int(av_px * 0.42))
        ini_draw = (
            f",drawtext=fontfile='{font_arg}':text='{initials}':fontcolor=0xF8FAFC:fontsize={ini_font}:x=(w-text_w)/2:y=(h-text_h)/2"
            if font_arg else ""
        )
        av_chain = (
            f"color=c=0x26262E@1.0:s={av_px}x{av_px}:d=0.1,format=rgba,"
            f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='if(lte(hypot(X-{r_av-0.5:.1f},Y-{r_av-0.5:.1f}),{r_av-0.5:.1f}),255,0)'"
            f"{ini_draw}[av]"
        )

    if clean_name and font_arg:
        safe_name = _escape_drawtext(clean_name)
        text_filter = (
            f",drawtext=fontfile='{font_arg}':text='{safe_name}':fontcolor=0xF8FAFC:"
            f"fontsize={font_px}:x={text_x}:y=(h-text_h)/2"
        )
    else:
        text_filter = ""

    fc = f"{av_chain};[0:v][av]overlay={pad_x}:{av_y}:format=auto{text_filter}[out]"
    cmd = [
        ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
        *inputs,
        "-filter_complex", fc,
        "-map", "[out]",
        "-frames:v", "1",
        out_path,
    ]
    res = subprocess.run(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if res.returncode != 0 or not os.path.isfile(out_path):
        err = res.stderr.decode("utf-8", errors="ignore").strip()
        raise RuntimeError(err[-240:] or "Falha ao gerar overlay do perfil.")
    return out_path
