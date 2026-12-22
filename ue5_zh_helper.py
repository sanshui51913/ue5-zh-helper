# -*- coding: utf-8 -*-
"""
UE5 动作配置与工作流中文化助手（核心脚本）

设计原则：
1. 纯只读安全模式：仅做中英对照解析、日志打印与外部清单导出，绝不修改、移动或移除任何工程资产。
2. 零 C++ 依赖：脱离 UE5 环境也可在标准 Python 3 下独立运行与测试。
3. 词典驱动 + 智能拆词：支持资产前缀识别、下划线分段与驼峰词根最长匹配。
"""

from __future__ import annotations

import datetime
import json
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    import unreal  # type: ignore
except ImportError:
    unreal = None


# 内置最小兜底词典：当外部 glossary_ue5_zh.json 缺失或损坏时自动回退使用
DEFAULT_MINIMAL_GLOSSARY: Dict[str, Dict[str, str]] = {
    "prefixes": {
        "ABP_": "动画蓝图",
        "AM_": "动画蒙太奇",
        "AS_": "动画序列",
        "A_": "动画序列",
        "BS_": "混合空间",
        "CR_": "控制绑定",
        "BP_": "蓝图",
        "M_": "材质",
        "MI_": "材质实例",
        "T_": "贴图",
        "SM_": "静态网格体",
        "SK_": "骨骼网格体",
    },
    "animation": {
        "Locomotion": "移动/基础动作",
        "Idle": "待机",
        "Walk": "行走",
        "Run": "奔跑",
        "Sprint": "冲刺",
        "Jump": "跳跃",
        "Fall": "下落",
        "Land": "落地",
        "Crouch": "蹲伏",
        "Dodge": "闪避",
        "Attack": "攻击",
        "BlendSpace": "混合空间",
        "AnimMontage": "动画蒙太奇",
        "AnimSequence": "动画序列",
        "AnimBlueprint": "动画蓝图",
        "StateMachine": "状态机",
        "State": "状态",
        "Transition": "状态转换/过渡规则",
        "Entry": "入口",
        "Conduit": "通道节点",
        "Slot": "插槽",
        "RootMotion": "根运动",
        "AimOffset": "瞄准偏移",
        "ControlRig": "控制绑定",
        "IK": "反向动力学(IK)",
        "FK": "正向动力学(FK)",
        "Retarget": "重定向",
        "Bone": "骨骼",
        "Socket": "插槽挂点",
        "Notify": "动画通知",
        "Curve": "动画曲线",
        "Speed": "速度标量",
        "Direction": "移动方向",
        "Velocity": "速度向量",
        "Acceleration": "加速度",
        "IsFalling": "是否下落中",
        "IsAccelerating": "是否加速中",
        "ShouldMove": "是否应当移动",
        "GroundSpeed": "地面移动速度",
    },
    "blueprint": {
        "EventGraph": "事件图表",
        "ConstructionScript": "构造脚本",
        "EventBeginPlay": "事件开始运行",
        "EventTick": "事件每帧更新",
        "CastTo": "类型转换为",
        "Branch": "分支判断(If)",
        "Sequence": "顺序执行",
        "Delay": "延迟",
        "Timeline": "时间轴",
        "FlipFlop": "交替切换",
        "Gate": "门控开关",
        "ForEachLoop": "遍历循环",
        "Variable": "变量",
        "Function": "函数",
        "Macro": "宏",
        "Interface": "接口",
        "Character": "角色",
        "Player": "玩家",
    },
    "materials_and_assets": {
        "Material": "材质",
        "Instance": "实例",
        "BaseColor": "基础颜色",
        "Roughness": "粗糙度",
        "Metallic": "金属度",
        "Normal": "法线",
        "Emissive": "自发光",
        "Opacity": "不透明度",
    },
}

_CAMEL_TOKEN_PATTERN = re.compile(
    r"[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|\d+"
)

_CACHED_GLOSSARY: Optional[Dict[str, Any]] = None
_CACHED_GLOSSARY_PATH: Optional[str] = None


def _log_info(message: str) -> None:
    """统一日志输出（自动适配 UE5 Output Log 与标准控制台）。"""
    if unreal is not None:
        unreal.log(f"[UE5中文助手] {message}")
    else:
        print(f"[UE5中文助手] {message}")


def _log_warning(message: str) -> None:
    """统一警告输出。"""
    if unreal is not None:
        unreal.log_warning(f"[UE5中文助手] {message}")
    else:
        print(f"[UE5中文助手][警告] {message}")


def _log_error(message: str) -> None:
    """统一错误输出。"""
    if unreal is not None:
        unreal.log_error(f"[UE5中文助手] {message}")
    else:
        print(f"[UE5中文助手][错误] {message}")


def get_default_glossary_path() -> str:
    """获取默认词典文件路径（与当前脚本同目录的 glossary_ue5_zh.json）。"""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_dir, "glossary_ue5_zh.json")


def _normalize_glossary(raw_data: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    """
    将分模块或扁平结构的 JSON 词典标准化为内部查询结构：
    {
        "prefixes": {"ABP_": "动画蓝图", ...},         # 保留原始大写前缀，按长度降序匹配
        "terms_lower": {"locomotion": "移动/基础动作", ...} # 小写键，便于大小写无关匹配
    }
    """
    prefixes: Dict[str, str] = {}
    terms_lower: Dict[str, str] = {}

    if not isinstance(raw_data, dict):
        raise ValueError("词典根节点必须是 JSON 对象 (dict)。")

    for section_key, section_val in raw_data.items():
        if section_key.startswith("_"):
            continue

        if section_key == "prefixes" and isinstance(section_val, dict):
            for k, v in section_val.items():
                if isinstance(k, str) and isinstance(v, str) and k.strip():
                    clean_k = k.strip()
                    if not clean_k.endswith("_"):
                        clean_k = clean_k + "_"
                    prefixes[clean_k] = v.strip()
        elif isinstance(section_val, dict):
            # 支持带 category 的单条结构 {"zh": "...", "category": "..."} 或模块分组 {"Idle": "待机"}
            if "zh" in section_val and isinstance(section_val["zh"], str):
                k = section_key.strip()
                if k.endswith("_"):
                    prefixes[k] = section_val["zh"].strip()
                else:
                    terms_lower[k.lower()] = section_val["zh"].strip()
            else:
                for k, v in section_val.items():
                    if isinstance(k, str) and isinstance(v, str) and k.strip():
                        clean_k = k.strip()
                        if clean_k.endswith("_"):
                            prefixes[clean_k] = v.strip()
                        else:
                            terms_lower[clean_k.lower()] = v.strip()
        elif isinstance(section_val, str) and section_key.strip():
            # 支持扁平键值对映射
            clean_k = section_key.strip()
            if clean_k.endswith("_"):
                prefixes[clean_k] = section_val.strip()
            else:
                terms_lower[clean_k.lower()] = section_val.strip()

    if not prefixes and not terms_lower:
        raise ValueError("词典内容为空，未解析到有效词条。")

    return {
        "prefixes": prefixes,
        "terms_lower": terms_lower,
    }


def load_glossary(
    glossary_path: Optional[str] = None, force_reload: bool = False
) -> Dict[str, Dict[str, str]]:
    """
    加载 UE5 中英词典。
    若指定或默认的 glossary_ue5_zh.json 缺失、为空或存在语法错误，
    将自动打印警告并回退到代码内置的最小默认词典，确保工具始终可用。
    """
    global _CACHED_GLOSSARY, _CACHED_GLOSSARY_PATH

    target_path = os.path.abspath(glossary_path or get_default_glossary_path())
    if (
        not force_reload
        and _CACHED_GLOSSARY is not None
        and _CACHED_GLOSSARY_PATH == target_path
    ):
        return _CACHED_GLOSSARY

    try:
        with open(target_path, "r", encoding="utf-8") as f:
            raw_data = json.load(f)
        normalized = _normalize_glossary(raw_data)
        _CACHED_GLOSSARY = normalized
        _CACHED_GLOSSARY_PATH = target_path
        return normalized
    except (FileNotFoundError, OSError, json.JSONDecodeError, ValueError) as exc:
        _log_warning(
            f"无法加载词典文件 '{target_path}' ({exc})，已自动回退到内置最小默认词典。"
        )
        fallback = _normalize_glossary(DEFAULT_MINIMAL_GLOSSARY)
        _CACHED_GLOSSARY = fallback
        _CACHED_GLOSSARY_PATH = target_path
        return fallback


def translate_unknown_text(text: str) -> str:
    """
    未知英文词条扩展翻译接口（预留占位）。
    默认直接返回原文本，不发起任何网络请求，确保离线稳定运行。
    后续如需接入本地大模型（如 Ollama）或离线翻译引擎，可在此函数内扩展。
    """
    return text


def _extract_clean_identifier(raw_name: str) -> str:
    """从可能的 UE 资产路径（如 /Game/Anim/ABP_Hero.ABP_Hero）中提取纯标识符名称。"""
    text = raw_name.strip()
    if not text:
        return ""
    if "/" in text or "\\" in text:
        text = text.replace("\\", "/").rstrip("/").split("/")[-1]
    if "." in text:
        text = text.split(".")[0]
    return text


def _translate_camel_segment(
    segment: str, terms_lower: Dict[str, str]
) -> Tuple[List[str], int]:
    """
    对单个不含下划线的片段进行整词优先 + 驼峰分词最长短语匹配翻译。
    返回: (翻译后的词块列表, 命中的词典词条数)
    """
    if not segment:
        return [], 0

    # 1. 整段直接命中（例如 BlendSpace、IsFalling、EventBeginPlay）
    direct = terms_lower.get(segment.lower())
    if direct is not None:
        return [direct], 1

    # 2. 按驼峰与数字切分后做贪心最长组合匹配（例如 MyAnimMontage -> My + 动画蒙太奇）
    tokens = _CAMEL_TOKEN_PATTERN.findall(segment)
    if not tokens:
        return [translate_unknown_text(segment)], 0

    result_parts: List[str] = []
    matched_count = 0
    idx = 0
    total = len(tokens)

    while idx < total:
        matched_phrase: Optional[str] = None
        matched_end = idx + 1

        for end in range(total, idx, -1):
            candidate = "".join(tokens[idx:end]).lower()
            if candidate in terms_lower:
                matched_phrase = terms_lower[candidate]
                matched_end = end
                break

        if matched_phrase is not None:
            result_parts.append(matched_phrase)
            matched_count += 1
            idx = matched_end
        else:
            raw_token = tokens[idx]
            if raw_token.isdigit():
                result_parts.append(raw_token)
            else:
                result_parts.append(translate_unknown_text(raw_token))
            idx += 1

    return result_parts, matched_count


def translate_identifier_with_stats(
    name: str, glossary: Optional[Dict[str, Dict[str, str]]] = None
) -> Tuple[str, int]:
    """
    智能拆词翻译标识符，并返回 (中文对照字符串, 命中词条数量)。
    示例:
        "ABP_Hero_Locomotion_Jump" -> ("[动画蓝图] Hero 移动/基础动作 跳跃", 3)
    """
    if not isinstance(name, str) or not name.strip():
        return "", 0

    active_glossary = glossary if glossary is not None else load_glossary()
    prefixes = active_glossary.get("prefixes", {})
    terms_lower = active_glossary.get("terms_lower", {})

    clean_name = _extract_clean_identifier(name)
    if not clean_name:
        return name.strip(), 0

    output_tokens: List[str] = []
    matched_count = 0
    remainder = clean_name

    # 1. 按前缀长度降序匹配标准 UE 资产前缀（如 ABP_ 优先于 A_，MI_ 优先于 M_）
    sorted_prefixes = sorted(prefixes.keys(), key=len, reverse=True)
    upper_name = remainder.upper()
    for prefix in sorted_prefixes:
        if upper_name.startswith(prefix.upper()):
            output_tokens.append(f"[{prefixes[prefix]}]")
            remainder = remainder[len(prefix):]
            matched_count += 1
            break

    # 2. 按下划线、连字符或空白切分剩余部分，并逐段进行驼峰解析
    if remainder:
        raw_segments = [seg for seg in re.split(r"[_\-\s]+", remainder) if seg]
        for seg in raw_segments:
            translated_parts, seg_matches = _translate_camel_segment(seg, terms_lower)
            output_tokens.extend(translated_parts)
            matched_count += seg_matches

    if not output_tokens:
        return translate_unknown_text(clean_name), 0

    return " ".join(output_tokens), matched_count


def translate_identifier(
    name: str, glossary: Optional[Dict[str, Dict[str, str]]] = None
) -> str:
    """
    将 UE5 资产名称、动画节点名、状态机名或蓝图变量名翻译为可读的中文对照描述。
    示例:
        translate_identifier("ABP_Hero_Locomotion_Jump")
        -> "[动画蓝图] Hero 移动/基础动作 跳跃"
    """
    translated, _ = translate_identifier_with_stats(name, glossary=glossary)
    return translated


def _collect_selected_editor_assets() -> List[Tuple[str, str, str]]:
    """
    读取 UE5 内容浏览器当前选中的资产信息列表。
    返回列表项格式: (资产原名, 资产类型名, 资产包路径)
    """
    if unreal is None:
        return []

    results: List[Tuple[str, str, str]] = []
    selected_assets = unreal.EditorUtilityLibrary.get_selected_assets()
    for asset in selected_assets:
        if asset is None:
            continue
        asset_name = asset.get_name()
        asset_class = asset.get_class().get_name() if asset.get_class() else "Unknown"
        try:
            asset_path = asset.get_path_name()
        except Exception:
            asset_path = asset_name
        results.append((asset_name, asset_class, asset_path))
    return results


def translate_selected_assets() -> List[Dict[str, Any]]:
    """
    读取 UE5 内容浏览器当前选中的资产，在 Output Log 中批量打印：
        原名 (资产类型) --> 中文对照
    并统计总选中数与词典命中数量。
    """
    if unreal is None:
        _log_warning(
            "当前运行在外部 Python 环境（未检测到 unreal 模块）。"
            "请在 UE5 编辑器中通过 Tools -> Execute Python Script 运行以读取选中资产。"
        )
        return []

    glossary = load_glossary()
    selected_items = _collect_selected_editor_assets()

    if not selected_items:
        _log_warning(
            "未检测到选中的资产！请先在内容浏览器（Content Browser）中选中一个或多个资产后再运行。"
        )
        return []

    records: List[Dict[str, Any]] = []
    matched_assets = 0

    _log_info("=" * 68)
    _log_info(f"开始解析选中资产（共 {len(selected_items)} 项，纯只读对照模式）：")

    for asset_name, asset_class, asset_path in selected_items:
        zh_text, hit_count = translate_identifier_with_stats(
            asset_name, glossary=glossary
        )
        class_zh, _ = translate_identifier_with_stats(asset_class, glossary=glossary)
        is_matched = hit_count > 0
        if is_matched:
            matched_assets += 1

        _log_info(f"  {asset_name} ({asset_class}) --> {zh_text}")
        records.append(
            {
                "name": asset_name,
                "asset_class": asset_class,
                "asset_class_zh": class_zh,
                "translation": zh_text,
                "hit_count": hit_count,
                "matched": is_matched,
                "path": asset_path,
            }
        )

    _log_info("-" * 68)
    _log_info(
        f"翻译对照完成：共扫描 {len(selected_items)} 个资产，"
        f"成功匹配词典 {matched_assets} 个，未命中 {len(selected_items) - matched_assets} 个。"
    )
    _log_info("=" * 68)
    return records


def print_chinese_ui_guide() -> str:
    """在控制台 / Output Log 输出 UE5 开启官方简体中文界面的操作路径与实用快捷键。"""
    guide_lines = [
        "=" * 68,
        "UE5 开启官方简体中文界面指引：",
        "  1. 顶部菜单打开: Edit -> Editor Preferences... (编辑 -> 编辑器偏好设置)",
        "  2. 左侧栏选择: General -> Region & Language (通用 -> 区域和语言)",
        "  3. 将 Editor Language (编辑器语言) 切换为: 中文（简体）",
        "  4. 实用技巧: 在蓝图/材质编辑器中，勾选或关注 'Show Friendly Variable Names'，",
        "     遇到中英文教程术语差异时，可随时结合本助手查看资产原名与中文对照。",
        "=" * 68,
    ]
    guide_text = "\n".join(guide_lines)
    for line in guide_lines:
        _log_info(line)
    return guide_text


def export_translation_report(
    output_path: Optional[str] = None,
    sample_identifiers: Optional[Sequence[str]] = None,
) -> Optional[str]:
    """
    将当前选中资产（或离线传入的标识符列表）的中英对照结果导出为 Markdown 或 TXT 清单。
    安全限制：仅允许导出 .md 或 .txt 报告文件，绝不触碰任何工程资产文件。
    """
    glossary = load_glossary()
    rows: List[Dict[str, str]] = []

    if sample_identifiers is not None:
        for item in sample_identifiers:
            zh_text, hits = translate_identifier_with_stats(item, glossary=glossary)
            rows.append(
                {
                    "name": item,
                    "asset_class": "OfflineSample",
                    "translation": zh_text,
                    "status": "已匹配" if hits > 0 else "原样保留",
                }
            )
    elif unreal is not None:
        selected_items = _collect_selected_editor_assets()
        if not selected_items:
            _log_warning("未选中任何资产，取消导出中英对照清单。")
            return None
        for asset_name, asset_class, _ in selected_items:
            zh_text, hits = translate_identifier_with_stats(
                asset_name, glossary=glossary
            )
            rows.append(
                {
                    "name": asset_name,
                    "asset_class": asset_class,
                    "translation": zh_text,
                    "status": "已匹配" if hits > 0 else "原样保留",
                }
            )
    else:
        _log_warning(
            "离线环境下调用 export_translation_report 请传入 sample_identifiers 参数。"
        )
        return None

    if not output_path:
        if unreal is not None:
            saved_dir = unreal.Paths.project_saved_dir()
            output_path = os.path.join(saved_dir, "UE5_ZH_Translation_Report.md")
        else:
            output_path = os.path.abspath("UE5_ZH_Translation_Report.md")

    abs_out = os.path.abspath(output_path)
    _, ext = os.path.splitext(abs_out)
    if ext.lower() not in (".md", ".txt"):
        raise ValueError("出于工程安全保护，报告导出路径仅支持 .md 或 .txt 后缀。")

    os.makedirs(os.path.dirname(abs_out) or ".", exist_ok=True)
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if ext.lower() == ".txt":
        lines = [
            f"UE5 资产与动作配置中英对照清单 (生成时间: {timestamp})",
            "=" * 72,
        ]
        for r in rows:
            lines.append(
                f"{r['name']} ({r['asset_class']}) --> {r['translation']} [{r['status']}]"
            )
        content = "\n".join(lines) + "\n"
    else:
        lines = [
            "# UE5 资产与动作配置中英对照清单",
            "",
            f"- **生成时间**：`{timestamp}`",
            f"- **资产总数**：`{len(rows)}`",
            "",
            "| 原始名称 | 资产类型 | 中文对照说明 | 匹配状态 |",
            "| :--- | :--- | :--- | :--- |",
        ]
        for r in rows:
            safe_name = r["name"].replace("|", "\\|")
            safe_cls = r["asset_class"].replace("|", "\\|")
            safe_zh = r["translation"].replace("|", "\\|")
            lines.append(
                f"| `{safe_name}` | `{safe_cls}` | {safe_zh} | {r['status']} |"
            )
        content = "\n".join(lines) + "\n"

    with open(abs_out, "w", encoding="utf-8") as f:
        f.write(content)

    _log_info(f"已导出中英对照清单至: {abs_out}")
    return abs_out


if __name__ == "__main__":
    if unreal is not None:
        # 在 UE5 中通过 Tools -> Execute Python Script 直接执行本脚本时：
        translate_selected_assets()
        print_chinese_ui_guide()
    else:
        # 在普通 Python 命令行直接运行时的快速演示：
        demo_names = [
            "ABP_Hero_Locomotion_Jump",
            "BS_Walk_Run_BlendSpace",
            "AM_Player_Attack_Combo",
            "CR_Mannequin_FootIK",
            "IsFalling",
            "MI_Character_Emissive",
        ]
        _log_info("当前为离线演示模式（未在 UE5 进程内）：")
        for demo in demo_names:
            _log_info(f"  {demo} --> {translate_identifier(demo)}")
        print_chinese_ui_guide()
