import { useState, type FormEvent } from "react";
import {
  listProfiles,
  listProfileVersions,
  saveProfile,
  type AgentProfile,
} from "../api";
import { errorText } from "../errorText";
import { useLoad } from "../useLoad";
import { Button } from "./ui/Button";
import { DataTable } from "./ui/DataTable";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Field } from "./ui/Field";
import { Panel } from "./ui/Panel";

const NEW_RUNS_ONLY =
  "Eine Änderung gilt nur für neue Runs. Laufende Runs behalten ihre Version.";

/** Edit form of a profile; it creates the next version (F-15.12). */
function ProfileForm({
  name,
  current,
  fetchFn,
  onSaved,
}: {
  name: string;
  current: AgentProfile;
  fetchFn: typeof fetch;
  onSaved: (message: string) => void;
}) {
  const [provider, setProvider] = useState(current.provider);
  const [model, setModel] = useState(current.model);
  const [modelVersion, setModelVersion] = useState(current.model_version);
  const [promptVersion, setPromptVersion] = useState(
    current.prompt_version ?? "",
  );
  const [parameters, setParameters] = useState(
    JSON.stringify(current.parameters ?? {}, null, 2),
  );
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    let parsed: unknown;
    try {
      parsed = JSON.parse(parameters);
    } catch {
      setError("Parameter sind kein gültiges JSON");
      return;
    }
    setSending(true);
    setError(null);
    try {
      const saved = await saveProfile(
        name,
        {
          ...current,
          provider,
          model,
          model_version: modelVersion,
          prompt_version: promptVersion === "" ? null : promptVersion,
          parameters: parsed as Record<string, unknown>,
        },
        fetchFn,
      );
      onSaved(
        saved.created
          ? `Version ${saved.version.ref.version} gespeichert. ${NEW_RUNS_ONLY}`
          : `Unverändert, Version ${saved.version.ref.version} bleibt aktuell.`,
      );
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSending(false);
    }
  };
  return (
    <form aria-label="Profil bearbeiten" onSubmit={(e) => void submit(e)}>
      <Field label="Provider">
        <input
          required
          value={provider}
          onChange={(e) => setProvider(e.target.value)}
        />
      </Field>
      <Field label="Modell">
        <input
          required
          value={model}
          onChange={(e) => setModel(e.target.value)}
        />
      </Field>
      <Field label="Modellversion">
        <input
          required
          value={modelVersion}
          onChange={(e) => setModelVersion(e.target.value)}
        />
      </Field>
      <Field label="Promptversion">
        <input
          value={promptVersion}
          onChange={(e) => setPromptVersion(e.target.value)}
        />
      </Field>
      <Field label="Parameter (JSON, ohne Secrets)">
        <textarea
          value={parameters}
          onChange={(e) => setParameters(e.target.value)}
        />
      </Field>
      <p>{NEW_RUNS_ONLY}</p>
      <Button type="submit" disabled={sending}>
        Neue Version speichern
      </Button>
      {error && <ErrorState>{error}</ErrorState>}
    </form>
  );
}

/**
 * System configuration (UI §2.1; F-15.12): profiles with provider, model, prompt version,
 * parameters, methods, budget and permissions. Every change creates a new version and an audit
 * event on the server; secrets are never stored, so none can be shown.
 */
export function SystemConfiguration({
  fetchFn = fetch,
}: {
  fetchFn?: typeof fetch;
}) {
  const [selected, setSelected] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const profileList = useLoad(listProfiles, fetchFn, "");
  const profiles = profileList.data;
  if (selected === null && profiles?.[0] !== undefined)
    setSelected(profiles[0].name);
  const versionList = useLoad(
    (f) => listProfileVersions(selected ?? "", f),
    fetchFn,
    selected,
  );
  const versions = versionList.data ?? [];
  const error = profileList.error ?? versionList.error;
  // A failed repeat keeps the loaded view and what is typed into it.
  if (profiles === undefined) {
    if (error === undefined) return <p>Lade Konfiguration …</p>;
    return (
      <ErrorState onRetry={profileList.reload}>{errorText(error)}</ErrorState>
    );
  }
  const latest = profiles.find((p) => p.name === selected)?.latest;
  return (
    <Panel label="Systemkonfiguration" level={2}>
      {profiles.length === 0 ? (
        <EmptyState>Keine Profile konfiguriert.</EmptyState>
      ) : (
        <ul aria-label="Profile">
          {profiles.map((p) => (
            <li key={p.name}>
              <Button
                aria-pressed={p.name === selected}
                onClick={() => setSelected(p.name)}
              >
                {p.name} v{p.latest.ref.version}
              </Button>
            </li>
          ))}
        </ul>
      )}
      {message && <p role="status">{message}</p>}
      {error !== undefined && (
        <ErrorState
          onRetry={() => {
            profileList.reload();
            versionList.reload();
          }}
        >
          {errorText(error)}
        </ErrorState>
      )}
      {selected && latest && (
        <>
          <ProfileForm
            key={`${selected}-${latest.ref.version}`}
            name={selected}
            current={latest.profile}
            fetchFn={fetchFn}
            onSaved={(text) => {
              setMessage(text);
              profileList.reload();
              versionList.reload();
            }}
          />
          <DataTable
            aria-label="Versionen"
            columns={["Version", "Modell", "Erstellt", "Hash"]}
          >
            <tbody>
              {versions.map((v) => (
                <tr key={v.ref.version}>
                  <td>{v.ref.version}</td>
                  <td>
                    {v.profile.provider}/{v.profile.model}@
                    {v.profile.model_version}
                  </td>
                  <td>{v.created_at}</td>
                  <td>
                    <code>{v.ref.content_hash.slice(0, 15)}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        </>
      )}
    </Panel>
  );
}
