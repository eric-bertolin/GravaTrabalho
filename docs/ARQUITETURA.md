# Arquitetura do GravaTrabalho

## 1. Visão geral

O app é dividido em camadas. As de baixo não conhecem as de cima, o que permite
testar numeração, configuração e junção sem abrir nenhuma janela.

```mermaid
flowchart TD
    subgraph UI["ui/ — Interface (PySide6)"]
        MW[main_window.py<br/>fluxos Gravar / Juntar / Limpar]
        CB[control_bar.py<br/>⏸ ▶ ⏹ 🎤 🔊]
        OV[overlays.py<br/>contagem · moldura · clique]
        SEL[selectors.py<br/>retângulo · janela]
        SD[save_dialog.py<br/>player · número]
    end
    subgraph CORE["core/ — Gravação"]
        REC[recorder.py<br/>máquina de estados]
        VID[video_capture.py<br/>FFmpeg gfxcapture]
        AUD[audio_capture.py<br/>mic + loopback]
        AREA[capture_area.py]
        FF[ffmpeg.py]
    end
    subgraph ST["storage/ — Dados"]
        CN[clip_naming.py]
        FC[folder_config.py]
        AS[settings.py]
    end
    MG[merge/merger.py]
    W32[win32/winapi.py<br/>ctypes]

    MW --> REC & CN & FC & AS & MG & AREA
    MW --> CB & OV & SEL & SD
    REC --> VID & AUD
    VID --> FF
    MG --> FF & CN
    AREA --> W32 & FC
    OV & CB --> W32
```

| Camada | Responsabilidade | Depende de Qt? |
|---|---|---|
| `storage/` | numeração dos clipes, config por pasta, config global | não |
| `merge/` | montar e executar o comando de junção | não |
| `core/` | capturar vídeo/áudio, alinhar e montar o clipe | só sinais (`QObject`) |
| `win32/` | API do Windows: DPI, janelas, exclusão de captura | não |
| `ui/` | janelas, popups e a orquestração dos fluxos | sim |

## 2. Tecnologias e por quê

| Necessidade | Solução | Motivo |
|---|---|---|
| Interface | **PySide6 (Qt 6)** | visual nativo do Windows 11, player de vídeo embutido (`QtMultimedia`) |
| Captura de tela | **FFmpeg `gfxcapture`** (Windows Graphics Capture) | funciona em notebooks com 2 GPUs (Intel + NVIDIA), onde o `ddagrab` falha com *"Selected output not supported"*; respeita janelas excluídas da captura |
| Codificação | NVENC → QuickSync → AMF → x264 | detectado no início (`ffmpeg.best_encoder`) testando um vídeo sintético |
| Áudio | **SoundCard** (WASAPI) + NumPy | o FFmpeg não captura o som do sistema (loopback) no Windows |
| Barra invisível | `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` | a janela aparece no monitor mas some de qualquer captura |
| Destaque de clique | **pynput** (hook global) + janela transparente | a janela do círculo NÃO é excluída, então aparece no vídeo |
| Lixeira | **Send2Trash** | recuperável, como pedido |

## 3. A gravação de um clipe

### 3.1 Máquina de estados (`core/recorder.py`)

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> ARMED: arm() — abre microfone e loopback\n(durante a contagem)
    ARMED --> RECORDING: start() — 1º segmento
    ARMED --> IDLE: cancel()
    RECORDING --> PAUSED: pause() — fecha segmento
    PAUSED --> RECORDING: resume() — novo segmento
    RECORDING --> FINALIZING: stop()
    PAUSED --> FINALIZING: stop()
    FINALIZING --> IDLE: finished(clip.mp4) / failed(msg)
```

### 3.2 Segmentos

Cada trecho entre "gravar/retomar" e "pausar/parar" é um **segmento**:

```
.gravando/
  seg000.mkv          vídeo (FFmpeg)          ┐
  seg000_mic.pcm      microfone, int16 48 kHz  ├ segmento 0
  seg000_system.pcm   som do sistema           ┘
  seg001.mkv …                                 segmento 1 (após retomar)
```

Pausar = encerrar o processo FFmpeg do segmento e fechar os arquivos de áudio.
Não há "pausa" dentro do FFmpeg, então o tempo pausado simplesmente não existe
nos arquivos.

### 3.3 Sincronização do áudio

O FFmpeg leva ~0,3 s para começar a capturar, mas áudio e vídeo **param no mesmo
instante** (o app fecha o áudio e envia `q` ao FFmpeg juntos). Por isso, na
finalização, cada fonte de áudio é **alinhada pelo fim**: corta-se o excesso do
começo (ou completa-se com silêncio) até ter exatamente a duração do vídeo do
segmento. As duas fontes são então somadas (mixagem) com proteção contra
saturação.

Os dispositivos de áudio ficam abertos durante o clipe inteiro (abrir leva ~0,5 s);
eles são abertos já na contagem 3-2-1. Mute escreve silêncio em vez do som,
para não quebrar a linha do tempo.

### 3.4 Montagem do clipe (`Recorder._build_clip`)

```mermaid
flowchart LR
    S0[seg000.mkv] --> C{concat<br/>sem recodificar}
    S1[seg001.mkv] --> C
    C --> V[video.mkv]
    P0[pcm mic/sistema<br/>de cada segmento] --> M[alinhar + mixar<br/>NumPy] --> A[audio.wav]
    V --> MUX{mux<br/>vídeo copy + AAC}
    A --> MUX
    MUX --> CLIP[clip.mp4]
```

## 4. Área de gravação

Tudo é guardado e calculado em **pixels físicos**. Em um notebook 1920×1080
com escala de 125 %, o Qt enxerga 1536×864 (pixels lógicos); a conversão fica em
`overlays.phys_to_logical` e `RegionSelector._phys`.

* **Tela inteira**: o monitor principal.
* **Retângulo**: desenhado sobre uma "foto" escurecida da tela.
* **Janela**: guarda título + executável + classe. Ao gravar, a janela é
  reencontrada (título+programa → só programa → só título), trazida para frente
  e seus limites visíveis (`DWMWA_EXTENDED_FRAME_BOUNDS`, sem a sombra do Win11)
  viram o retângulo. A área fica **fixa** durante o clipe. Se a janela não
  estiver aberta, o app oferece escolher outra ou usar a área da última
  gravação finalizada como retângulo.

Largura e altura são arredondadas para números pares (exigência do H.264) e o
retângulo é recortado aos limites da tela. O FFmpeg recebe a área como margens
de recorte (`crop_left/top/right/bottom`).

## 5. Numeração (`storage/clip_naming.py`)

* Clipe = `^\d+\.mp4$` na raiz da pasta; ordenação **numérica** (`2` antes de `10`).
* Nome com 2 dígitos mínimos (`01.mp4`) para o Explorer também ordenar certo.
* **Inserir** no número N: o clipe novo é movido primeiro para um nome provisório
  (se o arquivo estiver travado, nada mais é alterado); depois N e a sequência
  contínua seguinte são empurrados +1, do maior para o menor; por fim o
  provisório vira N.
* **Renumerar**: renomeia em duas etapas (nome temporário → final) para nunca
  sobrescrever.
* O popup de renumeração aparece ao abrir a pasta, ao voltar para o app depois
  de mudanças nos arquivos, antes de salvar e antes de juntar.

## 6. Junção (`merge/merger.py`)

Para cada clipe *i*, um único `filter_complex`:

```
[i:v] scale=W:H:force_original_aspect_ratio=decrease   ← maior tamanho que cabe, sem distorcer
      pad=W:H:(ow-iw)/2:(oh-ih)/2:black                 ← barras pretas centralizadas
      setsar=1, fps=30, format=yuv420p
[i:a] aresample=48000, stereo     (sem áudio → anullsrc com a mesma duração)
… concat=n=N:v=1:a=1
```

O progresso vem de `-progress pipe:1` (`out_time_us` ÷ duração total). O
arquivo é escrito como `.Nome.parcial.mp4` e só renomeado no fim; cancelar
apaga o parcial.

## 7. Threads

| Thread | O que faz | Como fala com a interface |
|---|---|---|
| principal (Qt) | janelas, timers | — |
| `audio-mic`, `audio-system` | lê blocos de 10 ms do dispositivo | flags (`muted`) + lock |
| `finalize` | concatena, mixa, mux | sinais `finished` / `failed` |
| `merge` | executa o FFmpeg e lê o progresso | `_Bridge` (sinais) |
| pynput | hook global de mouse | sinal `clicked` |

Os sinais do Qt entregam a mensagem na thread principal (conexão enfileirada),
então nenhuma thread de trabalho mexe em widgets diretamente.

## 8. Tratamento de falhas

* Microfone/loopback ausente → aviso na barra de status; grava silêncio no lugar.
* Segmento curto demais (FFmpeg não chegou a produzir quadros) → ignorado.
* App fechado com gravação não salva → `.gravando\clip.mp4` é oferecido para revisão.
* Arquivo travado pelo player → novas tentativas por até 3 s.
* Erros inesperados → `sys.excepthook` mostra um popup em vez de fechar o app.
