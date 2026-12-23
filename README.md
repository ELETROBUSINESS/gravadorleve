<p align="center">
  <img src="icone-gravador.png" alt="Gravador Leve" width="96" />
</p>

<h1 align="center">Gravador Leve</h1>

<p align="center">
  Gravador de tela leve para Windows com captura por hardware, faixas de áudio separadas e atualização automática.
</p>

<p align="center">
  <a href="https://github.com/ELETROBUSINESS/gravadorleve/releases/latest">
    <img src="https://img.shields.io/github/v/release/ELETROBUSINESS/gravadorleve?style=flat-square&color=E0131A&label=vers%C3%A3o" alt="Última versão" />
  </a>
  <img src="https://img.shields.io/badge/plataforma-Windows%2010%2F11%20x64-141418?style=flat-square" alt="Windows 10/11 x64" />
  <a href="https://github.com/ELETROBUSINESS/gravadorleve/releases">
    <img src="https://img.shields.io/github/downloads/ELETROBUSINESS/gravadorleve/total?style=flat-square&color=24242A&label=downloads" alt="Downloads" />
  </a>
</p>

<p align="center">
  <a href="https://github.com/ELETROBUSINESS/gravadorleve/releases/latest"><strong>Baixar última versão →</strong></a>
</p>

---

## Download

Acesse a [**página de Releases**](https://github.com/ELETROBUSINESS/gravadorleve/releases/latest) e baixe o arquivo adequado:

| Arquivo | Quando usar | Tamanho |
| :--- | :--- | :--- |
| **`GravadorLeve-Setup-X.Y.Z.exe`** | Primeira instalação (ou atualização vindo da `1.0.0`–`1.0.2`). Já inclui o FFmpeg embutido. | ~48 MB |
| **`GravadorLeve-Update-X.Y.Z.exe`** | Atualização leve **sem FFmpeg**, baixada automaticamente pelo próprio app. | ~9,8 MB |

> A instalação é feita por usuário (`%LOCALAPPDATA%\Programs\GravadorLeve`), sem exigir administrador para atualizações futuras.

---

## Por que usar

- **Mais leve que o OBS:** captura direta via DXGI (`ddagrab`) com fallback GDI e detecção automática de encoder de hardware (`NVIDIA NVENC`, `AMD AMF`, `Intel QSV` e fallback `libx264`).
- **Áudio separado em 3 faixas:** grava microfone e som do PC via WASAPI e gera arquivo `.mkv` com faixas independentes (`Jogo + Microfone`, `Microfone` e `Som do PC`) pronto para edição.
- **Prévia ao vivo integrada:** captura leve em Win32 GDI com reuso de buffers e pausa automática durante a gravação para zero impacto em FPS.
- **Interface minimalista:** barra nativa escura (DWM), redimensionamento livre, suporte a Aero Snap / divisão de tela e medidores verticais de áudio.
- **Badge flutuante:** indicador discreto durante a gravação.
- **Auto-atualização incremental:** verifica novas versões ao abrir e a cada 5 minutos, exibindo **`Atualização disponível`** na header e baixando apenas o pacote leve (~9,8 MB).

---

## Presets de qualidade

| Preset | Resolução | FPS |
| :--- | :--- | :--- |
| **Leve** | `1280×720` | `30 fps` |
| **Equilibrado** | `1280×720` | `60 fps` |
| **Alta** | `1920×1080` | `30 fps` |

---

## Atalhos globais

| Atalho | Ação |
| :--- | :--- |
| **`F9`** | Iniciar / Parar gravação |
| **`Ctrl + Shift + P`** | Pausar / Retomar gravação |

---

## Requisitos

- Windows 10 ou Windows 11 (64-bit)
- Nenhuma instalação externa necessária ao usar o `GravadorLeve-Setup-X.Y.Z.exe` (FFmpeg já embutido)

---

## Build e Release

Para gerar uma nova versão a partir do código-fonte (requer Python 3.13+, PyInstaller e Inno Setup 6):

```powershell
.\build_release.ps1 -RepoSlug "ELETROBUSINESS/gravadorleve"
```

O script lê `APP_VERSION` de `version.py`, gera os dois instaladores em `installer_output\` (`Setup` completo e `Update` leve) e cria o `manifest.json` em UTF-8 sem BOM com hash `SHA-256` apontando para o pacote leve.
