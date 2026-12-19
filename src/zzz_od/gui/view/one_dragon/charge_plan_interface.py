from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CaptionLabel,
    Dialog,
    FluentIcon,
    LineEdit,
    PrimaryPushButton,
    PushButton,
    StrongBodyLabel,
    ToolButton,
)

from one_dragon.base.config.config_item import ConfigItem
from one_dragon.utils.i18_utils import gt
from one_dragon.utils.log_utils import log
from one_dragon_qt.services.app_setting.app_setting_provider import GroupIdMixin
from one_dragon_qt.utils.config_utils import get_prop_adapter
from one_dragon_qt.widgets.column import Column
from one_dragon_qt.widgets.combo_box import ComboBox
from one_dragon_qt.widgets.draggable_list import DraggableList, DraggableListItem
from one_dragon_qt.widgets.setting_card.combo_box_setting_card import (
    ComboBoxSettingCard,
)
from one_dragon_qt.widgets.setting_card.expand_setting_card_group import (
    ExpandSettingCardGroup,
)
from one_dragon_qt.widgets.setting_card.help_card import HelpCard
from one_dragon_qt.widgets.setting_card.multi_push_setting_card import (
    MultiPushSettingCard,
)
from one_dragon_qt.widgets.setting_card.switch_setting_card import SwitchSettingCard
from one_dragon_qt.widgets.vertical_scroll_interface import VerticalScrollInterface
from zzz_od.application.battle_assistant.auto_battle_config import (
    get_auto_battle_op_config_list,
)
from zzz_od.application.charge_plan import charge_plan_const
from zzz_od.application.charge_plan.charge_plan_config import (
    CardNumEnum,
    ChargePlanConfig,
    ChargePlanItem,
    RestoreChargeEnum,
)
from zzz_od.application.notorious_hunt.notorious_hunt_config import (
    NotoriousHuntBuffEnum,
)
from zzz_od.context.zzz_context import ZContext
from zzz_od.gui.widgets.remielle_card import RemielleCard
from zzz_od.gui.widgets.remielle_theme import apply_primary_skin, apply_settings_skin


def _plan_fields(layout: QVBoxLayout, entries: list[tuple[str, ComboBox]]) -> dict[QWidget, QWidget]:
    """普通计划、活动设置共用两列。隐藏选项时标题跟随控件，不占据下一行。"""
    fields = QGridLayout()
    fields.setHorizontalSpacing(14)
    fields.setVerticalSpacing(8)
    groups = {}
    for index, (label, control) in enumerate(entries):
        field = QWidget()
        field_layout = QVBoxLayout(field)
        field_layout.setContentsMargins(0, 0, 0, 0)
        field_layout.setSpacing(4)
        field_layout.addWidget(CaptionLabel(label, field))
        control.setMinimumWidth(0)
        control.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        control.setAccessibleName(label)
        control.setPlaceholderText(f'选择{label}')
        field_layout.addWidget(control)
        groups[control] = field
        fields.addWidget(field, index // 2, index % 2)
    fields.setColumnStretch(0, 1)
    fields.setColumnStretch(1, 1)
    layout.addLayout(fields)
    return groups


class ChargePlanCard(DraggableListItem):

    changed = Signal(int, ChargePlanItem)
    delete = Signal(int)
    move_top = Signal(int)

    def __init__(self, ctx: ZContext,
                 idx: int, plan: ChargePlanItem,
                 config: ChargePlanConfig):
        self.ctx: ZContext = ctx
        self.idx: int = idx
        self.plan: ChargePlanItem = plan
        self.config: ChargePlanConfig = config

        # 创建所有控件
        self.category_combo_box = ComboBox()
        self.category_combo_box.currentIndexChanged.connect(self._on_category_changed)

        self.mission_type_combo_box = ComboBox()
        self.mission_type_combo_box.currentIndexChanged.connect(self._on_mission_type_changed)

        self.mission_combo_box = ComboBox()
        self.mission_combo_box.currentIndexChanged.connect(self._on_mission_changed)

        self.card_num_box = ComboBox()
        self.card_num_box.currentIndexChanged.connect(self._on_card_num_changed)

        self.notorious_hunt_buff_num_opt = ComboBox()
        self.notorious_hunt_buff_num_opt.currentIndexChanged.connect(self.on_notorious_hunt_buff_num_changed)

        self.predefined_team_opt = ComboBox()
        self.predefined_team_opt.currentIndexChanged.connect(self.on_predefined_team_changed)

        self.auto_battle_combo_box = ComboBox()
        self.auto_battle_combo_box.currentIndexChanged.connect(self._on_auto_battle_changed)

        run_times_label = CaptionLabel(text=gt('已运行次数'))
        self.run_times_input = LineEdit()
        self.run_times_input.setValidator(QIntValidator(0, 2147483647, self.run_times_input))
        self.run_times_input.textChanged.connect(self._on_run_times_changed)
        self.run_times_input.editingFinished.connect(self.init_run_times_input)

        plan_times_label = CaptionLabel(text=gt('计划次数'))
        self.plan_times_input = LineEdit()
        self.plan_times_input.setValidator(QIntValidator(0, 2147483647, self.plan_times_input))
        self.plan_times_input.textChanged.connect(self._on_plan_times_changed)
        self.plan_times_input.editingFinished.connect(self.init_plan_times_input)

        self.move_top_btn = ToolButton(FluentIcon.PIN, None)
        self.move_top_btn.clicked.connect(self._on_move_top_clicked)
        self.del_btn = ToolButton(FluentIcon.DELETE, None)
        self.del_btn.clicked.connect(self._on_del_clicked)

        content_widget = RemielleCard()
        layout = QVBoxLayout(content_widget)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(10)
        header = QHBoxLayout()
        self.plan_title: StrongBodyLabel = StrongBodyLabel('新增计划' if idx < 0 else f'计划 {idx + 1:02d}')
        header.addWidget(self.plan_title)
        header.addStretch(1)
        self.move_top_btn.setToolTip('移到计划列表顶部')
        self.move_top_btn.setAccessibleName('置顶计划')
        self.del_btn.setToolTip('删除这项计划，可在计划管理中撤销')
        self.del_btn.setAccessibleName('删除计划')
        header.addWidget(self.move_top_btn)
        header.addWidget(self.del_btn)
        layout.addLayout(header)
        self._fields = _plan_fields(layout, [
            ('副本类别', self.category_combo_box), ('材料类型', self.mission_type_combo_box),
            ('关卡目标', self.mission_combo_box), ('每轮用卡', self.card_num_box),
            ('预设编队', self.predefined_team_opt), ('战斗方案', self.auto_battle_combo_box),
            ('恶名增益', self.notorious_hunt_buff_num_opt),
        ])
        counts = QHBoxLayout()
        counts.addWidget(run_times_label)
        self.run_times_input.setFixedWidth(72)
        counts.addWidget(self.run_times_input)
        counts.addSpacing(10)
        counts.addWidget(plan_times_label)
        self.plan_times_input.setFixedWidth(72)
        counts.addWidget(self.plan_times_input)
        counts.addStretch(1)
        layout.addLayout(counts)

        # 调用 DraggableListItem 的 __init__
        DraggableListItem.__init__(
            self,
            data=plan,
            index=idx,
            content_widget=content_widget
        )

        self.init_with_plan(plan, config)

    def _set_field_visible(self, control: QWidget, visible: bool) -> None:
        """条件参数与标题一起显隐，避免留下孤立标签。"""
        control.setVisible(visible)
        self._fields[control].setVisible(visible)

    def after_update_item(self) -> None:
        self.idx = self.index
        self.plan_title.setText(f'计划 {self.idx + 1:02d}')
        self.init_with_plan(self.data, self.config)

    def init_category_combo_box(self) -> None:
        config_list = self.ctx.compendium_service.get_charge_plan_category_list()
        self.category_combo_box.set_items(config_list, self.plan.category_name)

    def init_mission_type_combo_box(self) -> None:
        config_list = self.ctx.compendium_service.get_charge_plan_mission_type_list(self.plan.category_name)
        self.mission_type_combo_box.set_items(config_list, self.plan.mission_type_name)
        self._set_field_visible(self.mission_type_combo_box,
            self.plan.category_name != '合成电池'
        )

    def init_mission_combo_box(self) -> None:
        config_list = self.ctx.compendium_service.get_charge_plan_mission_list(self.plan.category_name, self.plan.mission_type_name)
        self.mission_combo_box.set_items(config_list, self.plan.mission_name or '')
        self._set_field_visible(self.mission_combo_box, self.plan.category_name == '实战模拟室')

    def init_card_num_box(self) -> None:
        config_list = [config_enum.value for config_enum in CardNumEnum]
        self.card_num_box.set_items(config_list, self.plan.card_num)
        self._set_field_visible(self.card_num_box, self.plan.category_name == '实战模拟室')

    def init_notorious_hunt_buff_num_opt(self) -> None:
        """
        初始化不透明度下拉框
        """
        config_list = [config_enum.value for config_enum in NotoriousHuntBuffEnum]
        self.notorious_hunt_buff_num_opt.set_items(config_list, self.plan.notorious_hunt_buff_num)
        self._set_field_visible(self.notorious_hunt_buff_num_opt, self.plan.category_name == '恶名狩猎')

    def init_predefined_team_opt(self) -> None:
        """
        初始化预备编队的下拉框
        """
        config_list = ([ConfigItem('游戏内配队', -1)] +
                       [ConfigItem(team.name, team.idx) for team in self.ctx.team_config.team_list])
        self.predefined_team_opt.set_items(config_list, self.plan.predefined_team_idx)
        self._set_field_visible(self.predefined_team_opt,
            self.plan.category_name != '合成电池'
        )

    def init_auto_battle_box(self) -> None:
        config_list = get_auto_battle_op_config_list(sub_dir='auto_battle')
        self.auto_battle_combo_box.set_items(config_list, self.plan.auto_battle_config)
        self._set_field_visible(self.auto_battle_combo_box,
            self.plan.category_name != '合成电池'
            and self.plan.predefined_team_idx == -1
        )

    def init_run_times_input(self) -> None:
        self.run_times_input.blockSignals(True)
        self.run_times_input.setText(str(self.plan.run_times))
        self.run_times_input.blockSignals(False)

    def init_plan_times_input(self) -> None:
        self.plan_times_input.blockSignals(True)
        self.plan_times_input.setText(str(self.plan.plan_times))
        self.plan_times_input.blockSignals(False)

    def init_with_plan(
        self,
        plan: ChargePlanItem,
        config: ChargePlanConfig,
    ) -> None:
        """
        以一个体力计划进行初始化
        """
        self.plan = plan
        self.config = config

        self.init_category_combo_box()
        self.init_mission_type_combo_box()
        self.init_mission_combo_box()

        self.init_card_num_box()
        self.init_notorious_hunt_buff_num_opt()
        self.init_predefined_team_opt()
        self.init_auto_battle_box()

        self.init_run_times_input()
        self.init_plan_times_input()

    def _on_category_changed(self, idx: int) -> None:
        category_name = self.category_combo_box.itemData(idx)
        self.plan.category_name = category_name
        self.plan.tab_name = '训练'
        # 只在手动改变上级选项后清空旧目标，避免改成巡防却保留模拟室的关卡。
        self.plan.mission_type_name = ''
        self.plan.mission_name = None

        self.init_mission_type_combo_box()
        self.init_mission_combo_box()
        self.init_card_num_box()
        self.init_notorious_hunt_buff_num_opt()
        self.init_predefined_team_opt()
        self.init_auto_battle_box()

        self._emit_value()

    def _on_mission_type_changed(self, idx: int) -> None:
        mission_type_name = self.mission_type_combo_box.itemData(idx)
        self.plan.mission_type_name = mission_type_name
        self.plan.mission_name = None

        self.init_mission_combo_box()

        self._emit_value()

    def _on_mission_changed(self, idx: int) -> None:
        mission_name = self.mission_combo_box.itemData(idx)
        self.plan.mission_name = mission_name

        self._emit_value()

    def _on_card_num_changed(self, idx: int) -> None:
        self.plan.card_num = self.card_num_box.itemData(idx)
        self._emit_value()

    def on_notorious_hunt_buff_num_changed(self, idx: int) -> None:
        self.plan.notorious_hunt_buff_num = self.notorious_hunt_buff_num_opt.currentData()
        self._emit_value()

    def on_predefined_team_changed(self, idx: int) -> None:
        self.plan.predefined_team_idx = self.predefined_team_opt.currentData()
        self.init_auto_battle_box()
        self._emit_value()

    def _on_auto_battle_changed(self, idx: int) -> None:
        auto_battle = self.auto_battle_combo_box.itemData(idx)
        self.plan.auto_battle_config = auto_battle

        self._emit_value()

    def _on_run_times_changed(self) -> None:
        if not self.run_times_input.hasAcceptableInput():
            return
        self.plan.run_times = int(self.run_times_input.text())
        self._emit_value()

    def _on_plan_times_changed(self) -> None:
        if not self.plan_times_input.hasAcceptableInput():
            return
        self.plan.plan_times = int(self.plan_times_input.text())
        self._emit_value()

    def _emit_value(self) -> None:
        self.changed.emit(self.idx, self.plan)

    def _on_move_top_clicked(self) -> None:
        self.move_top.emit(self.idx)

    def _on_del_clicked(self) -> None:
        self.delete.emit(self.idx)



class MultiRewardEventConfigCard(QWidget):

    changed = Signal(ChargePlanItem)

    def __init__(
        self,
        ctx: ZContext,
        plan: ChargePlanItem | None = None,
        category_name: str = '实战模拟室',
    ) -> None:
        super().__init__()
        self.ctx: ZContext = ctx
        self.plan: ChargePlanItem = plan if plan is not None else ChargePlanItem()
        self.category_name: str = category_name

        self.mission_type_combo_box = ComboBox()
        self.mission_type_combo_box.currentIndexChanged.connect(self._on_mission_type_changed)

        self.mission_combo_box = ComboBox()
        self.mission_combo_box.currentIndexChanged.connect(self._on_mission_changed)

        self.predefined_team_opt = ComboBox()
        self.predefined_team_opt.currentIndexChanged.connect(self.on_predefined_team_changed)

        self.auto_battle_combo_box = ComboBox()
        self.auto_battle_combo_box.currentIndexChanged.connect(self._on_auto_battle_changed)

        patrol = category_name == '区域巡防'
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 10, 18, 16)
        self._fields = _plan_fields(layout, [
            ('巡防副本' if patrol else '材料类型', self.mission_type_combo_box), ('关卡目标', self.mission_combo_box),
            ('预设编队', self.predefined_team_opt), ('战斗方案', self.auto_battle_combo_box),
        ])
        if patrol:
            self._fields[self.mission_combo_box].hide()
            grid = layout.itemAt(0).layout()
            grid.addWidget(self._fields[self.mission_type_combo_box], 0, 0, 1, 2)
        self.init_with_plan(self.plan)

    def init_with_plan(self, plan: ChargePlanItem) -> None:
        """
        以多倍活动配置初始化。
        """
        self.plan = plan
        self.plan.tab_name = '训练'
        self.plan.category_name = self.category_name

        self.init_mission_type_combo_box()
        self.init_mission_combo_box()
        self.init_predefined_team_opt()
        self.init_auto_battle_box()

    def init_mission_type_combo_box(self) -> None:
        config_list = self.ctx.compendium_service.get_charge_plan_mission_type_list(self.plan.category_name)
        config_list = [
            config for config in config_list
            if config.label != '特训目标' and config.value not in ('特训目标', '代理人方案培养')
        ]
        self.mission_type_combo_box.set_items(config_list, self.plan.mission_type_name)

    def init_mission_combo_box(self) -> None:
        config_list = self.ctx.compendium_service.get_charge_plan_mission_list(
            self.plan.category_name, self.plan.mission_type_name
        )
        self.mission_combo_box.set_items(config_list, self.plan.mission_name or '')
        self.mission_combo_box.setVisible(self.plan.category_name == '实战模拟室')
        if self.plan.category_name == '区域巡防':
            self.plan.mission_name = None

    def init_predefined_team_opt(self) -> None:
        """
        初始化预备编队的下拉框。
        """
        config_list = ([ConfigItem('游戏内配队', -1)] +
                       [ConfigItem(team.name, team.idx) for team in self.ctx.team_config.team_list])
        self.predefined_team_opt.set_items(config_list, self.plan.predefined_team_idx)

    def init_auto_battle_box(self) -> None:
        config_list = get_auto_battle_op_config_list(sub_dir='auto_battle')
        self.auto_battle_combo_box.set_items(config_list, self.plan.auto_battle_config)
        self._fields[self.auto_battle_combo_box].setVisible(self.plan.predefined_team_idx == -1)

    def _on_mission_type_changed(self, idx: int) -> None:
        self.plan.mission_type_name = self.mission_type_combo_box.itemData(idx)
        self.plan.mission_name = None
        self.init_mission_combo_box()
        self._emit_value()

    def _on_mission_changed(self, idx: int) -> None:
        self.plan.mission_name = self.mission_combo_box.itemData(idx)
        self._emit_value()

    def on_predefined_team_changed(self, idx: int) -> None:
        self.plan.predefined_team_idx = self.predefined_team_opt.currentData()
        self.init_auto_battle_box()
        self._emit_value()

    def _on_auto_battle_changed(self, idx: int) -> None:
        self.plan.auto_battle_config = self.auto_battle_combo_box.itemData(idx)
        self._emit_value()

    def _emit_value(self) -> None:
        self.changed.emit(self.plan)


class ChargePlanInterface(VerticalScrollInterface, GroupIdMixin):

    def __init__(self, ctx: ZContext, parent=None):
        self.ctx: ZContext = ctx

        VerticalScrollInterface.__init__(
            self,
            object_name='zzz_charge_plan_interface',
            content_widget=None, parent=parent,
            nav_text_cn='体力计划'
        )

        self.config: ChargePlanConfig | None = None
        self.plan_list_backup: list[ChargePlanItem] = []
        self._undo_target: tuple[ChargePlanConfig, tuple[ChargePlanItem, ...]] | None = None

    def get_content_widget(self) -> QWidget:
        self.content_widget = Column()

        self.help_opt = HelpCard(
            url='https://github.com/ManSui5201314Love/RemielleAssistant/blob/main/docs/USER_GUIDE.md',
            title='体力计划说明',
            content='合理安排每日体力消耗，支持自定义优先级和循环执行',
        )
        self.content_widget.add_widget(self.help_opt)

        self.loop_opt = SwitchSettingCard(icon=FluentIcon.SYNC, title='循环执行', content='开启后，除本次已跳过的特训目标外，其余计划均已完成时会重置全部计划')
        self.skip_plan_opt = SwitchSettingCard(icon=FluentIcon.FLAG, title='跳过计划', content='开启后，某项计划因电量不足且无法恢复达标时，会依次尝试后续计划')
        self.content_widget.add_widget(self.loop_opt)
        self.content_widget.add_widget(self.skip_plan_opt)

        self.daily_reset_plan_times_opt = SwitchSettingCard(icon=FluentIcon.HISTORY, title='每日重置', content='开启后，每天首次运行体力计划前，会将所有体力计划已运行次数清零')
        self.restore_charge_opt = ComboBoxSettingCard(icon=FluentIcon.ADD_TO, title='恢复电量', content='电量不足时尝试按所选方式有效补足缺口', options_enum=RestoreChargeEnum)
        self.content_widget.add_widget(self.daily_reset_plan_times_opt)
        self.content_widget.add_widget(self.restore_charge_opt)
        # 设置页也会嵌入任务详情列，长说明换行，避免并排卡片挤出视口。
        for card in (self.loop_opt, self.skip_plan_opt, self.daily_reset_plan_times_opt, self.restore_charge_opt):
            card.contentLabel.setWordWrap(True)
            card.contentLabel.setMinimumWidth(0)
            card.contentLabel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            card.vBoxLayout.setAlignment(card.contentLabel, Qt.AlignmentFlag(0))
            for index in range(card.hBoxLayout.count()):
                card.hBoxLayout.setStretch(index, int(card.hBoxLayout.itemAt(index).layout() is card.vBoxLayout))
            card.setFixedHeight(68)

        self.double_reward_group = ExpandSettingCardGroup(
            icon=FluentIcon.FLAG,
            title='多倍活动',
            content='只用当前电量，优先实战模拟室。每轮最多安排一项活动。',
        )

        self.double_reward_opt = SwitchSettingCard(
            icon=FluentIcon.FLAG, title='实战模拟室活动'
        )
        self.double_reward_opt.value_changed.connect(
            self.on_double_reward_changed
        )
        self.double_reward_group.addSettingCard(self.double_reward_opt)
        self.combat_simulation_double_reward_config_card = MultiRewardEventConfigCard(
            self.ctx,
            category_name='实战模拟室',
        )
        self.combat_simulation_double_reward_config_card.changed.connect(
            self.set_combat_simulation_double_reward_config
        )
        self.double_reward_group.addSettingCard(
            self.combat_simulation_double_reward_config_card
        )
        self.patrol_reward_opt = SwitchSettingCard(icon=FluentIcon.FLAG, title='区域巡防活动')
        self.double_reward_group.addSettingCard(self.patrol_reward_opt)
        self.area_patrol_double_reward_config_card = MultiRewardEventConfigCard(
            self.ctx,
            category_name='区域巡防',
        )
        self.patrol_reward_opt.value_changed.connect(self.area_patrol_double_reward_config_card.setEnabled)
        self.area_patrol_double_reward_config_card.changed.connect(
            self.set_area_patrol_double_reward_config
        )
        self.double_reward_group.addSettingCard(
            self.area_patrol_double_reward_config_card
        )

        self.cancel_btn = PushButton(icon=FluentIcon.CANCEL, text=gt('撤销'))
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._on_cancel_clicked)

        self.remove_all_completed_btn = PushButton(
            icon=FluentIcon.DELETE, text='删除已完成'
        )
        self.remove_all_completed_btn.clicked.connect(self._on_remove_all_completed_clicked)

        self.remove_all_btn = PushButton(
            icon=FluentIcon.DELETE, text='删除所有'
        )
        self.remove_all_btn.clicked.connect(self._on_remove_all_clicked)

        self.remove_setting_card = MultiPushSettingCard(btn_list=[
            self.cancel_btn,
            self.remove_all_completed_btn,
            self.remove_all_btn
        ], icon=FluentIcon.DELETE, title='删除体力计划')
        self.content_widget.add_widget(self.remove_setting_card)

        # 创建可拖动的列表容器
        self.drag_list = DraggableList()
        self.drag_list.order_changed.connect(self._on_order_changed)
        self.content_widget.add_widget(self.drag_list)

        self.card_list: list[ChargePlanCard] = []

        self.plus_btn = PrimaryPushButton(FluentIcon.ADD, gt('添加计划'))
        apply_primary_skin(self.plus_btn)
        self.plus_btn.clicked.connect(self._on_add_clicked)
        # 先展示将执行的计划，通用偏好收进独立分组。
        while self.content_widget.v_layout.count():
            self.content_widget.v_layout.takeAt(0)
        header = QWidget(self.content_widget)
        heading = QHBoxLayout(header)
        heading.setContentsMargins(0, 4, 0, 4)
        title_column = QVBoxLayout()
        title_column.addWidget(StrongBodyLabel('刷本计划', header))
        self.order_hint = CaptionLabel('拖动计划可调整执行顺序', header)
        title_column.addWidget(self.order_hint)
        heading.addLayout(title_column, 1)
        heading.addWidget(self.plus_btn)
        self.content_widget.add_widget(header)
        self.empty_label: CaptionLabel = CaptionLabel('还没有体力计划。添加计划后可选择副本、次数和编队。')
        self.empty_label.setWordWrap(True)
        self.content_widget.add_widget(self.empty_label)
        self.content_widget.add_widget(self.drag_list)
        self.remove_setting_card.setTitle('计划管理')
        self.content_widget.add_widget(self.remove_setting_card)
        self.preferences: ExpandSettingCardGroup = ExpandSettingCardGroup(
            FluentIcon.SETTING, '执行偏好', '循环、跳过、每日重置与电量恢复', content_wrap=True)
        self.preferences.addSettingCards([
            self.loop_opt, self.skip_plan_opt, self.daily_reset_plan_times_opt, self.restore_charge_opt])
        self.content_widget.add_widget(self.preferences)
        self.content_widget.add_widget(self.double_reward_group)
        self.content_widget.add_widget(self.help_opt)
        self.content_widget.add_stretch(1)
        apply_settings_skin(self.content_widget)
        return self.content_widget

    def on_interface_shown(self) -> None:
        VerticalScrollInterface.on_interface_shown(self)

        self.config = self.ctx.run_context.get_config(
            app_id=charge_plan_const.APP_ID,
            instance_idx=self.ctx.current_instance_idx,
            group_id=self.group_id,
        )

        self.update_plan_list_display()

        # 切换账号加载时，下拉框重建不得将临时的第一项写入用户配置。
        for card, plan in (
            (self.combat_simulation_double_reward_config_card, self.config.combat_simulation_double_reward_config),
            (self.area_patrol_double_reward_config_card, self.config.area_patrol_double_reward_config),
        ):
            with QSignalBlocker(card):
                card.init_with_plan(plan)

        self.loop_opt.init_with_adapter(get_prop_adapter(self.config, 'loop'))
        self.skip_plan_opt.init_with_adapter(get_prop_adapter(self.config, 'skip_plan'))
        self.daily_reset_plan_times_opt.init_with_adapter(get_prop_adapter(self.config, 'daily_reset_plan_times'))
        self.double_reward_opt.init_with_adapter(get_prop_adapter(self.config, 'double_reward'))
        self.patrol_reward_opt.init_with_adapter(get_prop_adapter(self.config, 'patrol_reward_enabled'))
        self.restore_charge_opt.init_with_adapter(get_prop_adapter(self.config, 'restore_charge'))

        self.combat_simulation_double_reward_config_card.setEnabled(self.config.double_reward)
        self.area_patrol_double_reward_config_card.setEnabled(self.config.patrol_reward_enabled)

    def on_double_reward_changed(self, value: bool) -> None:
        self.combat_simulation_double_reward_config_card.setEnabled(value)

    def set_combat_simulation_double_reward_config(self, config: ChargePlanItem) -> None:
        self.config.combat_simulation_double_reward_config = config

    def set_area_patrol_double_reward_config(self, config: ChargePlanItem) -> None:
        self.config.area_patrol_double_reward_config = config

    def on_interface_hidden(self) -> None:
        VerticalScrollInterface.on_interface_hidden(self)

    def update_plan_list_display(self) -> None:
        plan_list = self.config.plan_list
        can_undo = self._can_undo()
        if not can_undo:
            self._undo_target = None
            self.plan_list_backup.clear()
        self.cancel_btn.setEnabled(can_undo)
        self.order_hint.setVisible(len(plan_list) > 1)
        self.empty_label.setVisible(not plan_list)
        self.drag_list.setVisible(bool(plan_list))
        self.remove_setting_card.setVisible(bool(plan_list) or can_undo)
        self.remove_all_btn.setEnabled(bool(plan_list))
        self.remove_all_completed_btn.setEnabled(any(item.run_times >= item.plan_times for item in plan_list))

        # 清空原来的卡片再创建新的卡片, 以防止部分信息未更新
        self.drag_list.clear()
        self.card_list.clear()
        idx = 0
        while idx < len(plan_list):
            card = ChargePlanCard(self.ctx, idx, self.config.plan_list[idx],
                                  config=self.config)
            card.changed.connect(self._on_plan_item_changed)
            card.delete.connect(self._on_plan_item_deleted)
            card.move_top.connect(self._on_plan_item_move_top)

            self.card_list.append(card)
            # 使用 DraggableList 的 add_list_item 方法直接添加 ChargePlanCard
            self.drag_list.add_list_item(card)
            idx += 1

        # 更新所有卡片的显示
        for idx, plan in enumerate(plan_list):
            self.card_list[idx].update_item(plan, idx)

    def _on_add_clicked(self) -> None:
        from zzz_od.gui.view.one_dragon.charge_plan_dialog import ChargePlanDialog
        dialog = ChargePlanDialog(self.ctx, self.config, parent=self.window())
        result = dialog.exec()
        if result:
            self.config.add_plan(dialog.plan)
        self.update_plan_list_display()

    def _on_plan_item_changed(self, idx: int, plan: ChargePlanItem) -> None:
        self.config.update_plan(idx, plan)
        self.remove_all_completed_btn.setEnabled(any(item.run_times >= item.plan_times for item in self.config.plan_list))

    def _on_plan_item_deleted(self, idx: int) -> None:
        self.config.delete_plan(idx)
        self.update_plan_list_display()

    def _on_plan_item_move_top(self, idx: int) -> None:
        self.config.move_top(idx)
        self.update_plan_list_display()

    def _on_remove_all_completed_clicked(self) -> None:
        dialog = Dialog('警告', '是否删除所有已完成的体力计划？', self)
        dialog.setTitleBarVisible(False)
        dialog.yesButton.setText('确定')
        dialog.cancelButton.setText('取消')
        if dialog.exec():
            not_completed_plans = [plan for plan in self.config.plan_list
                                   if plan.run_times < plan.plan_times]
            self._save_list_change(not_completed_plans)
        self.update_plan_list_display()

    def _on_remove_all_clicked(self) -> None:
        dialog = Dialog('警告', '是否删除所有体力计划？', self)
        dialog.setTitleBarVisible(False)
        dialog.yesButton.setText('确定')
        dialog.cancelButton.setText('取消')
        if dialog.exec():
            self._save_list_change([])
        self.update_plan_list_display()

    def _save_list_change(self, plans: list[ChargePlanItem], *, undo: bool = False) -> None:
        """删除和撤销必须落盘成功后才能改变撤销目标。"""
        previous = self.config.plan_list
        previous_data = self.config.data.copy()
        self.config.plan_list = plans
        try:
            self.config.save()
        except (OSError, ValueError):
            self.config.plan_list = previous
            self.config.data.clear()
            self.config.data.update(previous_data)
            log.exception('体力计划保存失败，已还原修改前的列表')
            self.show_info_bar('体力计划保存失败', '已保留原列表，请检查磁盘空间和写入权限后重试。', duration=4000)
            return
        if undo:
            self._undo_target = None
        else:
            self.plan_list_backup = previous.copy()
            self._undo_target = (self.config, tuple(plans))

    def _can_undo(self) -> bool:
        """旧撤销只属于删除后的同一账号与列表，不能覆盖用户后来添加或排序的计划。"""
        if self._undo_target is None:
            return False
        config, remaining = self._undo_target
        return (config is self.config and len(config.plan_list) == len(remaining)
                and all(current is old for current, old in zip(config.plan_list, remaining, strict=True)))

    def _on_cancel_clicked(self) -> None:
        if self._can_undo():
            self._save_list_change(self.plan_list_backup.copy(), undo=True)
        self.update_plan_list_display()

    def _on_order_changed(self, new_data_list: list) -> None:
        """
        拖拽改变顺序后的回调

        Args:
            new_data_list: 新顺序的数据列表
        """
        # 更新配置中的 plan_list 顺序
        self.config.plan_list = new_data_list
        self.config.save()
        self.cancel_btn.setEnabled(self._can_undo())

        # 重新构建 card_list 的顺序
        new_card_list: list[ChargePlanCard] = []
        for data in new_data_list:
            # 找到对应数据的 card
            for card in self.card_list:
                if card.data == data:
                    new_card_list.append(card)
                    break
        self.card_list = new_card_list

        # 更新所有卡片的索引
        for idx, card in enumerate(self.card_list):
            card.update_item(card.data, idx)
