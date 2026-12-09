import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from . import config, report, sources
from .aggregate import aggregate, prepare


def collect(assets, hours, skip=()):
    """Run every fetcher for every asset in parallel. Returns ({asset_key: [Item]}, statuses)."""
    configured = {"rss_feeds": "feeds", "gdelt": "gdelt", "stocktwits": "stocktwits", "yahoo_finance": "yahoo"}
    jobs = [(a, name, fn) for a in assets for name, fn in sources.FETCHERS.items()
            if name not in skip and getattr(a, configured.get(name, "news_queries"))]
    items = {a.key: [] for a in assets}
    statuses = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [(a, name, pool.submit(fn, a, hours)) for a, name, fn in jobs]
        for asset, name, future in futures:
            try:
                got = future.result()
                items[asset.key] += got
                statuses.append({"asset": asset.key, "source": name, "items": len(got), "error": None})
            except Exception as e:  # one broken source must not sink the run
                statuses.append({"asset": asset.key, "source": name, "items": 0, "error": str(e)[:200]})
    return items, statuses


def main(argv=None):
    p = argparse.ArgumentParser(prog="crowdpulse", description="วัดว่าคนส่วนใหญ่มองสินทรัพย์ขึ้นหรือลง จากข่าวและโซเชียล")
    p.add_argument("--assets", default=",".join(config.ASSETS), help="คั่นด้วย , (ค่าเริ่มต้น: ทั้งหมด)")
    p.add_argument("--hours", type=float, default=24, help="ช่วงเวลาย้อนหลัง (ชม.)")
    p.add_argument("--threshold", type=float, default=80, help="เกณฑ์ฉันทามติ เป็น %% (ค่าเริ่มต้น 80)")
    p.add_argument("--json", metavar="PATH", help="บันทึกผลเต็มเป็น JSON")
    p.add_argument("--html", metavar="PATH", help="บันทึกรายงาน HTML")
    p.add_argument("--history", metavar="PATH", default="data/history.csv", help="ไฟล์ CSV สะสมผลแต่ละรอบ")
    p.add_argument("--no-history", action="store_true")
    p.add_argument("--no-gdelt", action="store_true", help="ข้าม GDELT (ช้า เพราะจำกัด 1 คำขอ/5 วินาที)")
    args = p.parse_args(argv)

    unknown = [k for k in args.assets.split(",") if k not in config.ASSETS]
    if unknown:
        p.error(f"ไม่รู้จักสินทรัพย์: {', '.join(unknown)} (มี: {', '.join(config.ASSETS)})")
    if not 50 < args.threshold <= 100:
        p.error("--threshold ต้องอยู่ระหว่าง 50 ถึง 100")
    assets = [config.ASSETS[k] for k in args.assets.split(",")]
    threshold = args.threshold / 100

    now = datetime.now(timezone.utc)
    raw, statuses = collect(assets, args.hours, skip=("gdelt",) if args.no_gdelt else ())
    results = [aggregate(a, prepare(a, raw[a.key], args.hours, now), threshold) for a in assets]

    fear_greed = None
    if any(a.fear_greed for a in assets):
        try:
            fear_greed = sources.crypto_fear_greed()
        except Exception as e:
            statuses.append({"asset": "crypto", "source": "fear_greed", "items": 0, "error": str(e)[:200]})

    print(report.render_text(results, statuses, fear_greed, args.hours, threshold))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(report.to_dict(results, statuses, fear_greed, now, args.hours, threshold), f, ensure_ascii=False, indent=2)
    if args.html:
        with open(args.html, "w", encoding="utf-8") as f:
            f.write(report.render_html(results, statuses, fear_greed, now, args.hours, threshold))
    # exit 1 when nothing at all could be fetched, so cron/CI notices
    if not any(s["items"] for s in statuses):
        return 1
    if not args.no_history:
        report.append_history(args.history, results, now)
    return 0


if __name__ == "__main__":
    sys.exit(main())
