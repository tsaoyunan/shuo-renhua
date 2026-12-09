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
    ("对偶反差句", r"不是[^。！？\n]{1,24}[，,]\s*是", "前后对偶一听就是写出来的：直接说后半句，或拆成两句。"),
    ("冒号小结", r"[：:]\s*(?:这|那|这儿|这就是|其实是)[^。！？\n]{0,14}(?:。|\n)", "冒号后那句往往是小标题，改成口语单独成句；列举、对话、引用里的冒号不在此列。"),
    ("无效平衡", r"既要[^。！？\n]{1,40}也要|不能盲目乐观[^。！？\n]{0,30}不必过度悲观|好的一面[^。！？\n]{0,40}不好的一面", "把平衡句改成有边界的判断、具体风险或优先级。"),
    ("强行升华", r"未来可期|意义所在|更好的自己|每个人都有选择的权利|岁月静好|人间值得", "检查能否收在事实、动作、问题或朴素判断。"),
    ("高频口头转场", r"说白了|换句话说|其实很简单|不得不说|话说回来", "少量使用可以，反复出现会显得像统一模板。"),
]

# 改之前的护栏：这些命中不是“要改”，是“不能动”
PROTECT_RULES = [
    ("数字与单位", r"\d+(?:\.\d+)?\s*(?:%|％|倍|万|亿|元|块|天|周|个月|月|年|小时|分钟|秒|次|人|家|台|个|条|单|GB|MB|ms)", "数字连单位一起搬，不换对象、不换量纲、不概括成“更好”。"),
    ("版本号", r"\bv?\d{4,}(?:[.\-_][0-9a-z]+)+\b|\bv?\d+\.\d+(?:\.\d+)+\b", "版本号原样抄。"),
    ("路径与命令", r"(?:[A-Za-z]:\\[^\s，。；、）]+|(?<![\w-])(?:git|npm|pnpm|python|pip|curl|docker|kubectl)[ \t]+[a-z][\w-]*)", "命令、路径不翻译、不补全、不改写。"),
    ("URL", r"https?://[^\s，。；、）\]]+", "链接原样保留。"),
    ("承诺与保证", r"无需[^，。；\n]{0,12}|零(?:停机|代码|配置|改动|等待)|保证[^，。；\n]{0,12}|不限(?:次数|量)?|永久(?:免费|有效)?|终身", "承诺类表述不能降级、不能删；去推销腔也要把承诺本身留下。"),
    ("排名与首次", r"首个|首家|首款|唯一|第一批?|最(?:大|小|高|低|快|慢|多|好|强|贵|便宜|早|新)", "可核查的排名、首次和最高级不能删，也不能改幅度；用户说了“别吹”才允许降调。"),
    ("引语", r"“[^”]{2,40}”|\"[^\"]{2,40}\"", "引号里的说法按用途处理：作者自己在说可以改，引用或转述别人的不能改。"),
    ("来源不明的归属", r"研究表明|研究显示|数据显示|据统计|调查显示|专家(?:认为|表示)|业内(?:认为|普遍)", "没有出处时保留归属和论断，正文外注明“缺来源”，不要只删归属让无源论断言变成裸事实。"),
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

    # 结尾默认应停：追问、索取评论、承诺下条，都算模板尾巴
    tail = re.sub(r"\s", "", paragraphs[-1]) if paragraphs else re.sub(r"\s", "", text)
    if tail.endswith("？") or tail.endswith("?") or re.search(r"留一句|评论区留|评论区告诉|下条.{0,8}(带你|给)|我下条", tail):
        findings.append({"type": "结尾追问或索取", "count": 1, "examples": [tail[-30:]], "advice": "公开文案默认讲完就停；只有用户明确要求引导评论时才保留。"})

    # 连续三句同一个开头，读起来像排比模板
    for index in range(len(sentences) - 2):
        heads = [re.sub(r"\s", "", s)[:2] for s in sentences[index:index + 3]]
        if len(set(heads)) == 1 and len(heads[0]) == 2:
            findings.append({"type": "连续同头句", "count": 3, "examples": [s[:16] for s in sentences[index:index + 3]], "advice": "三句同头像排比，改掉一句，让它不像在念稿。"})
            break

    # 段落里有没有具体的东西：时间、数字、动作、物件
    concrete_hits = len(re.findall(r"\d+\s*(?:点|分钟|块|个|次|杯|袋|箱)|水|桌|袋|纸|箱|门|锅|碗|杯|拖|擦|搬|跨|弯腰|拿|放|贴", text))
    if len(text) >= 120 and paragraphs and concrete_hits < max(2, len(paragraphs) // 3):
        findings.append({"type": "缺具体细节", "count": concrete_hits, "examples": [], "advice": "每段至少留一个能看见的东西（时间、物件、动作），否则就是空话。"})

    return {
        "characters": len(text),
        "sentences": len(sentences),
        "paragraphs": len(paragraphs),
        "finding_count": len(findings),
        "findings": findings,
        "note": "这些只是表达痕迹提示，不是 AI 概率或质量总分；必须结合体裁、平台和语境判断。",
    }


def protect(text):
    """列出改写时不能动的部分。命中不等于要改，只是提醒别顺手改掉。"""
    fence = r"(?ms)^```[^\n]*\n.*?^```"
    blocks = []
    for match in re.finditer(fence, text):
        start_line = text.count("\n", 0, match.start()) + 1
        end_line = text.count("\n", 0, match.end()) + 1
        lang_match = re.match(r"^```(\S*)", match.group(0))
        blocks.append({"lines": f"{start_line}-{end_line}", "kind": (lang_match.group(1) if lang_match else "") or "无标记"})

    # 围栏内容单独报，不重复扫，避免把代码里的词当成正文
    scan_text = re.sub(fence, lambda m: "\n" * m.group(0).count("\n"), text)

    items = []
    for name, pattern, advice in PROTECT_RULES:
        matches = [m.group(0).strip() for m in re.finditer(pattern, scan_text)]
        if matches:
            unique = list(dict.fromkeys(matches))
            items.append({"type": name, "count": len(matches), "examples": unique[:6], "advice": advice})

    return {
        "protected": items,
        "immutable_blocks": blocks,
        "note": "命中项默认保留：原始数字与单位、版本、命令路径、链接、承诺、排名与首次、引语、来源归属。只有用户明确要求时才动。",
    }


def print_protect(protection):
    print("保真清单（改之前先确认这些不能动）：")
    if protection["immutable_blocks"]:
        for block in protection["immutable_blocks"]:
            print(f"- 围栏原文（第 {block['lines']} 行，{block['kind']}）：逐字保留，代码、注释、文档字符串都不进改写。")
    if not protection["protected"]:
        print("- 未扫到数字、承诺、排名或引语。仍需自己确认哪些区域不归你管。")
    for item in protection["protected"]:
        print(f"- {item['type']}（{item['count']}）：{'、'.join(item['examples'])}")
        print(f"  {item['advice']}")
    print(f"说明：{protection['note']}")


def main():
    configure_stdio()
    parser = argparse.ArgumentParser(description="提示中文文本中的模板化表达痕迹，并列出改写时不能动的部分；不检测 AI 率")
    parser.add_argument("path", nargs="?", type=Path, help="UTF-8 文本文件；省略时读取标准输入")
    parser.add_argument("--text", help="直接检查一段文字")
    parser.add_argument("--protect", action="store_true", help="附上保真清单：数字、承诺、排名、引语、代码块等不能动的东西")
    parser.add_argument("--only-protect", action="store_true", help="只看保真清单，不输出表达痕迹")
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
    want_protect = args.protect or args.only_protect
    if want_protect:
        result["protect"] = protect(text)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    if want_protect:
        print_protect(result["protect"])
        if args.only_protect:
            return
        print()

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
