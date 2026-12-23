# Erklärungen der Golden-Aufgaben (F-13.02)

Je Aufgabe aus `golden-m1` liegt eine Datei mit zwei Erklärungen vor, `BEGINNER` und `EXPERT`. Der Tactic Generator hat die Zielaussage im Modus `BLIND_REDISCOVERY` bewiesen, Lean hat den Beweis geprüft, und der Explanation Agent hat aus den akzeptierten Schritten beide Texte geschrieben.

Die Texte sind nicht geprüft und belegen nichts. Geprüft ist nur der Beweis, auf den `verification_result_id` verweist. Unter jedem Absatz steht entweder, auf welche Aussage, Schritte oder Lemmata er sich bezieht („Wortlaut ungeprüft“), oder „Nicht bewiesen“ (ADR-0017). `referenced` und `unproven` zählen beide Sorten, auch bei Holdout-Aufgaben.

Bei Holdout-Aufgaben ist `text` leer (`null`), weil eine Erklärung die Lösung beschreibt. Die Texte liegen nur im Artefaktspeicher des Laufs.

## Erneut erzeugen

```text
python -m mathlab.benchmarks.golden_explanations --image mathlab-lean:latest --artifacts VERZEICHNIS --model claude-sonnet-5-6
```

Der Lauf braucht das Lean-Image und eine mit claude.ai angemeldete Claude CLI. Aufgaben mit vorhandener Datei werden übersprungen. Unter Windows zeigt `--cli` auf die `claude.exe` des npm-Pakets, weil der `.cmd`-Starter mehrzeilige Systemprompts verändert.
