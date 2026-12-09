# Guia do código

Um passeio pelo código na ordem em que vale a pena ler: dos dados para a
interface. Para a visão geral, veja [ARQUITETURA.md](ARQUITETURA.md).

```
gravatrabalho/
├── __init__.py          nome e versão
├── __main__.py          permite "python -m gravatrabalho"
├── main.py              cria o QApplication, ícone, tratamento de erros
├── storage/             dados (sem interface)
├── win32/               API do Windows
├── core/                gravação
├── merge/               junção
└── ui/                  interface
tests/                   testes automáticos (pytest)
tools/make_icon.py       gera assets/icon.ico
build.ps1                gera o .exe
run.py                   lançador usado pelo PyInstaller
```

---

## 1. `storage/` — os dados

### `clip_naming.py`
O coração das regras de numeração. Não abre janelas, então é 100 % testado em
`tests/test_clip_naming.py`.

| Função | O que faz |
|---|---|
| `list_clips(pasta)` | acha `01.mp4`, `2.mp4`, `10.mp4`… e ordena **pelo número** |
| `next_number(pasta)` | maior número + 1 (ou 1 se vazia) |
| `has_gaps` / `renumber_plan` / `renumber` | detecta e corrige buracos (1,2,3,5 → 1,2,3,4) |
| `shift_plan(pasta, n)` | quais arquivos precisam andar +1 para liberar o número `n` |
| `save_clip(pasta, origem, n)` | move o clipe novo para a pasta com o número `n` |

Detalhe importante: renomear `03→04` quando `04` já existe apagaria um vídeo.
Por isso `_apply_renames` faz em **duas etapas**: tudo vira `.renomeando-xxxx-…`
e só depois recebe o nome final.

### `folder_config.py`
`FolderConfig` é um `dataclass` salvo como JSON oculto (`.gravatrabalho.json`)
em cada pasta. `from_dict` valida cada campo — um arquivo corrompido nunca
derruba o app, apenas volta aos padrões. `Rect` é sempre em pixels **físicos**.

> Curiosidade do Windows: não é possível sobrescrever um arquivo oculto com
> `write_text`; `save()` tira o atributo, grava e coloca de volta.

### `settings.py`
Configuração global (`%APPDATA%\GravaTrabalho\settings.json`): pasta raiz e
último trabalho. A raiz padrão usa `QStandardPaths` para achar "Documentos"
mesmo quando o OneDrive a redireciona.

---

## 2. `win32/winapi.py` — conversando com o Windows

Usa `ctypes` (vem com o Python) para chamar DLLs do Windows diretamente.

* `exclude_from_capture(hwnd)` → `SetWindowDisplayAffinity(hwnd, 0x11)`. É o
  truque que faz a barra de controles aparecer só para você.
* `list_windows()` → `EnumWindows` filtrando o que aparece no Alt+Tab: visível,
  sem dono, não "tool window", com título, não "cloaked" (apps UWP suspensos).
* `window_rect(hwnd)` → `DwmGetWindowAttribute(EXTENDED_FRAME_BOUNDS)`. O
  `GetWindowRect` comum inclui a sombra invisível de ~7 px do Windows 11.
* `find_window(título, exe)` → reencontra a janela salva mesmo que o título
  tenha mudado (ex.: o nome do documento no Word).

---

## 3. `core/` — a gravação

### `ffmpeg.py`
* `tool("ffmpeg")` procura o executável: dentro do `.exe` empacotado →
  `vendor/ffmpeg` → `PATH`.
* `run()` / `popen()` usam `CREATE_NO_WINDOW` para não piscar console.
* `best_encoder()` tenta codificar 0,1 s de vídeo preto com cada encoder
  (NVIDIA, Intel, AMD) e usa o primeiro que funcionar; senão x264 (CPU).
  `functools.cache` faz o teste rodar só uma vez.
* `probe()` lê duração/tamanho/áudio do cabeçalho que `ffmpeg -i` imprime
  (`parse_header`). O `ffprobe` não é usado: isso deixa o `.exe` ~230 MB menor.
  Se o cabeçalho não tiver duração, o arquivo é lido sem decodificar (`-c copy -f null`).

### `capture_area.py`
`resolve(cfg)` transforma "tela inteira / janela / retângulo" em um `Rect`
concreto, chamando `normalize` (recorta à tela, deixa par, valida tamanho
mínimo). `crop_values` converte para as margens que o `gfxcapture` entende.

### `video_capture.py`
`VideoSegment` = um processo FFmpeg:

```
ffmpeg -f lavfi -i "gfxcapture=monitor_idx=0:max_framerate=30:capture_cursor=1:
                    crop_left=…:crop_top=…:crop_right=…:crop_bottom=…,
                    hwdownload,format=bgra"
       -fps_mode cfr -r 30  <encoder>  -pix_fmt yuv420p  segNNN.mkv
```

* `hwdownload,format=bgra` traz o quadro da GPU para a memória comum.
* `-fps_mode cfr -r 30` garante 30 quadros/s constantes (o Windows só entrega
  quadros quando a tela muda).
* Parar = escrever `q` na entrada do processo (o FFmpeg fecha o arquivo direito).

### `audio_capture.py`
`AudioSource` é uma `Thread` por fonte (`mic` e `system`). Fluxo do `run()`:

```python
with dispositivo.recorder(48000, 2 canais, blocos de 480) as rec:
    while não parar:
        dados = rec.record(480)      # 10 ms
        _write(dados)                # PCM int16 no arquivo do segmento, ou nada se pausado
```

`begin_segment` / `end_segment` trocam o arquivo de destino sob um `Lock`.
`mix_segment` lê os PCM com `np.memmap` (sem carregar tudo na memória), alinha
pelo fim (`_fit_to_length`), soma em `int32` e satura para `int16`.

### `recorder.py`
`Recorder(QObject)` coordena tudo e emite sinais para a interface
(`state_changed`, `finished`, `failed`, `warning`). Leia junto com o diagrama de
estados da arquitetura. `_build_clip` é onde os segmentos viram `clip.mp4`.

---

## 4. `merge/merger.py`
`build_filter` monta o `filter_complex` (escala sem distorcer + barras pretas +
30 fps + áudio padronizado + concat). `MergeJob` roda numa thread, lê o
progresso do FFmpeg linha a linha (`out_time_us=…`) e chama `on_progress` /
`on_done`. Coberto por `tests/test_merger.py`, que gera clipes de verdade de
tamanhos e proporções diferentes (inclusive vertical e sem áudio) e junta.

---

## 5. `ui/` — a interface

### `common.py`
* `ICON` – glifos da fonte **Segoe Fluent Icons** (do próprio Windows 11):
  play, pause, stop, microfone, etc. Por isso os ícones combinam com o sistema.
* `IconButton` – botão que desenha ícone + texto.
* `ToggleSwitch` – a chave liga/desliga animada ("Mouse aparece?").
* `ask()` – popup com botões personalizados; o papel `"destructive"` pinta o
  botão de vermelho (usado no "Apagar").

### `main_window.py`
A janela principal e os três fluxos. Os métodos mais importantes:

| Método | Fluxo |
|---|---|
| `start_recording` → `_show_countdown` → `_begin_capture` | resolve a área, arma o áudio, esconde a janela, 3-2-1, mostra moldura + barra e começa |
| `_pause` / `_resume` / `_stop` | repassam ao `Recorder` e atualizam barra/moldura |
| `_on_clip_ready` → `_review_clip` | popup de salvar; salva/descarta; atualiza `last_window_rect` |
| `_offer_renumber` | popup de buracos na numeração |
| `merge_videos` | pergunta substituir/salvar como, roda `MergeJob` com barra de progresso |
| `clean_folder` | confirmação com "Apagar" em vermelho; envia clipes à Lixeira |
| `changeEvent` | ao voltar para o app, percebe mudanças feitas no Explorer |

`_set_cfg(**mudanças)` é o único lugar que altera e salva a configuração da
pasta — qualquer clique em opção passa por ele.

### `control_bar.py`
Janela sem borda, sempre no topo, excluída da captura. O relógio consulta
`recorder.elapsed()` a cada 200 ms (o tempo pausado não conta). Os botões de mute
trocam o ícone e ficam vermelhos quando mutados.

### `overlays.py`
* `CountdownOverlay` – não "rouba" o foco (`WA_ShowWithoutActivating`), assim a
  janela que vai ser gravada continua ativa. Clique cancela.
* `AreaBorder` – moldura vermelha; `WindowTransparentForInput` deixa os cliques
  passarem para o que está embaixo.
* `ClickHighlighter` – o `pynput` avisa cada clique numa thread própria; o sinal
  `clicked` leva o aviso para a thread da interface, que cria um `_Ripple`
  (círculo amarelo que cresce e some em 0,45 s) na posição do cursor.

### `selectors.py`
* `RegionSelector` – tira uma "foto" da tela, mostra escurecida em tela cheia e
  deixa desenhar o retângulo (mostra o tamanho em pixels reais). Enter mantém o
  retângulo atual; Esc ou botão direito cancelam.
* `WindowPicker` – lista de janelas abertas com programa e tamanho.

### `save_dialog.py`
`QMediaPlayer` + `QVideoWidget` para assistir. Ao abrir, toca sem som e pausa
no primeiro quadro (para mostrar uma prévia). O campo de número mostra em tempo
real o que vai acontecer ("os seguintes serão renumerados 03→04, 04→05").
`release_file()` solta o arquivo antes de mover — o Windows não deixa mover
arquivo aberto.

---

## 6. Testes

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

| Arquivo | Cobre |
|---|---|
| `test_clip_naming.py` | próximo número, inserção com deslocamento, buracos, renumeração |
| `test_config.py` | salvar/carregar configurações, arquivo corrompido, arquivo oculto |
| `test_capture_area.py` | recorte/arredondamento da área, comando do FFmpeg |
| `test_merger.py` | filtro de junção e uma junção real com tamanhos diferentes |

## 7. Como estender (ideias)

* **Atalhos de teclado globais**: `pynput.keyboard.GlobalHotKeys` no
  `main_window`, chamando `_pause/_resume/_stop`.
* **Webcam**: segundo input `dshow` no FFmpeg com `overlay` no canto.
* **Lista de clipes no app**: `clip_naming.list_clips` já fornece tudo.
* **Escolher dispositivos de áudio**: trocar `_device()` em `audio_capture.py`
  por um nome salvo na configuração.
