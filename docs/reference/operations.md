# Betrieb: Verbrauch, Quoten, Audit und Logs

Diese Seite beschreibt, wie MathLab Ressourcenverbrauch erfasst, Runs an Quoten stoppt, Steuerbefehle protokolliert und Logs schreibt. Die Ereignisse selbst stehen in [event-types.md](event-types.md).

## Verbrauch pro Aufruf (F-23.05)

Jeder Aufruf eines Agenten, etwa ein Modellaufruf, erzeugt ein Ereignis `usage.recorded`. Es nennt Agent, Ausführung, Operation (`model.complete`), Modell, Eingabe- und Ausgabetokens, Kosten, CPU- und GPU-Sekunden und den Speicherhöchststand. Agenten melden den Verbrauch über `AgentContext.record_usage`. Nicht gemessene Werte bleiben `None` und werden nicht als 0 gelesen (ADR-0003). Kosten sind die Angabe des Anbieters ohne Währungsumrechnung. Der CLI-Adapter meldet keine Kosten und keine CPU- oder GPU-Zeit. Der Ollama-Adapter meldet die GPU-Zeit (F-09.09): die Summe aus `prompt_eval_duration` und `eval_duration` der Antwort, wenn `/api/ps` das Modell mit `size_vram` größer 0 listet. Ollama liefert keine Auslastung der GPU, deshalb ist der Wert eine obere Grenze, wenn das Modell nur teilweise auf der GPU liegt. Die Ladezeit zählt nicht mit. Läuft das Modell nur auf der CPU oder fehlt eine der Angaben, bleibt der Wert `None`.

Die Run-Metriken (`mathlab.run_metrics`) summieren Tokens, Kosten, CPU- und GPU-Sekunden nur aus `usage.recorded`, für den Run und pro Agent (`usage_by_agent`). Aufrufe ohne Tokenangabe zählt `calls_without_token_count`. Die Tokens der Beweisversuche werden nicht zusätzlich addiert, weil die Aufrufe sie schon tragen.

## Quoten und Early Stopping (F-24.06)

`RunBudget` begrenzt Modellaufrufe, Tokens und Laufzeit. Optional kommen `max_cost`, `max_cpu_seconds`, `max_gpu_seconds` und eine Quote pro Agentenausführung (`AgentQuota` mit `max_model_calls`, `max_tokens`, `max_cost`) hinzu. Die Kostenquote ist standardmäßig aus, weil ADR-0003 kein USD-Budget vorsieht. Sie greift nur auf gemeldete Kosten.

| Erreichte Quote | Wirkung |
| --- | --- |
| Run-Quote | `quota.exceeded` mit `scope = RUN`, danach `run.completed` mit einem eigenen `stop_reason` (`MODEL_CALL_BUDGET`, `TOKEN_BUDGET`, `RUNTIME_BUDGET`, `COST_BUDGET`, `CPU_BUDGET`, `GPU_BUDGET`). Ein laufender Run endet `COMPLETED`, ein pausierter `CANCELLED`. |
| Agentenquote | `quota.exceeded` mit `scope = AGENT`, Agent und Ausführung. Der Agent endet `CANCELLED` mit dem Grund `quota exceeded: <resource>`, der Run läuft weiter. |

Nach dem Stopp folgt kein weiterer Aufruf. Quoten pro Benutzer und ihre Einstellung über die Control API sind F-24.10.

## Audit von Steuerbefehlen (F-20.10)

`command.accepted` und `command.rejected` nennen den Absender (`sender`) und seine Rolle (`sender_role`), auch bei Befehlen, die an fehlenden Rechten scheitern. Parameter mit geheimen Namen wie `token`, `password` oder `api_key` ersetzt `mathlab.core.secrets.redact` durch `[REDACTED]`, bevor das Ereignis geschrieben wird.

## Logs (F-23.05)

`mathlab-server` schreibt ein JSON-Objekt pro Zeile auf stderr mit `time`, `level`, `logger`, `trace_id`, `message` und gegebenenfalls `exception`. Über die `trace_id` lassen sich alle Logs eines Runs finden (F-23.01). Die Werte von Umgebungsvariablen mit geheimen Namen, etwa die Datenbankadresse, maskiert der `JsonLogFormatter` in jeder Zeile, auch in Exception-Texten.

## Risikoregister (F-24.09)

F-24.09 ordnet jedem der 13 Risiken aus ARCH §21 Features zu. `tests/test_risk_register.py` prüft, dass jedes Risiko genau einmal vorkommt und jedes zugeordnete Feature existiert und Akzeptanzkriterien hat. Bei jedem Meilenstein-Abschluss zeigt `uv run pytest -s tests/test_risk_register.py` den Stand, der in das Prüfprotokoll von F-24.09 eingetragen wird.
