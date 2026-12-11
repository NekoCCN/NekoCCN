import argparse
import base64
import html
import io
import math
import os
import random
import re
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from astronomy import Body, Illumination, MoonPhase, Time
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / 'scripts' / 'art'
LOCAL_ZONE = ZoneInfo('Asia/Shanghai')
BULBS = ['#ffe4ac', '#ffd098', '#faba9b', '#ffecc4']
CAPACITY = 30


class Calendar(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cells = {}
        self.labels = {}
        self.target = None
        self.parts = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'td' and a.get('data-date') and a.get('id'):
            self.cells[a['id']] = date.fromisoformat(a['data-date'])
        if tag == 'tool-tip':
            self.target = a.get('for')
            self.parts = []

    def handle_data(self, data):
        if self.target:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == 'tool-tip' and self.target:
            self.labels[self.target] = ''.join(self.parts).strip()
            self.target = None

    def counts(self):
        result = {}
        for key, day in self.cells.items():
            match = re.match(r'^(No|[\d,]+) contributions? on\b', self.labels.get(key, ''))
            if match:
                value = match[1].replace(',', '')
                result[day] = 0 if value == 'No' else int(value)
        return result


def fetch_calendar(login, days, html_file=None):
    found = {}
    for year in sorted({d.year for d in days}):
        if html_file:
            page = html_file.read_text()
        else:
            url = f'https://github.com/users/{login}/contributions?from={year}-01-01&to={year}-12-31'
            req = Request(url, headers={'User-Agent': 'Chulise-profile-calendar', 'Accept-Language': 'en-US'})
            with urlopen(req, timeout=30) as response:
                page = response.read().decode()
        parser = Calendar()
        parser.feed(page)
        found.update(parser.counts())
    missing = set(days) - found.keys()
    if missing:
        raise ValueError(f'Calendar missing {len(missing)} dates. Keeping the last successful image.')
    return [found[d] for d in days]


def moon_at(moment):
    utc = moment.astimezone(timezone.utc)
    time = Time.Make(utc.year, utc.month, utc.day, utc.hour, utc.minute, utc.second)
    return Illumination(Body.Moon, time).phase_fraction, MoonPhase(time) < 180


def draw_moon(image, fraction, waxing):
    draw = ImageDraw.Draw(image)
    cx, cy, radius = 473, 33, 20
    for dy in range(-radius, radius + 1):
        reach = math.sqrt(radius * radius - dy * dy)
        for dx in range(-int(reach), int(reach) + 1):
            u = dx if waxing else -dx
            lit = u >= (1 - 2*fraction)*reach and fraction > 0.0001
            draw.point((cx+dx, cy+dy), fill=('#ffe0b8' if lit else '#33304b'))
    front = Image.open(ART/'moon-front.png').convert('RGBA')
    image.paste(front, (449,10), front)


def render(days, counts, moment):
    image = Image.open(ART/'street.png').convert('RGB')
    draw = ImageDraw.Draw(image)
    fraction, waxing = moon_at(moment)
    draw_moon(image, fraction, waxing)
    unit = max(1, math.ceil(max(counts) / CAPACITY))
    groups = []
    for i, (day, count) in enumerate(zip(days, counts)):
        rng = random.Random(day.toordinal())
        x = 317 + i * 9
        roof = rng.randint(61, 76)
        bottom = roof + 40
        draw.rectangle((x, roof, x+8, 117), fill=rng.choice(['#252840','#292c45','#302e48']))
        draw.line((x+8,roof+1,x+8,117), fill='#3e3a50')
        draw.line((x+1,roof-1,x+6,roof-1), fill='#63536a')
        if i % 3 == 1:
            draw.line((x+5,roof-5,x+5,roof-2), fill='#51475c')
        windows = [(x+col*3, bottom-4-row*4) for col in range(3) for row in range(10)]
        for wx, wy in windows:
            draw.rectangle((wx,wy,wx+1,wy+1), fill='#36384d')
        rng.shuffle(windows)
        groups.append([(wx, wy, rng.choice(BULBS)) for wx,wy in windows[:math.ceil(count/unit)]])
    return image, groups, fraction, waxing, unit


def encode_svg(image, groups, days, counts, fraction, waxing, unit):
    buf = io.BytesIO()
    image.save(buf, format='PNG')
    bg = base64.b64encode(buf.getvalue()).decode()
    summary = ', '.join(f'{d.isoformat()}: {n}' for d,n in zip(days,counts))
    desc = f'Moon {fraction:.0%} illuminated. {unit} contribution(s) per window, rounded up. Oldest to newest: {summary}.'
    groups_svg = []
    for i, windows in enumerate(groups):
        bulbs = ''.join(f'<rect x="{x}" y="{y}" width="2" height="2" fill="{color}"/>' for x,y,color in windows)
        groups_svg.append(f'<g class="lights" style="animation-delay:{i*0.055:.3f}s"><title>{days[i]}: {counts[i]} contributions</title>{bulbs}</g>')
    rng = random.Random(7)
    drops = []
    for _ in range(56):
        x, y = rng.randrange(600), rng.randrange(258)
        if not (10 < x < 258 and 62 < y < 145):
            drops.append(f'M{x} {y}l-2 4')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1200" height="692" viewBox="0 0 600 346" role="img" aria-labelledby="title desc">
<title id="title">Chulise · 迷失者 — City Lights</title><desc id="desc">{html.escape(desc)} I am failed. I am completed.</desc>
<style>image{{image-rendering:pixelated}}.lights{{animation:light .28s ease-out backwards}}@keyframes light{{from{{opacity:0}}to{{opacity:1}}}}.rain{{animation:rain 1.8s linear infinite}}@keyframes rain{{0%{{opacity:0;transform:translate(0,0)}}35%{{opacity:.34}}100%{{opacity:0;transform:translate(-4px,8px)}}}}@media(prefers-reduced-motion:reduce){{.lights,.rain{{animation:none}}}}</style>
<image width="600" height="346" xlink:href="data:image/png;base64,{bg}"/>
<g shape-rendering="crispEdges">{''.join(groups_svg)}</g>
<path class="rain" d="{' '.join(drops)}" stroke="#b0b1cd" stroke-width=".65" opacity=".16"/></svg>'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--user', default='NekoCCN')
    parser.add_argument('--html', type=Path, help='Read a saved calendar for an offline preview.')
    parser.add_argument('--at', type=datetime.fromisoformat, help='ISO timestamp with timezone.')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9-]+',args.user):
        parser.error('Invalid GitHub login')
    moment = args.at or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        parser.error('--at requires an explicit timezone')
    end = moment.astimezone(LOCAL_ZONE).date()
    days = [end - timedelta(days=i) for i in reversed(range(31))]
    counts = fetch_calendar(args.user,days,args.html)
    image, groups, fraction, waxing, unit = render(days,counts,moment)
    svg = encode_svg(image,groups,days,counts,fraction,waxing,unit)
    target = ROOT/'assets/night.svg'
    tmp = target.with_suffix('.tmp')
    tmp.write_text(svg,encoding='utf-8')
    os.replace(tmp,target)


if __name__ == '__main__':
    main()
