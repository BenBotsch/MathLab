# Versuchsplan zu Beitrag A, Learning from Failed Proofs

Plan für [F-25.02](../backlog/epics/E25-forschungsbeitraege.md#f-2502-beitrag-a-learning-from-failed-proofs), Stand 2027-01-01. Es gibt noch keine Ergebnisse zur Hypothese. Der [Pilot](#pilot) ist gelaufen, den Versuch trägt `claude-haiku-5-5`. Freigegeben ist nur der Pilot ([ADR-0021](../decisions/adr-0021-pilot-vor-hauptlauf.md)), der Hauptlauf braucht eine zweite Freigabe. Mit dem ersten Aufruf des Hauptlaufs ist der Plan fest. Spätere Abweichungen stehen mit Datum und Grund im Bericht.

## Frage

Hilft es der Beweissuche, wenn sie neben früheren Erfolgen auch strukturierte Fehlversuche aus anderen Aufgaben sieht? Die Hypothese aus ARCH §20 A sagt ja, bei Suchqualität und bei Recheneffizienz. Die [Neuheitsprüfung](novelty-review.md#a-learning-from-failed-proofs) nennt Belege in beide Richtungen und verlangt die fünf Bedingungen unten.

## Bedingungen

| Bedingung | Rückmeldung von Lean innerhalb der Aufgabe | Gedächtnis aus anderen Aufgaben |
| --- | --- | --- |
| `resample` | nein, jeder Versuch beginnt neu | nein |
| `none` | ja | nein |
| `successes` | ja | vier Erfolge |
| `failures` | ja | vier Fehlversuche |
| `both` | ja | zwei Erfolge und zwei Fehlversuche |

`none` gegen `resample` misst das Gedächtnis innerhalb einer Aufgabe. Die drei übrigen gegen `none` messen das Gedächtnis über Aufgaben hinweg.

Modell, Grundprompt, Lean-Umgebung, Aufgaben und Tokenbudget sind überall gleich. Ausgeschaltet sind die festen Taktiken vor dem ersten Modellaufruf, das Lemma-Retrieval und der vorzeitige Abbruch nach Fehlerklasse. Sonst würden diese Teile die Wirkung des Gedächtnisses überdecken oder die Bedingungen verschieden lang laufen lassen. Der Hauptlauf prüft ohne Verifikations-Cache, weil Laufzeit und Lean-Zeit sonst von der Reihenfolge abhingen.

## Gedächtnis

Der Erfahrungslauf bearbeitet Aufgaben aus dem miniF2F-Teil `valid` unter der Bedingung `none`. Danach wird der Speicher eingefroren und sein Hash festgehalten. Der Hauptlauf liest ihn nur. So hängt kein Ergebnis von der Reihenfolge der Aufgaben ab.

Ein Fehlversuch nennt Ansatz, Fehlerklasse, Ursache aus der Lean-Meldung und die Bedingung, unter der er scheiterte, also Aussage, Modell und Budget. Den vollen gescheiterten Beweis enthält er nicht, weil gezeigte Fehlbeweise zum Abschreiben verleiten können. Ein Erfolg nennt Aussage und tragende Schritte. Die Einträge entstehen nach festen Regeln und ohne weitere Modellaufrufe. Jeder Eintrag ist auf dieselbe Länge begrenzt.

Alle drei Gedächtnisbedingungen nutzen dieselbe Suche, nämlich Ähnlichkeit der Aussagen mit `qwen3-embedding:0.6b` ([ADR-0012](../decisions/adr-0012-embedding-retrieval.md)). Findet sie zu wenige Einträge, bleibt der Platz leer und wird protokolliert.

Das vorhandene `negative_memory` genügt dafür nicht. Es findet nur Fehlversuche zur selben Aussage und wirkt in keinem Beweislauf. Den Speicher über Aufgaben hinweg liefert `mathlab.knowledge.experience_memory` (F-25.11).

### Regeln der Einträge

- Ein Erfolg entsteht aus `proof.step.verified`, an einem Lemma-Knoten aus `lemma.verified`. Ein zurückgezogenes Ergebnis zählt nicht.
- Ein Fehlversuch entsteht aus `proof.step.rejected`. Die Ablehnung eines Lemmas zählt gegen den letzten Vorschlag an seinem Knoten. Eine abgelehnte feste Taktik ohne Modellaufruf ergibt keinen Fehlversuch. Ohne aufgezeichneten Vorschlag entsteht gar kein Eintrag.
- Der Ansatz sind die Namen bekannter Taktiken in ihrer Reihenfolge, ohne direkte Wiederholungen, höchstens zwölf. Terme, Lemmas und Hypothesennamen des Beweises kommen darin nicht vor.
- Die Ursache ist die erste Zeile der ersten Fehlermeldung, höchstens 200 Zeichen. Sie kann Namen nennen, die Lean dort nennt.
- Die tragenden Schritte sind der geprüfte Beweis ohne Kommentare, `by` und reine `intro`-Zeilen.
- Das Budget eines Fehlversuchs stammt aus `proof.attempt.started`. Zeichnet der Lauf keine Versuche auf, übergibt es der Aufrufer.
- Ein Knoten, dessen Ziel keine `theorem`-Deklaration ist, ergibt keinen Eintrag.

### Einfrieren und Suche

`freeze` bettet die Aussagen ohne Theoremnamen ein, Einträge und Anfrage auf dieselbe Weise. Der Hash deckt Einträge, Vektoren und Einbettungsmodell ab. `FrozenMemory.load` lehnt eine nachträglich geänderte Datei ab, die Suche eine Einbettung mit anderem Modell.

Die Suche schließt Einträge zur selben und zu strukturgleichen Aussagen aus. Verglichen werden der Struktur-Fingerprint der Aussage ohne Lean-Kontext und ihr Text mit nach Position benannten Variablen der führenden Binder. `ℕ` und `Nat` gelten dabei als gleich, ebenso die anderen Zahlentypen. Der Fingerprint liest 424 der 500 miniF2F-Aussagen. Die übrigen 76 trennt nur der Textvergleich, der umgestellte Hypothesen oder Operanden nicht erkennt. Weil der Kontext nicht eingeht, fallen auch Einträge weg, deren Aussage sich erst durch ihren Kontext unterscheidet.

Einträge zum Problem des Ziels und zu dessen Varianten fallen weg, wenn der Aufrufer `ExperienceRecall` Problem-ID und Varianten übergibt ([ADR-0013](../decisions/adr-0013-wiederverwendung-blind-rediscovery.md)).

Die Suche ordnet nach Kosinus-Ähnlichkeit und nimmt zuerst je Aussage einen Eintrag, einen zweiten nur für freie Plätze. Vorgabe sind zwei Erfolge und zwei Fehlversuche mit je höchstens 800 Zeichen. `ExperienceLimits` stellt die Zahlen je Bedingung ein, mindestens 600 Zeichen je Eintrag. Bei einem langen Fehlversuch werden Aussage, Ursache und Taktikliste gekürzt, die Bedingung bleibt stehen.

Der Tactic Generator sucht je Aufgabe einmal, unmittelbar vor dem ersten Modellaufruf, und setzt die Einträge als nicht vertrauenswürdige Daten in jeden Prompt der Aufgabe. `knowledge.experience.recalled` hält den Hash des Speichers und die gezeigten Texte fest, auch wenn nichts gefunden wurde. Scheitert die Suche, scheitert die Aufgabe. Ein Lauf mit Gedächtnisbedingung rechnet so nie still ohne Gedächtnis weiter.

## Aufgaben

1. **Pilot** auf 40 zufälligen Aufgaben aus `valid`, je drei unabhängige Vorschläge. Er zeigt, ob ein Modell überhaupt Spielraum lässt. Auf der Golden Suite löst `claude-sonnet-5-6` alle 24 Stichproben ([Bericht](../../benchmarks/reports/ablations-m4/README.md)), dort wäre keine Verbesserung messbar.
2. **Erfahrungslauf** auf 120 anderen Aufgaben aus `valid`, je höchstens sechs Aufrufe.
3. **Vorauswahl** auf den kompilierenden Aufgaben aus `test`, je drei unabhängige Vorschläge. Aufgaben mit drei Treffern entfallen. Zuerst kommen alle mit ein oder zwei Treffern in den Hauptlauf, dann zufällig gezogene ohne Treffer. Die Vorschläge der Vorauswahl zählen in keiner Bedingung mit.
4. **Hauptlauf** auf den ausgewählten Aufgaben.

Vorher entfallen in `test` alle Aufgaben, deren Aussage im Struktur-Fingerprint einer aus dem Erfahrungslauf gleicht. Aussagen, die der Fingerprint-Parser nicht lesen kann, werden über den normalisierten Text verglichen und im Bericht gezählt.

Die Vorauswahl hängt vom Modell ab. Das Ergebnis gilt deshalb für Aufgaben, die dieses Modell nicht sicher löst, und nicht für miniF2F insgesamt.

## Budget je Versuch

Alle Bedingungen erhalten dasselbe Tokenbudget aus Ein- und Ausgabe. Längere Prompts durch Gedächtniseinträge gehen also zulasten weiterer Vorschläge.

Die gemeldete Eingabe der Claude-CLI taugt dafür nicht. Die CLI stellt jedem Aufruf einen eigenen Vorspann voran, und dessen Länge springt. In F-11.11 meldete sie für denselben Prompt einmal 4.883 und einmal 8.842 Tokens. Die Ursache ist nicht geklärt. Über alle 84 Aufrufe lag die Eingabe im Median bei 8.857 Tokens, die Ausgabe bei 124. Der Sprung ist damit größer als alles, was das Gedächtnis am Prompt ändert.

Das Budget zählt deshalb den selbst gesendeten Prompt und die gemeldeten Ausgabetokens. Die Promptlänge ermittelt für alle Bedingungen dieselbe feste, lokale Zählregel, die im Protokoll steht. Sie weicht von der Zählung des Anbieters ab, aber überall gleich. Der Bericht nennt zusätzlich den gemeldeten Gesamtverbrauch und die Lösungsquote bei gleicher Zahl von Aufrufen.

Die Höhe ist sechsmal der Median dessen, was ein Vorschlag der Vorauswahl auf den ausgewählten Aufgaben verbraucht ([ADR-0023](../decisions/adr-0023-budget-aus-vorauswahl.md), am 2027-01-02 vor dem Hauptlauf geändert). Vorher galt der Verbrauch im Erfahrungslauf, und der reichte auf den schwereren Aufgaben des Hauptlaufs nicht für einen Aufruf. Die Vorschläge der Vorauswahl zählen in keiner Bedingung. Ein Vorschlag zählt nur, wenn der Verbrauch einschließlich seines Aufrufs im Budget liegt. Passt schon der nächste Prompt nicht mehr hinein, endet der Versuch ohne diesen Aufruf.

Zehn Aufrufe je Versuch sind eine Sicherheitsgrenze. Nach dem Median passen sechs Aufrufe ins Budget, bei kürzeren Antworten mehr. `resample` hat die kürzesten Prompts und erreicht die Grenze am ehesten. Wie oft sie greift, steht je Bedingung im Bericht.

## Messgrößen

| Messgröße | Definition |
| --- | --- |
| Lösungsquote (Hauptgröße) | Anteil der Versuche, die Lean innerhalb des Budgets bestätigt |
| Pass@k | Anteil der Versuche mit bestätigtem Beweis unter den ersten k Vorschlägen, k = 1, 2, 4. Außer bei `resample` bauen die Vorschläge aufeinander auf. `benchmark_metrics.pass_at_k` rechnet dagegen mit k unabhängigen Stichproben und ist nicht vergleichbar. |
| Compute per Proof | Tokens aller Versuche, auch der erfolglosen, geteilt durch bestätigte Beweise. Dazu Modellaufrufe, Laufzeit und Lean-Zeit. |
| Wiederholte Sackgassen | Anteil der abgelehnten Vorschläge, deren Signatur im selben Versuch oder im eingefrorenen Speicher schon vorkommt |
| Correct Recovery Rate | Anteil der Versuche mit abgelehntem erstem Vorschlag, die danach noch gelingen |

Die Signatur einer Sackgasse besteht aus Fehlerklasse, erster Lean-Fehlermeldung ohne Namen und Zahlen und führender Taktik. Verglichen wird in allen Bedingungen mit demselben Speicher, auch wenn das Modell ihn nicht sieht. Die Correct Recovery Rate beschreibt nur, denn welche Versuche in ihren Nenner kommen, hängt selbst von der Bedingung ab.

## Auswertung

Der Hauptvergleich ist `both` gegen `successes` bei der Lösungsquote. Er prüft die Hypothese direkt, weil sich beide nur darin unterscheiden, ob zwei der vier Plätze Fehlversuche enthalten. Die Hypothese gilt als gestützt, wenn das 95-%-Intervall der Differenz über null liegt. Liegt `both` nicht auch über `resample`, steht das im Ergebnis gleichrangig daneben. Dann hilft das Gedächtnis zwar gegenüber Erfolgen allein, aber einfaches Neuziehen genügt.

Nebenvergleiche sind `none` gegen `resample`, jede Gedächtnisbedingung gegen `none`, `failures` gegen `successes` und `both` gegen `resample`. Ihre p-Werte werden nach Holm korrigiert. Alles Weitere ist explorativ und so gekennzeichnet.

Einheit der Auswertung ist die Aufgabe, nicht der Versuch. Je Aufgabe wird die Differenz der mittleren Lösungsquoten gebildet. Das Intervall stammt aus einem Bootstrap über Aufgaben, der p-Wert aus einem Permutationstest, der die Vorzeichen derselben Differenzen zufällig vertauscht. Dasselbe Bootstrap-Verfahren liefert die Intervalle aller Messgrößen und ihrer Differenzen. Compute per Proof wird je Ziehung als Verhältnis der Summen berechnet. Enthält eine Ziehung keinen Beweis, gilt der Wert als unendlich, und das Intervall ist nach oben offen. `compare` reicht nicht, weil es nur die Streuung zwischen Seeds erfasst. `compare_tasks` reicht nicht, weil es nur einen Versuch je Aufgabe kennt.

## Umfang

Eine Simulation mit 1.500 Wiederholungen je Zelle schätzt, wie oft der Versuch eine echte Verbesserung erkennt. Sie nimmt 40 % Lösungsquote ohne die Verbesserung an, eine logistisch-normal verteilte Schwierigkeit mit Streuung 2 und eine von Aufgabe zu Aufgabe schwankende Wirkung mit Streuung 0,5. Statt Bootstrap verwendet sie einen gepaarten t-Test. Diese Annahmen sind nicht gemessen. Sie werden vor der Freigabe des Hauptlaufs anhand des [Pilots](#ergebnis-vom-2027-01-01) ersetzt.

| Aufgaben × Wiederholungen | Versuche je Bedingung | +5 Punkte | +10 Punkte | +15 Punkte | halbe Intervallbreite |
| --- | --- | --- | --- | --- | --- |
| 100 × 2 | 200 | 22 % | 70 % | 96 % | 7,7 Punkte |
| 150 × 2 | 300 | 33 % | 86 % | 100 % | 6,3 Punkte |
| 100 × 3 | 300 | 34 % | 87 % | 100 % | 6,3 Punkte |
| 200 × 4 | 800 | 69 % | 100 % | 100 % | 3,9 Punkte |

Geplant sind 300 Versuche je Bedingung auf höchstens 150 Aufgaben. Sie verteilen sich gleichmäßig auf die Aufgaben. Geht das nicht auf, erhalten zufällig gezogene Aufgaben eine Wiederholung mehr. Bleiben nach der Vorauswahl weniger als 60 Aufgaben mit mindestens einer Fehlprobe, findet der Hauptlauf nicht statt. Mit 60 Aufgaben und vier Wiederholungen erkennt der Versuch 10 Punkte noch in 77 % der Fälle.

Einen Effekt von 10 Punkten erkennt dieser Umfang meistens, einen von 5 Punkten meistens nicht. LeanGraphSearch fand innerhalb einer Aufgabe 5 von 210 Aufgaben, rund 2,4 Punkte. Ein solcher Effekt bliebe hier unentdeckt. Ein Intervall um null bedeutet dann „kein großer Effekt“ und nicht „kein Effekt“.

## Aufwand

Grundlage sind die 84 Modellaufrufe und 111 nicht zwischengespeicherten Lean-Prüfungen aus F-11.11 mit `claude-sonnet-5-6`. Ein Modellaufruf dauerte im Mittel 9,5 s (Median 5,5 s), eine Prüfung 32,4 s (Median 25,6 s). Zusammen sind das rund 42 s und 8.700 Tokens je Aufruf, wenn alles nacheinander läuft. miniF2F ist schwerer als die Golden Suite, Antworten und Prüfungen können länger ausfallen. Für `claude-haiku-5-5`, das den Versuch trägt, misst erst der [Pilot](#ergebnis-vom-2027-01-01), und die Tabelle berücksichtigt ihn noch nicht.

| Phase | Aufrufe | Dauer | Tokens |
| --- | --- | --- | --- |
| Pilot, zwei Modelle | 240 | 2,8 h | 2 Mio. |
| Vorauswahl | höchstens 726 | 8,5 h | 6 Mio. |
| Erfahrungslauf | höchstens 720 | 8,4 h | 6 Mio. |
| Hauptlauf, 300 Versuche je Bedingung | rund 6.900, höchstens 9.000 | 81 bis 105 h | 60 bis 78 Mio. |
| Hauptlauf, 200 Versuche je Bedingung | rund 4.600, höchstens 6.000 | 54 bis 70 h | 40 bis 52 Mio. |

Die erwartete Zahl rechnet mit 4,6 Aufrufen je Versuch. Dabei brauchen erfolglose Versuche sechs und erfolgreiche im Mittel 2,5. Das ist eine grobe Annahme, denn `resample` schafft im selben Tokenbudget mehr Aufrufe und die Gedächtnisbedingungen weniger. Die Obergrenze ist ein Abbruchwert. Rechnerisch ließe die Sicherheitsgrenze 15.000 Aufrufe zu. Nach der Vorauswahl wird der Bedarf neu geschätzt, auch weil das Budget nach ADR-0023 größer ist als hier angenommen. Liegt er über dem Abbruchwert, sinkt die Zahl der Blöcke vor dem Start, oder der Benutzer gibt mehr frei. Mehrere Lean-Container nebeneinander würden die Dauer senken, das ist nicht gemessen.

## Ablauf und Abbruch

Der Hauptlauf läuft in Blöcken. Ein Block enthält eine Aufgabe mit einer Wiederholung in allen fünf Bedingungen, in zufälliger Reihenfolge. Bricht der Lauf am Limit der Subscription oder an der Obergrenze ab, zählen nur vollständige Blöcke. Fertige Zellen bleiben erhalten, ein neuer Start setzt fort.

- **Nach dem Pilot:** Es gewinnt das Modell mit den meisten Aufgaben, die bei drei Vorschlägen ein- oder zweimal gelingen. Bei Gleichstand gewinnt das mit weniger Tokens. Löst das gewählte Modell weniger als 10 % oder mehr als 90 % der Vorschläge, wird der Plan überarbeitet.
- **Während des Hauptlaufs:** Niemand vergleicht die Bedingungen vor dem Ende. Sichtbar sind nur Fortschritt, Verbrauch und technische Fehler.
- **Technische Fehler:** Ein Ausfall von Modell oder Prüfer ist kein Fehlversuch. Die Zelle wird höchstens zweimal wiederholt, danach entfällt der Block und wird gezählt.
- **Wechsel der Umgebung:** Ändern sich Modell-ID, CLI-Version oder Lean-Image, bricht der Lauf ab.

## Pilot

Der Pilot (F-25.13) steht in `src/mathlab/benchmarks/failed_proofs_pilot.py`. Die 40 Aufgaben sind einmal gezogen und in [tasks.json](../../benchmarks/reports/failed-proofs-pilot-m6/tasks.json) festgehalten. `experience_candidates` liefert für den Erfahrungslauf die übrigen Aufgaben aus `valid`.

### Regeln des Laufs

- **Aufrufe:** Jeder Modellaufruf wird vor dem Start gezählt, auch wenn er scheitert. Die Grenze von 240 gilt je Arbeitsverzeichnis über alle Starts. Ein neues Verzeichnis zählt wieder ab null, dort ist `--max-model-calls` um die schon verbrauchten Aufrufe zu senken.
- **Fortsetzen:** Fertige Vorschläge bleiben gespeichert. Die Antwort des Modells wird vor der Lean-Prüfung abgelegt, eine wiederholte Prüfung kostet also keinen zweiten Aufruf.
- **Zeitlimit:** Eine Lean-Prüfung darf 900 s dauern statt der sonst üblichen 300 s. Ein angenommener Beweis startet vier Container, ein abgelehnter einen. Ein knappes Limit träfe bei hoher Last deshalb vor allem richtige Beweise.
- **Überlast:** Reißt eine Prüfung ein Limit, folgt eine Kontrollprüfung mit einem trivialen Beweis. Scheitert sie am Limit oder dauert sie länger als 90 s, hält der Lauf an. Sonst läuft die Prüfung ein zweites Mal, danach gilt der Vorschlag als abgelehnt. Dieselbe Kontrolle steht vor jedem Start.
- **Cache:** Der Pilot nutzt den Verifikations-Cache, anders als der Hauptlauf. Der Bericht lässt Prüfungen aus dem Cache bei den Lean-Zeiten weg.
- **Unvollständige Aufgaben:** Fehlt einem Modell ein Vorschlag, entfällt die Aufgabe für beide. Der Bericht nennt sie.

### Ergebnis vom 2027-01-01

Nach der Regel unter [Ablauf und Abbruch](#ablauf-und-abbruch) trägt `claude-haiku-5-5` den Versuch. Grundlage sind 38 der 40 Aufgaben. Einzelheiten stehen im [Bericht](../../benchmarks/reports/failed-proofs-pilot-m6/README.md).

| | `claude-sonnet-5-6` | `claude-haiku-5-5` |
| --- | --- | --- |
| Gelöste Vorschläge | 90 % | 84 % |
| Aufgaben, teilweise gelöst | 3 | 7 |
| Aufgaben mit mindestens einer Fehlprobe | 5 | 10 |
| Ausgabetokens | 83.821 | 540.845 |

Drei Punkte betreffen den Hauptlauf und sind vor seiner Freigabe neu zu rechnen:

- Er verlangt mindestens 60 Aufgaben mit einer Fehlprobe. Bei 10 von 38 wie im Pilot (26 %) wären das aus den rund 240 Aufgaben in `test` nur wenig mehr als 60. Das ist eine Hochrechnung von `valid` auf `test`.
- Die Schätzungen unter [Aufwand](#aufwand) stammen von `claude-sonnet-5-6`. `claude-haiku-5-5` brauchte im Pilot rund das Sechseinhalbfache an Ausgabetokens, und ein Modellaufruf dauerte im Mittel 20,5 s statt 5,8 s.
- Die Simulation unter [Umfang](#umfang) nimmt 40 % Lösungsquote an. Im Pilot löste `claude-haiku-5-5` 84 % der Vorschläge, allerdings auf allen Aufgaben und nicht nur auf den vorausgewählten.

### Starten und auswerten

Das Arbeitsverzeichnis `.tmp/f2513-pilot` enthält Zähler, Antworten und Ergebnisse. Es ist nicht versioniert. Die 240 Aufrufe sind verbraucht, ein erneutes `run` macht keinen weiteren. `report` setzt das Verzeichnis voraus.

```bash
uv run --no-sync python -X utf8 -m mathlab.benchmarks.failed_proofs_pilot run --image mathlab-lean:latest --cli-version 2.1.358 --work .tmp/f2513-pilot --workers 2
uv run --no-sync python -X utf8 -m mathlab.benchmarks.failed_proofs_pilot report --work .tmp/f2513-pilot
```

Derselbe `run`-Befehl setzt einen angehaltenen Lauf fort. `report` schreibt `README.md` und `cells.json` neben die Aufgabenliste und entfernt dabei den Nachtrag von Hand. Nach jeder Änderung ist der Hash in [provenance.json](../provenance.json) anzupassen.

## Versuchslauf

Der Runner (F-25.12) steht in `src/mathlab/benchmarks/failed_proofs_experiment.py`, die Auswertung in `failed_proofs_analysis.py`. Er ist bisher nur mit einem Modell- und einem Prüfer-Double gelaufen. Die Vorgaben dieses Plans stehen als `ExperimentConfig` im Code und lassen sich mit `--config` ersetzen.

Festlegungen, die der Plan offen lässt:

- **Zählregel:** Bytes des Systemprompts und Prompts in UTF-8, geteilt durch vier und aufgerundet, dazu die gemeldeten Ausgabetokens.
- **Gleiche Umgebung:** Vorauswahl und Hauptlauf brechen ab, wenn sich Konfiguration, Prompt, Zählregel, Zeitlimit oder Umgebung gegenüber dem Erfahrungslauf geändert haben.
- **Zweite Prüfung:** Der Verification Agent prüft jeden angenommenen Beweis erneut, ohne Cache. Lehnt er ihn dann ab, gilt das als technischer Fehler. Ist der Rechner überlastet, hält der Lauf an. Die Lean-Zeit enthält beide Prüfungen.
- **Wiederholung:** Im Hauptlauf wird eine gescheiterte Zelle sofort wiederholt, damit der Block zeitlich zusammenbleibt. Drei technische Fehler in Folge halten den Lauf an, ein neuer Start setzt fort.
- **Laufzeit:** Bei fortgesetzten Zellen zählt die ursprüngliche Dauer abgelegter Antworten mit.
- **Aussagen ohne Vergleich:** Eine `test`-Aufgabe, deren Aussage der Speicher nicht vergleichen kann, entfällt mit Begründung.
- **Bericht:** Solange Blöcke offen sind, verweigert `report` den Vergleich. `--ended-early` gibt ihn frei, wenn der Lauf endgültig beendet ist.

Die Phasen laufen in dieser Reihenfolge, jede mit eigener Aufrufgrenze, die über alle Starts eines Arbeitsverzeichnisses gilt. Erfahrungslauf, Vorauswahl und Hauptlauf brauchen eine zweite Freigabe ([ADR-0021](../decisions/adr-0021-pilot-vor-hauptlauf.md)) und sind noch nicht freigegeben.

```bash
uv run --no-sync python -X utf8 -m mathlab.benchmarks.failed_proofs_experiment experience --image mathlab-lean:latest --cli-version 2.1.358 --work .tmp/f2502 --max-model-calls 720
uv run --no-sync python -X utf8 -m mathlab.benchmarks.failed_proofs_experiment preselect --image mathlab-lean:latest --cli-version 2.1.358 --work .tmp/f2502 --max-model-calls 726
uv run --no-sync python -X utf8 -m mathlab.benchmarks.failed_proofs_experiment main --image mathlab-lean:latest --cli-version 2.1.358 --work .tmp/f2502 --max-model-calls 9000
uv run --no-sync python -X utf8 -m mathlab.benchmarks.failed_proofs_experiment report --work .tmp/f2502 --output benchmarks/reports/failed-proofs-m6
```

## Probelauf vom 2027-01-02

Freigegeben mit [ADR-0022](../decisions/adr-0022-probelauf-beitrag-a.md). Er prüfte die Technik mit 6 Erfahrungsaufgaben, 12 `test`-Aufgaben und 3 Aufgaben im Hauptlauf. Seine Ergebnisse gehen nicht in den Versuch ein, und die Bedingungen werden nicht verglichen.

- **Aufrufe:** 57 von 114 freigegebenen, 6 im Erfahrungslauf, 36 in der Vorauswahl, 15 im Hauptlauf. Kein dauerhafter technischer Fehler.
- **Erfahrungslauf:** 6 Einträge, alle Erfolge, Budget 2.078 Tokens bei höchstens 4 Aufrufen.
- **Fortsetzen:** Eine gelöschte Zelle entstand ohne neuen Modellaufruf mit demselben Beweis neu.
- **Bericht:** `report` hat ihn geschrieben.
- **Erster Start:** Unter Last durch fremde Testläufe scheiterte die Kontrollprüfung am Zeitlimit, und der Lauf hielt vor dem ersten Aufruf an.
- **Befund:** In 14 der 15 Versuche des Hauptlaufs war schon der erste Aufruf größer als das Budget, es wurde nichts geprüft. Siehe [OD-20](../decisions/OPEN_DECISIONS.md#od-20-herleitung-des-tokenbudgets-im-versuch-zu-beitrag-a).
- **Nicht erprobt:** Fehlversuche im Speicher und eine zweite Runde mit Rückmeldung nach einer Ablehnung durch Lean.

## Protokoll

Der Bericht unter `benchmarks/reports/` enthält Commit, Modell-ID, CLI-Version, Digest des Lean-Images, Hash der Aufgabenliste und des Speichers, Prompts, Zufallsstartwerte für Auswahl und Reihenfolge, Zählregel, Budget sowie jede Zelle mit Vorschlägen, Lean-Ergebnis, Tokens, Laufzeit und angezeigten Einträgen. Dazu kommen ausgeschlossene Aufgaben und Blöcke mit Grund. Die Claude-CLI bietet keinen Startwert für die Textgenerierung. Wiederholungen sind deshalb unabhängige Ziehungen und lassen sich nicht Wort für Wort nachstellen.

Alle Läufe verwenden `BLIND_REDISCOVERY`. Als gelöst zählt nur ein Beweis mit Nachweis des Lean-Prüfers.

## Grenzen

- miniF2F ist seit Jahren öffentlich. Das Modell kann Lösungen aus dem Training kennen. Das trifft alle Bedingungen gleich, kann aber den Nutzen des Gedächtnisses verkleinern.
- Das Ergebnis gilt für ein Modell, eine Suche und eine Form der Einträge. Bleibt eine Wirkung aus, kann das auch an der Suche liegen. Der Bericht zeigt deshalb, wie ähnlich die gefundenen Einträge waren.
- `valid` und `test` stammen aus denselben Wettbewerben. Eine Übertragung auf andere Fachgebiete prüft F-25.03.
- Die Neuheitsprüfung stammt vom 2026-12-26 und wird vor einer Veröffentlichung wiederholt.

## Vorarbeiten

| Schritt | Feature |
| --- | --- |
| Pilot zur Modellwahl. Er braucht weder Gedächtnis noch Rückmeldung und kann zuerst laufen. | [F-25.13](../backlog/epics/E25-forschungsbeitraege.md#f-2513-pilot-zur-modellwahl-für-beitrag-a) |
| Erfahrungsspeicher über Aufgaben hinweg, der in den Prompt der Beweissuche eingeht | [F-25.11](../backlog/epics/E25-forschungsbeitraege.md#f-2511-erfahrungsspeicher-über-aufgaben-hinweg) |
| Versuchslauf mit fünf Bedingungen, Tokenbudget, Vorauswahl und Auswertung je Aufgabe | [F-25.12](../backlog/epics/E25-forschungsbeitraege.md#f-2512-versuchslauf-für-beitrag-a) |
| Vorauswahl, Erfahrungslauf, Hauptlauf und Bericht | F-25.02 |

F-11.17 verlangt ein abschaltbares Gedächtnis in der Ablationsstudie und kann F-25.11 mitnutzen. F-11.18 sucht Aufgaben, die `full` nur zum Teil löst, und kann die Vorauswahl übernehmen.
