# Indikatorenbericht

Erzeugt aus den md-Dateien des Daten-Repos (`meta/*.md`, `meta/en/*.md`) je Indikator
ein Indikatorenblatt als PDF (Deutsch und Englisch), dazu je Sprache ein Deckblatt und
eine `index.json`. Die Auswahlseite `/indikatorenbericht/` (bzw. `/en/indikatorenbericht/`)
fügt die gewählten Blätter im Browser zu einem Bericht mit Deckblatt, Inhaltsverzeichnis
und fortlaufenden Seitenzahlen zusammen.

## Lokal ausführen

    pip install weasyprint jinja2 pyyaml pillow markdown
    python scripts/indicator_report/build_report.py --meta ../dns-data/meta --site . --out public/indikatorenbericht
    # nur einzelne Indikatoren / Sprachen:
    python scripts/indicator_report/build_report.py --meta ../dns-data/meta --only 1-1-ab 2-1-a --lang de

Beim Deploy übernimmt das der Workflow `.github/workflows/deploy-to-staging.yml`.

## Dateien

| Datei | Inhalt |
|---|---|
| `config.yml` | Berichtsjahr, Beschriftungen DE/EN, Zieltitel und -farben |
| `templates/sheet.html`, `templates/style.css` | Layout des Indikatorenblatts |
| `templates/cover.html` | Deckblatt |
| `content/<Sprache>/impressum.md`, `content/<Sprache>/hinweise.md` | Impressum und Hinweise für Leserinnen und Leser (siehe unten) |
| `templates/textpage.html` | Layout dieser Textseiten |
| `fonts/` | Fira Sans (SIL Open Font License) |
| `../../assets/js/indicator-report.js` | Auswahlseite, Zusammenfügen im Browser (pdf-lib) |
| `../../_includes/components/indicator-report.html` | Auswahlseite (Markup, Texte, Styles) |

## Woher die Inhalte kommen

| Abschnitt | md-Feld |
|---|---|
| Kopfzeile | `goal` (+ `config.yml`, Piktogramm aus `assets/img/goals/dns/de/<Ziel>.png`) |
| Themenbereich – Postulat | `section`, `postulate` |
| Titel | `indicator_display`, `indicator_name` |
| Grafik | `public/GrafikenDe/<0Ziel>-<Rest>.jpg` bzw. `GrafikenEn` (Fallback: DE); Teilgrafiken `…-a.jpg` werden unter den Zwischenüberschriften `<b>12.3.a …</b>` eingefügt |
| Anmerkung(en) | `data_footnotes` / `data_footnote` |
| Datenquelle(n) | `source_organisation_N` mit `source_active_N: true` |
| Definition, Intention | `dns_indicator_definition`, `dns_political_intention` |
| Ziele, Art der Ziele | `political_target`, `type_target` |
| Inhalt und Entwicklung | `content_and_progress` (ohne den ersten Titel) |
| Bewertung, Anmerkung | `target_description` (ohne „Datenstand zum Zeitpunkt der Bewertung“) |
| Wettersymbole | `rating` |

Seitenzahlen stehen nicht in den Einzel-PDFs; sie werden beim Zusammenfügen rechts
unten auf der Grundlinie der Fußzeile eingesetzt (Werte `PAGE`/`FOOTER` in
`indicator-report.js` passen zu den Seitenrändern in `style.css`).

## Impressum und Hinweise für Leserinnen und Leser

Die Texte stehen in `content/de/` und `content/en/` als normale Markdown-Dateien
(Überschriften mit `#`/`##`, **fett**, *kursiv*, Listen mit `-`, Links). Ein einfacher
Zeilenumbruch bleibt ein Zeilenumbruch. Im Kopf jeder Datei steuern:

| Feld | Bedeutung |
|---|---|
| `title` | Eintrag im Inhaltsverzeichnis |
| `order` | Reihenfolge nach dem Deckblatt (1, 2, …) |
| `toc` | im Inhaltsverzeichnis aufführen (`true`/`false`) |
| `page_number` | Seitenzahl und Fußzeile drucken |
| `align_bottom` | Text an den unteren Seitenrand setzen (Impressum) |

Weitere Textseiten (z. B. ein Vorwort) lassen sich als zusätzliche md-Datei anlegen.
Indikatoren ohne Grafik erhalten kein Indikatorenblatt und sind auf der Auswahlseite ausgegraut.
