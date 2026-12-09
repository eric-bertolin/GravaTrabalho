# GravaTrabalho

Gravador de tela + áudio para Windows feito para gravar trabalhos da faculdade
em partes e juntar tudo em um vídeo final.

## O fluxo

1. **Pasta do trabalho** – cada trabalho é uma subpasta da pasta raiz
   (`Documentos\GravaTrabalho` por padrão). Crie com **Novo** e escolha na lista.
   Todos os vídeos são salvos nela.
2. **Área de gravação** – **Tela inteira**, **Janela** ou **Retângulo**. A escolha
   fica salva *na pasta* até você mudar, junto com as opções:
   * *Mouse aparece?* e *Clique do mouse destacado?*
   * *Resolução do vídeo final* (720p, 1080p, 1440p ou 4K).
3. **Gravar** – contagem 3-2-1 (clique nela para cancelar) e então aparece uma
   barra flutuante **que só você vê** (ela não sai no vídeo):

   | Símbolo | Ação |
   |---|---|
   | ⏸ / ▶ | pausar / retomar |
   | ⏹ | parar |
   | 🎤 | mutar / reativar o microfone |
   | 🔊 | mutar / reativar o som do sistema |

   Microfone e som do sistema começam **sempre ativos** em cada vídeo.
   Uma moldura vermelha (amarela tracejada quando pausado) mostra a área
   gravada — ela também não sai no vídeo. A barra pode ser arrastada.
4. **Salvar ou descartar** – ao parar, um popup mostra o vídeo para assistir.
   * **Salvar** usa o próximo número (`01.mp4`, `02.mp4`…): o maior número da pasta + 1.
     O número pode ser editado; se já existir, o vídeo é **inserido** e os
     seguintes são empurrados +1.
   * **Descartar** envia para a Lixeira.
   * Se a numeração tiver buracos (ex.: você apagou o `04`), o app oferece
     renumerar para 1, 2, 3, 4…
5. **Juntar vídeos** – une todos na ordem dos números, deixando cada um na
   resolução escolhida (ampliado ao máximo sem distorcer, com barras pretas
   onde sobrar). O resultado vai para `final\<nome da pasta>.mp4`.
   **Limpar pasta** (só depois do vídeo final existir) manda os clipes para a
   Lixeira e mantém só a versão final.

## Instalação para desenvolvimento

Requisitos: Windows 10 2004+ / 11, Python 3.11+ e FFmpeg 8+ (precisa do filtro `gfxcapture`).

```powershell
winget install Gyan.FFmpeg
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m gravatrabalho
```

Testes:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## Gerar o executável

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

Gera `dist\GravaTrabalho\GravaTrabalho.exe` com o FFmpeg embutido. A pasta
`dist\GravaTrabalho` inteira pode ser copiada para qualquer lugar.

## Onde ficam as coisas

| O quê | Onde |
|---|---|
| Configurações globais (pasta raiz, último trabalho) | `%APPDATA%\GravaTrabalho\settings.json` |
| Configurações do trabalho (área, opções, resolução) | `<pasta do trabalho>\.gravatrabalho.json` (oculto) |
| Gravação em andamento | `<pasta do trabalho>\.gravando\` (oculto, apagado ao salvar/descartar) |
| Clipes | `<pasta do trabalho>\01.mp4`, `02.mp4`, … |
| Vídeo final | `<pasta do trabalho>\final\<nome da pasta>.mp4` |

Se o app fechar no meio, na próxima vez que a pasta for aberta ele oferece
revisar a gravação pendente.

## Documentação

* [docs/ARQUITETURA.md](docs/ARQUITETURA.md) – visão geral, camadas, fluxos e decisões técnicas.
* [docs/GUIA_DO_CODIGO.md](docs/GUIA_DO_CODIGO.md) – explicação didática de cada módulo.

## Licenças

O código do GravaTrabalho é seu. As dependências: PySide6 (LGPL), SoundCard
(BSD), NumPy (BSD), Send2Trash (BSD), pynput (LGPL). O FFmpeg incluído no
executável é a build *full* do gyan.dev (GPL) — tudo bem para uso pessoal;
para distribuir o `.exe` publicamente, inclua o aviso de licença do FFmpeg.
