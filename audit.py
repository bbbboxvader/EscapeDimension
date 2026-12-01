"""Create the course Git audit HTML from the history reachable from one Git ref."""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
import subprocess
import webbrowser


def read_git(root, *args):
    return subprocess.check_output(
        ["git", "-C", str(root), *args], encoding="utf-8", stderr=subprocess.PIPE
    ).strip()


def report(root, ref):
    commit = read_git(root, "rev-parse", "--verify", f"{ref}^{{commit}}")
    kst = timezone(timedelta(hours=9))
    log = read_git(root, "log", "--format=%aI", commit)
    counts = Counter(datetime.fromisoformat(x).astimezone(kst).date() for x in log.splitlines())
    start, end = min(counts), max(counts)
    length = (end - start).days + 1
    series = [(start + timedelta(days=i), counts[start + timedelta(days=i)]) for i in range(length)]
    high = max(counts.values())
    peak = next(day for day, n in series if n == high)
    plot_x, plot_y, plot_w, plot_h = 67, 26, 940, 234
    vertical_max = max(5, ((high + 4) // 5) * 5)
    scale = plot_h / vertical_max
    step = plot_w / length
    tick = max(1, (length + 6) // 7)
    labels = set(range(0, length, tick)) | {length - 1}
    if length > 2 and length - 2 in labels:
        labels.discard(length - 2)
    draw = []
    for i in range(6):
        value = vertical_max * i // 5
        y = plot_y + plot_h - value * scale
        draw.append(f'<path d="M{plot_x} {y}h{plot_w}" stroke="#dce7eb"/>'
                    f'<text x="51" y="{y+5}" text-anchor="end">{value}</text>')
    for i, (day, n) in enumerate(series):
        x = plot_x + step * (i + .5)
        if n:
            w, h = min(28, step * .65), n * scale
            color = "#13517a" if n == high else "#00867c"
            draw.append(f'<rect fill="{color}" x="{x-w/2}" y="{plot_y+plot_h-h}" width="{w}" height="{h}">'
                        f'<title>{day.isoformat()} · {n}개</title></rect>')
            if step >= 25:
                draw.append(f'<text x="{x}" y="{plot_y+plot_h-h-6}" text-anchor="middle">{n}</text>')
        if i in labels:
            draw.append(f'<text x="{x}" y="291" text-anchor="middle">{day:%m/%d}</text>')
    name = escape(root.name)
    rows = "".join(f"<tr><td>{day.isoformat()}</td><td>{n}</td></tr>" for day, n in series)
    remote = "https://github.com/bbbboxvader/EscapeDimension"
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Escape Dimension Git 개발 통계</title><style>
:root {{ color-scheme:light; --navy:#10263a; --teal:#00867c; --muted:#496274; --line:#dce7eb }}
* {{ box-sizing:border-box }} body {{ margin:0; color:var(--navy); background:#f3f7f8;
font:17px/1.6 "Malgun Gothic",system-ui,sans-serif }} main {{ max-width:1170px; margin:auto; padding:42px 28px }}
h1 {{ margin:4px 0; font-size:clamp(27px,4vw,44px); line-height:1.2 }} h2 {{ font-size:22px; margin:0 0 12px }}
header p, footer, .muted {{ color:var(--muted) }} header a {{ color:var(--teal) }}
dl {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(175px,1fr)); gap:15px; margin:26px 0 }}
dl>div, figure, details {{ background:white; border:1px solid var(--line); border-radius:10px; padding:18px; margin:0 }}
dt {{ color:var(--muted); font-size:15px }} dd {{ margin:3px 0; font-size:29px; font-weight:700 }}
svg {{ display:block; width:100%; height:auto; min-width:570px; font-size:15px; fill:var(--muted) }}
.chart {{ overflow-x:auto }} figcaption {{ margin-top:8px; font-size:15px }}
details {{ margin-top:18px }} summary {{ cursor:pointer; font-weight:700 }}
table {{ border-collapse:collapse; width:100%; max-width:510px; margin-top:14px }}
td,th {{ padding:5px 12px; border-bottom:1px solid var(--line); text-align:left }}
td:last-child,th:last-child {{ text-align:right }} footer {{ font-size:14px; margin:20px 0 }} code {{ overflow-wrap:anywhere }}
@media print {{ body {{ background:white }} main {{ padding:8px }} figure,dl {{ break-inside:avoid }} }}
</style></head><body><main><header>
<div class="muted">2D 게임프로그래밍 3차 발표</div><h1>Git 개발 활동 보고서</h1>
<p><a href="{remote}">{name}</a> · 개발 스냅샷 <code>{commit[:7]}</code></p></header>
<dl><div><dt>시작일</dt><dd>{start:%Y.%m.%d}</dd></div><div><dt>마지막 커밋일</dt><dd>{end:%Y.%m.%d}</dd></div>
<div><dt>개발 기간</dt><dd>{length}일</dd></div><div><dt>총 커밋</dt><dd>{sum(counts.values())}개</dd></div></dl>
<figure><h2>일별 커밋 수</h2><div class="chart"><svg viewBox="0 0 1040 302" role="img"
aria-label="개발 기간의 일별 커밋 수. 전체 수치는 아래 표에서 확인할 수 있습니다.">{''.join(draw)}</svg></div>
<figcaption>활동일 {len(counts)}일 · 최다 {peak:%m월 %d일} {high}개</figcaption></figure>
<details><summary>일별 원자료 보기</summary><table><thead><tr><th scope="col">날짜 (KST)</th>
<th scope="col">커밋 수</th></tr></thead><tbody>{rows}</tbody></table></details>
<footer>스냅샷에서 도달 가능한 커밋을 해시당 한 번 집계했습니다. Git 작성 시각을 한국 시간으로 바꾸고 첫날과 마지막 날을 모두 포함했습니다.
커밋이 없는 날은 0개로 표시했습니다. 개발 기간은 달력일 기준입니다.
<br>과목 가이드의 항목을 재현한 자체 스크립트로 생성했습니다. 스냅샷 <code>{commit}</code></footer>
</main></body></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    try:
        root = Path(read_git(args.repo, "rev-parse", "--show-toplevel"))
        html = report(root, args.ref)
    except (subprocess.CalledProcessError, FileNotFoundError, ValueError) as exc:
        parser.exit(1, f"Git 저장소와 ref를 확인하세요. {exc}\n")
    output = (args.output or root / "git-audit-report.html").resolve()
    output.write_text(html, encoding="utf-8")
    print(output)
    if not args.no_open:
        webbrowser.open(output.as_uri())


if __name__ == "__main__":
    main()
