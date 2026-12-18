# Aufgabe: Musikbibliothek prüfen und Verbesserungen vorschlagen

Du bekommst den Tag-Export meines Musikordners:
- `01_zusammenfassung.md` - Zusammenfassung und Statistik
- `02_auffaelligkeiten.md` - automatisch gefundene Auffälligkeiten
- `03_duplikate.md` - Audio-Fingerprint-Duplikate (falls vorhanden)
- `tracks_part01.tsv`, `tracks_part02.tsv`, `tracks_part03.tsv` - eine Zeile pro Datei (tab-getrennt): `path`, `artist`, `albumartist`, `album`, `title`, `track`, `disc`, `year`, `genre`, `sek`, `kbps`, `codec`, `cover`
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
# Sortiton default rules: v1
# -- Standardregeln ---------------------------------------------------------
#  Diese Einträge steckten früher fest im Programm. Jetzt sind sie normale
#  Custom Rules: ändern, löschen oder unten eigene Einträge ergänzen.

[Artist]
# Namen, die ein Trenner falsch zusammengefügt hat:
Orchestr; a; Plays = Orchestra Plays

[Artist Regex]
# „A from B“ / „A with B“ werden zwei Künstler; lange „nunu…“-Ketten kürzen:
\s+from\s+ = ;
\s+with\s+ = ;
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
# Foo/Bar = Foo / Bar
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

Es gibt 41 Datei(en) in 3 Teil(en). Fang mit der Zusammenfassung an.
