# -*- coding: utf-8 -*-
"""
UE5 中文化助手离线自测脚本 (test_glossary.py)
无需启动 UE5，直接在命令行运行 `python test_glossary.py` 即可验证词典语法、智能拆词、容错回退与报告导出。
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest

import init_unreal
import ue5_zh_helper


class TestUE5ZhHelper(unittest.TestCase):
    """验证词典完整性、拆词翻译准确性与离线容错能力。"""

    def setUp(self) -> None:
        self.glossary_path = ue5_zh_helper.get_default_glossary_path()
        self.glossary = ue5_zh_helper.load_glossary(
            self.glossary_path, force_reload=True
        )

    def test_01_glossary_json_valid_and_required_terms(self) -> None:
        """测试 glossary_ue5_zh.json 可正常 json.load 且覆盖任务书要求的核心术语。"""
        self.assertTrue(
            os.path.isfile(self.glossary_path),
            f"词典文件不存在: {self.glossary_path}",
        )
        with open(self.glossary_path, "r", encoding="utf-8") as f:
            raw = json.load(f)

        self.assertIsInstance(raw, dict)
        for section in ("prefixes", "animation", "blueprint", "materials_and_assets"):
            self.assertIn(section, raw, f"词典缺少模块分组: {section}")

        required_prefixes = [
            "ABP_", "AM_", "AS_", "A_", "BS_", "CR_",
            "BP_", "M_", "MI_", "T_", "SM_", "SK_",
        ]
        for p in required_prefixes:
            self.assertIn(p, self.glossary["prefixes"], f"缺少资产前缀: {p}")

        required_terms = [
            # 动画与动作配置
            "Locomotion", "Idle", "Walk", "Run", "Sprint", "Jump", "Fall",
            "Land", "Crouch", "Dodge", "Attack", "BlendSpace", "AnimMontage",
            "AnimSequence", "AnimBlueprint", "StateMachine", "State",
            "Transition", "Entry", "Conduit", "Slot", "RootMotion",
            "AimOffset", "ControlRig", "IK", "FK", "Retarget", "Bone",
            "Socket", "Notify", "Curve", "Speed", "Direction", "Velocity",
            "Acceleration", "IsFalling", "IsAccelerating", "ShouldMove",
            "GroundSpeed",
            # 蓝图与流程节点
            "EventGraph", "ConstructionScript", "EventBeginPlay", "EventTick",
            "CastTo", "Branch", "Sequence", "Delay", "Timeline", "FlipFlop",
            "Gate", "ForEachLoop", "Variable", "Function", "Macro", "Interface",
            # 材质
            "Material", "Instance", "BaseColor", "Roughness", "Metallic",
            "Normal", "Emissive", "Opacity",
        ]
        for term in required_terms:
            self.assertIn(
                term.lower(),
                self.glossary["terms_lower"],
                f"缺少核心词条: {term}",
            )

    def test_02_translate_typical_identifiers(self) -> None:
        """测试典型 UE5 资产命名、驼峰变量与下划线复合名称的智能拆词翻译。"""
        cases = [
            (
                "ABP_Hero_Locomotion_Jump",
                "[动画蓝图] Hero 移动/基础动作 跳跃",
            ),
            (
                "ABP_Player_Locomotion",
                "[动画蓝图] 玩家 移动/基础动作",
            ),
            (
                "BS_Walk_Run_BlendSpace",
                "[混合空间] 行走 奔跑 混合空间",
            ),
            (
                "IsFalling",
                "是否下落中",
            ),
            (
                "MI_Character_Emissive",
                "[材质实例] 角色 自发光",
            ),
            (
                "CR_Hero_FootIK_ControlRig",
                "[控制绑定] Hero 脚部IK 控制绑定",
            ),
            (
                "AM_Enemy_Dodge_RootMotion",
                "[动画蒙太奇] 敌人 闪避 根运动",
            ),
            (
                "/Game/Characters/Hero/Animations/AS_JumpStart_Loop.AS_JumpStart_Loop",
                "[动画序列] 起跳 循环",
            ),
        ]

        for raw_name, expected in cases:
            actual = ue5_zh_helper.translate_identifier(
                raw_name, glossary=self.glossary
            )
            self.assertEqual(
                actual,
                expected,
                f"翻译结果不符: {raw_name} -> 实际 '{actual}', 期望 '{expected}'",
            )

    def test_03_camel_case_phrase_matching(self) -> None:
        """测试复合驼峰词根（如 CustomAnimMontage、CheckShouldMove）能正确贪心拆词。"""
        res1 = ue5_zh_helper.translate_identifier(
            "CustomAnimMontage", glossary=self.glossary
        )
        self.assertEqual(res1, "Custom 动画蒙太奇")

        res2 = ue5_zh_helper.translate_identifier(
            "CheckShouldMove01", glossary=self.glossary
        )
        self.assertEqual(res2, "Check 是否应当移动 01")

    def test_04_fallback_when_glossary_missing_or_corrupted(self) -> None:
        """测试外部词典缺失或 JSON 损坏时能自动回退至内置最小词典且不抛异常。"""
        missing_glossary = ue5_zh_helper.load_glossary(
            "non_existent_glossary_file_12345.json", force_reload=True
        )
        self.assertEqual(
            ue5_zh_helper.translate_identifier(
                "ABP_Hero_Locomotion_Jump", glossary=missing_glossary
            ),
            "[动画蓝图] Hero 移动/基础动作 跳跃",
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            bad_json = os.path.join(tmp_dir, "broken.json")
            with open(bad_json, "w", encoding="utf-8") as f:
                f.write("{ invalid json !!! ")

            fallback_glossary = ue5_zh_helper.load_glossary(
                bad_json, force_reload=True
            )
            self.assertIn("abp_", {k.lower() for k in fallback_glossary["prefixes"]})

        # 恢复默认缓存
        ue5_zh_helper.load_glossary(self.glossary_path, force_reload=True)

    def test_05_offline_report_export_and_menu_graceful_degrade(self) -> None:
        """测试离线导出 Markdown 对照报告以及 init_unreal 脱离 UE5 时的优雅降级。"""
        self.assertFalse(init_unreal.register_zh_helper_menu())

        with tempfile.TemporaryDirectory() as tmp_dir:
            report_md = os.path.join(tmp_dir, "sample_report.md")
            out_path = ue5_zh_helper.export_translation_report(
                output_path=report_md,
                sample_identifiers=[
                    "ABP_Player_Locomotion",
                    "BS_Walk_Run_BlendSpace",
                ],
            )
            self.assertEqual(out_path, os.path.abspath(report_md))
            self.assertTrue(os.path.isfile(report_md))
            with open(report_md, "r", encoding="utf-8") as f:
                text = f.read()
            self.assertIn("ABP_Player_Locomotion", text)
            self.assertIn("[动画蓝图] 玩家 移动/基础动作", text)


def print_showcase_examples() -> None:
    """打印真实 UE5 动作配置与资产命名的中英对照示例输出。"""
    glossary = ue5_zh_helper.load_glossary(force_reload=True)
    examples = [
        "ABP_Hero_Locomotion_Jump",
        "ABP_Player_Locomotion",
        "BS_Walk_Run_BlendSpace",
        "AM_Player_Attack_RootMotion",
        "CR_Hero_FootIK_ControlRig",
        "StateMachine_Locomotion_Transition",
        "IsFalling",
        "MI_Character_Emissive",
    ]
    print("\n" + "=" * 72)
    print("UE5 动作配置与资产中文化对照实测示例：")
    print("-" * 72)
    for name in examples:
        zh = ue5_zh_helper.translate_identifier(name, glossary=glossary)
        print(f"  {name:<36} --> {zh}")
    print("=" * 72 + "\n")


if __name__ == "__main__":
    print_showcase_examples()
    unittest.main(verbosity=2)
