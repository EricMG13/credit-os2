import type { ReactNode } from "react";

export default function NoteModeFrame({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children?: ReactNode;
}) {
  return (
    <div className="mx-auto grid w-full max-w-3xl gap-4 px-5 py-6">
      <header className="grid gap-1">
        <h1 className="cs-heading font-display text-h4 text-text-primary">{title}</h1>
        <p className="max-w-[74ch] text-body text-text-small-strong">{description}</p>
      </header>
      {children}
    </div>
  );
}
