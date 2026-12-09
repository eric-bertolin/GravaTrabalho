"""Janela principal e os fluxos de Gravar, Juntar e Limpar.

Seções da janela:
1. Trabalho      – pasta raiz, pasta do trabalho (criar/abrir) e situação dos clipes.
2. Área          – Tela inteira | Janela | Retângulo (salvo por pasta).
3. Opções        – "Mouse aparece?", "Clique do mouse destacado?", resolução final.
4. Ações         – Gravar · Juntar vídeos · Limpar pasta.
"""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QInputDialog, QLabel, QMainWindow, QMessageBox,
                               QProgressDialog, QSizePolicy, QVBoxLayout, QWidget)
from send2trash import send2trash

from .. import APP_NAME, __version__
from ..core import capture_area
from ..core.audio_capture import SOURCE_MIC, SOURCE_SYSTEM
from ..core.recorder import Recorder, State, temp_dir_for
from ..merge.merger import FINAL_DIR, MergeJob, alternative_path, final_path
from ..storage import clip_naming
from ..storage.folder_config import (MODE_REGION, MODE_SCREEN, MODE_WINDOW, RESOLUTIONS,
                                     FolderConfig, WindowRef)
from ..storage.settings import AppSettings
from ..win32 import winapi
from .common import IconButton, ToggleSwitch, ask, error, info
from .control_bar import ControlBar
from .overlays import AreaBorder, ClickHighlighter, CountdownOverlay
from .save_dialog import DISCARD, SAVE, SaveDialog
from .selectors import RegionSelector, WindowPicker

INVALID_CHARS = set('<>:"/\\|?*')

STYLE = """
QGroupBox { font-weight: 600; margin-top: 14px; padding-top: 6px; }
QLabel#muted { color: palette(placeholder-text); }
QPushButton#record { background:#c42b1c; color:white; border:none; border-radius:6px;
                     font: 600 15px 'Segoe UI'; min-height: 46px; }
QPushButton#record:hover { background:#d13b2c; }
QPushButton#record:disabled { background:#d9a19b; }
QPushButton[mode="true"]:checked { background:#0067c0; color:white; border:1px solid #0067c0; }
"""


def _retry(fn, attempts: int = 30, delay: float = 0.1):
    """Repete ``fn`` enquanto o arquivo estiver travado (o player libera de forma assíncrona)."""
    import time

    from PySide6.QtWidgets import QApplication

    for i in range(attempts):
        try:
            return fn()
        except PermissionError:
            if i == attempts - 1:
                raise
            QApplication.processEvents()
            time.sleep(delay)


class _Bridge(QObject):
    """Leva notícias de threads de trabalho para a thread da interface."""

    progress = Signal(float)
    done = Signal(object, object)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setMinimumWidth(500)
        self.settings = AppSettings.load()
        self.folder: Path | None = None
        self.cfg = FolderConfig()
        self.recorder = Recorder(self)
        self.recorder.finished.connect(self._on_clip_ready)
        self.recorder.failed.connect(self._on_record_failed)
        self.recorder.warning.connect(lambda m: self._toast(m))
        self._bar: ControlBar | None = None
        self._border: AreaBorder | None = None
        self._highlighter = ClickHighlighter()
        self._area: capture_area.ResolvedArea | None = None
        self._last_seen_clips: tuple[str, ...] | None = None
        self._loading = False
        self._build_ui()
        self.setStyleSheet(STYLE)
        self._load_folders(select=self.settings.last_folder)

    # =============================================================== UI
    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 10, 16, 16)
        root.setSpacing(6)

        title = QLabel(APP_NAME)
        f = QFont("Segoe UI", 1, QFont.DemiBold)
        f.setPixelSize(22)
        title.setFont(f)
        root.addWidget(title)

        # ---------------------------------------------------- trabalho
        box = QGroupBox("Trabalho")
        form = QVBoxLayout(box)
        rootrow = QHBoxLayout()
        self.lbl_root = QLabel()
        self.lbl_root.setObjectName("muted")
        self.lbl_root.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        btn_root = IconButton("folder", "Pasta raiz…")
        btn_root.clicked.connect(self._choose_root)
        rootrow.addWidget(self.lbl_root, 1)
        rootrow.addWidget(btn_root)
        form.addLayout(rootrow)

        row = QHBoxLayout()
        self.combo = QComboBox()
        self.combo.setMinimumHeight(34)
        self.combo.currentIndexChanged.connect(self._on_folder_changed)
        btn_new = IconButton("add", "Novo")
        btn_new.setToolTip("Criar uma nova pasta de trabalho")
        btn_new.clicked.connect(self._new_folder)
        self.btn_open = IconButton("folder", "")
        self.btn_open.setToolTip("Abrir a pasta no Explorer")
        self.btn_open.clicked.connect(lambda: self.folder and os.startfile(self.folder))
        row.addWidget(self.combo, 1)
        row.addWidget(btn_new)
        row.addWidget(self.btn_open)
        form.addLayout(row)
        self.lbl_status = QLabel()
        self.lbl_status.setObjectName("muted")
        form.addWidget(self.lbl_status)
        root.addWidget(box)

        # -------------------------------------------------------- área
        box = QGroupBox("Área de gravação")
        lay = QVBoxLayout(box)
        modes = QHBoxLayout()
        self.mode_group = QButtonGroup(self)
        self.mode_buttons = {}
        for mode, icon, text in ((MODE_SCREEN, "screen", "Tela inteira"),
                                 (MODE_WINDOW, "window", "Janela"),
                                 (MODE_REGION, "region", "Retângulo")):
            b = IconButton(icon, text)
            b.setCheckable(True)
            b.setProperty("mode", True)
            self.mode_group.addButton(b)
            self.mode_buttons[mode] = b
            b.clicked.connect(lambda _=False, m=mode: self._on_mode_clicked(m))
            modes.addWidget(b)
        lay.addLayout(modes)
        arow = QHBoxLayout()
        self.lbl_area = QLabel()
        self.lbl_area.setWordWrap(True)
        self.btn_area = IconButton("region", "Desenhar retângulo")
        self.btn_area.clicked.connect(self._on_area_action)
        arow.addWidget(self.lbl_area, 1)
        arow.addWidget(self.btn_area)
        lay.addLayout(arow)
        root.addWidget(box)

        # ------------------------------------------------------ opções
        box = QGroupBox("Opções")
        form = QFormLayout(box)
        form.setLabelAlignment(Qt.AlignLeft)
        self.sw_cursor = ToggleSwitch()
        self.sw_clicks = ToggleSwitch()
        self.sw_cursor.toggled.connect(lambda v: self._set_cfg(show_cursor=v))
        self.sw_clicks.toggled.connect(lambda v: self._set_cfg(highlight_clicks=v))
        form.addRow("Mouse aparece?", self.sw_cursor)
        form.addRow("Clique do mouse destacado?", self.sw_clicks)
        self.combo_res = QComboBox()
        for key, label in RESOLUTIONS.items():
            self.combo_res.addItem(label, key)
        self.combo_res.currentIndexChanged.connect(
            lambda _: self._set_cfg(output_resolution=self.combo_res.currentData()))
        form.addRow("Resolução do vídeo final:", self.combo_res)
        root.addWidget(box)

        # ------------------------------------------------------- ações
        root.addSpacing(8)
        self.btn_record = IconButton("record", "Gravar", icon_size=18)
        self.btn_record.setObjectName("record")
        self.btn_record.clicked.connect(self.start_recording)
        root.addWidget(self.btn_record)
        row = QHBoxLayout()
        self.btn_merge = IconButton("merge", "Juntar vídeos")
        self.btn_merge.clicked.connect(self.merge_videos)
        self.btn_clean = IconButton("delete", "Limpar pasta")
        self.btn_clean.clicked.connect(self.clean_folder)
        row.addWidget(self.btn_merge)
        row.addWidget(self.btn_clean)
        root.addLayout(row)
        ver = QLabel(f"v{__version__} · encoder: detectando…")
        ver.setObjectName("muted")
        ver.setAlignment(Qt.AlignRight)
        self.lbl_version = ver
        root.addWidget(ver)
        self.setCentralWidget(central)
        QTimer.singleShot(300, self._detect_encoder)

    def _detect_encoder(self):
        from ..core import ffmpeg
        try:
            enc = ffmpeg.best_encoder()
            names = {"h264_nvenc": "NVIDIA", "h264_qsv": "Intel", "h264_amf": "AMD", "libx264": "CPU"}
            self.lbl_version.setText(f"v{__version__} · encoder: {names.get(enc, enc)}")
        except Exception as exc:
            self.lbl_version.setText(f"v{__version__} · FFmpeg não encontrado")
            error(self, "FFmpeg não encontrado", str(exc))

    # ========================================================= pastas
    def _load_folders(self, select: str = "") -> None:
        root = Path(self.settings.root_folder)
        root.mkdir(parents=True, exist_ok=True)
        self.lbl_root.setText(f"Pasta raiz: {root}")
        self.lbl_root.setToolTip(str(root))
        subs = sorted((p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")),
                      key=lambda p: p.name.lower())
        self._loading = True
        self.combo.clear()
        for p in subs:
            self.combo.addItem(p.name, str(p))
        idx = self.combo.findData(select) if select else -1
        if idx < 0 and subs:
            idx = 0
        self._loading = False
        if idx >= 0:
            self.combo.setCurrentIndex(idx)
            self._on_folder_changed(idx)
        else:
            self.combo.setPlaceholderText("Crie um trabalho clicando em “Novo”")
            self.combo.setCurrentIndex(-1)
            self._set_folder(None)

    def _choose_root(self):
        d = QFileDialog.getExistingDirectory(self, "Escolha a pasta raiz dos trabalhos",
                                             self.settings.root_folder)
        if d:
            self.settings.root_folder = d
            self.settings.save()
            self._load_folders()

    def _new_folder(self):
        name, ok = QInputDialog.getText(self, "Novo trabalho", "Nome da pasta do trabalho:")
        name = name.strip().rstrip(".")
        if not ok or not name:
            return
        if any(c in INVALID_CHARS for c in name):
            error(self, "Nome inválido", 'O nome não pode conter: < > : " / \\ | ? *')
            return
        path = Path(self.settings.root_folder) / name
        if path.exists():
            error(self, "Já existe", f"Já existe uma pasta chamada “{name}”.")
            return
        path.mkdir(parents=True)
        self._load_folders(select=str(path))

    def _on_folder_changed(self, idx: int):
        if self._loading or idx < 0:
            return
        self._set_folder(Path(self.combo.itemData(idx)))
        self._recover_unsaved()
        self._offer_renumber(reason="open")

    def _set_folder(self, folder: Path | None):
        self.folder = folder
        self.cfg = FolderConfig.load(folder) if folder else FolderConfig()
        if folder:
            self.settings.last_folder = str(folder)
            self.settings.save()
        self._loading = True
        self.sw_cursor.setChecked(self.cfg.show_cursor)
        self.sw_clicks.setChecked(self.cfg.highlight_clicks)
        self.combo_res.setCurrentIndex(max(0, self.combo_res.findData(self.cfg.output_resolution)))
        self.mode_buttons[self.cfg.mode].setChecked(True)
        self._loading = False
        self._refresh()

    def _set_cfg(self, **changes):
        if self._loading or not self.folder:
            return
        for k, v in changes.items():
            setattr(self.cfg, k, v)
        self.cfg.save(self.folder)
        self._refresh()

    # ======================================================== situação
    def _refresh(self):
        has = self.folder is not None
        for w in (self.btn_record, self.btn_merge, self.btn_open, self.combo_res, self.sw_cursor,
                  self.sw_clicks, self.btn_area, *self.mode_buttons.values()):
            w.setEnabled(has)
        self._refresh_area_label()
        if not has:
            self.lbl_status.setText("Nenhum trabalho selecionado.")
            self.btn_clean.setEnabled(False)
            return
        clips = clip_naming.list_clips(self.folder)
        self._last_seen_clips = tuple(c.path.name for c in clips)
        fin = final_path(self.folder)
        if clips:
            txt = (f"{len(clips)} vídeo(s) na pasta ({clips[0].path.stem} a {clips[-1].path.stem})"
                   f" · próximo: {clip_naming.clip_filename(clip_naming.next_number(self.folder))}")
        else:
            txt = "Nenhum vídeo ainda · o primeiro será 01.mp4"
        if fin.exists():
            txt += f"\nVídeo final: {FINAL_DIR}\\{fin.name}"
        self.lbl_status.setText(txt)
        self.btn_merge.setEnabled(bool(clips))
        self.btn_clean.setEnabled(bool(clips) and fin.exists())

    def _refresh_area_label(self):
        c = self.cfg
        if c.mode == MODE_SCREEN:
            w, h = winapi.screen_size()
            self.lbl_area.setText(f"Tela inteira ({w}×{h})")
            self.btn_area.hide()
        elif c.mode == MODE_WINDOW:
            self.btn_area.show()
            self.btn_area.setText("Escolher janela")
            self.btn_area.set_icon("window")
            if c.window:
                extra = (f" — última gravação: {c.last_window_rect.w}×{c.last_window_rect.h}"
                         if c.last_window_rect else "")
                self.lbl_area.setText(f"Janela: “{c.window.title}” ({c.window.exe}){extra}")
            else:
                self.lbl_area.setText("Nenhuma janela escolhida.")
        else:
            self.btn_area.show()
            self.btn_area.setText("Desenhar retângulo")
            self.btn_area.set_icon("region")
            r = c.region
            self.lbl_area.setText(f"Retângulo {r.w}×{r.h} na posição ({r.x}, {r.y})" if r
                                  else "Nenhum retângulo definido.")
        self.btn_area.updateGeometry()

    def changeEvent(self, e):
        # ao voltar para o app (ex.: depois de apagar um vídeo no Explorer)
        if e.type() == QEvent.ActivationChange and self.isActiveWindow() and self.folder \
                and self.recorder.state == State.IDLE:
            before = self._last_seen_clips
            self._refresh()
            if before is not None and before != self._last_seen_clips:
                QTimer.singleShot(0, lambda: self._offer_renumber(reason="changed"))
        super().changeEvent(e)

    # ====================================================== renumerar
    def _offer_renumber(self, reason: str) -> None:
        if not self.folder or not clip_naming.has_gaps(self.folder):
            return
        plan = clip_naming.renumber_plan(self.folder)
        if not plan:
            return
        changes = "\n".join(f"   {a.name}  →  {b.name}" for a, b in plan[:12])
        if len(plan) > 12:
            changes += f"\n   … e mais {len(plan) - 12}"
        nums = ", ".join(c.path.stem for c in clip_naming.list_clips(self.folder))
        choice = ask(self, "Numeração com buracos",
                     f"A numeração dos vídeos não está em sequência ({nums}).\n\n"
                     f"Deseja renomear para ficar 1, 2, 3…? Alterações:\n{changes}",
                     [("Renumerar", "accept"), ("Agora não", "reject")])
        if choice == 0:
            try:
                clip_naming.renumber(self.folder)
            except OSError as exc:
                error(self, "Não foi possível renumerar",
                      f"{exc}\n\nVerifique se algum vídeo está aberto em outro programa.")
        self._refresh()

    # ============================================================ área
    def _on_mode_clicked(self, mode: str):
        if mode == MODE_WINDOW and not self.cfg.window:
            if not self._pick_window():
                self.mode_buttons[self.cfg.mode].setChecked(True)
                return
        if mode == MODE_REGION and not self.cfg.region:
            self.mode_buttons[self.cfg.mode].setChecked(True)
            self._draw_region()
            return
        self._set_cfg(mode=mode)

    def _on_area_action(self):
        if self.cfg.mode == MODE_WINDOW:
            self._pick_window()
        elif self.cfg.mode == MODE_REGION:
            self._draw_region()

    def _pick_window(self) -> bool:
        dlg = WindowPicker(self)
        if dlg.exec() and dlg.chosen:
            w = dlg.chosen
            self.cfg.window = WindowRef(w.title, w.exe, w.class_name)
            self._set_cfg(mode=MODE_WINDOW)
            self.mode_buttons[MODE_WINDOW].setChecked(True)
            return True
        return False

    def _draw_region(self, then=None):
        self.hide()

        def open_selector():
            sel = RegionSelector(self.cfg.region)

            def done(rect):
                self.cfg.region = rect
                self._set_cfg(mode=MODE_REGION)
                self.mode_buttons[MODE_REGION].setChecked(True)
                self._show_main()
                if then:
                    then()

            sel.selected.connect(done)
            sel.cancelled.connect(self._show_main)
            sel.open()
            self._selector = sel

        QTimer.singleShot(250, open_selector)  # espera a janela sumir antes da "foto" da tela

    def _show_main(self):
        self.show()
        self.raise_()
        self.activateWindow()

    # ========================================================= gravar
    def start_recording(self):
        if not self.folder or self.recorder.state != State.IDLE:
            return
        try:
            area = capture_area.resolve(self.cfg)
        except capture_area.WindowNotFound as exc:
            self._handle_missing_window(str(exc))
            return
        except capture_area.AreaError as exc:
            error(self, "Área de gravação", str(exc))
            return
        self._area = area
        try:
            self.recorder.arm(self.folder, self.cfg.show_cursor)
        except Exception as exc:
            error(self, "Não foi possível preparar a gravação", str(exc))
            return
        self.hide()
        if area.hwnd:
            winapi.bring_to_front(area.hwnd)
        QTimer.singleShot(200, self._show_countdown)

    def _handle_missing_window(self, msg: str):
        options = [("Escolher outra janela", "accept")]
        if self.cfg.last_window_rect:
            r = self.cfg.last_window_rect
            options.append((f"Usar a última área ({r.w}×{r.h}) como retângulo", "action"))
        options.append(("Cancelar", "reject"))
        choice = ask(self, "Janela não encontrada", msg, options, icon=QMessageBox.Warning)
        label = options[choice][0] if choice >= 0 else "Cancelar"
        if label == "Escolher outra janela":
            if self._pick_window():
                self.start_recording()
        elif label.startswith("Usar a última área"):
            self.cfg.region = self.cfg.last_window_rect
            self._set_cfg(mode=MODE_REGION)
            self.mode_buttons[MODE_REGION].setChecked(True)
            self.start_recording()

    def _show_countdown(self):
        cd = CountdownOverlay(self._area.rect, seconds=3)
        cd.finished.connect(self._begin_capture)
        cd.cancelled.connect(self._cancel_before_start)
        cd.start()
        self._countdown = cd

    def _cancel_before_start(self):
        self.recorder.cancel()
        self._show_main()

    def _begin_capture(self):
        # a janela pode ter sido restaurada/movida durante a contagem: recalcula
        try:
            self._area = capture_area.resolve(self.cfg)
        except capture_area.AreaError:
            pass
        if self._area.hwnd:
            winapi.bring_to_front(self._area.hwnd)
        self._border = AreaBorder(self._area.rect)
        self._border.show_excluded()
        bar = ControlBar(self.recorder.elapsed)
        bar.pause_clicked.connect(self._pause)
        bar.resume_clicked.connect(self._resume)
        bar.stop_clicked.connect(self._stop)
        bar.mic_toggled.connect(lambda m: self.recorder.set_muted(SOURCE_MIC, m))
        bar.system_toggled.connect(lambda m: self.recorder.set_muted(SOURCE_SYSTEM, m))
        self._bar = bar
        try:
            self.recorder.start(self._area.rect, winapi.screen_size())
        except Exception as exc:
            self._teardown_overlays()
            self.recorder.cancel()
            self._show_main()
            error(self, "Falha ao iniciar a gravação", str(exc))
            return
        bar.show_at_top()
        if self.cfg.highlight_clicks:
            self._highlighter.start()

    def _pause(self):
        self.recorder.pause()
        self._bar.set_paused(True)
        self._border.set_paused(True)

    def _resume(self):
        self.recorder.resume()
        self._bar.set_paused(False)
        self._border.set_paused(False)

    def _stop(self):
        self._highlighter.stop()
        if self._border:
            self._border.close()
            self._border = None
        self._bar.set_busy("Finalizando…")
        self.recorder.stop()

    def _teardown_overlays(self):
        self._highlighter.stop()
        for w in (self._border, self._bar):
            if w:
                w.close()
        self._border = self._bar = None

    def _on_record_failed(self, msg: str):
        self._teardown_overlays()
        self.recorder.cleanup()
        self._show_main()
        error(self, "A gravação falhou", msg)

    def _on_clip_ready(self, path: str):
        self._teardown_overlays()
        self._review_clip(Path(path), from_recording=True)

    # =================================================== salvar clipe
    def _review_clip(self, clip: Path, from_recording: bool):
        self._show_main()
        self._offer_renumber(reason="save")
        dlg = SaveDialog(clip, self.folder, self)
        dlg.exec()
        choice, number = dlg.choice, dlg.number
        dlg.deleteLater()  # destrói o player, liberando o arquivo
        try:
            if choice == SAVE:
                saved = _retry(lambda: clip_naming.save_clip(self.folder, clip, number))
                if from_recording and self.cfg.mode == MODE_WINDOW and self._area:
                    self.cfg.last_window_rect = self._area.rect
                    self.cfg.save(self.folder)
                self._toast(f"Vídeo salvo como {saved.name}")
            elif choice == DISCARD:
                _retry(lambda: send2trash(str(clip)))
                self._toast("Gravação enviada para a Lixeira")
        except OSError as exc:
            error(self, "Erro ao salvar", str(exc))
        finally:
            self.recorder.cleanup()
            self._refresh()

    def _recover_unsaved(self):
        """Se o app fechou antes de salvar, oferece revisar a gravação pendente."""
        tmp = temp_dir_for(self.folder)
        if not tmp.exists() or self.recorder.state != State.IDLE:
            return
        clip = tmp / "clip.mp4"
        if clip.is_file():
            choice = ask(self, "Gravação não salva",
                         "Foi encontrada uma gravação desta pasta que não foi salva nem descartada.",
                         [("Revisar agora", "accept"), ("Descartar", "destructive")])
            if choice == 0:
                QTimer.singleShot(0, lambda: self._review_clip(clip, from_recording=False))
                return
            send2trash(str(clip))
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    # =========================================================== juntar
    def merge_videos(self):
        if not self.folder:
            return
        self._offer_renumber(reason="merge")
        clips = clip_naming.list_clips(self.folder)
        if not clips:
            info(self, "Juntar vídeos", "A pasta ainda não tem vídeos.")
            return
        out = final_path(self.folder)
        if out.exists():
            alt = alternative_path(out)
            choice = ask(self, "Vídeo final já existe",
                         f"Já existe “{FINAL_DIR}\\{out.name}”. O que deseja fazer?",
                         [("Substituir", "destructive"), (f"Salvar como “{alt.name}”", "action"),
                          ("Cancelar", "reject")], default=1)
            if choice == 1:
                out = alt
            elif choice != 0:
                return
        w, h = self.cfg.output_size
        dlg = QProgressDialog(f"Juntando {len(clips)} vídeo(s) em {w}×{h}…", "Cancelar", 0, 1000, self)
        dlg.setWindowTitle("Juntar vídeos")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        dlg.setValue(0)
        bridge = _Bridge(self)
        job = MergeJob(self.folder, (w, h), out, bridge.progress.emit, bridge.done.emit)
        bridge.progress.connect(lambda v: dlg.setValue(int(v * 1000)))
        dlg.canceled.connect(job.cancel)

        def done(path, err):
            dlg.close()
            self._refresh()
            if err:
                error(self, "Erro ao juntar", err)
            elif path:
                c = ask(self, "Vídeo final pronto", f"Vídeo final criado:\n{path}",
                        [("Assistir", "action"), ("Abrir pasta", "action"), ("OK", "accept")], default=2,
                        icon=QMessageBox.Information)
                if c == 0:
                    os.startfile(path)
                elif c == 1:
                    os.startfile(Path(path).parent)

        bridge.done.connect(done)
        self._merge = (job, bridge)
        job.start()

    # ============================================================ limpar
    def clean_folder(self):
        if not self.folder:
            return
        clips = clip_naming.list_clips(self.folder)
        if not clips or not final_path(self.folder).exists():
            return
        choice = ask(self, "Limpar pasta",
                     "Tem certeza que deseja apagar os vídeos e manter apenas a versão final?",
                     [("Cancelar", "reject"), ("Apagar", "destructive")], default=0,
                     icon=QMessageBox.Warning,
                     details=f"{len(clips)} vídeo(s) serão enviados para a Lixeira.")
        if choice != 1:
            return
        failed = []
        for c in clips:
            try:
                send2trash(str(c.path))
            except OSError:
                failed.append(c.path.name)
        self._refresh()
        if failed:
            error(self, "Limpar pasta", "Não foi possível apagar: " + ", ".join(failed))
        else:
            self._toast("Vídeos enviados para a Lixeira")

    # =========================================================== outros
    def _toast(self, msg: str):
        self.statusBar().showMessage(msg, 6000)

    def closeEvent(self, e):
        if self.recorder.state not in (State.IDLE,):
            e.ignore()
            return
        super().closeEvent(e)
