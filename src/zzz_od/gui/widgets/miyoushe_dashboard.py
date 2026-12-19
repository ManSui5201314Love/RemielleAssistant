"""主页游戏档案与米游社详情；只呈现服务验证过的只读快照。"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QSizePolicy,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    ComboBox,
    FluentIcon,
    ProgressBar,
    PushButton,
    SubtitleLabel,
    TableWidget,
    TitleLabel,
    TransparentPushButton,
)

from zzz_od.gui.services.miyoushe_controller import MiyousheController
from zzz_od.gui.widgets.miyoushe_images import MiyoushePicture
from zzz_od.gui.widgets.remielle_card import RemielleCard
from zzz_od.gui.widgets.remielle_theme import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    apply_text_style,
    tone_colors,
)
from zzz_od.miyoushe.item_images import weapon_images
from zzz_od.miyoushe.record_models import GACHA_POOLS, gacha_item_type

ELEMENTS = {200: '物理', 201: '火', 202: '冰', 203: '电', 204: '风', 205: '以太', 300: '流明'}
SPECIALTIES = {1: '强攻', 2: '击破', 3: '异常', 4: '支援', 5: '防护', 6: '命破', 7: '锋御'}


def plain_label(label: BodyLabel | CaptionLabel | SubtitleLabel | TitleLabel) -> None:
    """账号名、代理人名和错误文本均不作为富文本解释。"""
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)


class MiyousheGallery(QWidget):
    """图片与文字直接排在页面上，按宽度换行，不再加一层卡片。"""

    def __init__(self, parent: QWidget | None = None, *, limit: int = 6, tile_size: int = 88,
                 summary: bool = False) -> None:
        super().__init__(parent)
        self.limit: int = limit
        self.tile_size: int = tile_size
        self._summary = summary
        self.tiles: list[QWidget] = []
        self._signature: tuple = ()
        self._beside: bool = False
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(12)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

    def set_items(self, items: list[dict], *, beside: bool = False) -> None:
        rows = items[:self.limit]
        signature = (beside, tuple((row.get('id'), row.get('name'), row.get('level'), row.get('rarity'),
                           row.get('icon_url'), row.get('time'), row.get('interval'), row.get('item_type')) for row in rows))
        if signature == self._signature:
            for tile, row in zip(self.tiles, rows, strict=True):
                tile.picture.set_source(row.get('icon_url', ''), row['name'])
            return
        self._signature = signature
        self._beside = beside
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop if beside else
                               Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.grid.setColumnStretch(0, int(beside))
        for tile in self.tiles:
            self.grid.removeWidget(tile)
            tile.hide()
            tile.deleteLater()
        self.tiles.clear()
        for row in rows:
            tile = QWidget(self)
            if beside:
                tile.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            else:
                tile.setFixedWidth(self.tile_size)
            outer = QHBoxLayout(tile) if beside else QVBoxLayout(tile)
            outer.setContentsMargins(0, 0, 0, 0)
            outer.setSpacing(18 if beside else 4)
            column = QVBoxLayout() if beside else outer
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(4)
            tile.picture = MiyoushePicture(tile, size=QSize(self.tile_size, self.tile_size))
            tile.picture.set_source(row.get('icon_url', ''), row['name'])
            outer.addWidget(tile.picture, 0, Qt.AlignmentFlag.AlignTop)
            if beside:
                outer.addLayout(column, 1)
            name = BodyLabel(row['name'], tile) if beside else CaptionLabel(row['name'], tile)
            name.setTextFormat(Qt.TextFormat.PlainText)
            name.setToolTip(row['name'])
            if beside:
                name.setWordWrap(True)
                apply_text_style(name)
                font = name.font()
                font.setBold(True)
                name.setFont(font)
            else:
                name.setText(name.fontMetrics().elidedText(row['name'], Qt.TextElideMode.ElideRight, self.tile_size))
                name.setAlignment(Qt.AlignmentFlag.AlignCenter)
            column.addWidget(name)
            detail = (f'Lv.{row["level"]} · {row.get("rarity", "未知")}' if 'level' in row
                      else f'{row.get("item_type", "未知")} · {row.get("rarity", "未知")} 级')
            caption = CaptionLabel(detail, tile)
            if not beside:
                caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
            caption.setTextColor(LIGHT_PALETTE.muted, DARK_PALETTE.muted)
            column.addWidget(caption)
            if 'pool' in row:
                date = CaptionLabel(row.get('time', '')[:19].replace('T', ' ') if beside else
                                    row.get('time', '')[:10], tile)
                date.setToolTip(row.get('time', '').replace('T', ' '))
                column.addWidget(date)
                label_type = SubtitleLabel if beside and 'interval' in row else CaptionLabel
                interval = label_type(f'{row["interval"]} 抽' if 'interval' in row else '抽数未知', tile)
                if 'interval' not in row:
                    interval.setTextColor(LIGHT_PALETTE.muted, DARK_PALETTE.muted)
                if not beside:
                    date.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    interval.setAlignment(Qt.AlignmentFlag.AlignCenter)
                interval.setToolTip('与同一频道上一次 S 级之间的抽数，包含本次；上一次不在可见记录中时不推算。')
                column.addWidget(interval)
            if beside:
                column.addStretch()
            self.tiles.append(tile)
        self._reflow()
        self.setVisible(bool(rows))

    def _reflow(self) -> None:
        if self._beside:
            columns = 2 if self._summary and self.width() >= 556 else 1
            self.grid.setColumnStretch(1, int(columns == 2))
        else:
            columns = max(1, min(self.limit, (self.width() + 12) // (self.tile_size + 12)))
        for index, tile in enumerate(self.tiles):
            self.grid.addWidget(tile, index // columns, index % columns)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._reflow()


def illustrated_gacha(sections: dict, *, s_only: bool = False) -> list[dict]:
    """图片按物品 ID 关联；抽数仅在同一频道两个可见 S 级之间计算。"""
    images = {(kind, item.get('id')): item.get('icon_url', '') for key, kind in
              (('agents', '代理人'), ('bangboos', '邦布'))
              for item in sections.get(key, {}).get('data', []) if sections.get(key, {}).get('ok')}
    images.update((('音擎', identity), url) for identity, url in weapon_images().items())
    pools = sections.get('gacha', {}).get('data', {}).get('pools', {})
    records: dict[str, dict] = {}
    for pool, outcome in pools.items():
        if not outcome.get('ok'):
            continue
        # 接口按最近到最早返回；先去重，保留十连内同一秒的官方次序。
        unique = {item['id']: item for item in outcome['data']['records'] if item.get('id')}
        previous: tuple[int, dict] | None = None
        for index, item in enumerate(unique.values()):
            kind = gacha_item_type(item.get('item_type', ''))
            row = dict(item, pool=pool, item_type=kind, icon_url=images.get((kind, item.get('item_id')), ''))
            if item['rarity'] == 'S':
                if previous is not None:
                    previous[1]['interval'] = index - previous[0]
                previous = (index, row)
            if not s_only or item['rarity'] == 'S':
                records.setdefault(item['id'], row)
    return sorted(records.values(), key=lambda row: row['time'], reverse=True)


class DailySummary(QWidget):
    """按便笺实际返回的项目排版，不把缺失或无上限的数据画成零进度。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        content = QVBoxLayout(self)
        content.setContentsMargins(0, 8, 0, 8)
        content.setSpacing(6)
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(18)
        self.grid.setVerticalSpacing(12)
        content.addLayout(self.grid)
        self.metrics: dict[str, tuple[QWidget, CaptionLabel, SubtitleLabel, ProgressBar]] = {}
        for key, caption, tone in (
            ('engagement', '活跃度', 'violet'), ('bounty_commission', '悬赏委托', 'rose'),
            ('weekly_task', '周常进度', 'gold'), ('survey_points', '调查点数', 'aqua'),
        ):
            item = QWidget(self)
            layout = QVBoxLayout(item)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(6)
            title = CaptionLabel(caption, item)
            number = SubtitleLabel(item)
            number.setTextFormat(Qt.TextFormat.PlainText)
            bar = ProgressBar(item, useAni=False)
            bar.setFixedHeight(4)
            # Qt 默认给进度条预留百分比文字宽度，这里数值已经单独呈现。
            bar.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            bar.setCustomBarColor(*tone_colors(tone))
            bar.setAccessibleName(caption)
            for widget in (title, number, bar):
                layout.addWidget(widget)
            self.metrics[key] = (item, title, number, bar)
            item.hide()
        self.note = CaptionLabel(self)
        plain_label(self.note)
        content.addWidget(self.note)
        self._summary: str = ''
        self._columns: int = 0
        self._active: tuple[str, ...] = ()

    def set_notes(self, notes: dict, stale: bool) -> None:
        summary, active = [], []
        for key, (item, title, number, bar) in self.metrics.items():
            value = notes.get(key)
            if not value:
                item.hide()
                number.clear()
                bar.setValue(0)
                continue
            active.append(key)
            current, maximum = value['current'], value['maximum']
            number.setText(f'{current}/{maximum}')
            summary.append(f'{title.text()} {number.text()}')
            bar.setVisible(maximum > 0)
            if maximum > 0:
                bar.setValue(min(100, round(100 * current / maximum)))
            item.show()
        scratch = {'done': '刮刮卡已刮', 'pending': '刮刮卡未刮'}.get(notes.get('scratch_card'))
        store = {'revenue_available': '录像店收益可领取', 'open': '录像店营业中',
                 'closed': '录像店未营业'}.get(notes.get('video_store'))
        details = [value for value in (scratch, store) if value]
        if not active and not details:
            details.append('街区日常 · 未知')
        if stale:
            details.append('旧快照')
        self.note.setText('  ·  '.join(details))
        self.note.setVisible(bool(details))
        self._summary = ' · '.join([*summary, *details])
        self.setAccessibleName(self._summary)
        if tuple(active) != self._active:
            self._active = tuple(active)
            self._columns = 0
        self._reflow()

    def text(self) -> str:
        return self._summary

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._reflow()

    def _reflow(self) -> None:
        columns = max(1, min(len(self._active), (self.width() + 18) // 124))
        if columns == 3 and len(self._active) == 4:
            columns = 2
        if columns == self._columns:
            return
        self._columns = columns
        for item, *_ in self.metrics.values():
            self.grid.removeWidget(item)
        for index, key in enumerate(self._active):
            self.grid.addWidget(self.metrics[key][0], index // columns, index % columns)


class MiyousheOverviewCard(QWidget):
    """总览直接显示游戏数据，所有详情与刷新仍使用同一个控制器。"""

    openRequested = Signal()
    recordsRequested = Signal(str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller: MiyousheController | None = None
        self._account_name: str = '未知'
        self._account: int | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        self.banner = RemielleCard(self)
        self.banner.setMinimumHeight(216)
        spotlight = QHBoxLayout(self.banner)
        spotlight.setContentsMargins(18, 14, 16, 14)
        spotlight.setSpacing(16)
        identity = QVBoxLayout()
        identity.setSpacing(5)
        self.profile = SubtitleLabel('未知', self.banner)
        plain_label(self.profile)
        identity.addWidget(self.profile)
        self.role_caption = CaptionLabel(self)
        plain_label(self.role_caption)
        self.role_caption.setTextColor(LIGHT_PALETTE.muted, DARK_PALETTE.muted)
        identity.addWidget(self.role_caption)
        self.account_progress = CaptionLabel(self)
        plain_label(self.account_progress)
        identity.addWidget(self.account_progress)
        self.metric_strip = QWidget(self.banner)
        grid = QHBoxLayout(self.metric_strip)
        grid.setContentsMargins(0, 9, 0, 9)
        grid.setSpacing(10)
        self.metrics: dict[str, BodyLabel] = {}
        for key in ('active_days', 'achievements', 'agent_count', 'bangboo_count'):
            metric = QWidget(self.metric_strip)
            metric_column = QVBoxLayout(metric)
            metric_column.setContentsMargins(0, 0, 0, 0)
            metric_column.setSpacing(2)
            label = SubtitleLabel('未知', metric)
            plain_label(label)
            self.metrics[key] = label
            metric_column.addWidget(label)
            title = CaptionLabel({'active_days': '活跃天数', 'achievements': '成就',
                                  'agent_count': '代理人', 'bangboo_count': '邦布'}[key], metric)
            title.setTextColor(LIGHT_PALETTE.muted, DARK_PALETTE.muted)
            metric_column.addWidget(title)
            grid.addWidget(metric, 1)
        identity.addWidget(self.metric_strip)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.refresh_button = PushButton(FluentIcon.SYNC, '同步游戏数据', self.banner)
        self.open_button = PushButton(FluentIcon.PEOPLE, '查看详情', self.banner)
        actions.addWidget(self.refresh_button)
        actions.addWidget(self.open_button)
        actions.addStretch(1)
        identity.addLayout(actions)
        spotlight.addLayout(identity, 1)
        self.portrait = QWidget(self.banner)
        portrait = QVBoxLayout(self.portrait)
        portrait.setContentsMargins(0, 0, 0, 0)
        portrait.setSpacing(6)
        self.featured = MiyoushePicture(self.portrait, size=QSize(148, 148))
        self.featured_name = CaptionLabel(self.portrait)
        self.featured_name.setTextFormat(Qt.TextFormat.PlainText)
        self.featured_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.featured_name.setFixedWidth(148)
        portrait.addWidget(self.featured)
        portrait.addWidget(self.featured_name)
        spotlight.addWidget(self.portrait, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.banner)
        self._compact: bool = False
        self._agents: list[dict] = []
        self.notes_row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.notes_row.setSpacing(24)
        layout.addLayout(self.notes_row)
        self.roster, self.gacha = CaptionLabel(self), CaptionLabel(self)
        for label in (self.roster, self.gacha):
            plain_label(label)
        self.daily = DailySummary(self)
        self.daily.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        # 给电量和常见的三项日常各留一份宽度，默认 1280 窗口也能排成一行。
        self.notes_row.addWidget(self.daily, 3)
        roster_heading = QHBoxLayout()
        self.roster_title = SubtitleLabel('代理人', self)
        roster_heading.addWidget(self.roster_title, 1)
        roster_heading.addWidget(self.roster)
        self.roster_button = TransparentPushButton('全部档案  ›', self)
        self.roster_button.setAccessibleName('查看全部代理人档案')
        self.roster_button.clicked.connect(lambda: self.recordsRequested.emit('agents', ''))
        roster_heading.addWidget(self.roster_button)
        layout.addLayout(roster_heading)
        self.agent_gallery = MiyousheGallery(self, tile_size=104)
        layout.addWidget(self.agent_gallery)
        self.gacha_title = SubtitleLabel('最近的 S 级调频', self)
        gacha_heading = QHBoxLayout()
        gacha_heading.addWidget(self.gacha_title, 1)
        self.gacha_button = TransparentPushButton('调频记录  ›', self)
        self.gacha_button.setAccessibleName('查看调频记录和逐抽明细')
        self._latest_pool = ''
        self.gacha_button.clicked.connect(lambda: self.recordsRequested.emit('gacha', self._latest_pool))
        gacha_heading.addWidget(self.gacha_button)
        layout.addLayout(gacha_heading)
        self.gacha_gallery = MiyousheGallery(self, limit=4, tile_size=108, summary=True)
        layout.addWidget(self.gacha_gallery)
        layout.addWidget(self.gacha)
        self.source = CaptionLabel(self)
        plain_label(self.source)
        layout.addWidget(self.source)
        self.open_button.clicked.connect(self.openRequested)
        self.refresh_button.clicked.connect(self._refresh_data)
        self.refresh()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        compact = event.size().width() < 540
        if compact == self._compact:
            return
        self._compact = compact
        self.notes_row.setDirection(QBoxLayout.Direction.TopToBottom if compact else QBoxLayout.Direction.LeftToRight)
        self.notes_row.setSpacing(4 if compact else 24)
        self._arrange_agents()

    def _arrange_agents(self) -> None:
        roster = self._agents
        # 小窗口或仅有一名代理人时，直接在图集中显示，避免同一张脸出现两次。
        featured = next((item for item in roster if item.get('chosen')), roster[0] if roster else {})
        show = len(roster) > 1 and not self._compact and bool(featured.get('icon_url'))
        self.portrait.setVisible(show)
        self.featured.set_source(featured.get('icon_url', '') if show else '', featured.get('name', '代理人'))
        caption = f'{featured["name"]} · Lv.{featured["level"]}' if show else ''
        self.featured_name.setText(self.featured_name.fontMetrics().elidedText(caption, Qt.TextElideMode.ElideRight, 148))
        self.featured_name.setToolTip(caption)
        self.agent_gallery.set_items([item for item in roster if item is not featured] if show else roster)

    def set_account_name(self, name: str, account: int | None = None) -> None:
        """未连接米游社时沿用本地账号名，等级与区服仍只来自官方快照。"""
        if (name, account) != (self._account_name, self._account):
            self._account_name, self._account = name, account
            self.refresh()

    def set_controller(self, controller: MiyousheController) -> None:
        if self.controller is not None:
            self.controller.changed.disconnect(self.refresh)
        self.controller = controller
        controller.changed.connect(self.refresh)
        self.refresh()

    def _refresh_data(self) -> None:
        if self.controller is not None:
            self.controller.refresh_dashboard()

    def refresh(self) -> None:
        controller = self.controller
        # 主窗口和米游社控制器可能先后收到切号信号，过渡时不能展示上一个账号的快照。
        if controller and self._account is not None and self._account != controller.account:
            controller = None
        snapshot = controller.snapshot if controller else {}
        role = snapshot.get('selected_role') or {}
        dashboard = controller.dashboard if controller else {}
        sections = dashboard.get('sections', {})
        connected = snapshot.get('state') == 'connected'
        has_data = connected or bool(sections)
        for element in (self.daily, self.roster_title, self.roster, self.roster_button,
                        self.gacha_title, self.gacha, self.gacha_button):
            element.setVisible(has_data)
        self.banner.setMinimumHeight(194 if has_data else 136)
        self.refresh_button.setVisible(connected)
        self.metric_strip.setVisible(connected)
        self.refresh_button.setEnabled(bool(controller and connected and not controller.busy))
        self.refresh_button.setText('正在同步…' if controller and controller.action == 'dashboard' else '同步游戏数据')
        self.open_button.setText('查看详情' if role else '连接米游社')
        self.profile.setText(role.get('nickname') or self._account_name)
        self.role_caption.setText(f'绳网等级 {role["level"]} · {role["region_name"]}' if role else
                                  '连接米游社后，可查看电量、代理人和调频记录。')
        profile = sections.get('profile', {})
        values = profile.get('data', {}) if profile.get('ok') else {}
        account_progress = []
        if values.get('reputation'):
            account_progress.append(values['reputation'])
        if 'shiyu_frontiers' in values:
            account_progress.append(f'本期式舆防卫战 {values["shiyu_frontiers"]} 层')
        self.account_progress.setText(' · '.join(account_progress))
        self.account_progress.setVisible(bool(account_progress))
        for key in ('active_days', 'achievements', 'agent_count', 'bangboo_count'):
            self.metrics[key].setText(str(values.get(key, '未知')))
        agents = sections.get('agents', {})
        roster = agents.get('data', []) if agents.get('ok') else []
        self.roster.setText(f'已同步 {len(roster)} 位' if agents.get('ok') else '未知')
        self.roster.setToolTip(' · '.join(item['name'] for item in roster[:6]) if roster else agents.get('error', '请先同步游戏数据'))
        self._agents = roster
        self._arrange_agents()
        self.daily.set_notes(controller.notes if controller else {}, bool(snapshot.get('notes_stale')))
        pools = sections.get('gacha', {}).get('data', {}).get('pools', {})
        records = [item for outcome in pools.values() if outcome.get('ok') for item in outcome['data']['records']]
        succeeded = sum(outcome.get('ok', False) for outcome in pools.values())
        recent_s = max((item for item in records if item['rarity'] == 'S'), key=lambda item: item['time'], default=None)
        if succeeded:
            self.gacha.setText(f'已同步 {len(records)} 条 · {succeeded}/{len(pools)} 个频道' +
                               (f' · 最近 S 级：{recent_s["name"]}' if recent_s else ' · 可见记录中暂无 S 级'))
        else:
            self.gacha.setText('调频记录 · 未知')
        gacha_errors = [f'{GACHA_POOLS.get(pool, "调频频道")}：{outcome.get("error", "暂不可用")}'
                        for pool, outcome in pools.items() if not outcome.get('ok')]
        hint = ('仅包含成功同步频道的本轮可见记录，不代表全部历史；在详情中切换频道。' if succeeded else
                sections.get('gacha', {}).get('error', '请先同步游戏数据'))
        self.gacha.setToolTip('；'.join([hint, *gacha_errors]))
        pictures = illustrated_gacha(sections, s_only=True)
        self._latest_pool = pictures[0]['pool'] if pictures else next(
            (key for key, outcome in pools.items() if outcome.get('ok')), '')
        self.gacha_gallery.set_items(pictures, beside=True)
        failures = [f'{name}：{item["error"]}' for name, item in sections.items() if not item.get('ok')]
        labels = {'profile': '账号概况', 'agents': '代理人', 'bangboos': '邦布', 'notes': '便笺', 'gacha': '调频记录'}
        for key, title in labels.items():
            failures = [value.replace(key + '：', title + '：', 1) for value in failures]
        status = controller.status_text if controller else '尚未连接'
        observed = dashboard.get('observed_at', '')
        source = (f'米游社接口快照 · {observed[:19].replace("T", " ")}' if observed else status)
        if snapshot.get('dashboard_stale'):
            source += ' · 旧快照，等待刷新'
        show_status = controller and (controller.busy or controller.state not in {'connected', 'not_logged_in'})
        if show_status and observed:
            source += f'\n{status}'
        if failures:
            source += f' · {len(failures)} 项暂不可用'
        self.source.setToolTip('；'.join(failures))
        self.source.setText(source)
        self.source.setVisible(has_data or bool(show_status))


class MiyousheRecordsView(QWidget):
    """完整代理人和邦布列表，以及可切换频道的调频记录表。"""

    def __init__(self, controller: MiyousheController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.category = ComboBox(self)
        for title, key in (('代理人档案', 'agents'), ('邦布档案', 'bangboos'), ('调频记录', 'gacha')):
            self.category.addItem(title, userData=key)
        self.pool = ComboBox(self)
        for key, title in GACHA_POOLS.items():
            self.pool.addItem(title, userData=key)
        row.addWidget(self.category, 1)
        row.addWidget(self.pool, 1)
        layout.addLayout(row)
        self.status = CaptionLabel(self)
        plain_label(self.status)
        layout.addWidget(self.status)
        record_heading = QHBoxLayout()
        self.gallery_title = SubtitleLabel('S 级调频', self)
        record_heading.addWidget(self.gallery_title, 1)
        self.details_button = PushButton('逐抽明细', self)
        self.details_button.setCheckable(True)
        self.details_button.setAccessibleName('显示或收起全部逐抽记录')
        self.details_button.toggled.connect(self.refresh)
        record_heading.addWidget(self.details_button)
        layout.addLayout(record_heading)
        self.gallery = MiyousheGallery(self, limit=100, tile_size=112)
        layout.addWidget(self.gallery)
        self.empty_gallery = CaptionLabel('本轮可见记录中暂无 S 级，逐抽明细仍可查看。', self)
        self.empty_gallery.setWordWrap(True)
        layout.addWidget(self.empty_gallery)
        self.table = TableWidget(self)
        self.table.setBorderVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setMinimumHeight(270)
        self.table.setMaximumHeight(380)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)
        self.category.currentIndexChanged.connect(self.refresh)
        self.pool.currentIndexChanged.connect(self.refresh)
        controller.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        key = self.category.currentData()
        self.pool.setVisible(key == 'gacha')
        self.gallery_title.setVisible(key == 'gacha')
        self.details_button.setVisible(key == 'gacha')
        self.details_button.setText('收起逐抽明细' if self.details_button.isChecked() else '逐抽明细')
        self.table.setVisible(key != 'gacha' or self.details_button.isChecked())
        sections = self.controller.dashboard.get('sections', {})
        outcome = sections.get(key, {})
        rows: list[list[str]] = []
        pictures: list[dict] = []
        message = '同步游戏数据后，这里会显示当前角色的档案。'
        if key == 'gacha':
            outcome = outcome.get('data', {}).get('pools', {}).get(self.pool.currentData(), {})
            headers = ['时间', '名称', '等级', '类型']
            if outcome.get('ok'):
                data = outcome['data']
                pictures = [item for item in illustrated_gacha(sections, s_only=True)
                            if item['pool'] == self.pool.currentData()]
                rows = [[item['time'][:19].replace('T', ' '), item['name'], item['rarity'], item['item_type']]
                        for item in data['records']]
                s_count = sum(item['rarity'] == 'S' for item in data['records'])
                message = (f'本频道 {len(rows)} 条 · S 级 {s_count} 条 · ' +
                           ('接口记录已读完' if data['complete'] else '本轮分页或时限边界'))
        else:
            headers = ['名称', '等级', '稀有度', '星级' if key == 'bangboos' else '影画', '属性 / 特性']
            if outcome.get('ok'):
                data = outcome['data']
                pictures = data
                rows = [[item['name'], str(item['level']), item['rarity'], str(item.get('rank', '未知')),
                         ' / '.join(value for value in (ELEMENTS.get(item.get('element')), SPECIALTIES.get(item.get('specialty'))) if value) or '未知']
                        for item in data]
                message = f'当前角色共 {len(rows)} 项；按等级排序。' if rows else '当前角色暂无这类档案。'
        if outcome and not outcome.get('ok'):
            message = outcome.get('error', '这项数据暂不可用，请重试同步。')
        if self.controller.snapshot.get('dashboard_stale'):
            message += ' 当前显示旧快照。'
        self.status.setText(message)
        self.status.setToolTip('仅包含接口当前可见记录，不代表全部历史；抽数只计算两个已知 S 级之间的区间，不推断当前保底。'
                               if key == 'gacha' else message)
        self.gallery.set_items(pictures, beside=key == 'gacha')
        self.empty_gallery.setVisible(key == 'gacha' and outcome.get('ok', False) and not pictures)
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(rows))
        for row, values in enumerate(rows):
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))
