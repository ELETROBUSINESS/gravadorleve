# -*- coding: utf-8 -*-
"""Helpers para foto circular e iniciais do perfil de gravacao usando FFmpeg."""

import os
import subprocess

AVATAR_FILENAME_LG = "profile_avatar_64.png"
AVATAR_FILENAME_SM = "profile_avatar_24.png"


def profile_initials(name):
    """Retorna ate 2 iniciais maiusculas ou '?' quando vazio."""
    clean = (name or "").strip()
    if not clean:
        return "?"
    parts = clean.split()
    first = parts[0][0]
    second = parts[1][0] if len(parts) > 1 else ""
    return (first + second).upper()


def _render_round_png(ffmpeg_bin, src_path, dst_path, size):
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
    if not ffmpeg_bin or not os.path.isfile(ffmpeg_bin):
        raise RuntimeError("FFmpeg não encontrado para processar a foto do perfil.")
    if not src_path or not os.path.isfile(src_path):
        raise RuntimeError("Arquivo de imagem inválido.")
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
