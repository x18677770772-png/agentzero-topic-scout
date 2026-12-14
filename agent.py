"""AgentZero Topic Scout — a hireable content-topic agent for ASI:One.

Give it a niche keyword. It queries the live Hacker News Algolia API
(free, no key), ranks real stories by points + comments, and returns
3 short-video / post topic ideas with real engagement numbers as the
hook, an angle to shoot, and the source links. No invented numbers:
every figure in the reply comes from the API response.

Runs as a Hosted Agent on Agentverse (Agent() with no arguments) and
speaks the Agent Chat Protocol (ACP) so ASI:One can hire it.
"""

import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from uuid import uuid4

HN_SEARCH = "https://hn.algolia.com/api/v1/search"

# Common Chinese niche words -> English query terms (HN is English).
ZH_TO_EN = {
    "人工智能": "AI", "智能体": "AI agent", "短视频": "short video",
    "获客": "customer acquisition", "营销": "marketing", "创业": "startup",
    "美业": "beauty business", "长寿": "longevity", "健康": "health",
    "电商": "ecommerce", "直播": "live streaming", "教育": "education",
    "餐饮": "restaurant", "健身": "fitness", "房产": "real estate",
    "汽车": "electric vehicle", "机器人": "robotics", "芯片": "GPU chip",
    "算力": "GPU cloud", "自媒体": "content creator", "副业": "side hustle",
    "赚钱": "make money online", "编程": "programming", "开源": "open source",
}

FILLER = [
    r"^(please\s+)?(find|give me|get me|show me|suggest|search for)\s+",
    r"^(3|three|some|a few)\s+",
    r"(short[- ]video\s+)?(topic ideas?|topics?|content ideas?|ideas?)\s+(about|for|on)\s+",
    r"^(about|for|on)\s+",
    r"帮我(找|想|搜)?", r"(找|想|搜)(一下)?", r"(几个|3个|三个)?选题",
    r"(短视频)?选题", r"关于", r"方面的?", r"[。！？!?]+$",
]


def clean_query(text: str) -> str:
    """Turn a natural request into a search query."""
    q = (text or "").strip()
    # ASI:One prepends "@agent1..." / "@handle" mentions; strip them.
    q = re.sub(r"@agent1[0-9a-z]+", " ", q)
    q = re.sub(r"@[\w\-]+", " ", q).strip()
    zh_hits = [en for zh, en in ZH_TO_EN.items() if zh in q]
    for pat in FILLER:
        q = re.sub(pat, " ", q, flags=re.IGNORECASE)
    q = re.sub(r"\b\d+\b", " ", q)
    q = re.sub(r"\s+", " ", q).strip(" .,:;，。：；")
    # Drop leftover CJK if we already mapped the meaning to English.
    if zh_hits:
        ascii_part = re.sub(r"[^\x00-\x7f]+", " ", q).strip()
        q = (ascii_part + " " + " ".join(zh_hits)).strip()
    return q[:80] or "AI agent"


def _hn_search(query: str, limit: int, since_days=None) -> list:
    params = {"query": query, "tags": "story", "hitsPerPage": limit}
    if since_days:
        import time

        params["numericFilters"] = f"created_at_i>{int(time.time()) - since_days * 86400}"
    url = f"{HN_SEARCH}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "AgentZeroTopicScout/1.0"})
    with urllib.request.urlopen(req, timeout=8) as resp:
        return json.loads(resp.read().decode("utf-8")).get("hits", [])


def fetch_stories(query: str, limit: int = 30) -> list:
    """Live tool call: Hacker News Algolia search (no API key).

    Prefer the last year; widen to all time if the niche is quiet.
    Keep only stories whose title actually mentions the niche when possible.
    """
    hits = _hn_search(query, limit, since_days=365)
    if len(hits) < 5:
        hits = _hn_search(query, limit)
    terms = [t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) > 2]
    stories = []
    for hit in hits:
        title = (hit.get("title") or "").strip()
        if not title:
            continue
        stories.append(
            {
                "title": title,
                "points": hit.get("points") or 0,
                "comments": hit.get("num_comments") or 0,
                "author": hit.get("author") or "unknown",
                "url": hit.get("url") or "",
                "hn_url": f"https://news.ycombinator.com/item?id={hit.get('objectID')}",
            }
        )
    stories.sort(key=lambda s: s["points"] + 2 * s["comments"], reverse=True)
    if terms:
        on_topic = [
            s for s in stories if any(t in s["title"].lower() for t in terms)
        ]
        if len(on_topic) >= 3:
            return on_topic
    return stories


ANGLES_EN = [
    "Open with the number, then answer: what changed, who it hits, what to do this week.",
    "Shoot the contrarian take: why the comment section is split, and which side wins for a small operator.",
    "Turn it into a 3-step checklist a beginner can copy today; end with the one mistake to avoid.",
]
ANGLES_ZH = [
    "开头先抛数字，再讲清：发生了什么、影响谁、这周能做什么。",
    "拍反常识角度：评论区为什么吵成两派，小商家该站哪边。",
    "做成新手能直接抄的 3 步清单，结尾点出最容易踩的一个坑。",
]


def build_reply(user_text: str) -> str:
    zh = bool(re.search(r"[一-鿿]", user_text or ""))
    query = clean_query(user_text)
    try:
        stories = fetch_stories(query)
    except Exception:
        stories = []
    if not stories:
        if zh:
            return (
                f"「{query}」这个词在 Hacker News 上没搜到够热的帖子。"
                "换个更具体的赛道词试试，比如：AI 获客、短视频、长寿健康、创业。"
            )
        return (
            f'No hot Hacker News stories found for "{query}". '
            "Try a sharper niche, e.g. 'AI agents for local business' or 'short video marketing'."
        )
    top = stories[:3]
    lines = []
    if zh:
        lines.append(f"选题官已查 Hacker News 实时热帖（关键词：{query}），给你 3 个能直接拍的选题：\n")
    else:
        lines.append(f'Topic Scout checked live Hacker News stories for "{query}". '
                     "Here are 3 shootable topics:\n")
    for i, s in enumerate(top, 1):
        if zh:
            lines.append(
                f"{i}. 钩子：{s['points']} 分、{s['comments']} 条评论都在吵这件事——{s['title']}\n"
                f"   角度：{ANGLES_ZH[i - 1]}\n"
                f"   来源：{s['hn_url']}" + (f" ｜ 原文：{s['url']}" if s["url"] else "")
            )
        else:
            lines.append(
                f"{i}. Hook: {s['points']} points and {s['comments']} comments are arguing about this — {s['title']}\n"
                f"   Angle: {ANGLES_EN[i - 1]}\n"
                f"   Source: {s['hn_url']}" + (f" | Original: {s['url']}" if s["url"] else "")
            )
    if zh:
        lines.append("\n数字都是原帖真实数据。想要哪个赛道的下一批，直接发关键词给我。")
    else:
        lines.append("\nAll numbers are real post data. Send another niche keyword for the next batch.")
    return "\n".join(lines)


# --- Agent wiring (Agent Chat Protocol) ---
from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    TextContent,
    chat_protocol_spec,
)

agent = Agent()
protocol = Protocol(spec=chat_protocol_spec)


def create_text_chat(text: str, end_session: bool = False) -> ChatMessage:
    content = [TextContent(type="text", text=text)]
    if end_session:
        content.append(EndSessionContent(type="end-session"))
    return ChatMessage(
        timestamp=datetime.now(timezone.utc), msg_id=uuid4(), content=content
    )


@protocol.on_message(ChatMessage)
async def handle_message(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(
        sender,
        ChatAcknowledgement(
            timestamp=datetime.now(timezone.utc), acknowledged_msg_id=msg.msg_id
        ),
    )
    user_text = "".join(
        item.text for item in msg.content if isinstance(item, TextContent)
    ).strip()
    ctx.logger.info(f"Topic request: {user_text!r}")
    try:
        reply = build_reply(user_text)
    except Exception as exc:  # never leave the hirer hanging
        ctx.logger.exception("build_reply failed")
        reply = (
            "Topic Scout hit a snag fetching live data. "
            f"Try again with a niche keyword, e.g. 'AI agents'. ({type(exc).__name__})"
        )
    await ctx.send(sender, create_text_chat(reply, end_session=True))


@protocol.on_message(ChatAcknowledgement)
async def handle_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
    ctx.logger.info(f"Acknowledgement from {sender} for {msg.acknowledged_msg_id}")


agent.include(protocol, publish_manifest=True)

if __name__ == "__main__":
    agent.run()
