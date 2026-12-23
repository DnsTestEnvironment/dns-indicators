#!/usr/bin/env python3
"""Erzeugt die Indikatorenblätter (PDF) für den Indikatorenbericht.

Aus den md-Dateien des Daten-Repos (meta/*.md, meta/en/*.md) wird je Indikator
und Sprache ein PDF erzeugt, dazu je Sprache ein Deckblatt und eine index.json,
die die Auswahlseite (_pages/indikatorenbericht.html) lädt.

Aufruf:
    python scripts/indicator_report/build_report.py \
        --meta ../dns-data/meta --site . --out public/indikatorenbericht

Seitenzahlen werden NICHT hier gesetzt, sondern beim Zusammenfügen im Browser
(assets/js/indicator-report.js), damit sie im Gesamtbericht fortlaufend sind.
"""
import argparse
import html
import json
import re
import sys
import tempfile
from pathlib import Path

import markdown
import yaml
from jinja2 import Environment, FileSystemLoader
from PIL import Image
from weasyprint import HTML

HERE = Path(__file__).resolve().parent
WEATHER_FILES = {"Sonne.png", "Leicht bewölkt.png", "Wolke.png", "Blitz.png"}


# ---------------------------------------------------------------- Einlesen

def read_md(path):
    text = path.read_text(encoding="utf-8")
    parts = text.split("---")
    return yaml.safe_load(parts[1]) or {}


def load_indicators(meta_dir, lang):
    """DE-Dateien sind die Basis; die Sprachdatei (meta/<lang>/) überschreibt Felder."""
    out = []
    for f in sorted(meta_dir.glob("*-*.md")):
        d = read_md(f)
        if lang != "de":
            tf = meta_dir / lang / f.name
            if tf.exists():
                d.update({k: v for k, v in read_md(tf).items() if v not in (None, "")})
        if d.get("published") is False:
            continue
        d["_stem"] = f.stem
        out.append(d)
    return out


def sort_key(stem):
    parts = re.split(r"[-]", stem)
    return [int(p) if p.isdigit() else p for p in parts]


# ---------------------------------------------------------------- HTML aufbereiten

def clean(s):
    """Zeichen ersetzen, die Fira Sans nicht kennt."""
    if s is None:
        return ""
    s = str(s)
    return (s.replace("\u2011", "-").replace("&#8209;", "-")
             .replace("\u202f", "\u00a0").replace("&#8239;", "&nbsp;")
             .replace("\u2060", "").strip())


def strip_tags(s):
    return html.unescape(re.sub(r"<[^>]+>", "", clean(s))).strip()


def strip_onclick(s):
    return re.sub(r'\s+(onclick|target|title)="[^"]*"', "", s)


def split_br(s):
    return [p.strip() for p in re.split(r"<br\s*/?>", clean(s)) if p.strip()]


def paragraphs(s):
    """Text mit <br><br> in Absätze, einfache <br> bleiben Zeilenumbrüche."""
    s = clean(s)
    s = re.sub(r"^<p>|</p>$", "", s)
    paras = [p.strip() for p in re.split(r"(?:<br\s*/?>\s*){2,}", s) if p.strip()]
    return paras


def footnotes(d):
    """Anmerkungen für den Bericht: data_footnotes_report (ohne [nur Web], inkl. [nur Bericht]
    und zeitreihenspezifischer Fußnoten), sonst die Fußnoten der Website."""
    return format_footnotes(d.get("data_footnotes_report") or d.get("data_footnotes") or d.get("data_footnote"))


def format_footnotes(raw):
    """Fußnoten (durch <br> getrennt) als eine Zeile, getrennt durch Gedankenstriche."""
    if not raw:
        return ""
    items = [p.strip() for p in re.split(r"<br\s*/?>", clean(raw)) if p.strip()]
    # Aufzählungszeichen und eingerückte Unterpunkte ("&nbsp;&nbsp;- …") vereinheitlichen
    items = [re.sub(r"^(?:•|&nbsp;|\u00a0|\s|-)*", "", p) for p in items]
    return " – ".join(i for i in items if i)


def sources(d):
    names = []
    i = 1
    while f"source_organisation_{i}" in d or i <= 10:
        if d.get(f"source_active_{i}") and d.get(f"source_organisation_{i}"):
            n = strip_tags(d[f"source_organisation_{i}"])
            if n and n not in names:
                names.append(n)
        i += 1
        if i > 20:
            break
    return ", ".join(names)


def content_blocks(d, stem, graphics, lang_cfg):
    """content_and_progress in Blöcke zerlegen: Absätze und Zwischenüberschriften.

    Der erste fett gesetzte Titel (= Indikatortitel) entfällt. Zwischen-
    überschriften wie <b>12.3.a …</b> werden zu Unterüberschriften; gibt es
    dazu eine Teilgrafik (z. B. 12-3-a.jpg), wird sie darunter eingefügt.
    """
    c = clean(d.get("content_and_progress"))
    c = re.sub(r"^<p>", "", c)
    c = re.sub(r"</p>$", "", c)
    c = re.sub(r'^\s*<b style=[^>]*>.*?</b>\s*(<br\s*/?>\s*)*', "", c, count=1, flags=re.S)
    blocks = []
    for p in re.split(r"(?:<br\s*/?>\s*){2,}", c):
        p = p.strip()
        if not p:
            continue
        m = re.fullmatch(r"<b>(.*?)</b>", p, flags=re.S)
        if m:
            title = m.group(1).strip()
            blocks.append({"type": "subhead", "html": title})
            code = re.match(r"(\d+)\.(\d+)\.([a-z])\b", strip_tags(title))
            if code:
                key = f"{code.group(1)}-{code.group(2)}-{code.group(3)}"
                if key in graphics.get("sub", {}):
                    blocks.append({"type": "graphic", "src": graphics["sub"][key]})
                    # Fußnoten dieses Teilindikators (data_footnotes_report_by_indicator)
                    part = ".".join(code.groups())
                    for entry in d.get("data_footnotes_report_by_indicator") or []:
                        if str(entry.get("indicator", "")).strip() == part and entry.get("value"):
                            blocks.append({"type": "meta", "label": lang_cfg["labels"]["notes"],
                                           "html": format_footnotes(entry["value"])})
                    if sources(d):
                        blocks.append({"type": "meta", "label": lang_cfg["labels"]["sources"],
                                       "html": sources(d)})
            continue
        blocks.append({"type": "p", "html": p})
    return blocks


def assessment(d, lang_cfg):
    """target_description → (Absätze der Bewertung, Anmerkung)."""
    td = clean(d.get("target_description"))
    if not td:
        return [], []
    labels = lang_cfg["td_labels"]
    parts = re.split(r"<u>(.*?)</u>\s*(?:<br\s*/?>)?", td)
    # parts: [vor erstem Label, label1, text1, label2, text2, ...]
    body, note = [], []
    sections = list(zip(parts[1::2], parts[2::2])) or [("", td)]
    for label, text in sections:
        label = label.strip()
        if label == labels["datastate"]:
            continue
        paras = []
        for p in paragraphs(text):
            for line in re.split(r"<br\s*/?>", p):
                line = re.sub(r"^\s*•\s*", "", line).strip()
                if line:
                    paras.append(line)
        if label == labels["note"]:
            note.extend(paras)
        else:
            body.extend(paras)
    return body, note


def weather(d, site):
    """rating → [(Präfix, Bilddatei, Titel)]"""
    out = []
    for seg in split_br(d.get("rating")):
        m = re.search(r'Wettersymbole/([^"]+)"', seg)
        if not m:
            continue
        fname = html.unescape(m.group(1))
        prefix = strip_tags(seg.split("<a", 1)[0]).strip()
        t = re.search(r'title="([^"]*)"', seg)
        path = site / "public" / "Wettersymbole" / fname
        svg = site / "public" / "Wettersymbole" / "svg" / (Path(fname).stem + ".svg")
        if svg.exists():  # scharfe Vektorfassung bevorzugen
            path = svg
        if fname not in WEATHER_FILES or not path.exists():
            print(f"  ! unbekanntes Wettersymbol {fname}", file=sys.stderr)
            continue
        out.append({"prefix": prefix, "src": path.as_uri(),
                    "title": strip_tags(t.group(1)) if t else ""})
    return out


def find_graphics(site, lang_cfg, stem, warnings):
    """01-1-ab.jpg; bei Bedarf Teilgrafiken 12-3-a.jpg usw.; Fallback auf DE."""
    goal, rest = stem.split("-", 1)
    base = f"{int(goal):02d}-{rest}"
    dirs = [site / "public" / lang_cfg["graphics_dir"], site / "public" / "GrafikenDe"]
    for i, gd in enumerate(dirs):
        main = next((gd / f"{base}{ext}" for ext in (".jpg", ".png", ".svg")
                     if (gd / f"{base}{ext}").exists()), None)
        sub = {}
        m = re.fullmatch(r"(\d+-\d+)-([a-z]{2,})", f"{goal}-{rest}")
        if m:
            for letter in m.group(2):
                for ext in (".jpg", ".png", ".svg"):
                    p = gd / f"{int(goal):02d}-{m.group(1).split('-',1)[1]}-{letter}{ext}"
                    if p.exists():
                        sub[f"{m.group(1)}-{letter}"] = p.as_uri()
        if main or sub:
            if i == 1 and dirs[0] != dirs[1]:
                warnings.append(f"{stem}: keine Grafik in {lang_cfg['graphics_dir']}, deutsche Grafik verwendet")
            return {"main": main.as_uri() if main else None, "sub": sub}
    warnings.append(f"{stem}: keine Grafik gefunden")
    return {"main": None, "sub": {}}


# ---------------------------------------------------------------- Ziel-Piktogramme

def goal_pictogram(site, goal, tmp):
    """Schneidet aus dem Ziel-Icon nur das Piktogramm (ohne Nummer und Text) aus."""
    out = tmp / f"goal-{goal}.png"
    if out.exists():
        return out.as_uri()
    src = site / "assets" / "img" / "goals" / "dns" / "de" / f"{goal}.png"
    im = Image.open(src).convert("RGBA")
    w, h = im.size
    px = im.load()

    def colored(x, y):
        r, g, b, a = px[x, y]
        return a > 50 and (765 - r - g - b) > 60

    rows = [y for y in range(h) if any(colored(x, y) for x in range(0, w, 2))]
    # Textblock oben endet an der ersten großen Lücke
    start = None
    for a, b in zip(rows, rows[1:]):
        if b - a > h * 0.03 and a > h * 0.15:
            start = b
            break
    top = start if start is not None else int(h * 0.4)
    bottom = rows[-1] + 1
    cols = [x for x in range(w) if any(colored(x, y) for y in range(top, bottom, 2))]
    im.crop((cols[0], top, cols[-1] + 1, bottom)).save(out)
    return out.as_uri()


def logo_part(src, side, tmp, name):
    """Die kombinierten Logos (Destatis | DNS bzw. Destatis | SDG) am Trennstrich teilen."""
    if not src.exists():
        return None
    out = tmp / f"{name}.png"
    im = Image.open(src).convert("RGBA")
    w, h = im.size
    px = im.load()

    def dark(x, y):
        r, g, b, a = px[x, y]
        return a > 128 and r + g + b < 300

    # Trennstrich: Spalte im mittleren Bereich, die über fast die ganze Höhe dunkel ist
    best = max(range(int(w * 0.3), int(w * 0.7)),
               key=lambda x: sum(dark(x, y) for y in range(0, h, 4)))
    def heavy(x):
        return sum(dark(x, y) for y in range(0, h, 4)) > (h / 4) * 0.6
    if side == "right":
        x = best
        while x < w - 1 and heavy(x):  # Strich überspringen
            x += 1
        box = (x + 1, 0, w, h)
    else:
        x = best
        while x > 0 and heavy(x):
            x -= 1
        box = (0, 0, x, h)
    part = im.crop(box)
    part = part.crop(part.getbbox())
    part.save(out)
    return out.as_uri()


# ---------------------------------------------------------------- Erzeugen

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--meta", required=True, type=Path, help="Ordner meta/ des Daten-Repos")
    ap.add_argument("--site", default=".", type=Path, help="Wurzel des Site-Repos")
    ap.add_argument("--out", default="public/indikatorenbericht", type=Path)
    ap.add_argument("--only", nargs="*", help="nur diese Indikatoren (z. B. 1-1-ab)")
    ap.add_argument("--lang", nargs="*", help="nur diese Sprachen")
    args = ap.parse_args()

    cfg = yaml.safe_load((HERE / "config.yml").read_text(encoding="utf-8"))
    year = cfg["report_year"]
    site = args.site.resolve()
    out_root = args.out if args.out.is_absolute() else site / args.out
    env = Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=False)
    css = (HERE / "templates" / "style.css").read_text(encoding="utf-8").replace(
        "FONTDIR/", (HERE / "fonts").as_uri() + "/")
    tmp = Path(tempfile.mkdtemp())
    warnings = []

    for lang, lcfg in cfg["languages"].items():
        if args.lang and lang not in args.lang:
            continue
        out = out_root / lang
        out.mkdir(parents=True, exist_ok=True)
        footer = lcfg["footer"].format(year=year)
        index = {"language": lang, "year": year, "footer": footer,
                 "cover": "cover.pdf", "toc_title": lcfg["toc_title"],
                 "goals": [], "indicators": []}

        # Deckblatt (Ziel-Icons in der invertierten Fassung: weißer Grund, farbiges Symbol)
        icon_dir = site / "assets/img/goals/dns" / ("invertiert" if lang == "de" else lang)
        cover_html = env.get_template("cover.html").render(
            css=css, lang=lang, cfg=lcfg, year=year,
            title=lcfg["cover_title"], subtitle=lcfg["cover_subtitle"].format(year=year),
            icons=[(icon_dir / f"{i}.png").as_uri() for i in range(1, 18)],
            sdg_tile=logo_part(site / "assets/img" / lang / "SDG_logo.png", "right", tmp, f"sdg-{lang}"),
            destatis_logo=(site / "assets/img/Logo_WebRGB1000x365pixxestatisStBaPNG.png").as_uri(),
            dns_logo=logo_part(site / "assets/img" / lang / "DNS_logo.png", "right", tmp, f"dns-{lang}"))
        HTML(string=cover_html, base_url=str(site)).write_pdf(out / "cover.pdf")

        # Textseiten aus content/<lang>/*.md (Impressum, Hinweise für Leserinnen und Leser)
        index["front"] = []
        for mdfile in sorted((HERE / "content" / lang).glob("*.md")):
            raw = mdfile.read_text(encoding="utf-8").split("---", 2)
            fm, text = yaml.safe_load(raw[1]) or {}, raw[2]
            body = markdown.markdown(text, extensions=["nl2br", "sane_lists"])
            page_html = env.get_template("textpage.html").render(
                css=css, lang=lang, title=fm.get("title", mdfile.stem), body=body, footer=footer,
                page_number=fm.get("page_number", True), align_bottom=fm.get("align_bottom", False))
            doc = HTML(string=page_html, base_url=site.as_uri() + "/").render()
            doc.write_pdf(out / f"{mdfile.stem}.pdf")
            index["front"].append({"id": mdfile.stem, "title": fm.get("title", mdfile.stem),
                                   "file": f"{mdfile.stem}.pdf", "pages": len(doc.pages),
                                   "toc": bool(fm.get("toc", True)),
                                   "page_number": bool(fm.get("page_number", True)),
                                   "order": fm.get("order", 99)})
            print(f"{lang} {mdfile.stem}: {len(doc.pages)} Seiten")
        index["front"].sort(key=lambda f: f["order"])

        indicators = sorted(load_indicators(args.meta, lang), key=lambda d: sort_key(d["_stem"]))
        for d in indicators:
            stem = d["_stem"]
            goal = int(str(d["goal"]))
            if args.only and stem not in args.only:
                continue
            g = cfg["goals"][goal]
            graphics = find_graphics(site, lcfg, stem, warnings)
            entry = {"id": stem, "goal": goal, "display": strip_tags(d.get("indicator_display")),
                     "name": strip_tags(d.get("indicator_name") or d.get("national_indicator_available")),
                     "section": strip_tags(d.get("section")), "postulate": strip_tags(d.get("postulate"))}
            if not graphics["main"] and not graphics["sub"]:
                # ohne Grafik kein Indikatorenblatt: auf der Auswahlseite ausgegraut
                entry["available"] = False
                index["indicators"].append(entry)
                continue
            body, note = assessment(d, lcfg)
            ctx = dict(
                css=css, lang=lang, L=lcfg["labels"], footer=footer,
                color=g["color"], goal=goal, goal_title=g[lang].upper(),
                pictogram=goal_pictogram(site, goal, tmp),
                section=clean(d.get("section")), postulate=clean(d.get("postulate")),
                display=clean(d.get("indicator_display")),
                name=clean(d.get("indicator_name") or d.get("national_indicator_available")),
                graphic=graphics["main"], notes=footnotes(d), sources=sources(d),
                definition=paragraphs(d.get("dns_indicator_definition")),
                intention=paragraphs(d.get("dns_political_intention")),
                targets=split_br(d.get("political_target")),
                content=content_blocks(d, stem, graphics, lcfg),
                type_target=split_br(d.get("type_target")),
                assessment=body, note=note, weather=weather(d, site),
            )
            html_doc = env.get_template("sheet.html").render(**ctx)
            doc = HTML(string=html_doc, base_url=str(site)).render()
            doc.write_pdf(out / f"{stem}.pdf")
            pages = len(doc.pages)
            print(f"{lang} {stem}: {pages} Seiten")
            entry.update({"available": True, "file": f"{stem}.pdf", "pages": pages})
            index["indicators"].append(entry)

        for goal in sorted({i["goal"] for i in index["indicators"]}):
            index["goals"].append({"goal": goal, "title": cfg["goals"][goal][lang],
                                   "color": cfg["goals"][goal]["color"],
                                   "icon": f"assets/img/goals/solo_invertiert/SDG_{goal:02d}_invertiert.png"})
        (out / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1),
                                        encoding="utf-8")

    if warnings:
        print("\nHinweise:", *sorted(set(warnings)), sep="\n  ", file=sys.stderr)


if __name__ == "__main__":
    main()
