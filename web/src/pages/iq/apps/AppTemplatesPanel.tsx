import { useEffect, useRef, useState } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Input } from "@/components/base/input/input";
import { RequestError } from "../../connected/api";
import { useResource } from "../../connected/useResource";
import * as api from "./appsApi";
import type { InstantiateTemplateRequest, StarterTemplate } from "./appsApi";

type Props = {
  loadTemplates?: typeof api.listAppTemplates;
  onOpenApp: (id: string, title: string, signal: AbortSignal, clauses: string[]) => Promise<void>;
  onOpenSafeAlternative: (label: string) => void;
  onBusyChange: (busy: boolean) => void;
  busy?: boolean;
};
const REFUSALS: Partial<Record<string, string>> = {
  "409 template_withdrawn": "This starter template has been withdrawn.",
  "409 app_exists": "This app ID is already in use. Choose another app ID.",
  "422 method_unverified": "This template's method requires requalification.",
  "422 no_approved_capability": "This template requires an approved capability you can access.",
  "422 method_held": "This template's method is held and cannot be activated.",
  "422 invalid_app_id":
    "Choose an app ID that starts with a lowercase letter and uses only lowercase letters, numbers, hyphens or underscores, up to 48 characters.",
  "503 unavailable": "Starter templates are currently unavailable. Try again later.",
};
const CARD = "grid content-start gap-2 rounded-md border border-border-hairline p-3";
const PANEL =
  "grid max-h-96 gap-3 overflow-auto border-t border-border-hairline bg-surface-card p-3 text-small";
const SECONDARY = { size: "sm", color: "secondary" } as const;
const aborted = (signal: AbortSignal) => signal.aborted;
const badge = (label: string, color: "warning" | "gray" = "warning") => (
  <Badge size="sm" color={color}>
    {label}
  </Badge>
);

const newAppId = (templateId: string) =>
  `${templateId.slice(0, 31)}-${crypto.randomUUID().replaceAll("-", "").slice(0, 16)}`;

function formValue(data: FormData, key: string) {
  const value = data.get(key);
  return typeof value === "string" ? value.trim() : "";
}

export function TemplateHolds({ clauses }: { clauses: string[] }) {
  if (!clauses.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-2">
      {badge("Held clauses (K3, 40D K9a)")}
      <span className="wrap-anywhere">{clauses.join(", ")}</span>
    </div>
  );
}

export function AppTemplatesPanel(props: Props) {
  const { onOpenApp, onOpenSafeAlternative, onBusyChange, busy = false, loadTemplates } = props;
  const gallery = useResource(loadTemplates ?? api.listAppTemplates);
  const [onboarding, setOnboarding] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [custom, setCustom] = useState<{ templateId: string; appId: string }>();
  const [error, setError] = useState("");
  const lifetime = useRef<{ controller: AbortController; locked: boolean }>(null);
  useEffect(() => {
    const active = { controller: new AbortController(), locked: false };
    lifetime.current = active;
    return () => {
      active.controller.abort();
      if (active.locked) onBusyChange(false);
    };
  }, [onBusyChange]);

  async function instantiate(template: StarterTemplate, overrides?: FormData) {
    const active = lifetime.current;
    if (busy || !active || active.locked || template.qualificationStatus !== "verified") return;
    const { signal } = active.controller;
    if (aborted(signal)) return;
    active.locked = true;
    setSubmitting(true);
    onBusyChange(true);
    setError("");
    try {
      const operationId = crypto.randomUUID();
      const body: InstantiateTemplateRequest = overrides
        ? {
            operationId,
            appId: formValue(overrides, "appId"),
            title: formValue(overrides, "title"),
            purpose: formValue(overrides, "purpose"),
          }
        : { operationId, appId: newAppId(template.templateId) };
      const { app, heldClauses } = await api.instantiateAppTemplate(template.templateId, body);
      if (aborted(signal)) return;
      await onOpenApp(app.appId, body.title ?? template.title, signal, heldClauses);
      if (!aborted(signal)) setCustom(undefined);
    } catch (failure) {
      if (aborted(signal)) return;
      const key =
        failure instanceof RequestError ? `${String(failure.status)} ${failure.message}` : "";
      setError(REFUSALS[key] ?? "Could not create an app from this template.");
    } finally {
      active.locked = false;
      if (!aborted(signal)) {
        setSubmitting(false);
        onBusyChange(false);
      }
    }
  }

  const dismissOnboarding = () => {
    setOnboarding(false);
  };
  const disabled = busy || submitting;
  return (
    <section aria-label="Starter templates" className={PANEL}>
      {onboarding && (
        <section aria-label="App onboarding" className={`${CARD} bg-surface-subtle`}>
          <h3 className="font-semibold">Get started with apps</h3>
          <ol className="list-decimal space-y-1 pl-5">
            <li>Choose a starter template or inspect the live capability catalogue.</li>
            <li>Run a zero-model Source Preview or Trial-3 document check.</li>
            <li>Save private versions, inspect history, or clone privately.</li>
          </ol>
          <Button {...SECONDARY} className="justify-self-start" onPress={dismissOnboarding}>
            Dismiss onboarding
          </Button>
        </section>
      )}
      {error && <p role="alert">{error}</p>}
      {gallery.error ? (
        <p role="alert">Starter templates could not be loaded.</p>
      ) : gallery.value ? (
        <div className="grid gap-3 sm:grid-cols-2">
          {gallery.value.templates.map((template) => {
            const { templateId, title, purpose, methodId, methodVersion, heldClauses } = template;
            const needsReview = template.qualificationStatus !== "verified";
            const blocked = disabled || needsReview;
            const open = custom?.templateId === templateId;
            const fields = [
              { label: "App ID", name: "appId", maxLength: 48, defaultValue: custom?.appId ?? "" },
              { label: "Title", name: "title", maxLength: 120, defaultValue: title },
              { label: "Purpose", name: "purpose", maxLength: 400, defaultValue: purpose },
            ];
            const handleDefaults = () => {
              void instantiate(template);
            };
            return (
              <article key={templateId} aria-label={title} className={CARD}>
                <h3 className="font-semibold">{title}</h3>
                <p>{purpose}</p>
                <div className="flex flex-wrap gap-2">
                  {badge(`${methodId} · ${methodVersion}`, "gray")}
                  {needsReview && badge("Requalification required")}
                </div>
                <TemplateHolds clauses={heldClauses} />
                <div className="flex flex-wrap gap-2">
                  <Button {...SECONDARY} isDisabled={blocked} onPress={handleDefaults}>
                    Use defaults
                  </Button>
                  <Button
                    {...SECONDARY}
                    aria-expanded={open}
                    isDisabled={blocked}
                    onPress={() => {
                      setCustom(open ? undefined : { templateId, appId: newAppId(templateId) });
                    }}
                  >
                    Customize &amp; instantiate
                  </Button>
                </div>
                {open && (
                  <form
                    onSubmit={(event) => {
                      event.preventDefault();
                      void instantiate(template, new FormData(event.currentTarget));
                    }}
                  >
                    <fieldset disabled={blocked} className="grid min-w-0 gap-2">
                      {fields.map((field) => (
                        <Input key={field.name} {...field} isRequired />
                      ))}
                      <Button {...SECONDARY} type="submit" className="justify-self-start">
                        Create private app
                      </Button>
                    </fieldset>
                  </form>
                )}
              </article>
            );
          })}
          {gallery.value.qualificationExamples.map((example) => (
            <article key={example.templateId} aria-label={example.title} className={CARD}>
              <h3 className="font-semibold">{example.title}</h3>
              <Badge size="sm" color="warning" className="justify-self-start">
                Held (LL-2 / V4-K16-14)
              </Badge>
              <p>{example.heldReason}</p>
              <div className="flex flex-wrap gap-2">
                <Button {...SECONDARY} isDisabled aria-disabled="true">
                  Launch Leveraged Loans (LL-2)
                </Button>
                <Button
                  {...SECONDARY}
                  isDisabled={disabled}
                  onPress={() => {
                    onOpenSafeAlternative(example.safeAlternative.label);
                  }}
                >
                  Safe alternative
                </Button>
              </div>
            </article>
          ))}
        </div>
      ) : (
        <p role="status">Loading starter templates…</p>
      )}
    </section>
  );
}
