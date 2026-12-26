# Neuheitsprüfung der Forschungsbeiträge

Die fünf Beiträge A bis E aus ARCH §20 sind Hypothesen. Dieses Dokument hält fest, was die Literatur zu jedem Beitrag schon zeigt, welche Frage offen bleibt und wie die Prüfung vor einer Veröffentlichung wiederholt wird. Alle genannten Arbeiten stehen mit Erscheinungsort und Lesetiefe in der [Literaturliste](literature.md).

## Ergebnis vom 2026-12-26

Keiner der fünf Beiträge ist als Idee neu. Bei jedem fand die Suche aber einen Vergleich, den keine gelesene Arbeit durchführt. Eine Veröffentlichung müsste sich deshalb auf den kontrollierten Vergleich stützen und nicht auf das Verfahren.

| Beitrag | Urteil | Nächste Arbeit | Offener Vergleich |
| --- | --- | --- | --- |
| [A Learning from Failed Proofs](#a-learning-from-failed-proofs) | teilweise abgedeckt | [Negative Knowledge](https://arxiv.org/abs/2606.21024) | Negative gegen rein positive Erfahrung über Aufgaben hinweg, in Lean und bei gleichem Gesamtbudget |
| [B Cross-Domain Mathematical Transfer](#b-cross-domain-mathematical-transfer) | teilweise abgedeckt | [DAPS](https://arxiv.org/abs/2610.41536) | Vollständig zurückgehaltenes Fachgebiet mit gemessenem negativem Transfer |
| [C Adaptive Hybrid Proof Systems](#c-adaptive-hybrid-proof-systems) | weitgehend abgedeckt | [LLM2Cert](https://arxiv.org/abs/2610.30524) | Gelernte Auswahl über LLM, CAS, SMT und Numerik mit einem gemeinsamen Kostenmaß |
| [D Proof Diversity Optimization](#d-proof-diversity-optimization) | teilweise abgedeckt | [ProofEvolve](https://arxiv.org/abs/2608.26334) | Wirkung der Vielfalt allein auf die Zahl wiederverwendeter Hilfssätze |
| [E Continual Mathematical Knowledge Acquisition](#e-continual-mathematical-knowledge-acquisition) | teilweise abgedeckt | [LeanAgent](https://arxiv.org/abs/2410.06209) | Gedächtnis, Fine-Tuning und beides auf derselben Folge formaler Aufgaben |

## Grenzen dieser Prüfung

Geprüft hat ein Agent mit Websuche und arXiv. Das ist keine systematische Übersichtsarbeit. Zitationsketten wurden nicht verfolgt, und Arbeiten ohne frei zugänglichen Text können fehlen. Die Volltexte wurden an den Stellen gelesen, die für den jeweiligen Beitrag zählen. „Nicht gefunden“ heißt deshalb nicht „gibt es nicht“.

Viele der Arbeiten sind Preprints aus dem zweiten Halbjahr 2026 ohne vermerkte Begutachtung. Ihre Zahlen sind Angaben der Autoren und wurden hier nicht nachgerechnet. Zahlen aus verschiedenen Arbeiten lassen sich nicht vergleichen, weil Modelle, Budgets und Aufgaben verschieden sind.

Ein fachkundiger Mensch hat diese Fassung noch nicht gelesen. Vor einer Veröffentlichung ist das nötig.

## Verfahren

Die Prüfung wird vor jeder Veröffentlichung wiederholt, außerdem vor dem Start eines Experiments, wenn die letzte mehr als drei Monate zurückliegt. Das Gebiet bewegt sich so schnell, dass eine ältere Prüfung nichts mehr belegt.

1. Die Hypothese in Bestandteile zerlegen. Dazu gehören das Verfahren, der Vergleich, das Aufgabengebiet und die Messgröße.
2. Je Beitrag mindestens drei Suchanfragen zum Stand der Forschung mit unterschiedlichem Vokabular stellen, auch mit Begriffen aus Nachbargebieten. Jede Anfrage steht mit Datum im [Suchprotokoll](#suchprotokoll).
3. Die [Literaturliste](literature.md) nach ihrer Pflegeregel durchgehen und neue Fassungen bereits bekannter Arbeiten lesen.
4. Bei jedem Treffer Titel, Autoren, Datum und Zusammenfassung an der Quelle prüfen. Bei den nächsten Arbeiten zusätzlich Methode, Vergleichsbedingungen und Ablationen im Volltext lesen.
5. Gezielt nach Gegenbelegen suchen, also nach Arbeiten, die der Hypothese widersprechen. Dafür ist je Beitrag mindestens eine eigene Anfrage nötig.
6. Urteil und offene Frage festhalten, das Datum setzen und die Literaturliste ergänzen.
7. Einen fachkundigen Menschen gegenlesen lassen und dessen Rolle sowie das Datum im Abschnitt des Beitrags eintragen.

Die Suche endet, wenn eine weitere Runde mit neuem Vokabular keine Arbeit mehr bringt, die das Urteil ändert.

| Urteil | Bedeutung | Folge |
| --- | --- | --- |
| neu | Weder Verfahren noch Vergleich gefunden | Beitrag wie geplant verfolgen |
| teilweise abgedeckt | Verfahren bekannt, der entscheidende Vergleich fehlt | Fragestellung auf den Vergleich verengen |
| weitgehend abgedeckt | Verfahren und ähnliche Vergleiche bekannt, nur eine enge Kombination fehlt | Vor dem Experiment entscheiden, ob sich der Aufwand lohnt |
| abgedeckt | Verfahren und Vergleich bekannt | Beitrag verwerfen oder als Replikation kennzeichnen |

Ein Urteil ist keine Aussage darüber, ob die Hypothese stimmt.

## A Learning from Failed Proofs

| Angabe | Inhalt |
| --- | --- |
| Datum | 2026-12-26 |
| Geprüft von | Claude (Agent) |
| Fachlich gegengelesen | offen |
| Urteil | teilweise abgedeckt |
| Feature | [F-25.02](../backlog/epics/E25-forschungsbeitraege.md#f-2502-beitrag-a-learning-from-failed-proofs) |

### Was es schon gibt

Am nächsten kommt [Negative Knowledge as Failure-aware Shared Memory](https://arxiv.org/abs/2606.21024). Die Arbeit vergleicht die vier Bedingungen, die auch Beitrag A braucht. Ohne Gedächtnis gelingt keine von drei Teilaufgaben zu partiellen Differentialgleichungen, mit positiven Einträgen eine, mit negativen Einträgen und mit beiden zusammen alle drei. Der Vergleich trägt keine statistische Aussage, und das Gedächtnis enthält 43 negative, aber nur 15 positive Einträge. Zwei weitere Versuche messen Wiederholungen auf ScienceAgentBench und die Übertragung auf andere Differentialgleichungen. Formale Beweise kommen nicht vor.

Forschungsagenten können Sackgassen bereits über Aufgaben hinweg speichern. [Ansatz](https://arxiv.org/abs/2610.02945) ruft auf Wunsch Sackgassen, Hindernisse und Gegenbeispiele aus anderen Projekten ab. Im Standard ist dieser Zugriff ausgeschaltet, und in den Ablationen der Arbeit war er es ebenfalls. Seine Wirkung ist dort also nicht gemessen. [Danus](https://arxiv.org/abs/2607.06447), [Euler](https://arxiv.org/abs/2610.19864) und [Sage-Turing Agent](https://arxiv.org/abs/2611.21299) halten gescheiterte Versuche innerhalb eines Projekts fest. Außerhalb der Mathematik speichert [APEX-EM](https://arxiv.org/abs/2603.29093) Erfolge und Fehlschläge gemeinsam und verbessert damit mehrere Agenten-Benchmarks.

Für Lean gibt es Messungen innerhalb einer einzelnen Aufgabe. [LeanGraphSearch](https://arxiv.org/abs/2610.22339) schaltet ein Fehlergedächtnis an und aus. Im Standardmodus steigt die Zahl der gelösten Aufgaben bei 8 Runden von 106 auf 111 unter 210. Bei 32 Runden verschwindet der Vorteil, dort sind es 143 ohne und 142 mit Fehlergedächtnis. [A Minimal Agent for Automated Theorem Proving](https://arxiv.org/abs/2602.24273) vergleicht kein Gedächtnis, einen Verlauf der letzten Versuche und einen selbst verwalteten Kontext, der am besten abschneidet.

Beim Training sind Fehlversuche ebenfalls untersucht, etwa in [TrialMaster](https://arxiv.org/abs/2404.07382) für die Aussagenlogik, in [APRIL](https://arxiv.org/abs/2602.02990) für die Reparatur von Lean-Beweisen und in [Learning From Failure](https://arxiv.org/abs/2402.11651) für Agenten allgemein. [AgentHER](https://arxiv.org/abs/2603.21357) deutet gescheiterte Verläufe in Lösungen anderer Ziele um und übertrifft damit ein Training nur auf Erfolgen. [Lean World Models](https://arxiv.org/abs/2612.34760) lernt, die Reaktion von Lean auf einen Schritt vorherzusagen.

### Gegenbelege

[Repair, Retry, and the Cost of Hindsight](https://arxiv.org/abs/2610.22698) findet, dass ein gezeigter gescheiterter Beweis den Erfolg senkt und zum Abschreiben verleitet. Beim Modell Qwen gleicht die zusätzlich gezeigte Fehlermeldung diesen Verlust aus. Einen Vorteil gegenüber unabhängigen neuen Versuchen belegt die Arbeit in keiner Bedingung, auch nicht bei 64 Versuchen oder gleichem Tokenbudget. [Fix, Not Just Resample](https://arxiv.org/abs/2610.26942) berichtet dagegen einen relativen Gewinn von bis zu 32 Prozent durch schrittweise Reparatur bei höherer Laufzeit. Eine [Untersuchung zum Gedächtnis von Agenten](https://arxiv.org/abs/2505.16067) zeigt außerdem, dass sich Fehler aus gespeicherten Erfahrungen fortpflanzen, wenn deren Qualität nicht geprüft wird. Die Frage ist also umstritten.

### Was offen ist

Nicht gefunden wurde ein Vergleich von strukturierter negativer und rein positiver Erfahrung für formale Beweise in Lean, der über Aufgaben hinweg läuft, allen Varianten dasselbe Gesamtbudget gibt und wiederholte Sackgassen als Messgröße hat.

### Folgen für das Experiment

Der Vergleich aus F-25.02 „mit und ohne Failure Memory“ genügt nicht. Es braucht vier Bedingungen, nämlich kein Gedächtnis, nur Erfolge, nur Fehlschläge und beides. Dazu kommt unabhängiges Neuziehen bei gleichem Tokenbudget als stärkste einfache Gegenprobe. Das Gedächtnis innerhalb einer Aufgabe und das über Aufgaben hinweg werden getrennt gemessen. Abgerufene Einträge enthalten Ursache und Bedingung des Fehlschlags und nicht nur den gescheiterten Beweistext.

## B Cross-Domain Mathematical Transfer

| Angabe | Inhalt |
| --- | --- |
| Datum | 2026-12-26 |
| Geprüft von | Claude (Agent) |
| Fachlich gegengelesen | offen |
| Urteil | teilweise abgedeckt |
| Feature | [F-25.03](../backlog/epics/E25-forschungsbeitraege.md#f-2503-beitrag-b-cross-domain-mathematical-transfer) |

### Was es schon gibt

Strukturbasiertes Retrieval für Lean ist gut untersucht. [DAPS](https://arxiv.org/abs/2610.41536) nutzt die Abhängigkeiten zwischen Sätzen und erreicht auf zurückgehaltenen Mathlib-Dateien einen Recall@16 von 78,74 Prozent, das sind 11,41 Punkte mehr als LeanHammer. Auf wettbewerbsnahen Anfragen außerhalb der Trainingsverteilung ist der Abstand größer. Zurückgehalten werden dabei Dateien und kein Fachgebiet. [LeanGraphSearch](https://arxiv.org/abs/2610.22339) erweitert Treffer über mehrere Abhängigkeitsschritte, und [R-DGCN](https://arxiv.org/abs/2612.07376) vergleicht Ausdrucksgraphen.

Generalisierung auf Unbekanntes wird auf anderen Ebenen gemessen. [Graph2Tac](https://arxiv.org/abs/2401.02949) prüft auf ungesehenen Coq-Paketen und löst dort 1,5-mal so viele Aufgaben wie die Variante ohne laufende Anpassung. [miniCTX](https://arxiv.org/abs/2408.03350) trennt nach Satz, Kontext und Projekt. [LeanHammer](https://arxiv.org/abs/2506.07477) wählt auch Sätze aus Bibliotheken außerhalb der Trainingsdaten aus. [ProofWala](https://arxiv.org/abs/2502.04671) zeigt Transfer zwischen Lean und Rocq und eine signifikante Verbesserung bei der Anpassung an die Kategorientheorie. Schon [HyperTree Proof Search](https://arxiv.org/abs/2205.11491) beansprucht Generalisierung weit weg von der Trainingsverteilung.

Eine Aufteilung nach Fachgebieten liefert [MSC-180](https://arxiv.org/abs/2512.18256) mit 60 Gebieten der Mathematics Subject Classification. Das beste Modell löst dort 18,89 Prozent, die Ergebnisse schwanken stark zwischen den Gebieten. Der Benchmark misst fertige Modelle und hält kein Gebiet vom Training zurück. [DreamProver](https://arxiv.org/abs/2604.26311) baut Lemma-Bibliotheken je Gebiet auf und testet sie im selben Gebiet.

### Gegenbelege

[When Does Structured Knowledge Help Neural Theorem Proving?](https://arxiv.org/abs/2609.34460) findet, dass Kontext aus einem Wissensgraphen im Mittel wenig bringt, kleinen Modellen eher hilft und großen eher schadet. Eine nachträgliche beste Wahl der Kontextform je Aufgabe löst zwar 6 bis 58 Prozent mehr Aufgaben, hat dafür aber viermal so viele Versuche. Bei gleicher Zahl von Versuchen bleiben auf miniF2F mit 488 Aufgaben je nach Modell 5 bis 27 zusätzlich gelöste Aufgaben. Das deutet darauf hin, dass eine Auswahl je Aufgabe mehr bringt als ein fester Kontext. Eine gezielte Suche nach weiteren Gegenbelegen blieb ohne Treffer.

### Was offen ist

Nicht gefunden wurde ein Versuch, der ein ganzes Fachgebiet vor dem Training festlegt und zurückhält, strukturelles und semantisches Retrieval darauf vergleicht und negativen Transfer getrennt berichtet.

### Folgen für das Experiment

Das zurückgehaltene Gebiet wird über die MSC-Einteilung bestimmt und nicht über Dateinamen. Semantisches Retrieval ist die Vergleichsvariante, dazu kommt ein Lauf ganz ohne Retrieval. Berichtet werden auch Aufgaben, die ohne Retrieval gelöst wurden und mit Retrieval nicht mehr. Der erwartete Effekt ist klein, deshalb braucht die Testmenge eine vorab berechnete Größe. Grundbegriffe aus Mathlib kommen in fast allen Gebieten vor, und die Leakage-Prüfung muss festlegen, welche davon erlaubt sind.

## C Adaptive Hybrid Proof Systems

| Angabe | Inhalt |
| --- | --- |
| Datum | 2026-12-26 |
| Geprüft von | Claude (Agent) |
| Fachlich gegengelesen | offen |
| Urteil | weitgehend abgedeckt |
| Feature | [F-25.04](../backlog/epics/E25-forschungsbeitraege.md#f-2504-beitrag-c-adaptive-hybrid-proof-systems) |

### Was es schon gibt

Budgetbewusste Auswahl zwischen Beweisern existiert. [BudgetPV](https://arxiv.org/abs/2611.26906) lernt, welches von mehreren Sprachmodellen ein Teilziel bearbeitet, und verteilt das Budget nach jeder Prüfung neu. [CoCo-Prover](https://arxiv.org/abs/2610.09681) wählt für die Programmverifikation zwischen Spezialisten mit bekannten Preisen und senkt die Kosten auf gemeinsam gelösten Aufgaben gegenüber der stärksten Vergleichsmethode um bis zu 30,9 Prozent. BudgetPV wählt nur zwischen Sprachmodellen. Bei CoCo-Prover ist einer der Spezialisten eine regelbasierte Lean-Automatisierung auf Grundlage von Aesop, die ohne Sprachmodell auskommt.

Die Auswahl zwischen verschiedenartigen Werkzeugen gibt es ebenfalls. [LLM2Cert](https://arxiv.org/abs/2610.30524) schickt jede Beweispflicht an einen SMT-Solver oder an Lean. Das vollständige System löst 81 von 105 Aufgaben zu dynamischen Systemen, mit SMT allein sind es 57 und mit Lean allein 60. [Thor](https://arxiv.org/abs/2205.10893) verbindet ein Sprachmodell mit einem Hammer und steigert die Erfolgsquote auf dem PISA-Benchmark von 39 auf 57 Prozent. Für Ungleichungen teilen [Li et al.](https://arxiv.org/abs/2502.13834) die Arbeit fest zwischen Sprachmodell und symbolischen Verfahren auf, und [NSPI](https://arxiv.org/abs/2605.15445) verbindet beide in einer festen Pipeline.

Bei klassischen Beweisern ist die gelernte Zeitaufteilung zwischen Strategien ein eigenes Forschungsgebiet, siehe [Mangla et al.](https://doi.org/10.1007/978-3-031-10769-6_33) und [Bártek et al.](https://arxiv.org/abs/2403.12869).

### Gegenbelege

[LLMRouterBench](https://arxiv.org/abs/2601.07206) vergleicht Verfahren, die Anfragen auf Sprachmodelle verteilen. Mehrere neuere Verfahren schlagen das beste Einzelmodell nicht verlässlich, die besten gewinnen im Mittel bis zu 4 Prozent Genauigkeit. Zur nachträglich besten Wahl bleibt ein großer Abstand. Mathematische Beweise sind nicht der Gegenstand, die Warnung betrifft aber genau die Hypothese von Beitrag C.

Auch eine einfache Regel kann stark sein. LLM2Cert setzt aus Einzelergebnissen zusammen, was herauskommt, wenn jede Beweispflicht zuerst an SMT und erst danach an Lean geht. Das deckt 80 der 81 Zertifikate ab, die das vollständige System geprüft hatte. Diese Menge ist im Nachhinein ausgewählt, daher taugt die Zahl nur als Hinweis.

### Was offen ist

Nicht gefunden wurde eine gelernte Auswahl über Sprachmodell, CAS, SMT-Solver und numerische Suche zusammen, bei der alle Varianten dasselbe Gesamtbudget in einem gemeinsamen Maß haben. Für gelernte Auswahl mit CAS oder numerischer Suche fand sich überhaupt keine Arbeit. Die Lücke ist trotzdem schmal, weil budgetbewusste Auswahl und die Aufteilung zwischen SMT und Lean schon einzeln gezeigt sind und die Erweiterung um weitere Werkzeuge naheliegt.

### Folgen für das Experiment

Neben den Einzelsystemen und der festen Pipeline gehört die Regel „erst SMT, dann Lean“ in den Vergleich. Eine nachträgliche beste Wahl je Aufgabe zeigt, wie viel eine Auswahl höchstens gewinnen kann. Sie muss mit demselben Gesamtbudget gerechnet werden, sonst misst sie nur zusätzliche Versuche. Ist dieser Abstand klein, lohnt der gelernte Controller nicht. Das gemeinsame Kostenmaß für Token, CPU-Zeit und GPU-Zeit wird vor dem ersten Lauf festgelegt. Die [gelernte Methodenauswahl](strategy-policy.md) im Projekt ist ein Vorläufer und sollte als weitere Vergleichsvariante mitlaufen.

## D Proof Diversity Optimization

| Angabe | Inhalt |
| --- | --- |
| Datum | 2026-12-26 |
| Geprüft von | Claude (Agent) |
| Fachlich gegengelesen | offen |
| Urteil | teilweise abgedeckt |
| Feature | [F-25.05](../backlog/epics/E25-forschungsbeitraege.md#f-2505-beitrag-d-proof-diversity-optimization) |

### Was es schon gibt

[ProofEvolve](https://arxiv.org/abs/2608.26334) verbindet beide Hälften der Hypothese. Das System hält ein Archiv strukturell verschiedener Teilbeweise und eine wachsende Bibliothek geprüfter Aussagen. Es löst im Mittel 57,8 Prozent der Aufgaben, die stärkste Vergleichsmethode LEAP 50,5 Prozent. Ein getrennter Versuch mit einem einzigen Beweisversuch je Aufgabe prüft die Bibliothek allein. Auf 744 Aufgaben aus demselben Lean Workbook, die nicht in die Bibliothek eingingen, bringt sie etwa vier Punkte, zufällig gewählte Einträge bringen nichts. Eine Ablation, die das Vielfaltsarchiv allein entfernt, war in den gelesenen Stellen nicht zu finden.

Für das Messen struktureller Vielfalt gibt es eine Grundlage. [How Far Apart Are Two Proofs?](https://arxiv.org/abs/2611.31811) vergleicht 19 Maße, von denen die auf der Abhängigkeitshülle am besten zur Einschätzung passen. Grundlage sind nur 5 Beweise eines Satzes in einem eigenen Kern und 19 Beweise zu drei Sätzen in Lean. Die Arbeit schlägt die Kennzahl distinct-proof@k vor und nennt Vielfaltssuche als künftige Richtung. [ProofRank](https://arxiv.org/abs/2605.10379) bewertet Vielfalt bei informellen Beweisen nach Beweistechnik.

Vielfalt kann die Erfolgsquote erhöhen, tut es aber nicht bei jedem Modell. In [Inference-Time Diversity](https://arxiv.org/abs/2601.16172) löst DeepSeek-Prover-V1.5 mit 15 vorgegebenen Taktikgerüsten bei 16 Versuchen 45 Prozent mehr Aufgaben, bloßes Umformulieren der Anfrage hilft nicht. [3D-Prover](https://arxiv.org/abs/2410.11133) filtert Taktiken nach Vielfalt und Qualität und erhöht damit die Beweisquote. [Rewarding the Unlikely](https://arxiv.org/abs/2506.02355) belohnt unwahrscheinliche Lösungen im Training.

Wiederverwendung von Hilfssätzen messen mehrere Arbeiten ohne Bezug zur Vielfalt. In [DreamProver](https://arxiv.org/abs/2604.26311) werden 58 Prozent der gelernten Hilfssätze auf Testaufgaben wiederverwendet. [Ota et al.](https://arxiv.org/abs/2606.28747) suchen nützliche Sätze aus Axiomen, und [LeanMine](https://arxiv.org/abs/2612.32601) nimmt die spätere Aufnahme in Mathlib als Zeichen allgemeinen Werts.

### Gegenbelege

Die Taktikgerüste aus Inference-Time Diversity lassen die Gesamtzahl bei DeepSeek-Prover-V2-7B unverändert, und Goedel-Prover verliert damit im Mittel 10 Aufgaben.

Zwei Untersuchungen zu [LEGO-Prover](https://arxiv.org/abs/2310.00656) mahnen zur Vorsicht. [LLM Library Learning Fails](https://arxiv.org/abs/2504.03048) findet keine direkte Wiederverwendung der gelernten Hilfssätze, und der Gewinn verschwindet, sobald der Rechenaufwand eingerechnet wird. [Library Learning Doesn't](https://arxiv.org/abs/2410.20274) führt den Gewinn auf Selbstkorrektur und Selbstkonsistenz zurück.

### Was offen ist

Nicht gefunden wurde ein Versuch, der nur die Vielfalt der Suche verändert, alles andere samt Rechenaufwand gleich lässt und danach zählt, wie viele der entstandenen Hilfssätze in Beweisen anderer Aufgaben vorkommen.

### Folgen für das Experiment

Vielfalt wird über die Abhängigkeitshülle gemessen, deren Eignung vorab an eigenen Beweispaaren geprüft wird, und zusätzlich als distinct-proof@k berichtet. Wiederverwendung zählt nur, wenn der geprüfte Beweis einer anderen Aufgabe den Hilfssatz tatsächlich benutzt. Zufällig gewählte Hilfssätze derselben Anzahl dienen als Gegenprobe. Mindestens zwei Modelle laufen mit, weil die Wirkung vom Modell abhängt. Alle Varianten erhalten dasselbe Budget, einschließlich des Aufwands für Aufbau und Prüfung der Bibliothek.

## E Continual Mathematical Knowledge Acquisition

| Angabe | Inhalt |
| --- | --- |
| Datum | 2026-12-26 |
| Geprüft von | Claude (Agent) |
| Fachlich gegengelesen | offen |
| Urteil | teilweise abgedeckt |
| Feature | [F-25.06](../backlog/epics/E25-forschungsbeitraege.md#f-2506-beitrag-e-continual-mathematical-knowledge-acquisition) |

### Was es schon gibt

Die Trainingshälfte deckt [LeanAgent](https://arxiv.org/abs/2410.06209) ab. Das System trainiert seinen Retriever nacheinander auf 23 Repositories, führt eine wachsende Datenbank und beweist 155 Sätze, denen in den Repositories bisher der formale Beweis fehlte. Gemessen werden Vergessen und Rückwärtstransfer, verglichen wird unter anderem mit einem Training auf allen Repositories zugleich. Eine Variante mit Gedächtnis und eingefrorenem Modell war in den gelesenen Stellen nicht zu finden. Werkzeuge für solche Versuche liefert [LeanDojo-v2](https://arxiv.org/abs/2611.09048).

Die Gedächtnishälfte decken Systeme ab, deren Modell unverändert bleibt. Dazu gehören [ProofEvolve](https://arxiv.org/abs/2608.26334), [DreamProver](https://arxiv.org/abs/2604.26311) und [Ansatz](https://arxiv.org/abs/2610.02945). [Kasaura et al.](https://arxiv.org/abs/2509.14274) lassen ein Modell eigene geprüfte Beweise im Kontext wiederverwenden.

Für allgemeine Agenten gibt es den Vergleich von Gedächtnis und Fine-Tuning bereits. [Retrieval-Augmented LLM Agents](https://arxiv.org/abs/2603.18272) stellt LoRA-Fine-Tuning, abgerufene Erfahrung und ein Fine-Tuning mit abgerufener Erfahrung gegenüber. Die Verbindung überträgt sich am besten auf schwerere, ungesehene Aufgaben, reines Fine-Tuning bricht dort oft ein. Die Umgebungen sind ALFWorld und ScienceWorld. Formale Beweise und eine fortlaufende Aufgabenfolge mit gemessenem Vergessen gehören nicht dazu.

Aus der allgemeinen Forschung zum fortlaufenden Lernen gibt [Continual Learning in Transition](https://arxiv.org/abs/2608.06216) einen Überblick. [Sparse Memory Finetuning](https://arxiv.org/abs/2510.15103) verringert in einem Versuch mit Wissensfragen den Rückgang des F1-Werts von 89 auf 11 Prozent, und [Zhang et al.](https://arxiv.org/abs/2609.06986) heben die Erhaltung nach 100 Aufgaben von 1,2 auf 34,9 Prozent.

### Gegenbelege

Fine-Tuning auf formale Mathematik kann andere Fähigkeiten verdrängen. In [Awakening the Sleeping Agent](https://arxiv.org/abs/2604.08388) fällt die Quote gültiger Werkzeugaufrufe von 89,4 Prozent auf nahezu null, 100 passende Beispiele stellen sie weitgehend wieder her. [Uemura et al.](https://arxiv.org/abs/2610.05200) begründen, warum überwachtes Fine-Tuning vergisst und Selbstdestillation weniger. Für die Gedächtnishälfte gelten die unter D genannten Zweifel am Nutzen gelernter Bibliotheken.

### Was offen ist

Nicht gefunden wurde ein Vergleich von Gedächtnis, Fine-Tuning und beidem zusammen auf derselben Folge formaler Aufgaben, der Erhaltung sowie Vorwärts- und Rückwärtstransfer bei gleichem Rechenaufwand misst.

### Folgen für das Experiment

Der Versuch braucht vier Varianten, nämlich ein unverändertes System, nur Gedächtnis, nur Fine-Tuning und beides. Für die letzte wird das Modell mit abgerufenen Einträgen trainiert, weil das im Vergleich allgemeiner Agenten am besten abschnitt. Alle durchlaufen dieselbe Aufgabenfolge, und zwar in mehreren Reihenfolgen, weil Transfer von der Reihenfolge abhängt. Die Golden Suite läuft nach jedem Schritt. Zusätzlich wird geprüft, ob das Modell weiterhin gültige Werkzeugaufrufe erzeugt. Das Training kann auf den [Trainingszyklen](training-cycles.md) aufsetzen, die das Vergessen schon messen.

## Suchprotokoll

Alle Anfragen liefen am 2026-12-26 über eine allgemeine Websuche. Titel, Datum und Zusammenfassung der verwendeten arXiv-Arbeiten wurden danach über die arXiv-Schnittstelle bestätigt.

| Beitrag | Zweck | Suchanfrage |
| --- | --- | --- |
| A | Stand | learning from failed proof attempts LLM theorem proving Lean failure memory negative experience proof search |
| A | Stand | persistent memory of failed attempts across problems theorem proving agent dead ends negative results reuse ablation with and without failure memory arXiv 2026 |
| A | Stand | negative knowledge failed strategies experience memory LLM formal prover Lean "failed" lessons cross-problem agent memory 2026 |
| A | Stand | graph memory mathematical research agents failed attempts counterexamples plans cross-problem continual "graph memory" theorem proving 2026 |
| A | Stand | failure memory cross-problem Lean theorem prover negative examples retrieval "failed" tactics store ablation positive-only memory experience reuse prover agent |
| A | Gegenbelege | agent memory of failures hurts performance negative experience replay degrades LLM no benefit over success-only memory |
| B | Stand | cross-domain transfer neural theorem proving held-out mathematical domain generalization graph retrieval premise selection Lean |
| B | Stand | out-of-distribution generalization LLM theorem prover leave-one-domain-out algebra geometry topology formal proofs benchmark transfer between mathematical fields |
| B | Stand | leave-one-domain-out evaluation neural theorem proving held-out mathematical field Mathlib cross-domain generalization graph retrieval proof transfer |
| B | Gegenbelege | retrieved premises hurt LLM theorem prover negative transfer retrieval does not improve Lean proving |
| C | Stand | adaptive orchestration LLM SMT solver computer algebra budget allocation theorem proving meta-controller hybrid proof system arXiv |
| C | Stand | learning to select solver strategy theorem proving LLM with SMT and computer algebra tool routing reinforcement learning tactic portfolio neuro-symbolic inequality proving Lean |
| C | Stand | neuro-symbolic theorem proving combining LLM with SMT solver, computer algebra system and numerical optimization adaptively choosing backend per goal, 2026 arXiv |
| C | Stand | learned strategy scheduling automated theorem prover portfolio time budget machine learning solver selection adaptive scheduling |
| C | Stand | tool selection router math agent LLM Lean SymPy Z3 numerical verification cost-aware bandit adaptive proof system computer algebra SMT formal |
| C | Gegenbelege | LLM routing fails to beat simple baseline static cascade best single model learned router no improvement equal cost |
| D | Stand | proof diversity LLM theorem proving diverse proofs structurally different lemma reuse diversity-driven search Lean arXiv |
| D | Stand | multiple distinct proofs of the same theorem LLM diversity metric proof structure dependency different proof methods evaluation 2026 |
| D | Stand | diversity reward reinforcement learning prover multiple proof strategies same theorem Lean "diverse" strategies exploration novelty lemma discovery reusable |
| D | Stand | quality-diversity search formal proofs Lean diverse proof strategies lemma library reuse across problems evolutionary archive |
| D | Gegenbelege | proof diversity does not improve theorem proving success diverse search no gain lemma library not reused equal compute |
| E | Stand | continual lifelong learning theorem proving Lean catastrophic forgetting growing verified lemma library LeanAgent backward transfer |
| E | Stand | continual learning neural theorem prover memory versus fine-tuning growing library retention forward transfer formal mathematics 2026 |
| E | Stand | memory versus fine-tuning continual learning theorem prover Lean retrieval external lemma library compared with weight updates retention forward transfer |
| E | Gegenbelege | retrieval memory outperforms fine-tuning or fine-tuning outperforms retrieval continual learning LLM agent experience comparison same task stream equal compute |
