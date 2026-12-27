import { Lock01 } from "@untitledui/icons";
import { Badge } from "@/components/base/badges/badges";
import type { WorkspaceFlagsReply } from "../selectionTypes";
import NoteModeFrame from "./NoteModeFrame";

const MODEL_AVAILABILITY = {
  "Admin approval required": "Requires admin approval",
  "Unavailable on this connection": "Unavailable on this connection",
} as const;

export default function ModelMode({ workspace }: { workspace: WorkspaceFlagsReply }) {
  const { activeModel, catalogAlternatives } = workspace;
  return (
    <NoteModeFrame
      title="Model & reasoning controls"
      description="Luna remains the only enabled model until Admin approval."
    >
      <section className="grid gap-2 rounded-ds-md border border-success-edge bg-action-subtle p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-body font-semibold text-text-primary">{activeModel.family}</h2>
          <Badge size="sm" color="success">
            Active
          </Badge>
        </div>
        <p className="text-small text-text-small-strong">
          {activeModel.vendor} {activeModel.route} · {activeModel.thinking} thinking
        </p>
      </section>
      {Object.entries(MODEL_AVAILABILITY).map(([reason, heading]) => {
        const models = catalogAlternatives.filter((model) => model.disabledReason === reason);
        if (!models.length) return null;
        return (
          <section key={reason} className="grid gap-2">
            <h2 className="text-small font-semibold text-text-primary">{heading}</h2>
            <ul aria-label={heading} className="grid gap-2 sm:grid-cols-2">
              {models.map(({ id, label }) => (
                <li key={id} className="min-w-0">
                  <button
                    type="button"
                    disabled
                    aria-disabled="true"
                    className="flex min-h-10 w-full cursor-not-allowed items-center justify-between gap-2 rounded-ds-sm border border-border-subtle bg-surface-subtle px-3 py-2 text-start text-small text-text-small-strong wrap-anywhere"
                  >
                    {label}
                    <Lock01 aria-hidden="true" className="size-4 shrink-0" />
                  </button>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
      <section className="grid gap-1 rounded-ds-md border border-border-hairline bg-surface-subtle p-4">
        <h2 className="text-small font-semibold text-text-primary">Linked conversations</h2>
        <p className="text-small text-text-small-strong">
          Once Admin approves another model, switching to it starts a linked conversation using only
          explicitly selected and authorized context. It waits for you to send the first message.
        </p>
      </section>
    </NoteModeFrame>
  );
}
