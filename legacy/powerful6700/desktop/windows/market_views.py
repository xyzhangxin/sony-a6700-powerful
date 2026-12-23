"""Windows PySide6 Shutter Sound Market UI mirroring Mac ShutterSoundMarketView."""
from __future__ import annotations

from pathlib import Path

import time
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from audio_market import (
    CAMERA_CLIP_DURATION,
    AudioMarketError,
    AudioMarketSession,
    AudioTrimRequest,
    MarketSound,
    camera_slot_name_error,
    default_camera_target_name,
    trim_waveform,
    validated_camera_target_name,
)
from design import ACCENT, AMBER, INK, MUTED, CheckBox, Symbol, attach_tooltip, button, column, label, line, panel, row, symbol_icon


class AudioTrimOverviewBar(QWidget):
    """Compact full-track overview scrubber when zoomed into a long audio file."""

    def __init__(self, duration: float, peaks: list[float], on_scrub, parent=None):
        super().__init__(parent)
        self.duration = max(0.01, duration)
        self.peaks = peaks or [0.2] * 120
        self.sel_start = 0.0
        self.sel_end = min(self.duration, CAMERA_CLIP_DURATION)
        self.view_start = 0.0
        self.view_end = self.duration
        self.is_zoomed = False
        self._on_scrub = on_scrub
        self._dragging = False
        self.setFixedHeight(22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_state(self, sel_start: float, sel_end: float, view_start: float, view_end: float, is_zoomed: bool):
        self.sel_start = sel_start
        self.sel_end = sel_end
        self.view_start = view_start
        self.view_end = view_end
        self.is_zoomed = is_zoomed
        self.update()

    def _scrub_at(self, x: float):
        w = max(1.0, float(self.width()))
        frac = max(0.0, min(1.0, x / w))
        self._on_scrub(frac * self.duration)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._scrub_at(float(event.position().x()))

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._scrub_at(float(event.position().x()))

    def mouseReleaseEvent(self, event):
        self._dragging = False

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect()
        w = float(rect.width())
        h = float(rect.height())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 12))
        p.drawRoundedRect(QRectF(0, 0, w, h), 5, 5)

        count = len(self.peaks)
        bars = min(count, 120)
        mid_y = h / 2.0
        p.setPen(QPen(QColor('#95a39e'), 1))
        for i in range(bars):
            b0 = (i * count) // bars
            b1 = max(b0 + 1, ((i + 1) * count) // bars)
            amp = max(self.peaks[b0:b1])
            x = (i + 0.5) / bars * w
            bh = max(1.0, amp * (mid_y - 3.0))
            p.drawLine(QPointF(x, mid_y - bh), QPointF(x, mid_y + bh))

        if self.is_zoomed:
            vx0 = (self.view_start / self.duration) * w
            vx1 = (self.view_end / self.duration) * w
            p.setPen(QPen(QColor(30, 36, 34, 95), 1))
            p.setBrush(QColor(30, 36, 34, 24))
            p.drawRoundedRect(QRectF(vx0, 1, max(10.0, vx1 - vx0), h - 2), 4, 4)

        sx0 = (self.sel_start / self.duration) * w
        sx1 = (self.sel_end / self.duration) * w
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(20, 94, 79, 165))
        p.drawRoundedRect(QRectF(sx0, 2, max(3.0, sx1 - sx0), h - 4), 2, 2)
        p.end()


class AudioTrimTimeline(QWidget):
    """Interactive waveform selector supporting 10ms..2000ms trim window, zoom, and playhead."""

    def __init__(self, duration: float, peaks: list[float], on_change, parent=None):
        super().__init__(parent)
        self.duration = max(0.01, duration)
        self.peaks = peaks or [0.2] * 180
        self.start = 0.0
        self.end = min(self.duration, CAMERA_CLIP_DURATION)
        self.view_start = 0.0
        self.view_end = self.duration
        self.playback_fraction: float | None = None
        self._on_change = on_change
        self._drag_mode: str | None = None
        self._drag_origin_x = 0.0
        self._drag_origin_start = self.start
        self._drag_origin_end = self.end
        self.setMinimumHeight(94)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    @property
    def _view_span(self) -> float:
        return max(0.001, self.view_end - self.view_start)

    def set_viewport(self, view_start: float, view_end: float):
        self.view_start = max(0.0, min(self.duration, view_start))
        self.view_end = max(self.view_start + 0.001, min(self.duration, view_end))
        self.update()

    def set_selection(self, start: float, end: float, *, notify: bool = True):
        min_len = min(0.010, self.duration)
        max_len = min(CAMERA_CLIP_DURATION, self.duration)
        s = max(0.0, min(self.duration - min_len, start))
        e = max(s + min_len, min(self.duration, s + max_len, end))
        self.start = s
        self.end = e
        self.update()
        if notify:
            self._on_change(self.start, self.end)

    def set_length(self, seconds: float):
        min_len = min(0.010, self.duration)
        max_len = min(CAMERA_CLIP_DURATION, self.duration)
        clamped = max(min_len, min(max_len, seconds))
        ns = self.start
        ne = ns + clamped
        if ne > self.duration:
            ne = self.duration
            ns = max(0.0, ne - clamped)
        self.set_selection(ns, ne)

    def move_start(self, target: float):
        min_len = min(0.010, self.duration)
        max_len = min(CAMERA_CLIP_DURATION, self.duration)
        lo = max(0.0, self.end - max_len)
        hi = self.end - min_len
        self.start = max(lo, min(hi, target))
        self.update()
        self._on_change(self.start, self.end)

    def move_end(self, target: float):
        min_len = min(0.010, self.duration)
        max_len = min(CAMERA_CLIP_DURATION, self.duration)
        lo = self.start + min_len
        hi = min(self.duration, self.start + max_len)
        self.end = max(lo, min(hi, target))
        self.update()
        self._on_change(self.start, self.end)

    def _x_to_time(self, x: float) -> float:
        w = max(1.0, float(self.width() - 24))
        frac = max(0.0, min(1.0, (x - 12.0) / w))
        return self.view_start + frac * self._view_span

    def _time_to_x(self, t: float) -> float:
        w = max(1.0, float(self.width() - 24))
        return 12.0 + ((t - self.view_start) / self._view_span) * w

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        x = float(event.position().x())
        sx = self._time_to_x(self.start)
        ex = self._time_to_x(self.end)
        self._drag_origin_x = x
        self._drag_origin_start = self.start
        self._drag_origin_end = self.end
        near_start = abs(x - sx) <= 11
        near_end = abs(x - ex) <= 11
        if near_start and near_end:
            self._drag_mode = 'start' if abs(x - sx) <= abs(x - ex) else 'end'
        elif near_start:
            self._drag_mode = 'start'
        elif near_end:
            self._drag_mode = 'end'
        elif sx <= x <= ex:
            self._drag_mode = 'window'
        else:
            length = self.end - self.start
            t = self._x_to_time(x)
            ns = max(0.0, min(self.duration - length, t - length / 2.0))
            self.start = ns
            self.end = ns + length
            self._drag_mode = 'window'
            self._drag_origin_start = self.start
            self._drag_origin_end = self.end
            self.update()
            self._on_change(self.start, self.end)

    def mouseMoveEvent(self, event):
        if not self._drag_mode:
            return
        x = float(event.position().x())
        dx_t = ((x - self._drag_origin_x) / max(1.0, float(self.width() - 24))) * self._view_span
        min_len = min(0.010, self.duration)
        max_len = min(CAMERA_CLIP_DURATION, self.duration)
        if self._drag_mode == 'start':
            lo = max(0.0, self._drag_origin_end - max_len)
            hi = self._drag_origin_end - min_len
            self.start = max(lo, min(hi, self._drag_origin_start + dx_t))
        elif self._drag_mode == 'end':
            lo = self._drag_origin_start + min_len
            hi = min(self.duration, self._drag_origin_start + max_len)
            self.end = max(lo, min(hi, self._drag_origin_end + dx_t))
        else:
            length = self._drag_origin_end - self._drag_origin_start
            self.start = max(0.0, min(self.duration - length, self._drag_origin_start + dx_t))
            self.end = self.start + length
        self.update()
        self._on_change(self.start, self.end)

    def mouseReleaseEvent(self, event):
        self._drag_mode = None

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect()
        p.setPen(QPen(QColor('#e6e9e8'), 1))
        p.setBrush(QColor('#ffffff'))
        p.drawRoundedRect(QRectF(0.5, 0.5, rect.width() - 1, rect.height() - 1), 8, 8)

        usable_w = max(1.0, float(rect.width() - 24))
        raw_sx = self._time_to_x(self.start)
        raw_ex = self._time_to_x(self.end)
        sx = max(12.0, min(12.0 + usable_w, raw_sx))
        ex = max(12.0, min(12.0 + usable_w, raw_ex))
        if ex > sx:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(20, 94, 79, 30))
            p.drawRect(QRectF(sx, 6, max(2.0, ex - sx), rect.height() - 12))

        count = len(self.peaks)
        start_bin = max(0, min(count - 1, int((self.view_start / self.duration) * count)))
        end_bin = max(start_bin + 1, min(count, int((self.view_end / self.duration) * count) + 1))
        vis_bins = end_bin - start_bin
        bars = min(vis_bins, max(80, int(usable_w / 2.4)))
        mid_y = rect.height() / 2.0
        max_h = rect.height() - 22.0
        for idx in range(bars):
            b0 = start_bin + (idx * vis_bins) // bars
            b1 = max(b0 + 1, start_bin + ((idx + 1) * vis_bins) // bars)
            amp = max(self.peaks[b0:min(count, b1)])
            t = self.view_start + ((idx + 0.5) / bars) * self._view_span
            bx = 12.0 + ((t - self.view_start) / self._view_span) * usable_w
            bh = max(3.0, amp * max_h)
            inside = self.start <= t <= self.end
            p.setPen(QPen(QColor(ACCENT if inside else '#bcc7c3'), 1.5))
            p.drawLine(QPointF(bx, mid_y - bh / 2.0), QPointF(bx, mid_y + bh / 2.0))

        if self.playback_fraction is not None:
            pt = self.start + (self.end - self.start) * max(0.0, min(1.0, self.playback_fraction))
            px = self._time_to_x(pt)
            if 12.0 <= px <= 12.0 + usable_w:
                p.setPen(QPen(QColor(INK), 1.5))
                p.drawLine(QPointF(px, 6), QPointF(px, rect.height() - 6))

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ACCENT))
        if 6.0 <= raw_sx <= rect.width() - 6.0:
            p.drawRoundedRect(QRectF(raw_sx - 4.0, 6, 8.0, rect.height() - 12), 3, 3)
        if 6.0 <= raw_ex <= rect.width() - 6.0:
            p.drawRoundedRect(QRectF(raw_ex - 4.0, 6, 8.0, rect.height() - 12), 3, 3)
        p.end()


class AudioTrimDialog(QDialog):
    """Modal audio clipper supporting 10 ms - 2000 ms clips, presets, fine-tuning, and zoom."""

    DURATION_PRESETS = (
        ('0.35s', 0.350),
        ('0.5s', 0.500),
        ('1.0s', 1.000),
        ('1.5s', 1.500),
        ('2.0s', 2.000),
    )

    def __init__(self, session: AudioMarketSession, request: AudioTrimRequest, parent=None):
        super().__init__(parent)
        self.session = session
        self.request = request
        self.saved_sound: MarketSound | None = None
        self._can_zoom = request.duration > 4.0
        self._zoom_span = min(request.duration, 4.0)
        self._zoomed = request.duration > 6.0
        self._view_start = 0.0
        self._play_started_at: float | None = None
        self._play_duration: float = 0.0
        self._preset_buttons: list[tuple[float, QPushButton]] = []
        self._full_btn: QPushButton | None = None

        self.setWindowTitle('重新裁剪音频片段' if request.is_editing_existing else '裁剪音频片段')
        self.setModal(True)
        self.setFixedWidth(640)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)

        head = row(layout, 10)
        head.addWidget(label('重新裁剪快门声' if request.is_editing_existing else '裁剪快门声', 'title', False))
        head.addStretch()
        head.addWidget(label(f'源文件 {request.duration:.2f} 秒 · 最长可裁 2.00 秒', 'small', False))
        layout.addWidget(label(request.title, 'body', False))

        peaks = trim_waveform(request.pcm_samples, bins=1200)
        self.timeline = AudioTrimTimeline(request.duration, peaks, self._on_range_changed, self)
        layout.addWidget(self.timeline)

        self.overview: AudioTrimOverviewBar | None = None
        self.zoom_btn: QPushButton | None = None
        if self._can_zoom:
            zrow = row(layout, 8)
            self.overview = AudioTrimOverviewBar(request.duration, peaks, self._on_overview_scrub, self)
            zrow.addWidget(self.overview, 1)
            self.zoom_btn = button(zrow, '全景' if self._zoomed else '局部放大', self._toggle_zoom, 'compactSecondary')
            self.zoom_btn.setToolTip('切换完整视图与 4 秒精细裁剪窗口')

        prow = row(layout, 6)
        prow.addWidget(label('快捷时长', 'small', False))
        for title, secs in self.DURATION_PRESETS:
            if secs <= request.duration + 0.005:
                btn = button(prow, title, lambda s=secs: self._apply_preset(s), 'compactSecondary')
                self._preset_buttons.append((secs, btn))
        if request.duration <= CAMERA_CLIP_DURATION + 0.001:
            self._full_btn = button(prow, '全长', self._select_full, 'compactSecondary')
        prow.addStretch()
        self.compat_label = label('', 'small', False)
        prow.addWidget(self.compat_label)

        frow = row(layout, 12)
        self.start_label = label('', 'small', False)
        frow.addWidget(self.start_label)
        button(frow, '-50ms', lambda: self._step_start(-0.050), 'compactSecondary')
        button(frow, '+50ms', lambda: self._step_start(0.050), 'compactSecondary')
        self.end_label = label('', 'small', False)
        frow.addWidget(self.end_label)
        button(frow, '-50ms', lambda: self._step_end(-0.050), 'compactSecondary')
        button(frow, '+50ms', lambda: self._step_end(0.050), 'compactSecondary')
        frow.addStretch()

        layout.addWidget(label('拖动两端手柄或点击快捷时长选择 10 ms～2.00 s 片段，点击空白处可快速定位。超过 350 ms 需将相机自定义快门声固件更新至最新版。', 'small'))

        self.err_label = label('', 'amber')
        self.err_label.hide()
        layout.addWidget(self.err_label)

        actions = row(layout, 10)
        self.preview_btn = button(actions, '试听片段', self._toggle_preview, 'secondary')
        actions.addStretch()
        button(actions, '取消', self.reject, 'secondary')
        self.save_btn = button(actions, '保存' if request.is_editing_existing else '保存并导入', self._save, 'primary')

        self._playhead_timer = QTimer(self)
        self._playhead_timer.setInterval(33)
        self._playhead_timer.timeout.connect(self._tick_playhead)

        self.session.changed.connect(self._sync_preview_button)
        self._sync_viewport()
        self._on_range_changed(self.timeline.start, self.timeline.end)

    def _sync_viewport(self):
        if self._zoomed and self._can_zoom:
            vs = max(0.0, min(self.request.duration - self._zoom_span, self._view_start))
            self._view_start = vs
            ve = min(self.request.duration, vs + self._zoom_span)
        else:
            vs, ve = 0.0, self.request.duration
        self.timeline.set_viewport(vs, ve)
        if self.overview is not None:
            self.overview.set_state(self.timeline.start, self.timeline.end, vs, ve, self._zoomed)
        if self.zoom_btn is not None:
            self.zoom_btn.setText('全景' if self._zoomed else '局部放大')

    def _keep_selection_visible(self):
        if not (self._zoomed and self._can_zoom):
            return
        if self.timeline.start < self._view_start or self.timeline.end > self._view_start + self._zoom_span:
            center = (self.timeline.start + self.timeline.end) / 2.0
            self._view_start = max(0.0, min(self.request.duration - self._zoom_span, center - self._zoom_span / 2.0))
        self._sync_viewport()

    def _toggle_zoom(self):
        self._zoomed = not self._zoomed
        if self._zoomed:
            center = (self.timeline.start + self.timeline.end) / 2.0
            self._view_start = max(0.0, min(self.request.duration - self._zoom_span, center - self._zoom_span / 2.0))
        self._sync_viewport()

    def _on_overview_scrub(self, target_time: float):
        if self._zoomed and self._can_zoom:
            self._view_start = max(0.0, min(self.request.duration - self._zoom_span, target_time - self._zoom_span / 2.0))
            self._sync_viewport()
        else:
            length = self.timeline.end - self.timeline.start
            ns = max(0.0, min(self.request.duration - length, target_time - length / 2.0))
            self.timeline.set_selection(ns, ns + length)

    def _apply_preset(self, seconds: float):
        self.timeline.set_length(seconds)
        self._keep_selection_visible()

    def _select_full(self):
        self.timeline.set_selection(0.0, self.request.duration)
        self._keep_selection_visible()

    def _step_start(self, delta: float):
        self.timeline.move_start(self.timeline.start + delta)
        self._keep_selection_visible()

    def _step_end(self, delta: float):
        self.timeline.move_end(self.timeline.end + delta)
        self._keep_selection_visible()

    def _on_range_changed(self, start: float, end: float):
        if self.session.playing_id == self.request.id:
            self.session.stop_preview()
        dur_ms = int(round((end - start) * 1000))
        self.start_label.setText(f'起点 {start:.3f} 秒')
        self.end_label.setText(f'终点 {end:.3f} 秒')
        exceeds_legacy = dur_ms > 350
        self.compat_label.setText(f'已选 {dur_ms} / 2000 ms · {"需新版固件" if exceeds_legacy else "兼容新旧固件"}')
        self.compat_label.setStyleSheet(f'font-size:11px;font-weight:600;color:{AMBER if exceeds_legacy else ACCENT};')
        for secs, btn in self._preset_buttons:
            active = abs((end - start) - secs) <= 0.006
            btn.setObjectName('compactPrimary' if active else 'compactSecondary')
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if self._full_btn is not None:
            is_full = start <= 0.005 and abs(end - self.request.duration) <= 0.005
            self._full_btn.setObjectName('compactPrimary' if is_full else 'compactSecondary')
            self._full_btn.style().unpolish(self._full_btn)
            self._full_btn.style().polish(self._full_btn)
        if self.overview is not None:
            self._sync_viewport()

    def _tick_playhead(self):
        if self.session.playing_id != self.request.id or self._play_started_at is None or self._play_duration <= 0:
            self._playhead_timer.stop()
            self.timeline.playback_fraction = None
            self.timeline.update()
            return
        frac = min(1.0, max(0.0, (time.monotonic() - self._play_started_at) / self._play_duration))
        self.timeline.playback_fraction = frac
        self.timeline.update()

    def _sync_preview_button(self):
        playing = self.session.playing_id == self.request.id
        self.preview_btn.setText('停止试听' if playing else '试听片段')
        if not playing:
            self._playhead_timer.stop()
            self._play_started_at = None
            self.timeline.playback_fraction = None
            self.timeline.update()

    def _toggle_preview(self):
        try:
            self.err_label.hide()
            was_playing = self.session.playing_id == self.request.id
            self.session.preview_trim_range(self.request, self.timeline.start, self.timeline.end)
            if not was_playing and self.session.playing_id == self.request.id:
                self._play_started_at = time.monotonic()
                self._play_duration = max(0.05, self.timeline.end - self.timeline.start)
                self._playhead_timer.start()
        except AudioMarketError as exc:
            self.err_label.setText(str(exc))
            self.err_label.show()

    def _save(self):
        try:
            self.err_label.hide()
            self.saved_sound = self.session.save_trim(self.request, self.timeline.start, self.timeline.end)
            self.accept()
        except AudioMarketError as exc:
            self.err_label.setText(str(exc))
            self.err_label.show()

    def done(self, result):
        self._playhead_timer.stop()
        self.session.stop_preview()
        super().done(result)


class RenameAudioDialog(QDialog):
    """Rename a locally imported personal sound with camera slot UTF-8 validation."""

    def __init__(self, session: AudioMarketSession, sound: MarketSound, parent=None):
        super().__init__(parent)
        self.session = session
        self.sound = sound
        self.setWindowTitle('重命名音频')
        self.setModal(True)
        self.setFixedWidth(440)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(12)
        layout.addWidget(label('重命名音频', 'heading'))
        layout.addWidget(label('修改「我的音频」中的显示名称；写入相机时将直接使用该名称（支持中文与英文，无需 .wav 后缀）。', 'muted'))

        self.input = QLineEdit(sound.title)
        self.input.setPlaceholderText('输入音频名称（支持中文、英文、数字、空格及 ._-）')
        self.input.textChanged.connect(self._validate)
        layout.addWidget(self.input)

        self.hint = label('', 'accent')
        layout.addWidget(self.hint)

        btns = row(layout, 10)
        btns.addStretch()
        button(btns, '取消', self.reject, 'secondary')
        self.save_btn = button(btns, '保存', self._save, 'primary')
        self._validate()

    def _validate(self):
        trimmed = self.input.text().strip()
        err = camera_slot_name_error(trimmed)
        if err and trimmed:
            self.hint.setText(err)
            self.hint.setStyleSheet(f'color:{AMBER};font-size:11px;')
            self.save_btn.setEnabled(False)
        elif not trimmed:
            self.hint.setText('写入相机槽位名称：（未输入）')
            self.hint.setStyleSheet(f'color:{MUTED};font-size:11px;')
            self.save_btn.setEnabled(False)
        else:
            self.hint.setText(f'写入相机槽位名称：{trimmed}')
            self.hint.setStyleSheet(f'color:{ACCENT};font-size:11px;')
            self.save_btn.setEnabled(True)

    def _save(self):
        try:
            self.session.rename_personal_sound(self.sound, self.input.text())
            self.accept()
        except AudioMarketError as exc:
            self.hint.setText(str(exc))
            self.hint.setStyleSheet(f'color:{AMBER};font-size:11px;')


class ShutterSoundInstallDialog(QDialog):
    """Choose slot 1..10, validate target name, warn on overwrite, and execute or simulate import."""

    def __init__(self, session: AudioMarketSession, sound: MarketSound, controller, parent=None):
        super().__init__(parent)
        self.session = session
        self.sound = sound
        self.ctrl = controller
        self.selected_slot = self._initial_slot()
        self.user_selected = False
        self.demo_installed_slot: int | None = None
        self.prepare_error = ''
        self.slot_buttons: dict[int, QPushButton] = {}
        self._recorded_install = False

        self.setWindowTitle('安装到相机槽位')
        self.setModal(True)
        self.setFixedWidth(600)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)

        head = row(layout, 12)
        titles = column(head, 4, 1)
        titles.addWidget(label('安装到相机槽位', 'title'))
        titles.addWidget(label(f'{sound.title} · {sound.duration_ms} 毫秒 · {sound.author}', 'muted'))
        self.preview_btn = button(head, '试听', lambda: self.ctrl['preview_sound'](sound), 'compactSecondary')
        head.setAlignment(self.preview_btn, Qt.AlignmentFlag.AlignTop)

        self.can_rename = sound.source_kind != 'catalog'
        if self.can_rename:
            name_row = row(layout, 8)
            name_row.addWidget(label('写入名称', 'heading', False))
            self.name_input = QLineEdit(default_camera_target_name(sound))
            self.name_input.setPlaceholderText('输入槽位名称（支持中文、英文、数字，无需 .wav）')
            self.name_input.textChanged.connect(lambda _: self.refresh())
            name_row.addWidget(self.name_input, 1)
            self.name_hint = label('', 'small')
            layout.addWidget(self.name_hint)
        else:
            self.name_input = None
            self.name_hint = None

        line(layout)

        slot_head = row(layout, 8)
        slot_head.addWidget(label('选择目标槽位（1～10）', 'heading', False))
        badge = label('默认 · 原厂（不可写入）', 'small', False)
        badge.setStyleSheet('font-size:10px;color:#6e787a;background:#eceeed;border-radius:9px;padding:2px 8px;')
        slot_head.addWidget(badge)
        slot_head.addStretch()
        self.refresh_slots_btn = button(slot_head, '刷新槽位', self.ctrl['refresh_slots'], 'compactSecondary')

        grid_host = QWidget()
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(8)
        for slot in range(1, 11):
            btn = QPushButton()
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumHeight(52)
            btn.clicked.connect(lambda _=False, s=slot: self._select_slot(s))
            self.slot_buttons[slot] = btn
            grid.addWidget(btn, (slot - 1) // 5, (slot - 1) % 5)
        layout.addWidget(grid_host)

        self.status_box = QFrame()
        self.status_box.setStyleSheet('background:#f0f2f1;border-radius:8px;')
        sb_layout = QVBoxLayout(self.status_box)
        sb_layout.setContentsMargins(12, 10, 12, 10)
        self.status_label = label('', 'body')
        sb_layout.addWidget(self.status_label)
        layout.addWidget(self.status_box)

        footer = row(layout, 10)
        self.cancel_btn = button(footer, '取消', self.reject, 'secondary')
        footer.addStretch()
        self.confirm_btn = button(footer, '确认导入', self._perform_install, 'primary')
        self.done_btn = button(footer, '完成', self.accept, 'primary')

        self.session.changed.connect(self.refresh)
        self.ctrl['ensure_slots_loaded']()
        self.refresh()

    def _initial_slot(self) -> int:
        if self.ctrl['is_physical']():
            slots = self.ctrl['get_camera_slots']() or []
            for row_item in slots:
                if row_item.get('status') == 'empty':
                    return int(row_item['slot'])
            return 1
        return self.session.suggested_slot or 1

    def _select_slot(self, slot: int):
        if self._in_flight():
            return
        self.user_selected = True
        if self.selected_slot != slot:
            self.selected_slot = slot
            self.prepare_error = ''
            self.demo_installed_slot = None
            self.ctrl['reset_import_flow']()
        self.refresh()

    def _in_flight(self) -> bool:
        return bool(self.ctrl['audio_import_busy']())

    def _slot_info(self) -> tuple[str, bool, bool]:
        if self.ctrl['is_physical']():
            slots = self.ctrl['get_camera_slots']() or []
            for item in slots:
                if int(item.get('slot', 0)) == self.selected_slot:
                    st = item.get('status')
                    if st == 'empty':
                        return ('[空]', False, False)
                    if st == 'unknown':
                        return ('[未读取]', False, True)
                    return (str(item.get('name', '已占用')), True, False)
            return ('[未读取]', False, True)
        existing = self.session.slots[self.selected_slot - 1].sound
        return (existing.title, True, False) if existing else ('[空]', False, False)

    def _physical_succeeded(self) -> bool:
        ex = self.ctrl['get_audio_execute']()
        return self.ctrl['is_physical']() and bool(ex and ex.get('status') == 'completed' and ex.get('independent_readback') is True)

    def _succeeded(self) -> bool:
        return self._physical_succeeded() if self.ctrl['is_physical']() else (self.demo_installed_slot is not None)

    def refresh(self):
        physical = self.ctrl['is_physical']()
        slots = self.ctrl['get_camera_slots']() or []
        if physical and not self.user_selected:
            for item in slots:
                if item.get('status') == 'empty':
                    self.selected_slot = int(item['slot'])
                    break

        is_playing = self.session.playing_id == self.sound.id or self.session.preparing_id == self.sound.id
        self.preview_btn.setText('停止试听' if is_playing else '试听')

        in_flight = self._in_flight()
        succeeded = self._succeeded()
        if self.name_input is not None:
            self.name_input.setEnabled(not in_flight and not succeeded)

        trimmed = self.name_input.text().strip() if self.name_input is not None else ''
        name_err = camera_slot_name_error(trimmed) if self.can_rename else None
        if self.name_hint is not None:
            if name_err and trimmed:
                self.name_hint.setText(name_err)
                self.name_hint.setStyleSheet(f'color:{AMBER};font-size:10px;')
            else:
                preview_name = trimmed or default_camera_target_name(self.sound)
                self.name_hint.setText(f'相机槽位将显示：{preview_name}（支持中文 UTF-8，无需 .wav 后缀）')
                self.name_hint.setStyleSheet(f'color:{MUTED};font-size:10px;')

        self.refresh_slots_btn.setVisible(physical)
        self.refresh_slots_btn.setText('读取中…' if self.ctrl['audio_slots_busy']() else '刷新槽位')
        self.refresh_slots_btn.setEnabled(not self.ctrl['is_busy']() and not in_flight)

        slot_map = {int(item.get('slot', 0)): item for item in slots}
        for slot, btn in self.slot_buttons.items():
            if physical:
                row_item = slot_map.get(slot)
                slot_lbl = '[空]' if (row_item and row_item.get('status') == 'empty') else (str(row_item.get('name', '[未读取]')) if row_item else '[未读取]')
            else:
                s = self.session.slots[slot - 1].sound
                slot_lbl = s.title if s else '[空]'
            short = slot_lbl if len(slot_lbl) <= 9 else slot_lbl[:8] + '…'
            btn.setText(f'槽位 {slot}\n{short}')
            btn.setEnabled(not in_flight)
            selected = slot == self.selected_slot
            border = f'1.5px solid {ACCENT}' if selected else '1px solid #d9dfdc'
            bg = '#edf3f1' if selected else '#f8faf9'
            btn.setStyleSheet(f'text-align:left;padding:6px 8px;border-radius:8px;border:{border};background:{bg};font-size:11px;font-weight:{"600" if selected else "400"};color:{INK};')

        slot_lbl, occupied, unknown = self._slot_info()
        needs_overwrite = occupied or (physical and unknown)
        slots_known = bool(slots and any(item.get('status') != 'unknown' for item in slots))
        can_install = self.ctrl['can_install_audio']()

        err_text = self.prepare_error or self.ctrl['get_audio_error']()
        if in_flight:
            msg = self.ctrl['get_flow_message']() or '正在执行声音导入…'
            self.status_box.setStyleSheet('background:#edf3f1;border-radius:8px;')
            self.status_label.setText(msg)
            self.status_label.setStyleSheet(f'color:{INK};font-size:12px;')
        elif self._physical_succeeded():
            if not self._recorded_install:
                self._recorded_install = True
                rec_cb = self.ctrl.get('record_install')
                if rec_cb is not None:
                    rec_cb(self.sound)
            ex = self.ctrl['get_audio_execute']()
            target_s = ex.get('target_slot', self.selected_slot)
            fname = trimmed or default_camera_target_name(self.sound)
            msg = f'槽位 {target_s} 已写入「{fname}」并通过独立回读验证。'
            if ex.get('restart_notice'):
                msg += '\n' + ex['restart_notice']
            if ex.get('backup_cleanup_failed'):
                msg += f"\n{ex.get('cleanup_warning') or '注意：临时备份槽位清理未确认。'}"
            self.status_box.setStyleSheet('background:#eaf5f0;border-radius:8px;')
            self.status_label.setText(msg)
            self.status_label.setStyleSheet(f'color:{ACCENT};font-size:12px;font-weight:600;')
        elif self.demo_installed_slot is not None and not physical:
            display = trimmed or self.sound.title
            self.status_box.setStyleSheet('background:#eaf5f0;border-radius:8px;')
            self.status_label.setText(f'已演示安装「{display}」到槽位 {self.demo_installed_slot}。')
            self.status_label.setStyleSheet(f'color:{ACCENT};font-size:12px;font-weight:600;')
        elif err_text:
            self.status_box.setStyleSheet('background:#faf4ed;border-radius:8px;')
            self.status_label.setText(err_text)
            self.status_label.setStyleSheet(f'color:{AMBER};font-size:12px;')
        elif not can_install:
            self.status_box.setStyleSheet('background:#faf4ed;border-radius:8px;')
            self.status_label.setText('相机未连接或自定义快门声未解锁，当前无法导入。')
            self.status_label.setStyleSheet(f'color:{AMBER};font-size:12px;')
        elif physical and self.ctrl['audio_slots_busy']() and not slots_known:
            self.status_box.setStyleSheet('background:#f0f2f1;border-radius:8px;')
            self.status_label.setText('正在读取相机 10 个槽位，请稍候…')
            self.status_label.setStyleSheet(f'color:{MUTED};font-size:12px;')
        elif physical and not slots_known:
            self.status_box.setStyleSheet('background:#faf4ed;border-radius:8px;')
            self.status_label.setText(f'尚未读取相机槽位内容，点击下方按钮将直接写入槽位 {self.selected_slot}。')
            self.status_label.setStyleSheet(f'color:{AMBER};font-size:12px;')
        elif occupied:
            self.status_box.setStyleSheet('background:#faf4ed;border-radius:8px;')
            self.status_label.setText(f'槽位 {self.selected_slot} 当前已有「{slot_lbl}」，点击确认将直接覆盖原声音。')
            self.status_label.setStyleSheet(f'color:{AMBER};font-size:12px;')
        else:
            self.status_box.setStyleSheet('background:#edf3f1;border-radius:8px;')
            self.status_label.setText(f'槽位 {self.selected_slot} 当前空闲，可直接导入。')
            self.status_label.setStyleSheet(f'color:{ACCENT};font-size:12px;')

        self.cancel_btn.setVisible(not succeeded)
        self.cancel_btn.setEnabled(not in_flight)
        self.confirm_btn.setVisible(not succeeded)
        self.done_btn.setVisible(succeeded)
        self.confirm_btn.setText('确认覆盖并导入' if needs_overwrite else '确认导入')
        self.confirm_btn.setObjectName('destructive' if needs_overwrite else 'primary')
        self.confirm_btn.setStyle(self.confirm_btn.style())
        valid_name = (not self.can_rename) or (bool(trimmed) and name_err is None)
        self.confirm_btn.setEnabled(can_install and not self.ctrl['is_busy']() and not in_flight and valid_name)

    def _perform_install(self):
        self.session.stop_preview()
        self.demo_installed_slot = None
        self.prepare_error = ''
        if self.ctrl['is_physical']():
            try:
                target_name = validated_camera_target_name(self.name_input.text()) if self.can_rename else None
                self.ctrl['start_import'](self.sound, self.selected_slot, target_name)
                self.refresh()
            except AudioMarketError as exc:
                self.prepare_error = str(exc)
                self.refresh()
        else:
            existing = self.session.slots[self.selected_slot - 1].sound
            expected_id = existing.id if existing else None
            trimmed = self.name_input.text().strip() if self.name_input is not None else ''
            display = trimmed or self.sound.title
            demo_sound = MarketSound(
                id=self.sound.id,
                title=display,
                subtitle=self.sound.subtitle,
                author=self.sound.author,
                duration_ms=self.sound.duration_ms,
                tags=list(self.sound.tags),
                source_kind=self.sound.source_kind,
                file_path=self.sound.file_path,
                package_id=self.sound.package_id,
                sound_id=self.sound.sound_id,
            )
            if self.session.install_demo(demo_sound, self.selected_slot, replacing=expected_id):
                self.demo_installed_slot = self.selected_slot
            self.refresh()

    def done(self, result):
        self.session.stop_preview()
        super().done(result)


class ShutterSoundMarketWidget(QWidget):
    """Main shutter sound market page integrated into Windows Powerful6700 shell."""

    def __init__(self, session: AudioMarketSession, controller, parent=None):
        super().__init__(parent)
        self.session = session
        self.ctrl = controller
        self.install_dialog: ShutterSoundInstallDialog | None = None
        self._tab_buttons: dict[str, QPushButton] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.status_bar = QFrame()
        self.status_bar.setObjectName('steps')
        self.status_card = QVBoxLayout(self.status_bar)
        self.status_card.setContentsMargins(28, 8, 28, 10)
        self.status_card.setSpacing(6)
        self.status_top = row(self.status_card, 10)
        self.status_reason = label('', 'amber')
        self.status_card.addWidget(self.status_reason)
        outer.addWidget(self.status_bar)
        line(outer)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(28, 18, 28, 14)
        body_layout.setSpacing(10)
        outer.addWidget(body, 1)

        head = row(body_layout, 10)
        head.addWidget(label('快门声市场', 'title', False))
        head.addStretch()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText('搜索声音名称、作者或关键词')
        self.search_input.setMaximumWidth(300)
        self.search_input.setFixedHeight(34)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setStyleSheet('QLineEdit { background:white; border:1px solid #d8dedc; border-radius:8px; padding:0 10px; font-size:12px; }')
        self.search_input.textChanged.connect(self._on_query_changed)
        head.addWidget(self.search_input, 1)
        self.upload_btn = button(head, '上传分享', lambda: self._open_upload(None), 'toolbarSecondary')
        self.upload_btn.setFixedHeight(34)
        self.upload_btn.setIcon(symbol_icon('upload', 14, ACCENT, 4))
        self.upload_btn.setIconSize(QSize(18, 14))
        self.upload_btn.setToolTip('将「我的音频」中的快门声上传分享到社区市场')
        self.import_btn = button(head, '导入音频', self._on_import_clicked, 'toolbarPrimary')
        self.import_btn.setFixedHeight(34)
        self.import_btn.setIcon(symbol_icon('download', 14, 'white', 4))
        self.import_btn.setIconSize(QSize(18, 14))
        self.import_btn.setToolTip('支持 WAV、MP3、M4A、AAC、AIFF、FLAC 和 WMA，导入时可试听并裁剪 10 毫秒～2 秒片段。')

        tabs = row(body_layout, 8)
        for cat in ('全部声音', '社区分享', '收藏', '我的音频'):
            b = button(tabs, cat, lambda c=cat: self._select_category(c), 'navTab')
            b.setCheckable(True)
            b.setFixedHeight(30)
            self._tab_buttons[cat] = b
        tabs.addStretch()
        self.sort_combo = QComboBox()
        self.sort_combo.setObjectName('marketSortCombo')
        self.sort_combo.setFixedHeight(28)
        self.sort_combo.setMinimumWidth(96)
        self.sort_combo.addItem('安装最多', 'popular')
        self.sort_combo.addItem('收藏最多', 'favorites')
        self.sort_combo.addItem('最新发布', 'recent')
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        tabs.addWidget(self.sort_combo)
        self.count_label = label('0 个声音', 'small', False)
        tabs.addWidget(self.count_label)
        self.refresh_cat_btn = button(tabs, '刷新目录', self.ctrl['refresh_catalog'], 'toolbarSubtle')
        self.refresh_cat_btn.setFixedHeight(28)

        self.notice_label = label('', 'small')
        self.notice_label.hide()
        body_layout.addWidget(self.notice_label)

        self.grid_scroll = QScrollArea()
        self.grid_scroll.setWidgetResizable(True)
        self.grid_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.grid_container = QWidget()
        self.grid_layout = QGridLayout(self.grid_container)
        self.grid_layout.setContentsMargins(0, 4, 0, 12)
        self.grid_layout.setSpacing(10)
        self.grid_layout.setColumnStretch(0, 1)
        self.grid_layout.setColumnStretch(1, 1)
        self.grid_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.grid_scroll.setWidget(self.grid_container)
        body_layout.addWidget(self.grid_scroll, 1)

        self.banner_label = label('', 'muted')
        body_layout.addWidget(self.banner_label)

        self.session.changed.connect(self.refresh)
        self.refresh()

    def _on_query_changed(self, text: str):
        self.session.query = text
        self._refresh_cards()

    def _select_category(self, category: str):
        self.session.category = category
        self.refresh()

    def _on_sort_changed(self, _index: int):
        sort_value = str(self.sort_combo.currentData() or 'popular')
        if self.session.sort_order != sort_value:
            self.session.sort_order = sort_value
            self.refresh()
            refresh_cb = self.ctrl.get('refresh_community')
            if refresh_cb is not None:
                refresh_cb()

    def _open_upload(self, sound: MarketSound | None):
        dlg = CommunityUploadDialog(
            self.session,
            self.ctrl,
            initial_sound_id=sound.id if sound else None,
            on_import_local=self._on_import_clicked,
            parent=self.window(),
        )
        dlg.exec()

    def _open_withdraw(self, sound: MarketSound):
        answer = QMessageBox.question(
            self,
            '从社区市场撤回？',
            f'「{sound.title}」将从社区快门声市场下架并删除云端音频，本地「我的音频」不受影响。',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Yes:
            cb = self.ctrl.get('delete_community')
            if cb is not None:
                cb(sound)

    def _on_import_clicked(self):
        filt = '音频文件 (*.wav *.mp3 *.m4a *.aac *.aiff *.aif *.flac *.wma);;所有文件 (*.*)'
        path_str, _ = QFileDialog.getOpenFileName(self, '选择快门声音频', '', filt)
        if not path_str:
            return
        self.import_file(Path(path_str))

    def import_file(self, path: Path) -> MarketSound | None:
        try:
            res = self.session.import_local(path)
            if isinstance(res, AudioTrimRequest):
                dlg = AudioTrimDialog(self.session, res, self.window())
                if dlg.exec():
                    return dlg.saved_sound
                return None
            return res
        except AudioMarketError as exc:
            self.session.error = str(exc)
            self.session.message = ''
            self.refresh()
            return None

    def _open_trim(self, sound: MarketSound):
        try:
            req = self.session.create_trim_request_for_sound(sound)
        except AudioMarketError as exc:
            self.session.error = str(exc)
            self.session.message = ''
            self.refresh()
            return
        dlg = AudioTrimDialog(self.session, req, self.window())
        dlg.exec()

    def _open_rename(self, sound: MarketSound):
        dlg = RenameAudioDialog(self.session, sound, self.window())
        dlg.exec()

    def _open_delete(self, sound: MarketSound):
        answer = QMessageBox.question(
            self,
            '删除本地音频？',
            f'「{sound.title}」将从「我的音频」移除。',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Yes:
            try:
                self.session.trash_personal_sound(sound)
            except AudioMarketError as exc:
                self.session.error = str(exc)
                self.refresh()

    def _open_install(self, sound: MarketSound):
        self.ctrl['reset_import_flow']()
        dlg = ShutterSoundInstallDialog(self.session, sound, self.ctrl, self.window())
        self.install_dialog = dlg
        try:
            dlg.exec()
        finally:
            self.install_dialog = None

    def notify_install_state(self):
        if self.install_dialog is not None and self.install_dialog.isVisible():
            self.install_dialog.refresh()

    @staticmethod
    def _clear_layout(layout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
            elif item.layout():
                ShutterSoundMarketWidget._clear_layout(item.layout())

    def _status_badge(self, text: str, fg: str, bg: str) -> QLabel:
        w = label(text, 'small', False)
        w.setStyleSheet(f'font-size:11px;font-weight:600;color:{fg};background:{bg};padding:4px 10px;border-radius:11px;')
        return w

    def _refresh_status_panel(self):
        self._clear_layout(self.status_top)
        physical = self.ctrl['is_physical']()
        connected = self.ctrl['is_camera_connected']()
        sound_state = self.ctrl['electronic_sound_state']()
        custom_state = self.ctrl['custom_sound_state']()
        sound_ok = sound_state == 'enabled'
        custom_ok = custom_state == 'enabled'
        custom_update = bool(self.ctrl.get('custom_sound_update_available', lambda: False)())
        custom_in_place = bool(self.ctrl.get('custom_sound_in_place_update', lambda: False)())
        state_map = {'enabled': '已解锁', 'disabled': '未解锁', 'partial': '部分解锁', 'error': '校验失败'}
        custom_map = {'enabled': '已解锁', 'disabled': '未安装', 'partial': '部分改动', 'error': '校验失败'}

        self.status_top.addWidget(self._status_badge('连接状态：已连接' if connected else '连接状态：未连接', ACCENT if connected else MUTED, '#e8f3ef' if connected else '#f0f2f1'))
        if connected:
            self.status_top.addWidget(self._status_badge('电子快门声音：' + state_map.get(sound_state, '未读取'), ACCENT if sound_ok else AMBER, '#e8f3ef' if sound_ok else '#faf4ed'))
            if custom_ok and custom_update:
                self.status_top.addWidget(self._status_badge('自定义快门声：可升级 2 秒', AMBER, '#faf4ed'))
            else:
                self.status_top.addWidget(self._status_badge('自定义快门声：' + custom_map.get(custom_state, '未读取'), ACCENT if custom_ok else (MUTED if custom_state == 'disabled' else AMBER), '#e8f3ef' if custom_ok else '#faf4ed'))
        else:
            self.status_top.addWidget(label('功能状态：连接后检查 · 未连接时仅支持试听、收藏和本地音频导入', 'small'))
        self.status_top.addStretch()

        if physical and connected:
            disc = button(self.status_top, '断开相机', self.ctrl['disconnect'], 'toolbarSecondary', not self.ctrl['is_busy']())
            disc.setObjectName('marketDisconnectButton')
            disc.setFixedHeight(30)
        if not connected:
            btn = button(self.status_top, '连接相机' if physical else '演示连接', self.ctrl['on_connect'], 'toolbarPrimary', not self.ctrl['is_busy']())
            btn.setObjectName('marketConnectButton')
            btn.setFixedHeight(30)
        elif not sound_ok or not custom_ok:
            if sound_ok and self.ctrl.get('custom_sound_recoverable', lambda: False)():
                rec_btn = button(self.status_top, '无损恢复（保留音频）', self.ctrl['recover_custom_sound'], 'toolbarPrimary', not self.ctrl['is_busy']())
                rec_btn.setObjectName('marketRecoverCustomSoundButton')
                rec_btn.setFixedHeight(30)
                go_btn = button(self.status_top, '去功能管理', self.ctrl['on_go_features'], 'toolbarSecondary', not self.ctrl['is_busy']())
                go_btn.setFixedHeight(30)
            else:
                go_btn = button(self.status_top, '去功能管理', self.ctrl['on_go_features'], 'toolbarPrimary', not self.ctrl['is_busy']())
                go_btn.setFixedHeight(30)
        elif custom_update:
            up_btn = button(self.status_top, '升级至 2 秒固件', self.ctrl['on_go_features'], 'toolbarPrimary', not self.ctrl['is_busy']())
            up_btn.setObjectName('marketUpgradeCustomSoundButton')
            up_btn.setFixedHeight(30)
        else:
            feat_btn = button(self.status_top, '功能管理', self.ctrl['on_go_features'], 'toolbarSecondary', not self.ctrl['is_busy']())
            feat_btn.setFixedHeight(30)

        cleanup = self.ctrl['camera_disconnect_result']() if physical and not connected else None
        if cleanup:
            warning = cleanup.get('cleanup_warning')
            confirmed = cleanup.get('cleanup_status') == 'msc-observed' and not warning
            self.status_reason.setText('已断开相机 · MSC 已恢复' if confirmed
                                       else warning or '相机断开后尚未确认 MSC 已恢复。')
            self.status_reason.show()
        elif connected and (not sound_ok or not custom_ok):
            if not sound_ok:
                self.status_reason.setText('当前相机尚未解锁「电子快门声音」；请先在「功能管理」解锁电子快门声音。')
            else:
                self.status_reason.setText(self.ctrl['custom_sound_reason']() or '当前相机未检测到十槽自定义快门声固件，暂不可写入声音槽位。')
            self.status_reason.show()
        elif connected and sound_ok and custom_ok and custom_update:
            self.status_reason.setText(
                '当前相机为旧版自定义快门声固件（最长 350 毫秒）；点击「升级至 2 秒固件」前往「功能管理」点「更新 自定义快门声」，可原位无损升级（完整保留全部 10 槽音频）。'
                if custom_in_place
                else '当前相机为较早版本的自定义快门声固件（最长 350 毫秒）；前往「功能管理」可升级至最新 2 秒变长版本。'
            )
            self.status_reason.show()
        else:
            self.status_reason.hide()

    def _refresh_cards(self):
        self._clear_layout(self.grid_layout)
        sounds = self.session.filtered_sounds()
        self.count_label.setText(f'{len(sounds)} 个声音')
        can_install = self.ctrl['can_install_audio']() and not self.ctrl['is_busy']()
        install_tip = self.ctrl['install_disabled_reason']()

        if not sounds:
            empty = QWidget()
            empty.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            v = QVBoxLayout(empty)
            v.setContentsMargins(32, 64, 32, 64)
            v.setSpacing(10)
            v.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
            query_text = self.session.query.strip()
            if query_text:
                icon_kind = 'search'
                title_text = '没有找到匹配的声音'
                desc_text = '试试其他名称或作者关键词，也可以清空搜索查看全部声音。'
            elif self.session.category == '收藏':
                icon_kind = 'bookmark'
                title_text = '还没有收藏'
                desc_text = '点击声音卡片右上角的收藏按钮，即可将喜欢的快门声收藏到这里。'
            elif self.session.category == '我的音频':
                icon_kind = 'waveform'
                title_text = '还没有本地音频'
                desc_text = '点击右上角「导入音频」导入 WAV、MP3、M4A 等音频，支持试听并裁剪 10 毫秒～2 秒片段。'
            else:
                icon_kind = 'waveform'
                title_text = '这里还没有音频'
                desc_text = '支持导入 WAV、MP3、M4A 等音频，或到「全部声音」中试听。'
            icon_w = Symbol(icon_kind, 38, MUTED, True)
            v.addWidget(icon_w, 0, Qt.AlignmentFlag.AlignHCenter)
            t_lbl = label(title_text, 'heading', False)
            t_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.addWidget(t_lbl, 0, Qt.AlignmentFlag.AlignHCenter)
            d_lbl = label(desc_text, 'muted', True)
            d_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            d_lbl.setMinimumWidth(380)
            d_lbl.setMaximumWidth(520)
            d_lbl.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.MinimumExpanding)
            v.addWidget(d_lbl, 0, Qt.AlignmentFlag.AlignHCenter)
            self.grid_layout.addWidget(empty, 0, 0, 1, 2)
            return

        for idx, sound in enumerate(sounds):
            card = QFrame()
            card.setObjectName('soundCard')
            selected = self.session.selected_sound_id == sound.id
            card.setStyleSheet(f'QFrame#soundCard {{ background:white; border:1px solid {ACCENT if selected else "#e6e9e8"}; border-radius:11px; }}')
            cv = QVBoxLayout(card)
            cv.setContentsMargins(0, 0, 0, 0)
            cv.setSpacing(0)

            shared_match = self.session.find_duplicate_community_sound(sound) if (sound.personal and not sound.is_official) else None
            summary = sound.subtitle or ' · '.join(sound.tags) or '24000 Hz · 16 位单声道'

            # Zone 1: Main Body (Play | Title + Badge + Subtitle | Large Favorite + Large Install)
            body_w = QWidget()
            top = QHBoxLayout(body_w)
            top.setContentsMargins(12, 11, 12, 11)
            top.setSpacing(10)

            active = self.session.playing_id == sound.id or self.session.preparing_id == sound.id
            play_btn = button(top, '', lambda s=sound: self.ctrl['preview_sound'](s), 'compactPrimary' if active else 'compactSecondary')
            play_btn.setFixedSize(36, 36)
            play_btn.setIcon(symbol_icon('stop_fill' if active else 'play_fill', 13, 'white' if active else ACCENT))
            play_btn.setIconSize(QSize(13, 13))
            attach_tooltip(play_btn, '停止试听' if active else '试听')

            info = column(top, 3, 1)
            title_row = row(info, 5)
            tl = label(sound.title, 'body', False)
            tl.setStyleSheet('font-size:13px;font-weight:600;')
            tl.setToolTip(sound.title)
            title_row.addWidget(tl)
            if sound.is_official:
                off = label('官方', 'small', False)
                off.setStyleSheet(f'font-size:9px;font-weight:600;color:{ACCENT};background:#e4f2ed;padding:1px 6px;border-radius:8px;')
                title_row.addWidget(off)
            elif sound.is_community and sound.owned:
                mine = label('我上传的', 'small', False)
                mine.setStyleSheet(f'font-size:9px;font-weight:600;color:{ACCENT};background:#e8f3ef;padding:1px 6px;border-radius:8px;')
                title_row.addWidget(mine)
            elif shared_match is not None:
                shared = label('已分享', 'small', False)
                shared.setStyleSheet(f'font-size:9px;font-weight:600;color:{ACCENT};background:#e8f3ef;padding:1px 6px;border-radius:8px;')
                title_row.addWidget(shared)
            title_row.addStretch()

            sum_lbl = label(summary, 'small', False)
            sum_lbl.setStyleSheet(f'font-size:11px;color:{MUTED};')
            sum_lbl.setToolTip(summary)
            info.addWidget(sum_lbl)

            fav = sound.id in self.session.favorites
            fav_btn = button(top, '', lambda s=sound: self.session.toggle_favorite(s, sync_cb=self.ctrl.get('sync_favorite')), 'iconButton')
            fav_btn.setFixedSize(32, 32)
            fav_btn.setStyleSheet(
                f'QPushButton {{ background:{"#e6f2ee" if fav else "#f3f5f4"}; border:0; border-radius:8px; padding:0; }}'
                f'QPushButton:hover {{ background:#ddece7; }}'
            )
            fav_btn.setIcon(symbol_icon('bookmark.fill' if fav else 'bookmark', 14, ACCENT if fav else MUTED))
            fav_btn.setIconSize(QSize(14, 14))
            attach_tooltip(fav_btn, '取消收藏' if fav else '收藏')

            inst_btn = button(top, '安装', lambda s=sound: self._open_install(s), 'compactSecondary', can_install)
            inst_btn.setFixedHeight(32)
            inst_btn.setIcon(symbol_icon('download', 12, ACCENT if can_install else '#a0aba7', 4))
            inst_btn.setIconSize(QSize(16, 12))
            inst_btn.setStyleSheet(
                f'QPushButton {{ background:#eaf3f0; color:{ACCENT}; border:1px solid #c6dcd5; border-radius:8px; padding:0 11px; font-size:12px; font-weight:600; }}'
                f'QPushButton:hover {{ background:{ACCENT}; color:white; border-color:{ACCENT}; }}'
                f'QPushButton:disabled {{ background:#f2f4f3; color:#a0aba7; border:1px solid #e6eae8; }}'
            )
            attach_tooltip(inst_btn, install_tip)
            cv.addWidget(body_w)

            # Hairline Divider
            sep = QFrame()
            sep.setFixedHeight(1)
            sep.setStyleSheet('background:#eef1f0;border:0;')
            cv.addWidget(sep)

            # Zone 2: Footer Strip (Duration + Source + Stats | Compact Secondary Management Icons)
            footer_w = QFrame()
            footer_w.setFixedHeight(34)
            footer_w.setStyleSheet('background:#fafbfb;border-bottom-left-radius:10px;border-bottom-right-radius:10px;')
            bot = QHBoxLayout(footer_w)
            bot.setContentsMargins(12, 0, 12, 0)
            bot.setSpacing(6)

            meta_parts = [f'{sound.duration_ms} 毫秒']
            if sound.is_community or sound.is_official:
                meta_parts.append(sound.author)
            elif sound.personal:
                meta_parts.append('社区同步' if shared_match is not None else '仅本机')
            counts = self.session.counts_for(sound)
            if counts is not None:
                meta_parts.append(f'安装 {counts[0]}')
                meta_parts.append(f'收藏 {counts[1]}')
            meta_lbl = label(' · '.join(meta_parts), 'small', False)
            meta_lbl.setStyleSheet(f'font-size:11px;color:{MUTED};')
            if counts is not None:
                meta_lbl.setToolTip(f'已安装 {counts[0]} 次 · 已收藏 {counts[1]} 次')
            bot.addWidget(meta_lbl, 1)

            def _small_mgmt_btn(icon_kind, tip, callback, *, accent=False):
                b = button(bot, '', callback, 'iconButton')
                b.setFixedSize(24, 24)
                b.setStyleSheet(
                    f'QPushButton {{ background:{"#eaf3f0" if accent else "#f1f3f2"}; border:0; border-radius:6px; padding:0; }}'
                    f'QPushButton:hover {{ background:#e2ede9; }}'
                )
                b.setIcon(symbol_icon(icon_kind, 11, ACCENT if accent else MUTED))
                b.setIconSize(QSize(11, 11))
                attach_tooltip(b, tip)
                return b

            if sound.personal and not sound.is_official:
                if shared_match is None:
                    _small_mgmt_btn('upload', '上传分享到社区市场', lambda s=sound: self._open_upload(s), accent=True)
                _small_mgmt_btn('scissors', '裁剪音频片段（最长 2 秒）', lambda s=sound: self._open_trim(s))
                _small_mgmt_btn('pencil', '重命名', lambda s=sound: self._open_rename(s))
                _small_mgmt_btn('trash', '删除本地音频', lambda s=sound: self._open_delete(s))
            elif sound.is_community and sound.owned and not sound.is_official:
                _small_mgmt_btn('trash', '从社区市场撤回', lambda s=sound: self._open_withdraw(s))

            cv.addWidget(footer_w)
            self.grid_layout.addWidget(card, idx // 2, idx % 2)

    def refresh(self):
        for cat, btn in self._tab_buttons.items():
            btn.setChecked(self.session.category == cat)
        self.sort_combo.setVisible(self.session.category in ('全部声音', '社区分享'))
        self.refresh_cat_btn.setEnabled(not self.session.loading_catalog)
        if self.session.community_notice:
            self.notice_label.setText(self.session.community_notice)
            self.notice_label.show()
        else:
            self.notice_label.hide()
        self._refresh_status_panel()
        self._refresh_cards()
        if self.session.error:
            self.banner_label.setText(self.session.error)
            self.banner_label.setStyleSheet(f'color:{AMBER};font-size:12px;')
            self.banner_label.show()
        elif self.session.message:
            self.banner_label.setText(self.session.message)
            self.banner_label.setStyleSheet(f'color:{ACCENT};font-size:12px;')
            self.banner_label.show()
        else:
            self.banner_label.hide()


class CommunityUploadDialog(QDialog):
    """Upload a local personal shutter sound to the community marketplace."""

    LICENSES = ('CC0-1.0', 'CC-BY-4.0', 'CC-BY-SA-4.0', 'MIT', 'Apache-2.0')

    def __init__(self, session: AudioMarketSession, controller, *, initial_sound_id=None, on_import_local=None, parent=None):
        super().__init__(parent)
        self.session = session
        self.ctrl = controller
        self._on_import_local = on_import_local
        self._uploading = False
        self.setWindowTitle('上传自定义快门声')
        self.setModal(True)
        self.setFixedWidth(520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)

        layout.addWidget(label('上传自定义快门声', 'title'))
        layout.addWidget(label('将已裁剪的 24000 Hz / 16 位单声道快门声分享到社区市场。无需账号，本机会自动保存撤回凭证。', 'muted'))

        self.sound_combo = QComboBox()
        self.title_input = QLineEdit()
        self.title_hint = label('', 'small')
        self.desc_input = QLineEdit()
        self.author_input = QLineEdit()
        self.tags_input = QLineEdit()
        self.license_combo = QComboBox()
        self.agree_check = CheckBox('我确认该音频不包含侵权或违规内容，同意按所选协议公开分享给所有用户')
        self.duplicate_notice = label('', 'amber')
        self.duplicate_notice.setStyleSheet(f'color:{AMBER};background:#faf4ed;border-radius:8px;padding:8px 10px;font-size:11px;')
        self.duplicate_notice.hide()
        self.error_label = label('', 'amber')
        self.error_label.hide()

        if not self.session.personal_sounds:
            layout.addWidget(label('「我的音频」中还没有可上传的本地快门声。请先导入并裁剪音频后再分享。', 'muted'))
            actions = row(layout, 10)
            button(actions, '取消', self.reject, 'secondary')
            actions.addStretch()
            button(actions, '先导入本地音频', self._trigger_import, 'primary')
            return

        pick_row = row(layout, 8)
        pick_row.addWidget(label('选择音频', 'heading', False))
        for sound in self.session.personal_sounds:
            self.sound_combo.addItem(f'{sound.title}（{sound.duration_ms} 毫秒）', sound.id)
        if initial_sound_id:
            idx = self.sound_combo.findData(initial_sound_id)
            if idx >= 0:
                self.sound_combo.setCurrentIndex(idx)
        self.sound_combo.currentIndexChanged.connect(self._on_sound_changed)
        pick_row.addWidget(self.sound_combo, 1)
        self.preview_btn = button(pick_row, '试听', self._preview_selected, 'compactSecondary')
        layout.addWidget(self.duplicate_notice)

        title_row = row(layout, 8)
        title_row.addWidget(label('声音名称', 'heading', False))
        self.title_input.setPlaceholderText('必填，1～60 字（同时作为默认相机槽位名）')
        self.title_input.textChanged.connect(lambda _: self._validate())
        title_row.addWidget(self.title_input, 1)
        layout.addWidget(self.title_hint)

        desc_row = row(layout, 8)
        desc_row.addWidget(label('简介', 'heading', False))
        self.desc_input.setPlaceholderText('选填，简单描述声音特点（最多 200 字）')
        desc_row.addWidget(self.desc_input, 1)

        author_row = row(layout, 8)
        author_row.addWidget(label('作者昵称', 'heading', False))
        self.author_input.setPlaceholderText('选填，留空显示为「匿名」')
        author_row.addWidget(self.author_input, 1)

        tags_row = row(layout, 8)
        tags_row.addWidget(label('标签', 'heading', False))
        self.tags_input.setPlaceholderText('选填，逗号分隔，如：机械, 复古, 清脆（最多 5 个）')
        self.tags_input.textChanged.connect(lambda _: self._validate())
        tags_row.addWidget(self.tags_input, 1)

        lic_row = row(layout, 8)
        lic_row.addWidget(label('共享协议', 'heading', False))
        for lic in self.LICENSES:
            self.license_combo.addItem(lic, lic)
        lic_row.addWidget(self.license_combo)
        lic_row.addStretch()

        self.agree_check.stateChanged.connect(lambda _: self._validate())
        layout.addWidget(self.agree_check)
        layout.addWidget(self.error_label)

        footer = row(layout, 10)
        self.cancel_btn = button(footer, '取消', self.reject, 'secondary')
        footer.addStretch()
        self.submit_btn = button(footer, '发布到市场', self._submit, 'primary')

        self._on_sound_changed()
        self._validate()

    def _trigger_import(self):
        self.reject()
        if self._on_import_local is not None:
            self._on_import_local()

    def _current_sound(self) -> MarketSound | None:
        sid = self.sound_combo.currentData()
        for sound in self.session.personal_sounds:
            if sound.id == sid:
                return sound
        return self.session.personal_sounds[0] if self.session.personal_sounds else None

    def _on_sound_changed(self):
        sound = self._current_sound()
        if sound is not None:
            self.title_input.setText(sound.title)
        self._validate()

    def _preview_selected(self):
        sound = self._current_sound()
        if sound is not None:
            self.ctrl['preview_sound'](sound)

    def _parsed_tags(self) -> list[str]:
        raw = self.tags_input.text().replace('，', ',').replace('、', ',')
        seen = set()
        out = []
        for part in raw.split(','):
            clean = part.strip()
            if clean and clean.lower() not in seen:
                seen.add(clean.lower())
                out.append(clean)
        return out

    def _validate(self):
        sound = self._current_sound()
        duplicate = self.session.find_duplicate_community_sound(sound) if sound is not None else None
        if duplicate is not None:
            self.duplicate_notice.setText(f'市场中已存在完全相同的快门声「{duplicate.title}」，请勿重复上传。')
            self.duplicate_notice.show()
        else:
            self.duplicate_notice.hide()
        trimmed = self.title_input.text().strip()
        err = None
        if trimmed:
            if len(trimmed) > 60:
                err = '名称不能超过 60 个字符。'
            else:
                err = camera_slot_name_error(trimmed)
        tags = self._parsed_tags()
        if err:
            self.title_hint.setText(err)
            self.title_hint.setStyleSheet(f'color:{AMBER};font-size:10px;')
        elif len(tags) > 5:
            self.title_hint.setText('最多填写 5 个标签。')
            self.title_hint.setStyleSheet(f'color:{AMBER};font-size:10px;')
        else:
            self.title_hint.setText('')
        ok = (
            not self._uploading
            and sound is not None
            and duplicate is None
            and bool(trimmed)
            and err is None
            and len(tags) <= 5
            and self.agree_check.isChecked()
        )
        self.submit_btn.setEnabled(ok)

    def _submit(self):
        sound = self._current_sound()
        upload_cb = self.ctrl.get('upload_community')
        if sound is None or upload_cb is None or self._uploading:
            return
        self._uploading = True
        self.error_label.hide()
        self.submit_btn.setText('正在上传…')
        self.submit_btn.setEnabled(False)
        self.cancel_btn.setEnabled(False)

        def on_done(ok: bool, err: str):
            self._uploading = False
            self.cancel_btn.setEnabled(True)
            self.submit_btn.setText('发布到市场')
            if ok:
                self.session.category = '社区分享'
                self.session.changed.emit()
                self.accept()
            else:
                self.error_label.setText(err or '上传失败，请稍后重试。')
                self.error_label.show()
                self._validate()

        upload_cb(
            sound=sound,
            title=self.title_input.text().strip(),
            description=self.desc_input.text().strip(),
            author=self.author_input.text().strip(),
            tags=self._parsed_tags(),
            license=str(self.license_combo.currentData() or 'CC0-1.0'),
            callback=on_done,
        )

    def done(self, result):
        self.session.stop_preview()
        super().done(result)
