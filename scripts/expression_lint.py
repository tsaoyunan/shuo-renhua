#!/usr/bin/env python3
"""Advisory Chinese expression lint. It does not estimate an AI-detection rate."""

import argparse
import json
import re
import sys
from pathlib import Path

RULES = [
    ("连接词", r"首先|其次|再次|此外|与此同时|值得注意的是|综上所述|总而言之|归根结底", "能靠事实顺序推进时，删掉机械过渡。"),
    ("序号式分点", r"(?m)^[ \t]*(?:\d+[.、]|[（(]\s*\d+\s*[）)]|(?:\*\*)?第[一二三四五六七八九十]+[，,、])", "公开平台正文改用粗体短判断和自然段；用户明确要求编号时忽略此提示。"),
    ("抽象大词", r"赋能|抓手|闭环|底层逻辑|降本增效|数字化转型|情绪价值|生活质感|仪式感|松弛感|深度融合|显著提升|大幅降低", "检查能否换成具体对象、动作或结果；专业术语不要误删。"),
    ("强行洞察", r"不是[^。！？\n]{1,24}而是|不仅是[^。！？\n]{1,24}更是|从本质上说|这背后反映的是|核心就一句话|说人话就是", "若前后并不冲突或没有新增判断，改成直接叙述。"),
    ("无效平衡", r"既要[^。！？\n]{1,40}也要|不能盲目乐观[^。！？\n]{0,30}不必过度悲观|好的一面[^。！？\n]{0,40}不好的一面", "把平衡句改成有边界的判断、具体风险或优先级。"),
    ("强行升华", r"未来可期|意义所在|更好的自己|每个人都有选择的权利|岁月静好|人间值得", "检查能否收在事实、动作、问题或朴素判断。"),
    ("高频口头转场", r"说白了|换句话说|其实很简单|不得不说|话说回来", "少量使用可以，反复出现会显得像统一模板。"),
]


def configure_stdio():
    for stream in (sys.stdout, sys.stdin):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def snippets(text, pattern, limit=4):
    return [match.group(0).strip() for match in list(re.finditer(pattern, text, re.IGNORECASE))[:limit]]


def lint(text):
    findings = []
    for name, pattern, advice in RULES:
        matches = snippets(text, pattern)
        if matches:
            findings.append({"type": name, "count": len(list(re.finditer(pattern, text, re.IGNORECASE))), "examples": matches, "advice": advice})

    for name, symbol, threshold, advice in [
        ("破折号偏密", "——", 3, "只保留真正需要插入解释或停顿的位置。"),
        ("连续感叹号", "！", 4, "检查是否在用标点代替事实和情绪铺垫。"),
    ]:
        count = text.count(symbol)
        if count >= threshold:
            findings.append({"type": name, "count": count, "examples": [], "advice": advice})

    sentences = [s.strip() for s in re.split(r"[。！？!?；;\n]+", text) if len(s.strip()) >= 2]
    lengths = [len(re.sub(r"\s", "", sentence)) for sentence in sentences]
    if len(lengths) >= 5 and max(lengths) - min(lengths) <= 4:
        findings.append({"type": "句长过于均匀", "count": len(lengths), "examples": lengths, "advice": "按信息重点调整长短，不要为了变化而全写碎句。"})

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    paragraph_lengths = [len(re.sub(r"\s", "", p)) for p in paragraphs]
    if len(paragraph_lengths) >= 3 and min(paragraph_lengths) > 0 and max(paragraph_lengths) / min(paragraph_lengths) < 1.2:
        findings.append({"type": "段长过于均匀", "count": len(paragraph_lengths), "examples": paragraph_lengths, "advice": "重要处展开，次要处压缩；教程和表格不必机械打散。"})

    repeated_sentences = {}
    for sentence in sentences:
        normalized = re.sub(r"\s", "", sentence)
        if len(normalized) >= 6:
            repeated_sentences[normalized] = repeated_sentences.get(normalized, 0) + 1
    repeated = [s for s, count in repeated_sentences.items() if count > 1]
    if repeated:
        findings.append({"type": "完整句重复", "count": len(repeated), "examples": repeated[:3], "advice": "若非刻意强调，删掉重复表达。"})

    return {
        "characters": len(text),
        "sentences": len(sentences),
        "paragraphs": len(paragraphs),
        "finding_count": len(findings),
        "findings": findings,
        "note": "这些只是表达痕迹提示，不是 AI 概率或质量总分；必须结合体裁、平台和语境判断。",
    }


def main():
    configure_stdio()
    parser = argparse.ArgumentParser(description="提示中文文本中的模板化表达痕迹，不检测 AI 率")
    parser.add_argument("path", nargs="?", type=Path, help="UTF-8 文本文件；省略时读取标准输入")
    parser.add_argument("--text", help="直接检查一段文字")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    if args.text is not None and args.path is not None:
        parser.error("文件路径和 --text 只能二选一")
    if args.text is not None:
        text = args.text
    elif args.path is not None:
        if not args.path.is_file():
            parser.error(f"文件不存在：{args.path}")
        text = args.path.read_text(encoding="utf-8-sig")
    else:
        text = sys.stdin.read()
    if not text.strip():
        parser.error("没有可检查的文本")

    result = lint(text)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    print(f"文本：{result['characters']} 字符，{result['sentences']} 句，{result['paragraphs']} 段")
    print(f"发现 {result['finding_count']} 类可复查痕迹：")
    if not result["findings"]:
        print("- 未命中内置提示规则。仍需人工检查事实、判断、作者声音和场景适配。")
    for finding in result["findings"]:
        print(f"\n- {finding['type']}（{finding['count']}）")
        if finding["examples"]:
            print(f"  例：{finding['examples']}")
        print(f"  建议：{finding['advice']}")
    print(f"\n说明：{result['note']}")


if __name__ == "__main__":
    main()
