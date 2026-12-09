"""Output: terminal text, JSON, CSV history and a self-contained HTML page."""
import csv
import html
import os

from .aggregate import CONSENSUS, INSUFFICIENT, LEANING, SPLIT
from .sentiment import BEARISH, BULLISH

DIRECTION_TH = {BULLISH: "มองขึ้น (Bullish)", BEARISH: "มองลง (Bearish)"}
VERDICT_TH = {
    CONSENSUS: "ฉันทามติชัดเจน",
    LEANING: "เอนเอียง ยังไม่ถึงเกณฑ์",
    SPLIT: "เสียงแตก",
    INSUFFICIENT: "ข้อมูลไม่พอ",
}
CHANNEL_TH = {"news": "ข่าว", "social": "โซเชียล"}
DISCLAIMER = ("เครื่องมือนี้วัดอารมณ์ตลาดจากข้อความสาธารณะ ไม่ใช่คำแนะนำการลงทุน "
              "และไม่ได้พยากรณ์ราคา")


def _pct(x):
    return f"{x * 100:.0f}%"


def _channel_line(result):
    parts = []
    for name in ("news", "social"):
        ch = result.channels.get(name)
        if not ch:
            parts.append(f"{CHANNEL_TH[name]}: ไม่มีข้อมูล")
            continue
        share = f"ขึ้น {_pct(ch.bull_share)}" if ch.bull_share is not None else "ไม่มีความเห็น"
        used = "" if name in result.channels_used else " (น้อยเกินไป ไม่นำมาคิด)"
        parts.append(f"{CHANNEL_TH[name]}: {share} — ขึ้น {ch.bullish} / ลง {ch.bearish} / กลาง {ch.neutral}{used}")
    return parts


def labeling_lines(labeling):
    """Say plainly how the news headlines were labelled in this run."""
    if labeling["mode"] != "claude":
        lines = [f"การติดป้ายข่าว: คลังคำ ({labeling['lexicon']} พาดหัว)"]
        if labeling["notice"]:
            lines.append("⚠ " + labeling["notice"])
        return lines
    lines = [f"การติดป้ายข่าว: Claude API ({labeling['model']}) — ใหม่ {labeling['labeled']} · "
             f"จากแคช {labeling['cached']} · tokens เข้า {labeling['input_tokens']:,} / ออก {labeling['output_tokens']:,}"]
    if labeling["lexicon"]:
        lines.append(f"⚠ {labeling['lexicon']} พาดหัวที่ Claude ติดป้ายไม่สำเร็จ ใช้คลังคำแทน")
    lines += [f"  ✗ {e}" for e in labeling["errors"]]
    return lines


def headline(result):
    if result.bull_share is None:
        return VERDICT_TH[INSUFFICIENT]
    text = (f"{_pct(result.majority_share)} {DIRECTION_TH[result.direction]} "
            f"±{result.margin * 100:.0f} · {VERDICT_TH[result.verdict]}")
    if not result.channels_agree:
        text += " · ข่าวกับโซเชียลมองสวนทางกัน"
    return text


def render_text(results, statuses, fear_greed, hours, threshold, labeling, show=3):
    lines = [f"CrowdPulse — คนส่วนใหญ่คิดอย่างไร (ย้อนหลัง {hours:g} ชม. · เกณฑ์ฉันทามติ {_pct(threshold)})", ""]
    for r in results:
        lines.append(f"■ {r.asset.name}: {headline(r)}")
        lines += [f"    {p}" for p in _channel_line(r)]
        if r.asset.fear_greed and fear_greed:
            lines.append(f"    Crypto Fear & Greed: {fear_greed[0]}/100 ({fear_greed[1]})")
        for label in (BULLISH, BEARISH):
            picks = [i for i in r.items if i.label == label and i.channel == "news"][:show]
            for i in picks:
                lines.append(f"      {'▲' if label == BULLISH else '▼'} {i.text[:110]}  [{i.outlet}]")
        lines.append("")
    failed = [s for s in statuses if s["error"]]
    lines.append(f"แหล่งข้อมูล: สำเร็จ {len(statuses) - len(failed)}/{len(statuses)}")
    for s in failed:
        lines.append(f"  ✗ {s['asset']}/{s['source']}: {s['error']}")
    lines += labeling_lines(labeling)
    lines += ["", DISCLAIMER]
    return "\n".join(lines)


def to_dict(results, statuses, fear_greed, generated_at, hours, threshold, labeling):
    return {
        "generated_at": generated_at.isoformat(timespec="seconds"),
        "window_hours": hours,
        "threshold": threshold,
        "news_labeling": labeling,
        "crypto_fear_greed": {"value": fear_greed[0], "label": fear_greed[1]} if fear_greed else None,
        "assets": [{
            "key": r.asset.key,
            "name": r.asset.name,
            "verdict": r.verdict,
            "direction": r.direction,
            "bull_share": r.bull_share,
            "majority_share": r.majority_share,
            "margin_of_error": r.margin,
            "channels_agree": r.channels_agree,
            "channels_used": list(r.channels_used),
            "channels": {name: {"bullish": c.bullish, "bearish": c.bearish, "neutral": c.neutral,
                                "bull_share": c.bull_share} for name, c in r.channels.items()},
            "items": [{"channel": i.channel, "source": i.source, "outlet": i.outlet, "label": i.label,
                       "labeled_by": i.labeled_by, "text": i.text, "url": i.url,
                       "published": i.published.isoformat() if i.published else None} for i in r.items],
        } for r in results],
        "sources": statuses,
    }


def append_history(path, results, generated_at, labeling):
    """One row per asset per run, so the trend can be charted later."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["generated_at", "asset", "verdict", "direction", "bull_share", "opinions",
                        "news_bull_share", "news_opinions", "social_bull_share", "social_opinions", "news_labeler"])
        for r in results:
            row = [generated_at.isoformat(timespec="seconds"), r.asset.key, r.verdict, r.direction,
                   "" if r.bull_share is None else f"{r.bull_share:.4f}", r.opinions]
            for name in ("news", "social"):
                ch = r.channels.get(name)
                row += ["" if not ch or ch.bull_share is None else f"{ch.bull_share:.4f}", ch.opinions if ch else 0]
            w.writerow(row + [labeling["model"] or "lexicon"])


_CSS = """
:root{--bg:#f6f7f9;--card:#fff;--text:#16181d;--muted:#5d6470;--line:#e1e4ea;--bull:#12805c;--bear:#c0392b;--neutral:#c9ced6}
@media (prefers-color-scheme:dark){:root{--bg:#111318;--card:#1a1d24;--text:#eceef2;--muted:#9aa2b1;--line:#2b303b;--bull:#3ecf8e;--bear:#ff6b5e;--neutral:#3a404d}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:16px/1.5 system-ui,-apple-system,"Sarabun","Thonburi",sans-serif}
main{max-width:880px;margin:0 auto;padding:24px 16px 48px}h1{font-size:1.5rem;margin:0 0 4px}
.sub,.meta,.note{color:var(--muted);font-size:.875rem}.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;margin-top:16px}
.top{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;align-items:baseline}h2{font-size:1.1rem;margin:0}
.big{font-size:1.6rem;font-weight:700;font-variant-numeric:tabular-nums}.bullish{color:var(--bull)}.bearish{color:var(--bear)}
.tag{display:inline-block;border:1px solid var(--line);border-radius:999px;padding:1px 10px;font-size:.8rem;margin-left:6px}
.tag.consensus{border-color:currentColor;font-weight:600}
.bar{display:flex;height:12px;border-radius:6px;overflow:hidden;background:var(--neutral);margin:10px 0 4px}
.bar i{display:block;height:100%}.bar .b{background:var(--bull)}.bar .r{background:var(--bear)}
.row{display:grid;grid-template-columns:72px 1fr;gap:8px;align-items:center;font-size:.875rem;margin-top:8px}
ul{margin:8px 0 0;padding-left:20px;font-size:.9rem}li{margin:2px 0;overflow-wrap:anywhere}a{color:inherit}
"""


def _bar(bull, bear, neutral):
    total = (bull + bear + neutral) or 1
    return (f'<div class="bar"><i class="b" style="width:{bull / total * 100:.1f}%"></i>'
            f'<i class="r" style="width:{bear / total * 100:.1f}%"></i></div>')


def render_html(results, statuses, fear_greed, generated_at, hours, threshold, labeling, show=4):
    e = html.escape
    out = ['<!doctype html><html lang="th"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           f"<title>CrowdPulse</title><style>{_CSS}</style></head><body><main>",
           "<h1>CrowdPulse — คนส่วนใหญ่คิดอย่างไร</h1>",
           f'<div class="sub">ย้อนหลัง {hours:g} ชม. · เกณฑ์ฉันทามติ {_pct(threshold)} · '
           f'อัปเดต {e(generated_at.astimezone().strftime("%Y-%m-%d %H:%M %Z"))}</div>']
    for r in results:
        out.append('<section class="card"><div class="top">')
        out.append(f"<h2>{e(r.asset.name)}</h2>")
        if r.bull_share is None:
            out.append(f'<div class="meta">{VERDICT_TH[INSUFFICIENT]}</div></div>')
        else:
            out.append(f'<div><span class="big {r.direction}">{_pct(r.majority_share)} {e(DIRECTION_TH[r.direction])}</span>'
                       f'<span class="tag {r.verdict} {r.direction if r.verdict == CONSENSUS else ""}">{VERDICT_TH[r.verdict]}</span></div></div>')
            notes = [f"ความคลาดเคลื่อนโดยประมาณ ±{r.margin * 100:.0f} จุด จาก {r.opinions} ความเห็น"]
            if not r.channels_agree:
                notes.append("ข่าวกับโซเชียลมองสวนทางกัน")
            out.append(f'<div class="meta">{" · ".join(notes)}</div>')
        for name in ("news", "social"):
            ch = r.channels.get(name)
            if not ch:
                continue
            used = "" if name in r.channels_used else " · น้อยเกินไป ไม่นำมาคิด"
            out.append(f'<div class="row"><div>{CHANNEL_TH[name]}</div><div>{_bar(ch.bullish, ch.bearish, ch.neutral)}'
                       f'<span class="meta">ขึ้น {ch.bullish} · ลง {ch.bearish} · กลาง {ch.neutral}{used}</span></div></div>')
        if r.asset.fear_greed and fear_greed:
            out.append(f'<div class="meta" style="margin-top:8px">Crypto Fear &amp; Greed: {fear_greed[0]}/100 ({e(fear_greed[1])})</div>')
        picks = []
        for label in (BULLISH, BEARISH):
            picks += [i for i in r.items if i.label == label and i.channel == "news"][:show]
        if picks:
            out.append("<ul>")
            for i in picks:
                text = e(i.text[:160])
                if i.url.startswith(("https://", "http://")):
                    text = f'<a href="{e(i.url, quote=True)}" rel="noopener noreferrer">{text}</a>'
                out.append(f'<li><span class="{i.label}">{"▲" if i.label == BULLISH else "▼"}</span> {text} '
                           f'<span class="meta">{e(i.outlet)}</span></li>')
            out.append("</ul>")
        out.append("</section>")
    failed = [s for s in statuses if s["error"]]
    out.append(f'<p class="note">แหล่งข้อมูลสำเร็จ {len(statuses) - len(failed)}/{len(statuses)}'
               + "".join(f"<br>✗ {e(s['asset'])}/{e(s['source'])}: {e(s['error'])}" for s in failed) + "</p>")
    out.append('<p class="note">' + "<br>".join(e(line) for line in labeling_lines(labeling)) + "</p>")
    out.append(f'<p class="note">{DISCLAIMER}</p></main></body></html>')
    return "\n".join(out)
