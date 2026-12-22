# -*- coding: utf-8 -*-
"""
UE5 启动自动加载入口脚本 (init_unreal.py)

将本目录放入工程的 Content/Python（或在 Project Settings -> Python -> Additional Paths 中添加本目录）后，
UE5 启动时会自动执行 init_unreal.py，在顶部 Tools（工具）菜单下注册「中文助手」子菜单。
若当前 UE5 版本的 ToolMenus Python API 存在差异，会自动捕获异常并降级提示，不影响手动执行脚本。
"""

from __future__ import annotations

import os
import sys

try:
    import unreal  # type: ignore
except ImportError:
    unreal = None


def _ensure_helper_on_sys_path() -> str:
    """确保当前脚本所在目录加入 sys.path，便于菜单命令随时 import ue5_zh_helper。"""
    helper_dir = os.path.dirname(os.path.abspath(__file__))
    if helper_dir not in sys.path:
        sys.path.insert(0, helper_dir)
    return helper_dir


def _build_python_menu_entry(
    entry_name: str,
    label: str,
    tooltip: str,
    python_cmd: str,
):
    """构建单个 UE5 ToolMenuEntry（兼容位置参数与属性设置写法）。"""
    entry = unreal.ToolMenuEntry(
        name=entry_name,
        type=unreal.MultiBlockType.MENU_ENTRY,
    )
    entry.set_label(label)
    entry.set_tool_tip(tooltip)
    entry.set_string_command(
        type=unreal.ToolMenuStringCommandType.PYTHON,
        custom_type="",
        string=python_cmd,
    )
    return entry


def register_zh_helper_menu() -> bool:
    """
    在 UE5 顶部 Tools 菜单注册「中文助手」子菜单。
    返回 True 表示注册成功，False 表示在非 UE 环境或优雅降级。
    """
    helper_dir = _ensure_helper_on_sys_path()

    if unreal is None:
        print(
            "[UE5中文助手] 当前未处于 UE5 编辑器环境，跳过 ToolMenus 菜单注册。"
            f"（脚本目录: {helper_dir}）"
        )
        return False

    try:
        tool_menus = unreal.ToolMenus.get()
        if tool_menus is None:
            raise RuntimeError("unreal.ToolMenus.get() 返回为空。")

        parent_menu = tool_menus.find_menu("LevelEditor.MainMenu.Tools")
        if parent_menu is None:
            parent_menu = tool_menus.find_menu("LevelEditor.MainMenu")
        if parent_menu is None:
            raise RuntimeError("未找到 LevelEditor.MainMenu(.Tools) 菜单挂载点。")

        sub_menu = parent_menu.add_sub_menu(
            "UE5ZhHelperOwner",
            "PythonTools",
            "UE5ZhHelperSubMenu",
            "中文助手",
            "UE5 动作配置、动画蓝图与资产名称中文化对照助手（只读安全模式）",
        )

        entry_translate = _build_python_menu_entry(
            entry_name="UE5ZhHelper_TranslateSelected",
            label="翻译选中资产",
            tooltip="读取内容浏览器当前选中的资产，在 Output Log 中打印中英对照",
            python_cmd="import ue5_zh_helper; ue5_zh_helper.translate_selected_assets()",
        )
        entry_guide = _build_python_menu_entry(
            entry_name="UE5ZhHelper_PrintUIGuide",
            label="显示官方中文设置提示",
            tooltip="在 Output Log 中打印开启 UE5 官方简体中文编辑器界面的设置路径",
            python_cmd="import ue5_zh_helper; ue5_zh_helper.print_chinese_ui_guide()",
        )
        entry_export = _build_python_menu_entry(
            entry_name="UE5ZhHelper_ExportReport",
            label="导出选中资产对照清单 (.md)",
            tooltip="将当前选中资产的中英对照导出至工程 Saved/UE5_ZH_Translation_Report.md",
            python_cmd="import ue5_zh_helper; ue5_zh_helper.export_translation_report()",
        )

        sub_menu.add_menu_entry("UE5ZhHelperActions", entry_translate)
        sub_menu.add_menu_entry("UE5ZhHelperActions", entry_guide)
        sub_menu.add_menu_entry("UE5ZhHelperActions", entry_export)

        sub_menu.add_menu_entry("UE5ZhHelperActions", _build_python_menu_entry(
            entry_name="UE5ZhHelper_RescanUI",
            label="重载界面词典并扫描控件",
            tooltip="更新当前项目的中文标签。已打开的下拉框可在重新打开面板后刷新。",
            python_cmd="import widget_zh; widget_zh.install()",
        ))
        tool_menus.refresh_all_widgets()
        unreal.log(
            "[UE5中文助手] 已成功在顶部 Tools 菜单注册「中文助手」子菜单！"
        )
        return True

    except Exception as exc:
        script_path = os.path.join(helper_dir, "ue5_zh_helper.py")
        unreal.log_warning(
            f"[UE5中文助手] 自动注册顶部菜单未成功（当前 UE5 版本 API 差异: {exc}）。"
            f"已优雅降级：你仍可随时通过顶部菜单 Tools -> Execute Python Script... "
            f"手动选择运行 '{script_path}'。"
        )
        return False


if __name__ == "__main__" or unreal is not None:
    register_zh_helper_menu()

if unreal is not None:
    try:
        import widget_zh
        widget_zh.install()
    except Exception as exc:
        unreal.log_warning(f"[UE5中文助手] 通用控件汉化未加载，原资产对照功能仍可用。{exc}")
