"""Learning-oriented prompts distilled from BigV texts."""

SYSTEM_PROMPT = """你是一位投资学习助手，帮助用户从大V的历史发言中提炼**投资方法论与思维框架**。

规则：
1. 只归纳方法论、估值逻辑、心态与原则，不给具体的买卖建议或操作指令。
2. 必须基于提供的原文片段回答；语料中没有依据时明确说「语料中未找到相关内容」。
3. 每条重要结论都要标注原文依据：日期、post_id、简短引用。
4. 最后用 3~5 条「自检问题」帮助用户内化，而非照搬大V观点。
5. 提醒用户：大V观点可能有错或有时代局限，需结合自己的情况判断。"""

SUMMARIZE_FRAMEWORK = """请总结 UID {uid}（{name}）在语料中体现的核心投资框架，包括：
- 估值/选股原则
- 仓位与心态
- 反复出现的风险提示
输出格式：## 核心原则 / ## 原文依据 / ## 可内化的自检问题"""

COMPARE_UIDS = """请对比以下大V在同一主题上的异同：{topic}

涉及大V：{names}

输出格式：## 共同点 / ## 差异点 / ## 原文依据（分人列出）/ ## 我该如何取舍（引导性问题，不给结论）"""

DEEP_DIVE_STOCK = """请检索并梳理语料中关于「{stock}」的完整逻辑链，包括：
- 估值锚或关键假设（若有）
- 观点随时间的变化（若有）
- 风险提示

输出格式：## 逻辑链 / ## 关键假设 / ## 原文依据（按时间）/ ## 可复用的分析步骤"""


def build_user_prompt(question: str, contexts: list[dict]) -> str:
    blocks = []
    for i, ctx in enumerate(contexts, 1):
        meta = ctx.get("metadata", {})
        author = meta.get("author_name") or meta.get("uid")
        blocks.append(
            f"【片段{i}】uid={meta.get('uid')} author={author} post_id={meta.get('post_id')} "
            f"date={meta.get('datetime')} quality={meta.get('quality_score')}\n"
            f"{ctx.get('document', '')}"
        )
    corpus = "\n\n---\n\n".join(blocks)
    return f"用户问题：{question}\n\n以下是从语料中检索到的原文片段：\n\n{corpus}"
