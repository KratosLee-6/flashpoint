#!/usr/bin/env python3
"""
画语小精灵 · 画作 AI 评测器
调用 minimax vision(或 mmx CLI)对儿童画作进行 4 维度评分

用法:
    # 标准调用(用 minimax API 直连)
    python3 evaluator.py ~/Pictures/p1.jpg --age 8 --name 小明 --theme "海底世界"

    # 强制使用 mmx CLI(本地安装时)
    python3 evaluator.py ~/Pictures/p1.jpg --age 8 --use-mmx

    # 输出 JSON
    python3 evaluator.py ~/Pictures/p1.jpg --age 8 --json

    # 直接写入数据库
    python3 evaluator.py ~/Pictures/p1.jpg --age 8 --name 小明 --theme "海底世界" --save
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

# 订阅系统
sys.path.insert(0, str(Path(__file__).parent))
try:
    from subscription import check_usage_limit, HUAYU_HOME
    SUBSCRIPTION_ENABLED = True
except ImportError:
    SUBSCRIPTION_ENABLED = False

# ============ Prompt 模板 ============

PROMPT_TEMPLATES = {
    "3-6": """你是一位经验丰富的儿童美术教育专家。请分析这幅 3-6 岁孩子的画作。

【评价维度】(每项 0-5 分,5 分制)

1. **审美感知**(0-5):色彩运用/线条韵律/形状组合/空间布局
   - 3 岁:能选喜欢的颜色
   - 4 岁:能发现冷暖色
   - 5 岁:能感受对比色
   - 6 岁:能描述"颜色让我感到什么"

2. **艺术表现**(0-5):媒材运用/技法探索/完成度
   - 3 岁:涂鸦为主
   - 4 岁:开始有封闭图形
   - 5 岁:能画人物(头+四肢)
   - 6 岁:能画有细节的场景

3. **创意实践**(0-5):主题独特性/想象元素/故事性
   - 给画命名 → 自创故事情节 → 自创"想象中的事物"

4. **文化理解**(0-5):节日/传统元素/情感传递
   - 模仿家人 → 模仿动画角色 → 节日/传统元素

【输出格式】严格的 JSON,不要有其他文字:
```json
{
  "审美感知": {"score": 4.2, "comment": "暖冷色对比强烈"},
  "艺术表现": {"score": 3.8, "comment": "蜡笔叠色有层次"},
  "创意实践": {"score": 4.5, "comment": "自创会发光的鱼"},
  "文化理解": {"score": 3.5, "comment": "海洋元素丰富"},
  "highlights": ["亮点 1", "亮点 2", "亮点 3"],
  "suggestions": ["建议 1(给家长的具体行动)", "建议 2", "建议 3"],
  "summary": "一句话总结这幅画(50-80 字)"
}
```
""",

    "7-9": """你是一位经验丰富的儿童美术教育专家。请分析这幅 7-9 岁孩子的画作。

【评价维度】(每项 0-5 分,5 分制)

1. **审美感知**:色彩感知/线条韵律/构图意识/形式美感
   - 7 岁:认识三原色三间色
   - 8 岁:感受冷暖色对比
   - 9 岁:理解对比/协调

2. **艺术表现**:媒材选择/基础技法/细节刻画/完成度
   - 7 岁:基础线条(直线/曲线/折线)
   - 8 岁:基础形状组合
   - 9 岁:多种媒材尝试

3. **创意实践**:主题构思/原创元素/个性化表达
   - 临摹为主 → 临摹+简单创作 → 加入个人想法

4. **文化理解**:中外名画/艺术背景/评述能力
   - 认识名画 → 了解背景 → 尝试"评画"

【输出格式】严格的 JSON:
```json
{
  "审美感知": {"score": 4.0, "comment": "..."},
  "艺术表现": {"score": 3.5, "comment": "..."},
  "创意实践": {"score": 4.5, "comment": "..."},
  "文化理解": {"score": 3.5, "comment": "..."},
  "highlights": ["亮点 1", "亮点 2"],
  "suggestions": ["具体建议 1", "建议 2", "建议 3"],
  "summary": "一句话总结(50-80 字)"
}
```
""",

    "10-12": """你是一位经验丰富的儿童美术教育专家。请分析这幅 10-12 岁孩子的画作。

【评价维度】(每项 0-5 分,5 分制)

1. **审美感知**:构图意识/形式美感/风格感知
   - 感受构图 → 理解形式美感 → 能分析作品风格

2. **艺术表现**:基础构图/媒材熟练度/个人风格
   - 掌握基础构图 → 主题创作 → 个人风格雏形

3. **创意实践**:主题深度/系列创作/跨学科
   - 主题创作 → 系列创作 → 跨学科创作

4. **文化理解**:美术史/艺术与社会/艺术观
   - 中外美术史 → 艺术与社会 → 自己的艺术观

【输出格式】严格的 JSON:
```json
{
  "审美感知": {"score": 4.5, "comment": "..."},
  "艺术表现": {"score": 4.0, "comment": "..."},
  "创意实践": {"score": 4.2, "comment": "..."},
  "文化理解": {"score": 3.8, "comment": "..."},
  "highlights": ["亮点 1", "亮点 2"],
  "suggestions": ["具体建议 1", "建议 2", "建议 3"],
  "summary": "一句话总结(50-80 字)"
}
```
""",
}


def get_age_range(age: int) -> str:
    """根据年龄返回区间键"""
    if age <= 6:
        return "3-6"
    elif age <= 9:
        return "7-9"
    elif age <= 12:
        return "10-12"
    else:
        return "7-9"  # 默认 fallback


# ============ 调用后端 ============

def call_minimax_vision(image_path: str, prompt: str) -> dict:
    """调用 minimax anthropic 兼容 API"""
    api_key = os.environ.get("ANTHROPIC_API_KEY", "") or os.environ.get(
        "MINIMAX_API_KEY", ""
    )
    base_url = os.environ.get(
        "ANTHROPIC_BASE_URL", "https://api.minimaxi.com/anthropic"
    )
    model = os.environ.get("ANTHROPIC_MODEL", "MiniMax-M2.7")

    if not api_key:
        return {
            "error": "未配置 API key,请设置环境变量 ANTHROPIC_API_KEY 或 MINIMAX_API_KEY",
            "fallback": True,
        }

    import base64
    with open(image_path, "rb") as f:
        image_data = base64.b64encode(f.read()).decode("utf-8")

    # 检测图片 MIME 类型
    ext = Path(image_path).suffix.lower()
    mime = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }.get(ext, "image/jpeg")

    import httpx

    payload = {
        "model": model,
        "max_tokens": 2000,
        "system": "你是儿童美术教育专家,严格按用户要求输出 JSON。",
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": mime,
                            "data": image_data,
                        },
                    },
                    {"type": "text", "text": prompt},
                ],
            }
        ],
    }

    try:
        with httpx.Client(timeout=60) as client:
            resp = client.post(
                f"{base_url}/v1/messages",
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json=payload,
            )

        if resp.status_code != 200:
            return {
                "error": f"API {resp.status_code}: {resp.text[:200]}",
                "fallback": True,
            }

        data = resp.json()
        content = data.get("content", [])
        if isinstance(content, list):
            text = "".join(
                b.get("text", "") for b in content if isinstance(b, dict)
            )
        else:
            text = content

        return parse_json_response(text)

    except Exception as e:
        return {"error": str(e), "fallback": True}


def call_mmx_vision(image_path: str, prompt: str) -> dict:
    """调用本地 mmx CLI(降级方案)"""
    if not shutil.which("mmx"):
        return {
            "error": "mmx CLI 未安装,请使用 minimax 后端或安装 mmx",
            "fallback": True,
        }

    try:
        result = subprocess.run(
            ["mmx", "vision", image_path, prompt],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            return {
                "error": f"mmx vision 失败: {result.stderr[:200]}",
                "fallback": True,
            }
        return parse_json_response(result.stdout)

    except subprocess.TimeoutExpired:
        return {"error": "mmx vision 超时(>120s)", "fallback": True}
    except Exception as e:
        return {"error": str(e), "fallback": True}


def parse_json_response(text: str) -> dict:
    """从 AI 响应中提取 JSON"""
    import re

    # 尝试提取 ```json ... ``` 块
    json_match = re.search(r"```json\s*([\s\S]*?)```", text)
    if json_match:
        try:
            return json.loads(json_match.group(1))
        except json.JSONDecodeError:
            pass

    # 尝试直接解析
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 失败:返回原始文本 + 错误标记
    return {
        "error": "无法解析 JSON 响应",
        "raw_response": text[:1000],
        "fallback": True,
    }


def fallback_evaluation(image_path: str, age: int) -> dict:
    """无 AI 时的占位评估(返回模板 + 提示)"""
    age_range = get_age_range(age)
    return {
        "审美感知": {"score": 0, "comment": "[未调用 AI] 请配置 minimax API key 或 mmx CLI"},
        "艺术表现": {"score": 0, "comment": "[未调用 AI]"},
        "创意实践": {"score": 0, "comment": "[未调用 AI]"},
        "文化理解": {"score": 0, "comment": "[未调用 AI]"},
        "highlights": ["[请先配置 AI 通道]"],
        "suggestions": [
            "设置环境变量 ANTHROPIC_API_KEY 后重试",
            "或安装 mmx CLI: pip install mmx-cli",
        ],
        "summary": f"[占位评估] {age_range} 岁孩子的画作",
        "fallback": True,
    }


# ============ 主入口 ============

def evaluate(image_path: str, age: int, use_mmx: bool = False) -> dict:
    """主评估函数"""
    image_path = os.path.abspath(image_path)
    if not os.path.exists(image_path):
        return {"error": f"图片不存在: {image_path}"}

    age_range = get_age_range(age)
    prompt = PROMPT_TEMPLATES[age_range]

    if use_mmx:
        result = call_mmx_vision(image_path, prompt)
    else:
        result = call_minimax_vision(image_path, prompt)

    if result.get("fallback") or result.get("error"):
        # 第一次失败再试 mmx
        if not use_mmx and shutil.which("mmx"):
            result = call_mmx_vision(image_path, prompt)

    if result.get("fallback") or result.get("error"):
        result = fallback_evaluation(image_path, age)

    result["image_path"] = image_path
    result["age"] = age
    result["age_range"] = age_range
    return result


def main():
    parser = argparse.ArgumentParser(description="画语小精灵 · 画作 AI 评测器")
    parser.add_argument("image", help="图片路径")
    parser.add_argument("--age", type=int, required=True, help="孩子年龄")
    parser.add_argument("--name", help="孩子昵称(配合 --save 写入数据库)")
    parser.add_argument("--theme", default="", help="画作主题")
    parser.add_argument("--use-mmx", action="store_true", help="强制使用 mmx CLI")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--save", action="store_true", help="写入数据库")
    parser.add_argument("--grade", help="年级(写入数据库)")
    parser.add_argument("--class", dest="class_name", help="班级(写入数据库)")
    parser.add_argument("--user", default="default", help="用户标识(用于次数限制)")

    args = parser.parse_args()

    # === 订阅检查(每次评画前) ===
    if SUBSCRIPTION_ENABLED:
        usage = check_usage_limit(args.user, "evaluate", increment=True)
        if not usage["allowed"]:
            print("\n⚠️  试用版次数已达上限!")
            print(f"   本周已用:{usage['used']} / {usage['limit']} 次")
            print(f"\n💡 升级完整版:")
            print(f"   1. 联系作者获取卡券密码")
            print(f"   2. 运行:python3 activate.py <密码>")
            print(f"   3. 立即解锁无限评画")
            sys.exit(1)
        else:
            type_label = "完整版" if usage["is_premium"] else "试用版"
            print(f"\n📊 {type_label} · 评画剩余 {usage['remaining']} / {usage['limit']} 次")

    result = evaluate(args.image, args.age, use_mmx=args.use_mmx)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        # 人性化输出
        print(f"\n🎨 画语小精灵 · 评画报告\n")
        print(f"📷 图片: {args.image}")
        print(f"👶 年龄: {args.age} 岁({result['age_range']})")
        print(f"\n【四维度评分】")
        for dim in ["审美感知", "艺术表现", "创意实践", "文化理解"]:
            if dim in result and isinstance(result[dim], dict):
                score = result[dim].get("score", 0)
                comment = result[dim].get("comment", "")
                print(f"  {dim}: {score}  | {comment}")
        if result.get("highlights"):
            print(f"\n✨ 亮点:")
            for h in result["highlights"]:
                print(f"  • {h}")
        if result.get("suggestions"):
            print(f"\n💡 建议:")
            for s in result["suggestions"]:
                print(f"  • {s}")
        if result.get("summary"):
            print(f"\n📝 总结: {result['summary']}")
        if result.get("error"):
            print(f"\n⚠️  警告: {result['error']}")
        if result.get("fallback"):
            print(f"\n⚠️  当前为占位输出,请配置 AI 通道")

    # 写入数据库
    if args.save and args.name:
        scores = {}
        for dim in ["审美感知", "艺术表现", "创意实践", "文化理解"]:
            if dim in result and isinstance(result[dim], dict):
                scores[dim] = result[dim].get("score", 0)

        highlights = "\n".join(result.get("highlights", []))
        suggestions = "\n".join(result.get("suggestions", []))

        # 调 student_db.py
        student_db = Path(__file__).parent / "student_db.py"
        cmd = [
            sys.executable,
            str(student_db),
            "add",
            "--name", args.name,
            "--age", str(args.age),
            "--image-path", args.image,
            "--scores", json.dumps(scores, ensure_ascii=False),
            "--highlights", highlights,
            "--suggestions", suggestions,
        ]
        if args.theme:
            cmd.extend(["--theme", args.theme])
        if args.grade:
            cmd.extend(["--grade", args.grade])
        if args.class_name:
            cmd.extend(["--class", args.class_name])

        subprocess.run(cmd)


if __name__ == "__main__":
    main()