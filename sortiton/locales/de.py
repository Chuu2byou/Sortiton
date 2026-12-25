"""The German translation catalog."""

from __future__ import annotations

DE: dict[str, str] = {
    "cli.description": "Tags bereinigen, umbenennen und eine Bibliothek sortieren. Geschrieben wird nur mit --apply.",
    "cli.tags.help": "Tags bereinigen (Künstler, Album-Künstler, Titel, Album, Genre)",
    "cli.tags.folder": "Musikordner (rekursiv)",
    "cli.tags.target": "Optionaler Ordner: dorthin kopieren und nur die Kopien bereinigen",
    "cli.tags.apply": "Änderungen schreiben",
    "cli.rename.help": "Dateien aus Tags umbenennen",
    "cli.rename.folder": "Musikordner (rekursiv)",
    "cli.rename.target": "Optionaler Ordner: dorthin kopieren und nur die Kopien umbenennen",
    "cli.rename.pattern": 'Namensmuster (Standard: "%%artist%% - %%title%%")',
    "cli.rename.apply": "Umbenennen ausführen",
    "cli.sort.help": "Nach Künstler/Album einsortieren",
    "cli.sort.source": "Quellordner (unsortiert)",
    "cli.sort.target": "Zielordner (Bibliothek)",
    "cli.sort.pattern": 'Dateinamensmuster (Standard: "%%artist%% - %%title%%")',
    "cli.sort.move": "Verschieben statt kopieren",
    "cli.sort.apply": "Sortieren ausführen",
    "cli.all.help": "All-in-One: Tags bereinigen + umbenennen + sortieren",
    "cli.all.source": "Quellordner (unsortiert)",
    "cli.all.target": "Zielordner (Bibliothek)",
    "cli.all.pattern": 'Dateinamensmuster (Standard: "%%artist%% - %%title%%")',
    "cli.all.move": "Verschieben statt kopieren",
    "cli.all.apply": "Alles ausführen",
    "cli.rules.help": "Eigene Regeln (my_rules.ini) anzeigen/anlegen",
    "cli.rules.template": "Vorlage anlegen, falls die Datei noch fehlt",
    "journal.error.open": ("  FEHLER: Das Journal konnte nicht angelegt werden - "
                           "es wurde nichts geändert, weil sich der Lauf nicht "
                           "rückgängig machen ließe."),
    "journal.error.write": ("  WARNUNG: Das Journal konnte nicht geschrieben werden "
                            "({error}) - dieser Lauf ist möglicherweise nicht vollständig "
                            "rückgängig zu machen."),
    "journal.error.intent": ("  FEHLER: Die Absicht für '{op}' konnte nicht gespeichert "
                             "werden - die Datei bleibt unverändert."),
    "journal.error.complete": ("  FEHLER: Der Abschluss für '{op}' konnte nicht gespeichert "
                               "werden - der Lauf wird gestoppt."),
    "journal.error.stopped": ("  Lauf gestoppt: Der Abschluss der letzten Änderung ist nicht "
                              "im Journal gespeichert. Die Absicht bleibt sichtbar."),
    "journal.unresolved": ("  HINWEIS: {count} offene Absicht(en) ohne Abschluss - "
                           "nicht automatisch rückgängig gemacht."),
    "journal.damaged": ("  WARNUNG: Das Journal enthält {count} unlesbare Zeile(n); "
                        "der Plan ist möglicherweise unvollständig."),
    "journal.legacy": ("  HINWEIS: {count} Eintrag/Einträge ohne belegte Dateiidentität "
                       "(älteres Journal) - der Inhalt am Pfad wird nicht geprüft."),
    "cli.log_file": "  Protokoll: {path}",
    "cli.scan.help": "Dateien, Alben und Künstler zählen (ändert nichts)",
    "cli.scan.folder": "Musikordner (rekursiv)",
    "cli.quiet": "Fortschrittszeile auf stderr unterdrücken",
    "cli.export.help": "Musikordner lesen und Berichte für ein LLM schreiben (nur lesend)",
    "cli.export.folder": "Musikordner (rekursiv)",
    "cli.export.output": "Ausgabeordner (Standard: neuer Ordner mit Zeitstempel im Export-Verzeichnis)",
    "cli.export.chunk": "Zeichen pro tracks_partNN.tsv (Standard: 60000)",
    "cli.export.examples": "Beispiele pro Report-Abschnitt (Standard: 40)",
    "cli.export.jsonl": "zusätzlich alle_tags.jsonl mit allen Tags schreiben",
    "cli.export.check_case": "nur Groß-/Kleinschreibungs-Unterschiede melden",
    "cli.export.fingerprint": "Audio-Fingerprints vergleichen (braucht fpcalc)",
    "cli.export.fp_seconds": "Sekunden pro Fingerprint (Standard: 120)",
    "cli.export.fp_threshold": "Ähnlichkeitsschwelle 0.0-1.0 (Standard: 0.70)",
    "cli.export.threads": "parallele Leser (Standard: Anzahl der CPUs)",
    "cli.tags.backup": "Dateien vor dem Schreiben in einen Backup-Ordner kopieren",
    "cli.tags.track_format": ('Track-/Disc-Nummern: keep, number (1/11 -> 1) oder '
                              'padded (1 -> 01)'),
    "cli.tags.diff": "die geplanten Tag-Änderungen nach Feld gruppiert zeigen",
    "cli.tags.diff_csv": "die geplanten Tag-Änderungen als Fixes-CSV schreiben",
    "cli.all.backup": "Dateien vor dem Schreiben in einen Backup-Ordner kopieren",
    "cli.all.track_format": ('Track-/Disc-Nummern: keep, number (1/11 -> 1) oder '
                             'padded (1 -> 01)'),
    "cli.all.diff": "die geplanten Tag-Änderungen nach Feld gruppiert zeigen",
    "cli.all.diff_csv": "die geplanten Tag-Änderungen als Fixes-CSV schreiben",
    "cli.rule_warning": "  REGEL-WARNUNG: {text}",
    "cli.custom_rules": "  Eigene Regeln: {summary}  ({file})",
    "cli.cancelled": "  Abgebrochen.",

    "external.error.missing": "  FEHLER: fehlende(s) Werkzeug(e): {tools}",
    "external.hint.ffprobe": ("  ffprobe fehlt - bitte ffmpeg installieren "
                              "(Debian/Ubuntu: sudo apt install ffmpeg | "
                              "Fedora: sudo dnf install ffmpeg | "
                              "Arch: sudo pacman -S ffmpeg)."),
    "external.hint.ffmpeg": ("  ffmpeg fehlt - bitte ffmpeg installieren "
                             "(Debian/Ubuntu: sudo apt install ffmpeg | "
                             "Fedora: sudo dnf install ffmpeg | "
                             "Arch: sudo pacman -S ffmpeg)."),
    "external.hint.fpcalc": ("  fpcalc fehlt - Debian/Ubuntu: "
                             "sudo apt install libchromaprint-tools | "
                             "Fedora: sudo dnf install chromaprint-tools | "
                             "Arch: sudo pacman -S chromaprint."),
    "external.hint.mutagen": "  mutagen fehlt - bitte ausführen: pip install mutagen.",

    "export.title": "EXPORT - Berichte für ein LLM (nur lesend)",
    "export.done": "  Fertig: {files} Datei(en) -> {outdir}",
    "export.cancelled": "  Abgebrochen - unvollständige Ausgabe bleibt in {outdir}",
    "export.fp.cache": "  Fingerprints: {cached} aus Cache, {todo} neu zu berechnen",
    "export.fp.unknown_error": "unbekannter Fehler",
    "export.fp.failed": ("  Hinweis: {count} Datei(en) ohne Fingerprint, "
                         "Details in fpcalc_fehler.log"),
    "export.error.threshold": "  FEHLER: --fp-schwelle muss zwischen 0.0 und 1.0 liegen.",
    "export.error.minimum": "  FEHLER: {option} muss mindestens {minimum} sein.",
    "export.error.maximum": "  FEHLER: {option} darf höchstens {maximum} sein.",
    "export.error.number": "  FEHLER: {option} muss eine endliche Zahl sein.",
    "export.error.outdir": "  FEHLER: Ausgabeordner {path} lässt sich nicht anlegen: {error}",
    "export.error.no_files": "  FEHLER: Keine Audiodateien gefunden.",
    "export.error.write": "  FEHLER: Schreiben in {path} nicht möglich: {error}",
    "export.error.rollback": ("  FEHLER: Die Veröffentlichung ist fehlgeschlagen ({error}) und "
                              "die Rücknahme ebenfalls. Die Sicherung des vorherigen Berichts "
                              "bleibt erhalten: {path}"),
    "export.error.manifest_conflict": ("  FEHLER: {path} gehört nicht zu Sortiton "
                                       "und bleibt unverändert."),
    "cli.export.report_lang": "Sprache der Berichte (Standard: wie die Oberfläche)",
    "export.fp.progress": "berechnen …",

    "fixes.title": "FIXES - Einzelkorrekturen aus einer CSV",
    "fixes.label.csv": "  CSV: {value}",
    "fixes.label.rows": "  Zeilen: {value}",
    "fixes.writing": "  Schreibe {count} Korrektur(en) …",
    "fixes.done": ("  Fertig: {changed} geändert, {skipped} übersprungen "
                    "von {total} Zeile(n)"),
    "fixes.hint.apply": "  Nur Vorschau - erneut mit --apply ausführen, um zu schreiben.",
    "fixes.warn.empty": "    Hinweis: ein leerer Wert löscht das Feld '{field}'",
    "fixes.skip.changed": ("  Zeile {line}: {path} [{field}] - Wert hat sich geändert "
                           "(erwartet '{expected}', gefunden '{current}'), übersprungen"),
    "fixes.skip.late": ("  Zeile {line}: {path} [{field}] - Wert hat sich seit der Vorschau "
                        "geändert (erwartet '{expected}'), nicht geschrieben"),
    "fixes.row_error": "  Zeile {line}: abgelehnt - {reason}",
    "fixes.error.csv": "  FEHLER: CSV-Datei nicht gefunden: {path}",
    "fixes.error.read": "  FEHLER: {path} kann nicht gelesen werden: {error}",
    "fixes.error.encoding": ("  FEHLER: {path} ist nicht UTF-8-kodiert "
                             "(z. B. Windows-1252). Bitte als UTF-8 speichern."),
    "fixes.error.no_rows": "  FEHLER: keine verwendbaren Zeilen in {path}.",
    "fixes.error.columns": "4 Spalten erwartet (path;field;old;new), {count} gefunden",
    "fixes.error.path": "Pfad fehlt",
    "fixes.error.root_required": "relativer Pfad braucht --root",
    "fixes.error.outside_root": "Pfad liegt außerhalb von --root",
    "fixes.error.extension": "keine Audiodatei: '{path}'",
    "fixes.error.missing_file": "Datei nicht gefunden: '{path}'",
    "fixes.error.field": "unbekanntes Feld '{field}'",
    "fixes.error.value": "ungültiger Wert '{value}' für Feld '{field}'",
    "fixes.error.duplicate": "doppelte Zeile für '{path}' Feld '{field}'",
    "fixes.error.unreadable": "Tags von '{path}' können nicht gelesen werden",
    "cli.fixes.help": "Einzelkorrekturen aus einer CSV anwenden (path;field;old;new)",
    "cli.fixes.file": "CSV-Datei mit den Korrekturen",
    "cli.fixes.root": "Wurzelordner, auf den sich die CSV-Pfade beziehen",
    "cli.fixes.apply": "die Korrekturen schreiben",
    "cli.fixes.backup": "Dateien vor dem Schreiben in einen Backup-Ordner kopieren",

    "dedupe.title": "DEDUPE - doppelte Dateien nach .duplicates verschieben",
    "dedupe.label.mode": "  Modus    : {value}",
    "dedupe.label.target": "  Ziel     : {value}",
    "dedupe.mode.content": "identischer Dateiinhalt",
    "dedupe.mode.tags": "gleicher Künstler + Titel + Album + Länge",
    "dedupe.mode.tags.hint": ("  Hinweis: Tag-Modus ist eine Heuristik - verschiedene "
                              "Kodierungen derselben Aufnahme können zusammenfallen, "
                              "gleich klingende Dateien mit abweichenden Tags nicht."),
    "dedupe.found": ("  {groups} Duplikat-Gruppe(n) gefunden - {files} Datei(en) "
                     "können verschoben werden."),
    "dedupe.group": "  Gruppe {index}: `{keeper}` bleibt, {count} Datei(en) wandern",
    "dedupe.move": "    `{source}`  ->  `{target}`",
    "dedupe.moving": "  Verschiebe {count} Duplikat(e) …",
    "dedupe.none": "  Keine Duplikate gefunden.",
    "dedupe.done": ("  Duplikate: {changed} Datei(en) in {groups} Gruppe(n), "
                    "{total} geprüft."),
    "dedupe.hint.apply": "  Nur Vorschau - erneut mit --apply ausführen, um zu verschieben.",
    "dedupe.skip.changed": "  Übersprungen (seit dem Scan geändert): {name}",
    "dedupe.error.mode": "  FEHLER: unbekannter Modus: {mode}",
    "dedupe.error.read": "  FEHLER: {name} kann nicht gelesen werden: {error}",
    "cli.dedupe.help": ("Doppelte Audiodateien nach .duplicates verschieben "
                        "(löscht nie)"),
    "cli.dedupe.folder": "Musikordner, der geprüft wird",
    "cli.dedupe.by": "was als Duplikat gilt (Standard: Inhalt)",
    "cli.dedupe.apply": "die Duplikate nach .duplicates verschieben",


    "export.report.summary.title": "# Zusammenfassung Musikordner",
    "export.report.summary.folder": "- Ordner: `{root}`",
    "export.report.summary.created": "- Erstellt: {date}",
    "export.report.summary.files": "- Dateien: **{n}** (Lesefehler: {errors})",
    "export.report.summary.size": "- Gesamtgröße: {gb:.2f} GB",
    "export.report.summary.duration": "- Gesamtdauer: {hours:.1f} Stunden",
    "export.report.summary.loose": ("- Lose Dateien direkt im Wurzelordner "
                                    "(unsortiert): {count}"),
    "export.report.summary.warning": ("> [!WARNING]\n"
                                      "> Es konnten keine Dateien erfolgreich gelesen "
                                      "werden."),
    "export.report.formats.title": "## Formate",
    "export.report.formats.bitrate": ("- Bitrate {codec}: Median {median:.0f} kbps, "
                                      "unter {threshold} kbps: {below} von {total}"),
    "export.report.formats.no_cover": "- Ohne Cover: {count}",
    "export.report.tags.title": ("## Fehlende Tags (Anzahl Dateien; `disc` fehlt bei "
                                 "Einzel-CDs normal)"),
    "export.report.tags.entry": "- {field}: {count} ({percent:.1f} %)",
    "export.report.tags.disc": ("- disc: {count} ({percent:.1f} %; meist normal bei "
                                "Einzel-CDs)"),
    "export.report.folders.title": "## Oberste Ordner (Dateien)",
    "export.report.folders.root": "(Wurzel)",
    "export.report.genres.title": "## Genres (alle, mit Anzahl)",
    "export.report.dates.title": "## Datumsformate im Jahr-Tag",
    "export.report.dates.entry": "- {format}: {count}{example}",
    "export.report.dates.example": " (z. B. `{path}`)",
    "export.report.decades.title": "## Jahrzehnte",
    "export.report.decades.entry": "- {prefix}0er: {count}",
    "export.report.artists.title": "## Top-Künstler",
    "export.report.tracks.title": "## Tracknummern-Qualität pro Mehrspur-Album",
    "export.report.tracks.checked": "- Mehrspur-Alben/Ordner geprüft: {count}",
    "export.report.tracks.missing_multi": ("- Dateien mit fehlendem Track-Tag innerhalb "
                                           "dieser Mehrspur-Alben: {count}"),
    "export.report.tracks.albums_missing": ("- Alben mit mindestens einem fehlenden "
                                            "Track-Tag: {count}"),
    "export.report.tracks.all_missing": ("- Alben, bei denen sämtliche Track-Tags fehlen: "
                                         "{count}"),
    "export.report.tracks.gap_albums": "- Alben mit belastbaren Tracknummern-Lücken: {count}",
    "export.report.tracks.sparse": ("- Weitere Alben mit sehr sparsamen/unklaren "
                                    "Nummernfolgen: {count}"),
    "export.report.tracks.incomplete.title": "### Fehlende Track-Tags ({count})",
    "export.report.tracks.incomplete.note": ("_Ein fehlender Track-Tag wird nicht "
                                             "automatisch als fehlender Track gewertet._"),
    "export.report.tracks.incomplete.all": ("{label} / `{album}`: ALLE {total} Track-Tags "
                                            "fehlen"),
    "export.report.tracks.incomplete.some": ("{label} / `{album}`: {missing} von {total} "
                                             "Track-Tags fehlen"),
    "export.report.tracks.gaps.title": "### Belastbare Tracknummern-Lücken ({count})",
    "export.report.tracks.gaps.note": ("_Nur dichte Folgen ab 1 oder explizite "
                                       "Gesamtzahlen (z. B. 03/12) werden als Lücke "
                                       "gewertet._"),
    "export.report.tracks.gaps.entry": "{label} / `{album}`: belastbare Lücken -> {gaps}",
    "export.report.tracks.gaps.more": ", ... ({count} Lücken)",
    "export.report.tracks.no_album": "(ohne Album)",
    "export.report.anomalies.title": "# Automatisch gefundene Auffälligkeiten",
    "export.report.anomalies.note": ("_Nur Hinweise, keine bewiesenen Fehler. Verglichen "
                                     "wird ohne Groß/Klein, Akzente, Leerzeichen und "
                                     "Bindestrich-Arten._"),
    "export.report.variants.title": "## {title} ({count})",
    "export.report.variants.artist": "Künstler: nur Schreibweise verschieden",
    "export.report.variants.albumartist": "Album-Künstler: nur Schreibweise verschieden",
    "export.report.variants.album": "Album (pro Künstler): nur Schreibweise verschieden",
    "export.report.variants.genre": "Genre: nur Schreibweise verschieden",
    "export.report.folder_artist.title": ("## Oberster Ordner passt nicht zu "
                                          "Album-Künstler/Künstler-Tag ({count} Paare)"),
    "export.report.folder_artist.note": ("_Schon herausgerechnet: gekappte Ordnernamen "
                                         "(ab {trunc} Zeichen als Anfang des Tags "
                                         "akzeptiert) und Ordner, die einem von mehreren "
                                         "Künstlern im Tag entsprechen ({skipped} Dateien "
                                         "betroffen, Ordner- und Album-Prüfung zusammen)._"),
    "export.report.folder_album.title": ("## Album-Ordner passt nicht zum Album-Tag "
                                         "({count} Paare)"),
    "export.report.folder_tag": 'Ordner "{folder}" <-> Tag "{tag}" ({count}x)',
    "export.report.style.title": "## Stil-Probleme in Tags ({count} Dateien)",
    "export.report.style.junk": "Junk im {field} ('{match}')",
    "export.report.style.double_space": "Doppelte Leerzeichen im {field}",
    "export.report.style.track_in_title": "Tracknummer im Titel-Tag",
    "export.report.style.underscores": "Unterstriche statt Leerzeichen im Titel",
    "export.report.style.all_caps": "{field} nur in GROSSBUCHSTABEN",
    "export.report.style.all_lower": "{field} nur kleingeschrieben",
    "export.report.field.title": "Titel",
    "export.report.field.artist": "Künstler",
    "export.report.field.album": "Album",
    "export.report.field.albumartist": "Album-Künstler",
    "export.report.field.genre": "Genre",
    "export.report.filename.title": ("## Dateiname enthält den Titel-Tag nicht ({count}; "
                                     "`: / ? * |` -> `_` und gekürzte Namen sind schon "
                                     "herausgerechnet)"),
    "export.report.filename.entry": '`{path}` (Titel-Tag: "{title}")',
    "export.report.covers.title": ("## Cover ({count} Datei(en) ohne eingebettetes Cover)"),
    "export.report.covers.note": ("_Eine Cover-Datei im Ordner (cover.jpg, folder.jpg, "
                                  "front.jpg, …) wird nur gemeldet, nichts automatisch "
                                  "eingebettet._"),
    "export.report.covers.unembedded.title": ("### Cover-Datei vorhanden, nicht eingebettet "
                                              "({folders} Ordner, {files} Datei(en))"),
    "export.report.covers.unembedded.entry": "- `{folder}` – {cover} ({count} Datei(en))",
    "export.report.covers.missing.title": ("### Weder eingebettet noch Cover-Datei "
                                           "({folders} Ordner, {files} Datei(en))"),
    "export.report.covers.missing.entry": "- `{folder}` ({count} Datei(en))",
    "export.report.duplicates.title": ("## Mögliche Duplikate (gleicher Künstler+Titel) "
                                       "({count} Gruppen)"),
    "export.report.inconsistent.title": ("## Ordner mit uneinheitlichem Album/"
                                         "Album-Künstler/Genre ({count}; Wurzel "
                                         "ausgenommen)"),
    "export.report.dup_tracks.title": ("## Doppelte Tracknummern im selben Ordner+Album "
                                       "({count})"),
    "export.report.samplers.title": ("## Vermutliche Sampler ohne expliziten "
                                     "Album-Künstler ({count})"),
    "export.report.sampler.missing_albumartist": ("`{dir}` ({artists} Künstler, "
                                                  "Album-Künstler fehlt bei "
                                                  "{missing}/{total})"),
    "export.report.sampler.various": ("`{dir}` ({artists} Künstler, Album-Künstler "
                                      "überall \"Various Artists\")"),
    "export.report.errors.title": "## Lesefehler ({count})",
    "export.report.unreadable": "nicht lesbar",
    "export.report.list.empty": "- (keine)",
    "export.report.list.more": "- ... ({count} weitere)",
    "export.report.date.empty": "(leer)",
    "export.report.date.year": "YYYY",
    "export.report.date.ymd": "YYYY-MM-DD",
    "export.report.date.ymd_dot": "YYYY.MM.DD",
    "export.report.date.ym": "YYYY-MM",
    "export.report.date.slash_ymd": "YYYY/MM/DD",
    "export.report.date.slash_ym": "YYYY/MM",
    "export.report.date.dmy": "DD.MM.YYYY",
    "export.report.date.iso": "ISO-Zeitstempel",
    "export.report.date.range": "YYYY-YYYY (Bereich)",
    "export.report.date.other": "Freitext / Sonstiges",
    "export.report.fp.title": ("## Audio-Fingerprint-Duplikate ({groups} Gruppen; "
                               "{n_fp}/{n_total} Dateien hatten einen Fingerprint; "
                               "Basisschwelle {threshold:.0%})"),
    "export.report.fp.note": ("_Die Einstufung kombiniert Audio-Ähnlichkeit, "
                              "Künstler+Titel, Album, Dauer und Duplikat-Marker im "
                              "Dateinamen. Der Prozentwert einer Gruppe ist die "
                              "*schwächste bestätigte Verbindung* innerhalb der Gruppe, "
                              "nicht die Ähnlichkeit jedes einzelnen Paars: weitere "
                              "Dateien können über eine Kette ähnlicher Aufnahmen "
                              "angehängt sein. Ein hoher Fingerprint-Wert allein beweist "
                              "keine identische Aufnahme. Versionen, Cover, Instrumentals, "
                              "Edits und verschiedene Sprachfassungen können ebenfalls "
                              "hohe Ähnlichkeit erreichen. Ein technischer "
                              "Qualitätshinweis nennt bei wahrscheinlichen Dubletten eine "
                              "Variante mit höherer Bitrate, löscht oder bevorzugt aber "
                              "nichts automatisch._"),
    "export.report.fp.bucket.title": "### {title} ({count} Gruppen)",
    "export.report.fp.bucket.sehr_wahrscheinlich": "Sehr wahrscheinlich echte Dublette",
    "export.report.fp.bucket.wahrscheinlich": "Wahrscheinliche Dublette",
    "export.report.fp.bucket.pruefen": "Prüfen – könnte andere Version sein",
    "export.report.fp.bucket.aehnlich": "Ähnliche Aufnahme / mögliche Variante",
    "export.report.fp.flag.same_identity": "Künstler+Titel gleich",
    "export.report.fp.flag.diff_identity": "Künstler/Titel verschieden",
    "export.report.fp.flag.same_duration": "Länge ähnlich",
    "export.report.fp.flag.diff_duration": "Länge verschieden",
    "export.report.fp.flag.same_album": "Album gleich",
    "export.report.fp.flag.marker": "Duplikat-Marker im Dateinamen",
    "export.report.fp.quality_hint": "; höhere Bitrate: `{path}` ({kbps}k)",
    "export.prompt": """\
# Aufgabe: Musikbibliothek prüfen und Verbesserungen vorschlagen

Du bekommst den Tag-Export meines Musikordners:
- `01_zusammenfassung.md` - Zusammenfassung und Statistik
- `02_auffaelligkeiten.md` - automatisch gefundene Auffälligkeiten
- `03_duplikate.md` - Audio-Fingerprint-Duplikate (falls vorhanden)
- {part_files} - eine Zeile pro Datei (tab-getrennt): {cols}
  (`path` ist relativ zum Musikordner, `sek` = Dauer in Sekunden, `cover` = j/n;
  mehrere Werte in einem Tag sind mit " | " getrennt)
- `alle_tags.jsonl` - alle Tags jeder Datei, ein JSON-Objekt pro Zeile (nur mit `--jsonl`)
- `fpcalc_fehler.log` - Fehler des Fingerprint-Werkzeugs (nur wenn welche auftraten)

Die Listen in `01_*` und `02_*` sind nach einigen Beispielen gekürzt („... (N weitere)“).
Die TSV-Dateien sind vollständig – nutze sie, wenn etwas erschöpfend sein muss.

Meine Sortier-Software (Sortiton) arbeitet mit Regeln in einer `my_rules.ini`.

## Bereits aktive Regeln
Diese nicht wiederholen; nur ergänzen, was fehlt oder ihnen widerspricht.

```ini
{rules}
```

## Was ich von dir möchte
1. **Überblick:** Was ist der Zustand der Bibliothek? Was sind die größten Baustellen?
2. **Regeln für `my_rules.ini`** - für Wiederkehrendes (Schreibweisen von Künstlern,
   Genres vereinheitlichen), exakt in diesem Format:
   ```ini
   [Artist]
   Falscher Künstler = Richtiger Künstler

   [Artist Regex]
   ^Falscher Künstler$ = Richtiger Künstler

   [Genre]
   Falsches Genre = Richtiges Genre
   Müll-Genre =

   [Protected]
   Simon & Garfunkel
   ```
   `[Artist]` ersetzt den Text **überall** im Wert: eine Regel `Rock = Stone`
   macht auch aus „Rockstar“ ein „Stonestar“. Nutze `[Artist Regex]` mit `^...$`,
   wenn nur der vollständige Name passen darf.
3. **Einzelkorrekturen** für Dateien, die eine Regel nicht abdeckt, als CSV mit Semikolon:
   `path;feld;alt;neu` (feld = artist, albumartist, album, title, track, disc, year, genre)
   `alt` muss **exakt** der TSV-Zelle entsprechen – auch `1/3` bei `track` und der
   Rohtext bei `year` – sonst wird die Zeile übersprungen. Speichern und dann
   `sortiton fixes datei.csv --root ~/Musik` (Vorschau) bzw. mit `--apply` ausführen.
4. **Ordner-/Dateinamen:** Wo passt die Ordnerstruktur nicht zu den Tags?
   Vorschläge für ein einheitliches Schema.
5. **Duplikate, Sampler, fehlende Cover/Tags und Tracknummern** kurz priorisiert auflisten.

## Regeln für dich
- Erfinde nichts. Jahre, Alben o. Ä. nur vorschlagen, wenn sie aus den Daten
  eindeutig hervorgehen; sonst als Rückfrage markieren.
- Groß-/Kleinschreibung NICHT anfassen: GROSSBUCHSTABEN, nur-klein und andere Stilisierungen
  (z. B. "Ado - KIRA", "amnesia", "deadmau5") sind meist die Originalschreibweise und korrekt.
  Melde nur Fälle, in denen DASSELBE Album/derselbe Künstler in mehreren Schreibweisen vorkommt.
- Sonderzeichen in Dateinamen wurden vom Dateisystem oft durch `_` ersetzt (`: / ? * |`) -
  das ist kein Fehler. `(2)` am Dateinamen deutet auf eine doppelte Datei hin.
- Genres können Länder, Sprachen, Fandoms, Plattform-Kategorien (z. B. "Music",
  "Film & Animation") oder Spaß-Tags enthalten. Schlage eine kleine, sinnvolle Liste echter
  Genres vor und frage mich bei Grenzfällen (z. B. "Hololive", "Japanese"), ob ich sie
  behalten will. Falsch geschriebene Kürzel (EDM, R&B, IDM, UK ...) darfst du korrigieren.
- Audio-Fingerprint-Gruppen sind nach Ähnlichkeit gestuft. Gleiche Aufnahme (Kopie) und verwandte Version (Instrumental,
  Cover, andere Sprache, Edit, Kurzfassung) sind NICHT dasselbe. Versionen behalten, echte
  Kopien zusammenfassen und dabei die bessere Datei (höhere Bitrate, vollständige Dauer,
  richtiger Ordner) nennen.
- Weicht ein Ordnername von den Tags ab, sag mir, ob eher der Ordner oder der Tag
  angepasst werden sollte.
- Tags, die zum Original passen, sind korrekt - "Auffälligkeiten" der Zusammenfassung sind nur
  Hinweise, keine Fehler. Prüfe selbst, ob wirklich etwas falsch ist.
- Bei Unsicherheit lieber fragen als raten.
- Arbeite die Teile der Reihe nach ab; gib pro Teil nur die *Änderungen* aus.
- Am Ende: eine zusammengeführte, deduplizierte `my_rules.ini`.

Es gibt {n} Datei(en) in {parts} Teil(en). Fang mit der Zusammenfassung an.
""",

    "export.prompt.no_rules": "# (noch keine eigenen Regeln – `my_rules.ini` ist leer oder fehlt)",

    "log.title": "# Sortiton - Protokoll",
    "log.start": "# Start   : {time}",
    "log.command": "# Befehl  : {command}",
    "log.system": ("# System  : ffprobe={ffprobe}, mutagen={mutagen}, "
                   "Lesen={read} Worker, Schreiben={write} Worker"),
    "log.end": "# Ende    : {time}",
    "log.end_rc": "# Ende    : {time}  (rc={rc})",
    "log.available": "ok",
    "log.missing": "fehlt",
    "log.mode.preview": "VORSCHAU (nichts wird geändert)",
    "log.mode.live": "LIVE (Änderungen werden ausgeführt)",
    "log.mode_line": "  Modus: {mode}",

    "file.error.no_free_name": "Kein freier Zielname gefunden für: {path}",

    "task.error.folder": "  FEHLER: Ordner nicht gefunden: {path}",
    "task.error.source": "  FEHLER: Quellordner nicht gefunden: {path}",
    "task.error.target_required": "  FEHLER: --move erfordert einen Zielordner.",
    "task.error.target_missing": "  FEHLER: Ein Zielordner ist erforderlich.",
    "task.error.target_invalid": "  FEHLER: Ziel ist kein beschreibbarer Ordner: {path}",
    "task.error.target_in_source": ("  FEHLER: Der Zielordner darf nicht der Quellordner "
                                    "sein oder darin liegen: {target}"),
    "task.label.folder": "  Ordner : {value}",
    "task.label.source": "  Quelle : {value}",
    "task.label.target": "  Ziel   : {value}",
    "task.label.copy_target": "  Kopie   : {value}",
    "task.label.pattern": "  Muster : {value}",
    "task.label.files": "  Dateien: {value}",
    "task.diff.title": "  Geplante Tag-Änderungen",
    "task.diff.none": "  Keine Tag-Änderungen.",
    "task.diff.csv": "  Diff-CSV: {path} ({count} Zeile(n))",
    "task.diff.csv_error": "  FEHLER: Diff-CSV konnte nicht geschrieben werden ({path}): {error}",
    "task.diff.csv_exists": ("  FEHLER: Konflikt: Diff-CSV-Ziel ist bereits belegt, "
                             "nichts geschrieben ({path})"),
    "task.label.mode": "  Modus  : {value}",
    "task.title.tags": "MUSIK - TAG-BEREINIGUNG",
    "task.title.rename": "MUSIK - UMBENENNEN (Tags -> Dateiname)",
    "task.title.sort": "MUSIK - SORTIEREN  [{action}]",
    "task.title.all": "MUSIK - ALL-IN-ONE  (Tags -> Umbenennen -> Sortieren)",
    "task.action.move": "MOVE (verschieben)",
    "task.action.copy": "COPY (kopieren)",
    "task.writing": "  Schreibe {count} Datei(en) …",
    "task.progress.writing": "schreibe …",
    "task.progress.sorting": "sortiere …",
    "task.progress.copying": "kopiere …",
    "task.ok": "  OK: {name}",
    "task.error.file": "  FEHLER '{name}': {error}",
    "task.error.unreadable": "  ÜBERSPRUNGEN (kein Leseprogramm konnte sie lesen): {name}",
    "task.unreadable.count": ("  Nicht lesbar: {count} von {total} Datei(en) - "
                              "sie wurden nicht geprüft und nicht geändert."),
    "task.tags.nothing": "  Keine Änderungen nötig - alle lesbaren Dateien sind bereits sauber.",
    "task.tags.none_readable": ("  FEHLER: Keine der {total} Datei(en) konnte gelesen werden. "
                                "Das ist kein sauberer Bestand, sondern ein Leseproblem."),
    "task.skip.symlink": "  ÜBERSPRUNGEN (symbolischer Link, bleibt unverändert): {name}",
    "task.progress.backup": "sichere …",
    "task.backup.done": "  Backup von {count} Datei(en): {path}",
    "task.backup.failed": "  Backup-Ordner konnte nicht angelegt werden ({path}): {error}",
    "task.backup.prune_failed": "  Altes Backup '{path}' konnte nicht entfernt werden: {error}",
    "task.backup.incomplete": ("  Backup unvollständig; es wurde keine Datei geändert. "
                               "Teil-Backup: {path}"),
    "task.backup.aborted": "  Lauf gestoppt: Das gewünschte Backup ist nicht vollständig.",
    "task.copy.aborted": "  Lauf gestoppt: Die Kopie ist nicht vollständig.",
    "task.copy.partial": ("  ACHTUNG: {count} Kopie(en) liegen bereits in {path}. "
                          "Der Lauf wurde gestoppt, aber der Zielordner ist nicht mehr "
                          "unverändert - diese Dateien bleiben dort liegen."),
    "task.backup.file_error": "  BACKUP FEHLGESCHLAGEN '{name}': {error}",
    "task.scan.done": "  {files} Dateien · {albums} Alben · {artists} Künstler",
    "task.tags.done": "  Fertig. Dateien mit Änderungen: {changed} / {total}",
    "task.rename.done": "  Umbenannt: {renamed}   Bereits korrekt/übersprungen: {skipped}",
    "task.rename.stale": ("  Lauf gestoppt: Der Plan ist veraltet - '{name}' wurde "
                          "seit der Vorschau geändert oder entfernt."),
    "task.rename.changed": "die Datei wurde seit der Vorschau geändert: {name}",
    "task.rename.conflict": "das Ziel ist inzwischen belegt: {name}",
    "task.rename.partial": ("  Teilweise ausgeführt: {done} von {total} Schritten; "
                            "die übrigen Dateien blieben unverändert."),
    "task.sort.done": "  Verarbeitet: {done} / {total}   Übersprungen: {skipped}",
    "task.placed": "  Einsortiert: {count}",
    "task.copied": "  Kopiert: {count}",
    "task.error.count": "  Fehler: {count}",
    "task.hint.apply": "  --> Zum Schreiben: --apply anhängen.",
    "task.hint.apply_run": "  --> Zum Ausführen: --apply anhängen.",
    "task.step": "#  {title}",
    "task.aborted": "  ABBRUCH in '{title}' (rc={rc}).",
    "task.cancelled": "  Abgebrochen.",
    "task.all.done": "  ALL-IN-ONE fertig. ({mode})",
    "task.mode.applied": "ausgeführt",
    "task.mode.preview": "Vorschau",
    "task.step.tags": "Tags bereinigen",
    "task.step.rename": "Umbenennen",
    "task.step.sort": "Sortieren",
    "task.step.label": "{index}/{total} · {title}",

    "rules.file": "  Regeldatei : {path}",
    "rules.created": "  Angelegt   : {path}",
    "rules.present": "  Vorhanden  : {path}  (nichts geändert)",
    "rules.error.create": "  FEHLER: Vorlage konnte nicht angelegt werden: {error}",
    "rules.loaded": "  Geladen    : {summary}",
    "rules.none": "keine Einträge (Datei leer oder nur Kommentare)",
    "rules.warning": "  WARNUNG    : {text}",
    "rules.status.ok": "  Status     : in Ordnung",
    "rules.warn.read": "Regeldatei konnte nicht gelesen werden ({file}): {error}",
    "rules.warn.write": "Regeldatei konnte nicht aktualisiert werden ({file}): {error}",
    "rules.warn.invalid": "Regeldatei ist fehlerhaft ({file}): {error}",
    "rules.warn.artist_no_equals": 'Künstler-Regel „{rule}“ ohne „=“ – übersprungen (alt = neu).',
    "rules.warn.regex_no_equals": 'Regex-Regel „{rule}“ ohne „=“ – übersprungen (MUSTER = ERSATZ).',
    "rules.warn.regex_invalid": 'Regex-Regel „{rule}“ ungültig – übersprungen: {error}',
    "rules.warn.regex_too_long": 'Regex-Regel „{rule}“ ist zu lang – übersprungen.',
    "rules.warn.regex_unsafe": ('Regex-Regel „{rule}“ enthält verschachtelte/alternierende '
                                'Quantoren (ReDoS-Risiko) – übersprungen.'),
    "rules.warn.genre_no_equals": 'Genre-Regel „{rule}“ ohne „=“ – übersprungen (alt = neu).',
    "rules.warn.pipe_separator": ('Künstler-Regel „{rule}“ enthält „|“ – wird wie „;“ '
                                  'gelesen (Mehrfachwerte sind intern mit „; “ verbunden).'),
    "rules.warn.protected_conflict": ('Künstler-Regel „{rule}“ steht auch unter [Protected] – '
                                      '[Protected] hat Vorrang, die Regel wird ignoriert.'),
    "rules.summary.artists": "{count} Künstler",
    "rules.summary.artists_plural": "{count} Künstler",
    "rules.summary.regex": "{count} Regex",
    "rules.summary.genre": "{count} Genre",
    "rules.summary.protected": "{count} geschützt",

    "rules.defaults.body": """\
# -- Standardregeln ---------------------------------------------------------
#  Diese Einträge steckten früher fest im Programm. Jetzt sind sie normale
#  Custom Rules: ändern, löschen oder unten eigene Einträge ergänzen.

[Artist]
# Namen, die ein Trenner falsch zusammengefügt hat:
Orchestr; a; Plays = Orchestra Plays

[Artist Regex]
# „A from B“ / „A with B“ werden zwei Künstler; lange „nunu…“-Ketten kürzen:
\\s+from\\s+ = ;
\\s+with\\s+ = ;
nu{16,} = nunununununununu

[Genre]
# Gängige Schreibweisen von Musikstilen:
jpop = J-Pop
j pop = J-Pop
j-pop = J-Pop
jrock = J-Rock
j rock = J-Rock
j-rock = J-Rock
kpop = K-Pop
k pop = K-Pop
k-pop = K-Pop
cpop = C-Pop
c pop = C-Pop
c-pop = C-Pop
vtuber = VTuber
vocaloid = Vocaloid

[Protected]
# Beispiel & Co
# Foo/Bar = Foo / Bar""",

    "rules.template.header": """\
# Deine Regeln für Sortiton (my_rules.ini).
# Wird bei jedem Lauf gelesen. Alles hier ist änderbar – es gibt keine
# versteckten Regeln.
#
#  Aufbau: eine Regel pro Zeile „alt = neu“
#
#    [Artist]         Ersetzungen für Künstler / Album-Künstler
#                     (Groß-/Kleinschreibung wird ignoriert)
#    [Artist Regex]   Ersetzungen per regulärem Ausdruck (Gruppen wie \\1 möglich)
#    [Genre]          Genre-Schreibweisen vereinheitlichen –
#                     ein leerer Wert rechts vom „=“ löscht das Genre
#    [Protected]      Namen, die unverändert bleiben sollen (z. B. mit „&“,
#                     „/“ oder „,“) – sie werden nie getrennt. Optional:
#                     „= Wunsch-Schreibweise“ dahinter.
#
#  Die Standardregeln unten sind aktiv. Passe sie frei an, lösche sie oder
#  ergänze eigene Einträge. Die Beispiele sind auskommentiert (#).

[Artist]
# Beispielband = Beispiel Band

[Artist Regex]
# (?i)\\bbeispiel\\s*band\\b = Beispiel Band

[Genre]
# synthiepop = Synth-Pop
# muellgenre = 

[Protected]
# Beispiel & Co
# Foo/Bar = Foo / Bar""",

    "gui.window.title": "Sortiton",
    "gui.button.custom_rules": "Eigene Regeln",
    "gui.chip.tool_ok": "{tool} ✓ {version}",
    "gui.chip.tool_ok_noversion": "{tool} ✓",
    "gui.chip.tool_missing": "{tool} fehlt",
    "gui.tab.tags": "Tags bereinigen",
    "gui.tab.rename": "Umbenennen",
    "gui.tab.sort": "Sortieren",
    "gui.tab.all": "Alles anwenden",
    "gui.tab.tools": "Werkzeuge",
    "gui.button.preview": "Vorschau",
    "gui.button.change": "Ändern…",
    "gui.button.write_tags": "Tags schreiben",
    "gui.button.rename": "Umbenennen",
    "gui.button.sort": "Sortieren",
    "gui.button.run_all": "Alles ausführen",
    "gui.button.run_tool": "Ausführen",
    "gui.button.write_fixes": "Korrekturen schreiben",
    "gui.button.copy_prompt": "Prompt kopieren",
    "gui.button.open_export": "Report öffnen",
    "gui.button.clear": "Leeren",
    "gui.button.open_logs": "Logs öffnen",
    "gui.button.insert_template": "Vorlage einfügen",
    "gui.button.system_editor": "System-Editor",
    "gui.button.cancel": "Abbrechen",
    "gui.button.save": "Speichern",
    "gui.label.music_folder": "Musikordner",
    "gui.label.source_folder": "Quellordner",
    "gui.label.target_folder": "Zielordner",
    "gui.label.target_folder.tags": "Bereinigt nach (optional)",
    "gui.label.target_folder.rename": "Umbenannt nach (optional)",
    "gui.label.pattern": "Namensmuster",
    "gui.label.mode": "Modus",
    "gui.mode.copy": "Kopieren",
    "gui.mode.move": "Verschieben",
    "gui.label.log": "Protokoll",
    "gui.hint.tags": ("Bereinigt Künstler, Album-Künstler, Titel, Album und Genre. Eigene "
                      "Regeln: „Eigene Regeln“ oben rechts. Dateien werden nie "
                      "verschoben oder sortiert. Mit einem Zielordner wird der Ordner "
                      "dorthin kopiert und nur die Kopien werden bereinigt; die Quelle "
                      "behält ihre Tags."),
    "gui.hint.rename_placeholders": ("Platzhalter: %artist%  %albumartist%  %album%  %title%"
                                     "  %track%  %disc%  %year%"),
    "gui.hint.sort": ("Ziel: Künstler/Album/Datei – ohne Album-Tag nur Künstler/Datei. "
                      "Belegte Namen bekommen „ (2)“, „ (3)“ …"),
    "gui.hint.all": ("Ein Durchlauf: Tags bereinigen → Dateien umbenennen → in die Bibliothek "
                     "sortieren."),
    "gui.hint.rename": ("Benennt Dateien nach ihren Tags um. Die Vorschau zeigt zuerst "
                        "die neuen Namen – vor „Umbenennen“ ändert sich nichts. Mit "
                        "einem Zielordner wird der Ordner dorthin kopiert und nur die "
                        "Kopien werden umbenannt; die Quelle behält ihre Namen."),
    "gui.hint.tools": ("Hilfswerkzeuge mit eigenem Ablauf: Berichte exportieren, "
                       "Korrekturen aus einer CSV anwenden oder Duplikate finden."),
    "gui.hint.export": ("Nur lesend: liest den Ordner und schreibt die Berichte. "
                        "In der Bibliothek ändert sich nichts."),
    "gui.hint.dedupe": ("Verschiebt doppelte Audiodateien nach .duplicates. Nichts "
                        "wird gelöscht; restore holt sie zurück. Standard ist "
                        "identischer Inhalt; der Tag-Modus braucht einen Tag-Leser."),
    "gui.hint.fixes": ("Wendet Einzelkorrekturen aus einer CSV an (der Export-Prompt "
                       "verlangt genau dieses Format). Nur Zeilen, deren aktueller "
                       "Wert noch passt, werden geschrieben."),
    "gui.confirm.tags.title": "Tags wirklich schreiben?",
    "gui.confirm.tags.text": ("{changes} Änderungen in {files} Dateien:\n"
                              "Künstler, Album-Künstler, Titel, Album und Genre.\n\n"
                              "Dateien werden nie verschoben oder sortiert. Das lässt "
                              "sich nicht rückgängig machen."),
    "gui.confirm.rename.title": "Dateien wirklich umbenennen?",
    "gui.confirm.rename.text": ("{files} Dateien werden nach dem Muster umbenannt:\n"
                                "{pattern}\n\nKollisionen bekommen „ (2)“, „ (3)“ …"),
    "gui.confirm.sort.title": "Wirklich sortieren?",
    "gui.confirm.sort.text": ("{files} Dateien werden nach Künstler/Album sortiert ({mode}) nach:\n"
                              "{target}\n\nVorhandene Dateien werden nie überschrieben."),
    "gui.confirm.all.title": "Wirklich alles ausführen?",
    "gui.confirm.all.text": ("Drei Schritte in einem Durchlauf für {files} Dateien:\n\n"
                             "  1. Tags bereinigen\n"
                             "  2. Dateien umbenennen\n"
                             "  3. In die Bibliothek sortieren ({mode})\n\n"
                             "  Ziel: {target}"),
    "gui.confirm.note": "Eine Vorschau ändert nichts.",
    "gui.confirm.tools.title": "Korrekturen wirklich schreiben?",
    "gui.confirm.tools.text": ("{changes} Korrekturen aus {files} CSV-Zeile(n) werden "
                               "in die Audiodateien geschrieben."),
    "gui.confirm.dedupe.title": "Duplikate wirklich verschieben?",
    "gui.confirm.dedupe.text": ("{files} doppelte Datei(en) aus {folder} werden in den "
                                "versteckten Ordner .duplicates verschoben. Nichts wird "
                                "gelöscht; sortiton restore holt sie zurück."),
    "gui.confirm.ok": "Änderungen schreiben",
    "gui.confirm.backup": "Backup der Originaldateien erstellen",
    "gui.confirm.append": "\n\nJetzt ausführen?",
    "gui.dialog.pick_folder": "Ordner wählen",
    "gui.dialog.target_missing.title": "Zielordner fehlt",
    "gui.dialog.target_missing.text": "Erst einen Zielordner wählen.",
    "gui.dialog.target_invalid.title": "Ungültiger Zielordner",
    "gui.dialog.target_invalid.text": "Der Zielordner kann nicht erstellt oder beschrieben werden: {path}",
    "gui.dialog.target_in_source.title": "Zielordner im Quellordner",
    "gui.dialog.target_in_source.text": ("Der Zielordner darf nicht der Quellordner sein "
                                         "oder darin liegen:\n\nQuelle: {source}\n"
                                         "Ziel: {target}"),
    "gui.dialog.folder_missing.title": "Ordner fehlt",
    "gui.dialog.folder_missing.text": "Erst einen Ordner wählen.",
    "gui.dialog.folder_not_found.title": "Ordner nicht gefunden",
    "gui.dialog.folder_not_found.text": "Dieser Ordner existiert nicht:\n{path}",
    "gui.dialog.file_not_found.title": "Datei nicht gefunden",
    "gui.dialog.file_not_found.text": "Diese Datei existiert nicht:\n{path}",
    "gui.dialog.save_failed.title": "Speichern fehlgeschlagen",
    "gui.dialog.save_failed.text": "Die Regeldatei konnte nicht geschrieben werden:\n\n{error}",
    "gui.status.ready": "bereit",
    "gui.status.running": "läuft",
    "gui.status.failed": "fehlgeschlagen (rc={rc})",
    "gui.status.cancelled": "abgebrochen",
    "gui.status.cancelling": "wird abgebrochen – Fenster schließt danach",
    "gui.status.progress": "{current} / {total} · {text}",
    "gui.job.tags": "Tag-Bereinigung",
    "gui.job.rename": "Umbenennen",
    "gui.job.sort": "Sortieren",
    "gui.job.all": "Alles anwenden",
    "gui.job.export": "Berichte exportieren",
    "gui.job.fixes": "CSV-Korrekturen anwenden",
    "gui.job.dedupe": "Duplikate finden",
    "gui.job.preview": "{name} (Vorschau)",
    "gui.job.run": "{name} (ausführen)",
    "gui.log.job": "▶ {description}",
    "gui.log.log_file": "  Protokoll: {path}",
    "gui.log.error": "FEHLER:\n{text}",
    "gui.log.rule_warning": "  Regel-Warnung: {text}",
    "gui.log.rules": "  {prefix}: {summary}  ({file})",
    "gui.log.no_rules": "keine Regeln geladen",
    "gui.rules.prefix": "Eigene Regeln",
    "gui.rules.prefix_saved": "Eigene Regeln gespeichert",
    "gui.rules.editor.title": "Eigene Regeln – my_rules.ini",
    "gui.rules.editor.heading": "Eigene Regeln",
    "gui.rules.editor.hint": 'Eine Regel pro Zeile „alt = neu“ – gespeichert wird nach {path}',
    "gui.rules.status.template": "Vorlage eingesetzt – noch nicht gespeichert",
    "gui.rules.status.saved_warnings": "Gespeichert, {count} Warnungen – siehe Protokoll",
    "gui.rules.status.saved": "Gespeichert ✓  ({summary})",
    "gui.rules.status.none": "keine Einträge",
    "gui.rules.status.prefilled": "Vorbelegt – noch nicht gespeichert",
    "gui.rules.status.reloaded": "Von der Festplatte neu geladen",
    "gui.rules.status.missing": "Die Regeldatei existiert nicht auf der Festplatte",
    "gui.button.reload": "Neu laden",
    "gui.button.overwrite": "Überschreiben",
    "gui.button.discard": "Verwerfen",
    "gui.button.keep_editing": "Weiter bearbeiten",
    "gui.button.replace": "Ersetzen",
    "gui.rules.conflict.title": "Regeldatei wurde extern geändert",
    "gui.rules.conflict.text": ("Die Datei wurde seit dem Öffnen von einem anderen Programm "
                                "geändert. Lade die externe Fassung neu, überschreibe sie mit "
                                "dem Editorinhalt oder brich ab."),
    "gui.rules.confirm_discard.title": "Änderungen verwerfen?",
    "gui.rules.confirm_discard.text": ("Im Editor stehen ungespeicherte Änderungen. Fenster "
                                       "schließen und die Änderungen verwerfen?"),
    "gui.rules.confirm_replace.title": "Editorinhalt ersetzen?",
    "gui.rules.confirm_replace.text": ("Im Editor steht noch ungespeicherter Text. "
                                       "Durch den neuen Inhalt ersetzen?"),
    "gui.rules.confirm_template.title": "Vorlage einfügen?",
    "gui.rules.confirm_template.text": ("Der Text im Feld wird durch die Vorlage ersetzt – die Datei "
                                        "selbst bleibt unverändert, bis du speicherst."),
    "gui.language.de": "DE",
    "gui.language.en": "EN",
    "gui.dialog.busy.title": "Bitte warten",
    "gui.dialog.busy.text": "Es läuft noch ein Auftrag. Bitte warten, bis er fertig ist.",
    "gui.dialog.preview_stale.title": "Vorschau nötig",
    "gui.dialog.preview_stale.text": ("Die Eingaben wurden geändert oder der letzte "
                                      "Lauf hat geschrieben. Bitte vor dem Schreiben "
                                      "eine neue Vorschau erstellen."),
    "gui.dialog.force_close.title": "Trotzdem schließen?",
    "gui.dialog.force_close.text": ("Der Auftrag läuft noch. Beim Schließen kann "
                                    "eine Datei mitten im Schreiben unterbrochen "
                                    "werden. Trotzdem schließen?"),
    "gui.dialog.filetype.csv": "CSV / Text",
    "gui.dialog.filetype.all": "Alle Dateien",
    "gui.dialog.close.title": "Ein Auftrag läuft noch",
    "gui.dialog.close.text": ("Ein Auftrag läuft noch. Abbrechen und das Fenster "
                              "schließen, sobald er beendet ist?"),

    "gui.button.settings": "Einstellungen",
    "gui.button.hide_config": "Konfiguration ausblenden",
    "gui.button.show_config": "Konfiguration einblenden",
    "gui.button.choose_folder": "Ordner auswählen",
    "gui.button.choose_file": "Datei auswählen …",
    "gui.button.refresh": "Aktualisieren",
    "gui.button.preview_create": "Vorschau erstellen",
    "gui.button.details": "Details anzeigen",
    "gui.button.back": "Zurück",
    "gui.button.close": "Schließen",
    "gui.button.open_backup": "Backup öffnen",
    "gui.button.open_settings": "Einstellungen öffnen",
    "gui.section.music_folder": "Musikordner",
    "gui.section.folders": "Ordner",
    "gui.section.options": "Optionen",
    "gui.section.active_rules": "Aktive Bereinigung",
    "gui.section.preview": "Vorschau",
    "gui.section.preview_summary": "Vorschau – Zusammenfassung aller Änderungen",
    "gui.section.result": "Ergebnis",
    "gui.result.none": "Noch kein Lauf – hier erscheinen die Zahlen des letzten Laufs.",
    "gui.choice.report_lang.ui": "Wie die Oberfläche",
    "gui.choice.report_lang.en": "Englisch",
    "gui.choice.report_lang.de": "Deutsch",
    "gui.tool.export": "Export",
    "gui.tool.export.run": "Export starten",
    "gui.tool.fixes": "Korrekturen",
    "gui.tool.fixes.run": "Korrekturen schreiben",
    "gui.tool.dedupe": "Duplikate",
    "gui.tool.dedupe.run": "Duplikate verschieben",
    "gui.choice.by.content": "Identischer Inhalt",
    "gui.choice.by.tags": "Gleiche Tags + Länge",
    "gui.tools.section.files": "Dateien & Ordner",
    "gui.tools.section.report": "Inhalt der Berichte",
    "gui.tools.section.advanced": "Duplikate & Tempo",
    "gui.tools.section.more_options": "Weitere Optionen",
    "gui.tools.label.export.folder": "Musikordner",
    "gui.tools.label.export.output": "Berichtsordner (optional)",
    "gui.tools.label.fixes.file": "Korrekturdatei (CSV)",
    "gui.tools.label.fixes.root": "Musikordner",
    "gui.tools.label.dedupe.folder": "Musikordner",
    "gui.tools.label.dedupe.by": "Was als Duplikat gilt",
    "gui.tools.badge.readonly": "nur lesend",
    "gui.tools.badge.writes": "schreibt Dateien",
    "gui.tools.readonly_note": "Nur lesend – es ändert sich nichts.",
    "gui.tools.fine_tuning_hint": ("Berichtslänge, Duplikatprüfung und Leseranzahl "
                                   "stehen in den Einstellungen."),
    "gui.label.last_entries": "Letzte Einträge",
    "gui.stats.unknown": "Noch kein Ordner analysiert",
    "gui.stats.scanning": "Dateien werden gezählt …",
    "gui.stats.press_refresh": "„Aktualisieren“ zählt die Dateien",
    "gui.stats.summary": "{files} Audiodateien · {albums} Alben · {artists} Künstler",
    "gui.pill.artist": "Künstler {count}",
    "gui.pill.regex": "Muster {count}",
    "gui.pill.genre": "Genre {count}",
    "gui.pill.protected": "Geschützt {count}",
    "gui.pill.none": "Keine eigenen Regeln",
    "gui.pill.warnings": "{count} Warnungen",
    "gui.preview.none": "Noch keine Vorschau. „Vorschau erstellen“ zeigt, was sich ändert.",
    "gui.preview.run_first": "Erst eine Vorschau erstellen",
    "gui.preview.running": "Vorschau wird erstellt …",
    "gui.preview.stale": "Vorschau ist veraltet, bitte neu erstellen",
    "gui.preview.unchanged": "Nichts zu tun – alles ist bereits korrekt.",
    "gui.preview.summary_tags": "{changes} Änderungen in {files} Dateien",
    "gui.preview.summary_files": "{files} Dateien betroffen",
    "gui.preview.more": "+{count} weitere",
    "gui.preview.collapse": "− Einklappen",
    "gui.preview.details.count": "{count} Änderung",
    "gui.preview.details.count_plural": "{count} Änderungen",
    "gui.preview.details.truncated": ("Es werden nur die ersten {shown} von {total} "
                                      "Änderungen angezeigt."),
    "gui.preview.details.empty_value": "(leer)",
    "gui.preview.column.field": "Feld",
    "gui.preview.column.old": "Vorher",
    "gui.preview.column.new": "Nachher",
    "gui.preview.column.more": "Weitere",
    "gui.field.artist": "Künstler",
    "gui.field.album_artist": "Album-Künstler",
    "gui.field.title": "Titel",
    "gui.field.album": "Album",
    "gui.field.genre": "Genre",
    "gui.field.track": "Track",
    "gui.field.disc": "Disc",
    "gui.field.year": "Jahr",
    "gui.field.file": "Datei",
    "gui.field.folder": "Ordner",
    "gui.result.changed": "geändert",
    "gui.result.planned": "Änderungen geplant",
    "gui.result.analysed": "Dateien analysiert",
    "gui.result.skipped": "übersprungen",
    "gui.result.unreadable": "nicht lesbar (nicht geprüft)",
    "gui.result.kept": "behalten (ausdrücklich gewählt)",
    "gui.result.errors": "Fehler",
    "gui.result.tags_changed": "Tags bereinigt",
    "gui.result.copied": "Dateien kopiert",
    "gui.result.renamed": "Dateien umbenannt",
    "gui.result.sorted": "Dateien sortiert",
    "gui.result.parts": "Report-Dateien",
    "gui.result.duplicates": "Duplikat-Gruppen",
    "gui.status.scanning": "Analysiere Dateien …",
    "gui.status.percent": "{current} / {total} · {percent} %",
    "gui.log.ffprobe_missing": "  Hinweis: ffprobe fehlt – Tags werden langsamer gelesen (ffmpeg installieren).",
    "gui.settings.title": "Einstellungen",
    "gui.settings.heading": "Einstellungen",
    "gui.settings.scale": "Darstellung: {percent} %",
    "gui.settings.theme": "Farbschema",
    "gui.theme.auto": "Auto (System)",
    "gui.theme.light": "Hell",
    "gui.theme.dark": "Dunkel",
    "gui.settings.tools": "Externe Programme",
    "gui.settings.language": "Sprache",
    "gui.settings.numbers": "Track- & Disc-Nummern",
    "gui.settings.numbers_hint": ('Gilt für „Tags schreiben“ und „Alles ausführen“. '
                                  '„Behalten“ lässt die Werte unverändert.'),
    "gui.settings.option.export.chunk_chars": "Maximale Zeichen pro Berichtsdatei",
    "gui.settings.option.export.examples": "Maximale Beispiele pro Abschnitt",
    "gui.settings.option.export.jsonl": "Vollständige Tag-Liste beilegen",
    "gui.settings.option.export.check_case": "Nur Groß-/Kleinschreibung prüfen",
    "gui.settings.option.export.fingerprint": "Audio-Fingerprints vergleichen",
    "gui.settings.option.export.fp_seconds": "Fingerprint-Dauer (Sekunden)",
    "gui.settings.option.export.fp_threshold": "Mindestähnlichkeit der Fingerprints",
    "gui.settings.option.export.threads": "Parallele Lesevorgänge",
    "gui.settings.option.export.report_lang": "Sprache der Berichte",
    "gui.number.keep": "Behalten",
    "gui.number.number": "Nummer",
    "gui.number.padded": "Aufgefüllt",

    "cli.restore.help": "Änderungen eines früheren Laufs rückgängig machen",
    "cli.restore.journal": "Journal, das zurückgenommen wird (Standard: das neueste)",
    "cli.restore.list": "die vorhandenen Journale auflisten und sonst nichts tun",
    "cli.restore.apply": "die Änderungen wirklich zurücknehmen",
    "cli.restore.backup": "die Dateien vor dem Rückgängigmachen in einen Backup-Ordner kopieren",
    "cli.restore.keep_copies": ("die Kopien eines Kopier-Laufs liegen lassen "
                                "(Standard: sie werden gelöscht)"),
    "task.title.restore": "MUSIK - RÜCKGÄNGIG (Wiederherstellung aus dem Journal)",
    "task.label.journal": "  Journal: {value}",
    "task.label.events": "  Ereignisse: {value}",
    "task.progress.restore": "wird zurückgenommen …",
    "restore.error.no_journal": "  FEHLER: kein Journal gefunden (nichts rückgängig zu machen).",
    "restore.error.schema": ("  FEHLER: Dieses Journal stammt von einem neueren Sortiton "
                             "({version}; diese Version kennt {known})."),
    "restore.error.tag_writer": ("  FEHLER: Für Tag-Schritte wird mutagen oder ffmpeg "
                                 "benötigt; reine Umbenennungen brauchen keins."),
    "restore.nothing": "  Das Journal enthält keine Änderungen.",
    "restore.undoing": "  {count} Änderungen werden zurückgenommen …",
    "restore.remove_copy": "  Kopie entfernen: {name}",
    "restore.ok.tags": "  OK Tags    : {name}",
    "restore.ok.copy": "  OK gelöscht: {name}",
    "restore.ok.move": "  OK zurück  : {name}",
    "restore.done": ("  Fertig. Zurückgenommen: {changed}   Übersprungen: {skipped}   "
                     "({total} Ereignisse)"),
    "restore.skip.failed": "  übersprungen (der Lauf war fehlerhaft): {name}",
    "restore.skip.missing": "  übersprungen (Datei ist weg): {name}",
    "restore.skip.exists": "  übersprungen (der alte Name ist wieder belegt): {name}",
    "restore.skip.keep_copy": "  behalten (--keep-copies): {name}",
    "restore.skip.only_copy": ("  behalten (das Original ist weg – es ist die letzte Kopie): "
                               "{name}"),
    "restore.skip.unknown": "  übersprungen (nicht rücknehmbar): {op}",
    "restore.skip.changed": "  übersprungen (seit dem Lauf geändert: {fields}): {name}",
    "restore.skip.modified": "  behalten (die Kopie weicht vom Original ab): {name}",
    "restore.skip.replaced": "  übersprungen (die Datei wurde seit dem Lauf ersetzt): {name}",
    "restore.list.title": "  Journale im Log-Ordner: {count}",
    "restore.list.none": "  Noch keine Journale ({path}).",
    "restore.list.empty": "keine Änderungen",
    "restore.list.entry": "  {name}   {start}   {summary}",
    "gui.button.undo": "Letzten Lauf rückgängig",
    "gui.job.restore": "Rückgängig",
    "gui.restore.title": "Lauf rückgängig machen",
    "gui.restore.heading": "Die Änderungen eines früheren Laufs zurücknehmen",
    "gui.restore.journals": "Journale",
    "gui.restore.none": "Im Log-Ordner wurde kein Journal gefunden.",
    "gui.restore.pick": "Links ein Journal auswählen.",
    "gui.restore.summary": "{total} Ereignisse: {parts}",
    "gui.restore.note": ("Zurückgenommen werden nur die Änderungen aus diesem Journal. "
                          "Gelöschte Kopien bleiben weg."),
    "gui.restore.empty": "Dieses Journal enthält nichts, was sich zurücknehmen lässt.",
    "gui.restore.busy": "Es läuft noch ein Auftrag - das Rückgängigmachen startete nicht.",
    "gui.restore.run": "Jetzt zurücknehmen",
    "gui.restore.more": "… und {count} weitere",
    "gui.restore.op.tags": "Tags",
    "gui.restore.op.move": "Zurück",
    "gui.restore.op.copy": "Kopie löschen",
    "gui.restore.op.failed": "Fehlgeschlagen",
    "gui.restore.op.other": "Sonstiges",
    "gui.confirm.restore.title": "Wirklich zurücknehmen?",
    "gui.confirm.restore.text": ("{changes} Änderungen dieses Laufs werden "
                                  "zurückgenommen. Gelöschte Kopien kommen nicht zurück."),
    "gui.confirm.keep_copies": "Die Kopien eines Kopier-Laufs behalten",
    "gui.preview.column.step": "Schritt",
    "gui.preview.column.file": "Datei",
    "gui.preview.keep": "Behaltene Datei: {path}",
    "gui.step.tags": "Tags",
    "gui.step.rename": "Umbenennen",
    "gui.step.sort": "Sortieren",
    "gui.step.dedupe": "Duplikat",
    "gui.preview.search": "Änderungen durchsuchen …",
    "gui.preview.filter.all": "Alle Schritte",
    "gui.preview.filtered": "{shown} von {total} Änderungen",
    "gui.preview.no_match": "Keine Änderung passt zum Filter.",
    "gui.preview.copy_rows": "Ausgewählte Änderungen kopieren ({shortcut})",
    "gui.preview.detail.row": "{step} · {field}",
    "gui.preview.detail.file": "Datei: {path}",
    "gui.preview.detail.old": "Vorher: {value}",
    "gui.preview.detail.new": "Nachher: {value}",
    "gui.preview.detail.hint": "Zeile auswählen, um die vollständigen Werte zu sehen",
    "gui.pattern.unknown_placeholder": "Unbekannter Platzhalter: {names}",
    "gui.log.search": "Protokoll durchsuchen …",
    "gui.rules.search": "Regeln durchsuchen …",
    "gui.search.next": "Weiter",
    "gui.search.previous": "Zurück",
    "gui.search.none": "Kein Treffer",
    "gui.status.prompt_copied": "Prompt in die Zwischenablage kopiert",
    "gui.dialog.export_missing.title": "Report nicht gefunden",
    "gui.dialog.export_missing.text": "Die Prompt-Datei des letzten Exports fehlt:\n{path}",
    "gui.tooltip.with_key": "{text} ({key})",

    # Analyze-Funktion
    "analyze.title": "ANALYZE - Vorschläge von einem lokalen LLM (nur lesend)",
    "analyze.config.source": "  Export     : {path}",
    "analyze.config.output": "  Ausgabe    : {path}",
    "analyze.config.llm": "  Modell     : {model}  ({url})",
    "analyze.server.start": "  Starte llama-server: {model} ({url})",
    "analyze.server.failed": "  FEHLER: llama-server ließ sich nicht starten: {error}",
    "analyze.server.timeout": "llama-server meldete sich nicht innerhalb von {timeout}s bereit.",
    "analyze.server.stopped": "  llama-server beendet.",
    "analyze.progress": "Chunk {chunk}/{total} · {group}",
    "analyze.progress.label": "Chunk {chunk}/{total} · {group}",
    "analyze.cache.hit": "  Chunk {chunk}: aus dem Cache",
    "analyze.chunk.failed": "  Chunk {chunk} fehlgeschlagen: {reason}",
    "analyze.skipped_rows": "  Hinweis: {count} fehlerhafte Zeile(n) übersprungen.",
    "analyze.warn.reasoning_budget": ("  Hinweis: --reasoning-budget {budget} gilt nur "
                                      "für den selbst gestarteten Server; der externe "
                                      "Server nutzt sein eigenes Budget."),
    "analyze.done": ("  Fertig: {chunks} Chunk(s), {failed} fehlgeschlagen -> {outdir}\n"
                     "  Vorschläge: {rules} Regel(n), {fixes} Korrektur(en), "
                     "{findings} Befund(e), {rejected} verworfen, {cache_hits} aus dem Cache "
                     "({files} Datei(en))"),
    "analyze.error.export": "  FEHLER: Export {path} lässt sich nicht lesen: {error}",
    "analyze.error.no_tsv": "  FEHLER: {path} enthält keine tracks_part*.tsv.",
    "analyze.error.columns": ("  FEHLER: {path} hat einen unerwarteten Kopf "
                              "(erwartet: {expected}; gefunden: {found})."),
    "analyze.error.export_dir": "  FEHLER: Export-Ordner nicht gefunden: {path}",
    "analyze.error.conflict_url_gguf": ("  FEHLER: --llm-url und --llm-gguf lassen sich "
                                        "nicht zusammen verwenden."),
    "analyze.error.output_not_empty": "  FEHLER: Ausgabeordner {path} ist nicht leer.",
    "analyze.error.output_inside_export": ("  FEHLER: Ausgabeordner {path} darf nicht im "
                                           "Export-Ordner liegen."),
    "analyze.error.output_path": "  FEHLER: Ungültiger Ausgabeordner: {path}",
    "analyze.error.budget": ("  FEHLER: Der Prompt passt nicht zu --llm-ctx {ctx}. "
                             "--llm-ctx erhöhen oder --llm-chunk-chars verringern."),
    "analyze.error.gguf": "  FEHLER: GGUF-Datei nicht gefunden: {path}",
    "analyze.error.number": "  FEHLER: {option} muss eine endliche ganze Zahl sein.",
    "analyze.error.minimum": "  FEHLER: {option} muss mindestens {minimum} sein.",
    "analyze.error.maximum": "  FEHLER: {option} darf höchstens {maximum} sein.",
    "analyze.error.options": "  FEHLER: ungültige Optionen.",
    "analyze.error.http": "  FEHLER: Der LLM-Server antwortete mit HTTP {status}.",
    "analyze.error.timeout": "  FEHLER: Der LLM-Server antwortete nicht innerhalb von {timeout}s.",
    "analyze.error.json": "  FEHLER: Der LLM-Server lieferte kein gültiges JSON.",
    "analyze.error.schema": "  FEHLER: Die LLM-Antwort passt nicht zum Schema.",
    "analyze.error.write": "  FEHLER: Schreiben in {path} nicht möglich: {error}",
    "analyze.reject.schema": "Antwort passt nicht zum Schema ({detail})",
    "analyze.reject.field": "Unbekanntes Feld: {field}",
    "analyze.reject.path": "Pfad kommt im Export nicht vor: {path}",
    "analyze.reject.value": "Ungültiger Wert für {field}: {value}",
    "analyze.reject.alt": "Alter Wert passt nicht zur TSV-Zelle: {cell}",
    "analyze.reject.noop": "Alter und neuer Wert sind gleich",
    "analyze.reject.fix_conflict": ("Widersprüchliche Korrekturen für dieselbe Datei "
                                    "und dasselbe Feld ({others})"),
    "analyze.reject.rule_section": "Unbekannter Regelabschnitt: {section}",
    "analyze.reject.rule_key": "Ungültiger oder leerer Regelschlüssel in Abschnitt {section}",
    "analyze.reject.rule_value": "Ungültiger Regelwert in Abschnitt {section}",
    "analyze.reject.rule_parse": "Regel ist ungültig: {warning}",
    "analyze.reject.rule_conflict_active": ("Widerspricht aktiver Regel in {section} "
                                            "({existing_key} = {existing})"),
    "analyze.reject.rule_conflict_candidate": ("Widerspricht einem früheren Vorschlag "
                                               "aus Chunk {chunk} ({existing})"),
    "analyze.reject.rule_ineffective": "Regel ändert keinen Wert in dieser Bibliothek",
    "analyze.reject.rule_empty_genre": ("Leere Genre-Regel für {rule} würde das Genre "
                                        "löschen statt umbenennen"),
    "analyze.reject.fix_ungrounded": ("Neuer Wert {value} ist weder durch die "
                                      "Bibliothek noch durch den alten Wert belegt"),
    "analyze.reject.rule_collapse": ("Regel lässt einen Teil eines mehrwertigen "
                                     "Schlüssels ohne Beleg weg: {part}"),
    "analyze.prompt.system": (
        "Du prüfst die Metadaten einer privaten Musikbibliothek und machst nur Vorschläge.\n"
        "Erfinde nichts: Jahre, Alben und Künstler müssen aus den Daten stammen. Bei "
        "Unsicherheit formuliere einen Befund statt einer Korrektur oder Regel.\n"
        "Übernimm path, alt und alle Zellwerte zeichengenau aus der TSV, inklusive "
        "' | ' in mehrwertigen Feldern und Schrägstrich-Schreibweisen wie '1/3' bei "
        "track/disc.\n"
        "Groß-/Kleinschreibung ist oft Absicht (stilisierte oder VTuber-Namen); schlage "
        "nur echte Inkonsistenzen vor.\n"
        "Schlage keine Regeln für Namen vor, die in diesem Chunk oder dieser Bibliothek "
        "nicht vorkommen, und wiederhole keine Regel aus den aktiven Regeln.\n"
        "Antworte mit einem JSON-Objekt mit genau drei Schlüsseln: 'befunde' (Liste), "
        "'regeln' (Objekt) und 'korrekturen' (Liste).\n"
        "Jeder Befund hat kategorie, pfad, feld, beobachtung und vorschlag. Jede "
        "Korrektur hat path, feld, alt und neu mit exakt den Werten aus der TSV.\n"
        "Das Objekt 'regeln' hat genau vier Abschnitte: 'artist' ist ein flaches "
        "JSON-Objekt, das jede alte Künstlerschreibweise direkt als Schlüssel auf die "
        "neue Schreibweise abbildet (niemals verschachtelt, niemals Schlüssel wie "
        "'old', 'new', 'pattern', 'replacement', 'note' oder 'description'); "
        "'artist_regex' bildet einen regulären Ausdruck auf seinen Ersatz ab; 'genre' "
        "bildet ein altes Genre (klein geschrieben) auf das neue Genre ab; ein leeres "
        "Ziel löscht das Genre und ist nur erlaubt, wenn das Genre eindeutig falsch "
        "oder unerwünscht ist und durch die Bibliothek belegt wird; 'protected' ist "
        "eine Liste reiner Künstlernamen. Nutze leere Objekte oder Listen, wenn es "
        "keine Regeln gibt.\n"
        "Aktive Regeln sind bereits angewendet; sie sind nur Kontext und keine "
        "Vorlage für neue Werte. Übernimm niemals einen Wert aus den aktiven Regeln "
        "auf andere Zeilen.\n"
        "Achte auf abweichende Schreibweisen innerhalb desselben Albums oder "
        "Künstlers, uneinheitliche Genre-Trennzeichen (' | ') und doppelte Titel.\n"
        "Nutze die Belege unter 'Schreibweisen in der Bibliothek', um Richtung und "
        "Ziel zu begründen, aber übernimm sie nicht blind.\n"
        "Prüfe alle Zeilen des Chunks zusammen: schlage nicht für eine Zeile A -> B "
        "und für eine andere Zeile desselben Feldes B -> A vor; wähle eine einheitliche "
        "Richtung oder formuliere einen Befund.\n"
        "Schlage für eine Datei und ein Feld nichts Widersprüchliches vor und niemals "
        "einen neuen Wert, der dem alten entspricht.\n"
        "Melde als Befund nur konkrete Probleme oder Vorschläge; schreibe keine "
        "Befunde, dass alles in Ordnung sei.\n"
        "Halte die Antwort kompakt und vollständig: kürze niemals das JSON. Schreibe "
        "Freitextfelder in der Sprache der Aufgabe; JSON-Schlüssel bleiben wie "
        "vorgegeben. Gib ausschließlich ein einzelnes vollständiges JSON-Objekt nach "
        "dem Schema aus, keinen Text davor oder danach (nur JSON)."),
    "analyze.prompt.user": ("## Aktive Regeln (nicht wiederholen)\n```ini\n{active_rules}\n```\n"
                            "## Aufgabe\n{kind_hint}\n{evidence}"
                            "## Daten (TSV; Spalten: {columns})\n{data}"),
    "analyze.prompt.evidence": (
        "## Schreibweisen in der Bibliothek (Belege, keine Vorgabe)\n{evidence}"),
    "analyze.prompt.evidence.kind.artist": "Artist",
    "analyze.prompt.evidence.kind.genre": "Genre",
    "analyze.prompt.evidence.kind.album": "Album",
    "analyze.prompt.evidence.kind.path": "Pfad",
    "analyze.prompt.evidence.variants": "weitere Schreibweise",
    "analyze.prompt.evidence.near": "ähnlich (prüfen)",
    "analyze.prompt.evidence.active": "aktive Regel →",
    "analyze.prompt.overview": (
        "Werte die Bibliotheksberichte aus. Melde allgemeine oder bibliotheksweite "
        "Befunde; schlage Korrekturen oder Regeln nur vor, wenn sie sich klar aus den "
        "Berichten ergeben."),
    "analyze.prompt.rows": (
        "Prüfe diese Titel auf inkonsistente Metadaten und schlage Korrekturen oder "
        "Regeln vor. Die Spalte `gruppe` markiert die Gruppenzugehörigkeit im Chunk; "
        "Regeln gelten für die ganze Bibliothek."),
    "analyze.prompt.no_rules": "(keine aktiven Regeln)",
    "analyze.prompt.truncated": "\n… (gekürzt)",
    "analyze.output.report.title": "# Auswertungsbericht",
    "analyze.output.report.meta": ("- Export: `{export}`\n- Modell: `{model}`\n"
                                   "- Chunks: {chunks} ({failed} fehlgeschlagen)"),
    "analyze.output.report.note_alt": ("Hinweis: `alt` kann veraltet sein, wenn Dateien "
                                       "seit dem Export geändert wurden; `fixes` prüft "
                                       "das beim Anwenden erneut."),
    "analyze.output.report.overview_heading": "## Überblick (Chunk {chunk})",
    "analyze.output.report.no_findings": "_Keine Befunde._",
    "analyze.output.report.chunk_heading": "## Chunk {chunk}: {label}",
    "analyze.output.report.other_heading": "## Weitere Befunde",
    "analyze.output.report.warnings_heading": "## Warnungen zu breiten Regeln",
    "analyze.output.report.warning": ("- `[{section}]` `{rule}`{value} ändert mehrere Werte, "
                                      "z. B. {examples}"),
    "analyze.output.report.failed_heading": "## Fehlgeschlagene Chunks",
    "analyze.output.report.failed": "- Chunk {chunk}: {reason}",
    "analyze.output.finding": "- **{category}** {path}{field}: {observation} → {suggestion}",
    "analyze.output.finding_field": " ({field})",
    "analyze.output.ini_comment": ("# Vorschläge aus sortiton analyze - vor dem Übernehmen "
                                   "in my_rules.ini prüfen"),
    "analyze.output.verworfen.title": "# Verworfene Vorschläge",
    "analyze.output.verworfen.none": "Es wurden keine Vorschläge verworfen.",
    "analyze.output.verworfen.entry": ("- **{kind}** (Chunk {chunk}, {source}): {summary} — "
                                       "{reason}"),
    "analyze.output.verworfen.fix_summary": "`{path}` {field}: '{old}' → '{new}'",
    "analyze.output.verworfen.rule_summary": "[{section}] {rule} = {value}",
    "analyze.output.verworfen.protected_summary": "[protected] {rule}",
    "analyze.output.verworfen.finding_summary": "{path} {field}: {observation}",
    "analyze.output.verworfen.generic_summary": "(ungültiger Eintrag)",
    "analyze.output.verworfen.failed_heading": "## Fehlgeschlagene Chunks",
    "analyze.output.kind.fix": "Korrektur",
    "analyze.output.kind.rule": "Regel",
    "analyze.output.kind.finding": "Befund",
    "analyze.output.kind.chunk": "Antwort",
    "analyze.output.source.model": "Modell",
    "analyze.output.source.rule": "Regel",
    "cli.analyze.help": ("Export-Ordner mit einem lokalen LLM auswerten und Vorschläge "
                         "schreiben (nur lesend)"),
    "cli.analyze.export_dir": "Export-Ordner von 'sortiton export'",
    "cli.analyze.output": ("Ausgabeordner für Vorschläge (Standard: freier Ordner neben "
                           "dem Export)"),
    "cli.analyze.llm_url": ("Basis-URL eines laufenden llama-server "
                            "(Standard: http://127.0.0.1:8080/v1)"),
    "cli.analyze.llm_gguf": "GGUF-Modelldatei; startet llama-server automatisch",
    "cli.analyze.llm_model": "Modellname im Request (Standard: local)",
    "cli.analyze.llm_ctx": ("Kontextgröße für den selbst gestarteten Server und das "
                            "Budget (Standard: 12288)"),
    "cli.analyze.chunk_chars": "maximale Zeichen TSV-Payload pro Chunk (Standard: 6000)",
    "cli.analyze.reasoning_budget": ("Denk-Tokens für den selbst gestarteten Server "
                                     "(0 schaltet Denken ab, Standard: 512)"),
    "cli.analyze.timeout": "Sekunden pro HTTP-Request (Standard: 600)",
    "cli.analyze.retries": "Wiederholungen bei Timeout oder kaputtem JSON (0-3, Standard: 1)",
    "cli.analyze.max_chunks": "nur die ersten N Chunks auswerten (0 = alle)",
    "cli.analyze.no_cache": "Cache nicht lesen und nicht schreiben",
    "cli.analyze.report_lang": "Sprache für Bericht und Prompts (Standard: Oberflächensprache)",
    "external.hint.llama_server": ("  llama-server fehlt - bitte llama.cpp installieren "
                                   "(Paket llama.cpp oder Release-Binary), um --llm-gguf "
                                   "zu nutzen."),
    "gui.hint.analyze": ("Nur lesend: schickt die Export-Berichte an ein lokales LLM und "
                         "schreibt vorgeschlagene Regeln, Korrekturen und einen Bericht. "
                         "Nichts wird automatisch angewendet."),
    "gui.job.analyze": "Export mit LLM auswerten",
    "gui.tool.analyze": "Analyse",
    "gui.tool.analyze.run": "Analyse starten",
    "gui.result.analyze.rules": "Regelvorschläge",
    "gui.result.analyze.fixes": "Korrekturvorschläge",
    "gui.result.analyze.findings": "Befunde",
    "gui.result.analyze.rejected": "Verworfen",
    "gui.result.analyze.cache": "Aus dem Cache",
    "gui.result.analyze.chunks": "Chunks",
    "gui.result.analyze.failed": "Fehlgeschlagene Chunks",
    "gui.tools.label.analyze.export_dir": "Export-Ordner",
    "gui.tools.label.analyze.output": "Ausgabeordner",
    "gui.tools.label.analyze.report_lang": "Sprache des Berichts",
    "gui.tools.label.analyze.llm_url": "Server-URL",
    "gui.tools.label.analyze.llm_gguf": "GGUF-Datei",
    "gui.tools.label.analyze.llm_model": "Modellname",
    "gui.tools.label.analyze.llm_ctx": "Kontextgröße",
    "gui.tools.label.analyze.llm_chunk_chars": "Zeichen pro Chunk",
    "gui.tools.label.analyze.llm_timeout": "Timeout (Sekunden)",
    "gui.tools.label.analyze.llm_retries": "Wiederholungen",
    "gui.tools.label.analyze.max_chunks": "Maximale Chunks",
    "gui.tools.label.analyze.no_cache": "Cache ignorieren",
    "gui.settings.option.analyze.report_lang": "Sprache des Berichts",
    "gui.settings.option.analyze.llm_url": "Server-URL",
    "gui.settings.option.analyze.llm_gguf": "GGUF-Modelldatei",
    "gui.settings.option.analyze.llm_model": "Modellname",
    "gui.settings.option.analyze.llm_ctx": "Kontextgröße",
    "gui.settings.option.analyze.llm_reasoning_budget": "Denk-Tokens",
    "gui.settings.option.analyze.llm_chunk_chars": "Zeichen pro Chunk",
    "gui.settings.option.analyze.llm_timeout": "Timeout pro Request (Sekunden)",
    "gui.settings.option.analyze.llm_retries": "Wiederholungen",
    "gui.settings.option.analyze.max_chunks": "Chunk-Limit",
    "gui.settings.option.analyze.no_cache": "Cache abschalten",
    "gui.tab.audit": "Audit Review",
    "gui.audit.queue.placeholder": "Pfad zu review_queue.jsonl",
    "gui.audit.queue.open": "Öffnen …",
    "gui.audit.feedback": "Feedback",
    "gui.audit.feedback.tip": "Feedback.jsonl (append-only; neueste Entscheidung je candidate_id zählt)",
    "gui.audit.proposal": "Allowlist-Vorschlag",
    "gui.audit.proposal.tip": "allowlist.proposed.toml (wird nie aktiv, aktive allowlist.toml bleibt unberührt)",
    "gui.audit.progress": "{decided}/{total} entschieden",
    "gui.audit.counts": ("Akzeptiert {accept_fix} · Behalten {reject_keep} · "
                         "Allowlist {allowlist_add} · Später {defer_review} · "
                         "Offen {open}"),
    "gui.audit.calibration.counts": ("Akzeptiert {accept_fix} · Behalten {reject_keep} · "
                                     "Allowlist {allowlist_add} · Später {defer_review}"),
    "gui.audit.counts.tip": ("accept_fix {accept_fix} · reject_keep {reject_keep} · "
                             "allowlist_add {allowlist_add} · defer_review {defer_review} · "
                             "offen {open}"),
    "gui.audit.filter.status": "Status",
    "gui.audit.filter.rule": "Regel",
    "gui.audit.filter.field": "Feld",
    "gui.audit.filter.juror": "Juror",
    "gui.audit.filter.codepoint": "Codepoint",
    "gui.audit.filter.sort": "Sortierung",
    "gui.audit.filter.search": "Suche (alt, ref, Pfade, Grund)",
    "gui.audit.filter.toggle": "Filter",
    "gui.audit.filter.toggle_active": "Filter ({count})",
    "gui.audit.filter.reset": "Zurücksetzen",
    "gui.audit.filter.all": "alle",
    "gui.audit.search.placeholder": "In alt, ref, Pfaden oder Grund suchen …",
    "gui.audit.cards.count": "{shown} / {total} Karten",
    "gui.audit.cards.empty": "Keine passenden Karten für den aktuellen Filter.",
    "gui.audit.view.review": "Review",
    "gui.audit.view.auto": "Auto",
    "gui.audit.status.open": "offen",
    "gui.audit.status.decided": "entschieden",
    "gui.audit.status.deferred": "zurückgestellt",
    "gui.audit.status.accepted": "akzeptiert",
    "gui.audit.status.kept": "behalten",
    "gui.audit.status.allowlisted": "Allowlist",
    "gui.audit.sort.queue": "Queue",
    "gui.audit.sort.p_fix_desc": "p_fix absteigend",
    "gui.audit.sort.p_fix_asc": "p_fix aufsteigend",
    "gui.audit.sort.uncertain": "unsicherste zuerst",
    "gui.audit.juror.fix": "fix",
    "gui.audit.juror.keep": "keep",
    "gui.audit.juror.uncertain": "uncertain",
    "gui.audit.juror.review": "review",
    "gui.audit.juror.none": "ohne Juror",
    "gui.audit.detail.empty": "Keine Karte ausgewählt.",
    "gui.audit.detail.empty_hint": "Links eine Karte wählen oder eine review_queue.jsonl öffnen.",
    "gui.audit.detail.diff": "Vergleich (Zeichen-Diff)",
    "gui.audit.detail.whitespace": "Leerzeichen",
    "gui.audit.detail.whitespace.tip": "Leer-, Steuer- und unsichtbare Zeichen hervorheben",
    "gui.audit.detail.copy_alt": "ALT kopieren",
    "gui.audit.detail.copy_ref": "REF kopieren",
    "gui.audit.detail.copied": "Kopiert",
    "gui.audit.detail.similarity": "Ähnlichkeit",
    "gui.audit.detail.visible": "sichtbar (Leer- und Steuerzeichen)",
    "gui.audit.detail.codepoints": "Unicode-Zeichen",
    "gui.audit.detail.paths": "Beispielpfade",
    "gui.audit.detail.evidence": "Belege & Kontext",
    "gui.audit.detail.evidence.alt_count": "ALT {count}×",
    "gui.audit.detail.evidence.ref_count": "REF {count}×",
    "gui.audit.detail.evidence.affected": "{count} betroffen",
    "gui.audit.detail.evidence.path_supports": "Pfad stützt: {support}",
    "gui.audit.detail.juror": "Juror-Einschätzung",
    "gui.audit.detail.juror.empty": "Keine Juror-Einschätzung für diese Karte.",
    "gui.audit.detail.juror.fix_pct": "Fix {pct}%",
    "gui.audit.detail.juror.keep_pct": "Behalten {pct}%",
    "gui.audit.detail.chosen": "Zielwert",
    "gui.audit.detail.chosen.placeholder": "Fix-Wert (bearbeitbar, z. B. FAKE TYPE.)",
    "gui.audit.detail.use_ref": "Ref",
    "gui.audit.detail.use_ref.tip": "Vorschlag (REF) in Zielwert übernehmen",
    "gui.audit.detail.use_alt": "Alt",
    "gui.audit.detail.use_alt.tip": "Ursprungswert (ALT) in Zielwert übernehmen",
    "gui.audit.detail.note": "Notiz",
    "gui.audit.detail.note.placeholder": "kurze Notiz (optional)",
    "gui.audit.action.accept": "Akzeptieren A",
    "gui.audit.action.accept.tip": "Fix akzeptieren (accept_fix, scope once) · Taste A",
    "gui.audit.action.keep": "Behalten K",
    "gui.audit.action.keep.tip": "Alt-Wert behalten (reject_keep, scope once) · Taste K",
    "gui.audit.action.allowlist": "Allowlist W ▾",
    "gui.audit.action.allowlist.tip": "Behalten + Allowlist-Vorschlag (allowlist_add, Scope wählbar) · Taste W",
    "gui.audit.action.defer": "Später S",
    "gui.audit.action.defer.tip": "Später / überspringen (defer_review) · Taste S",
    "gui.audit.action.undo": "Undo Z",
    "gui.audit.action.undo.tip": "Letzte Entscheidung rückgängig (append-only) · Taste Z",
    "gui.audit.action.previous": "Vorherige Karte (↑)",
    "gui.audit.action.next": "Nächste Karte (↓)",
    "gui.audit.action.next_open": "Nächste offene Karte",
    "gui.audit.scope.title": "Allowlist-Scope",
    "gui.audit.scope.prompt": "Geltungsbereich des Vorschlags:",
    "gui.audit.scope.artist": "Artist (ganzer Wert)",
    "gui.audit.scope.value": "Wert des Feldes",
    "gui.audit.scope.codepoint": "Unicode-Codepoint",
    "gui.audit.scope.pair": "Paar alt → ref",
    "gui.audit.calibration.show": "Kalibrierung",
    "gui.audit.calibration.title": "Kalibrierung",
    "gui.audit.calibration.by_rule": "Nach Regel",
    "gui.audit.calibration.by_bucket": "Nach p_fix-Bereich",
    "gui.audit.calibration.col_key": "Kategorie",
    "gui.audit.calibration.col_total": "Gesamt",
    "gui.audit.calibration.col_accept": "Akzeptiert",
    "gui.audit.calibration.col_keep": "Behalten",
    "gui.audit.calibration.col_allowlist": "Allowlist",
    "gui.audit.calibration.col_defer": "Später",
    "gui.audit.calibration.copy": "Bericht kopieren",
    "gui.audit.calibration.total": "{count} Feedback-Einträge",
    "gui.audit.auto.path": "Auto-Vorschläge: {path}",
    "gui.audit.auto.empty": "Keine auto_suggest.jsonl im selben Ordner.",
    "gui.audit.auto.readonly": "Nur lesen · sichere Vorschläge",
    "gui.audit.summary": ("Quelle: {source} · {rows} · {candidates} · "
                          "review={review} · Backend: {backend}"),
    "gui.audit.summary.rows": "{count} Zeile",
    "gui.audit.summary.rows_plural": "{count} Zeilen",
    "gui.audit.summary.candidates": "{count} Kandidat",
    "gui.audit.summary.candidates_plural": "{count} Kandidaten",
    "gui.audit.summary.full": "Quelle: {source} · Zonen: {zones} · Backend: {backend}",
    "gui.audit.codepoints.more": "… +{count} weitere",
    "gui.audit.auto.paths": "Pfade",
    "gui.audit.options.toggle": "Pfade && Info",
    "gui.audit.options.tip": "Queue-/Ausgabepfade, Zusammenfassung und Juror-Infos ein-/ausblenden",
    "gui.audit.connection": ("Juror (nur Anzeige, kein Key gespeichert): endpoint={endpoint} · "
                             "model={model} · Key nur aus Umgebungsvariable {key_env}"),
    "gui.audit.connection.short": "Juror: {model} · {endpoint} · Key: {key_env}",
    "gui.audit.queue.label": "Queue",
}
