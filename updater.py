# -*- coding: utf-8 -*-
"""Modulo de verificacao, download e execucao de atualizacoes do Gravador Leve."""

import ctypes
from dataclasses import dataclass
import hashlib
import json
import os
import re
import subprocess
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from version import APP_EXE_NAME, APP_NAME, APP_VERSION

UPDATE_TIMEOUT_SEC = 15
DOWNLOAD_CHUNK_SIZE = 65536


class UpdateError(Exception):
    """Erro operacional durante verificacao ou download de atualizacao."""


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    download_url: str
    sha256: str = ""
    notes: str = ""


def parse_version(raw):
    """Converte uma string de versao (ex: 'v1.2.3') em tupla numerica comparavel."""
    if not isinstance(raw, str):
        return (0,)
    cleaned = raw.strip().lstrip("vV")
    nums = [int(part) for part in re.findall(r"\d+", cleaned)]
    return tuple(nums) if nums else (0,)


def is_newer_version(candidate, current=APP_VERSION):
    """Retorna True se candidate for estritamente mais nova que current."""
    cand = list(parse_version(candidate))
    curr = list(parse_version(current))
    size = max(len(cand), len(curr))
    cand.extend([0] * (size - len(cand)))
    curr.extend([0] * (size - len(curr)))
    return tuple(cand) > tuple(curr)


def _validate_url(url):
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise UpdateError("URL de atualização inválida. Use um endereço http:// ou https://.")
    return url.strip()


def fetch_update_manifest(manifest_url):
    """Consulta o manifesto JSON remoto e retorna UpdateInfo."""
    url = _validate_url(manifest_url)
    req = Request(
        url,
        headers={
            "User-Agent": f"{APP_NAME}/{APP_VERSION}",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen(req, timeout=UPDATE_TIMEOUT_SEC) as resp:
            raw = resp.read().decode("utf-8-sig", errors="replace")
    except HTTPError as exc:
        raise UpdateError(f"Servidor respondeu HTTP {exc.code} ao verificar atualização.") from exc
    except URLError as exc:
        raise UpdateError(f"Falha de conexão ao verificar atualização: {exc.reason}") from exc
    except Exception as exc:
        raise UpdateError(f"Erro ao consultar atualização: {exc}") from exc

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise UpdateError("Manifesto de atualização não é um JSON válido.") from exc

    if not isinstance(data, dict):
        raise UpdateError("Formato de manifesto inválido (esperado objeto JSON).")

    version = str(data.get("version") or "").strip()
    download_url = str(data.get("download_url") or "").strip()
    if not version or not download_url:
        raise UpdateError("Manifesto incompleto: campos 'version' e 'download_url' são obrigatórios.")

    _validate_url(download_url)
    return UpdateInfo(
        version=version,
        download_url=download_url,
        sha256=str(data.get("sha256") or "").strip().lower(),
        notes=str(data.get("notes") or "").strip(),
    )


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(DOWNLOAD_CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest().lower()


def download_installer(update_info, on_progress=None):
    """Baixa o instalador para %TEMP% e valida SHA-256 se informado."""
    url = _validate_url(update_info.download_url)
    target_dir = os.path.join(tempfile.gettempdir(), f"{APP_EXE_NAME}_update")
    os.makedirs(target_dir, exist_ok=True)
    # Remove instaladores antigos para nao acumular centenas de MB em %TEMP%
    for name in os.listdir(target_dir):
        if name.lower().endswith(".exe"):
            try:
                os.remove(os.path.join(target_dir, name))
            except OSError:
                pass
    safe_ver = re.sub(r"[^0-9A-Za-z._-]", "_", update_info.version)
    target_path = os.path.join(target_dir, f"{APP_EXE_NAME}-Setup-{safe_ver}.exe")

    req = Request(url, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
    try:
        with urlopen(req, timeout=UPDATE_TIMEOUT_SEC) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            downloaded = 0
            last_pct_sent = -1
            with open(target_path, "wb") as fh:
                while True:
                    chunk = resp.read(DOWNLOAD_CHUNK_SIZE)
                    if not chunk:
                        break
                    fh.write(chunk)
                    downloaded += len(chunk)
                    if on_progress and total > 0:
                        pct = min(100.0, (downloaded / total) * 100.0)
                        pct_int = int(pct)
                        if pct_int != last_pct_sent:
                            last_pct_sent = pct_int
                            on_progress(pct)
    except Exception as exc:
        if os.path.isfile(target_path):
            try:
                os.remove(target_path)
            except OSError:
                pass
        raise UpdateError(f"Falha ao baixar o instalador: {exc}") from exc

    if update_info.sha256:
        actual = _sha256_file(target_path)
        if actual != update_info.sha256:
            try:
                os.remove(target_path)
            except OSError:
                pass
            raise UpdateError("Integridade do arquivo inválida (SHA-256 divergente).")

    return target_path


def launch_installer(installer_path, silent=False):
    """Inicia o instalador do Windows em processo destacado."""
    if not installer_path or not os.path.isfile(installer_path):
        raise UpdateError("Arquivo de instalador não encontrado.")

    args = [installer_path]
    if silent:
        args.extend([
            "/SILENT",
            "/NORESTART",
            "/CLOSEAPPLICATIONS",
            "/FORCECLOSEAPPLICATIONS",
        ])
    else:
        args.extend(["/CLOSEAPPLICATIONS"])

    creation_flags = 0
    if hasattr(subprocess, "DETACHED_PROCESS"):
        creation_flags |= subprocess.DETACHED_PROCESS
    if hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
        creation_flags |= subprocess.CREATE_NEW_PROCESS_GROUP

    # Tenta Popen direto; se o executavel exigir elevacao (WinError 740), cai para ShellExecuteW.
    param_str = subprocess.list2cmdline(args[1:]) if len(args) > 1 else ""
    try:
        subprocess.Popen(args, close_fds=True, creationflags=creation_flags)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 740 and os.name == "nt":
            try:
                rc = ctypes.windll.shell32.ShellExecuteW(
                    None, "runas", installer_path, param_str or None, None, 1
                )
                if rc <= 32:
                    raise UpdateError(f"Elevação recusada ou falhou ao iniciar o instalador (código {rc}).")
                return
            except UpdateError:
                raise
            except Exception as shell_exc:
                raise UpdateError(f"Não foi possível elevar o instalador: {shell_exc}") from shell_exc
        raise UpdateError(f"Não foi possível iniciar o instalador: {exc}") from exc
