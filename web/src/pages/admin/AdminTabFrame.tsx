import type { ReactNode } from "react";

export default function AdminTabFrame({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children?: ReactNode;
}) {
  return (
    <div className="grid gap-4">
      <header className="grid gap-1">
        <h2 className="text-h4 font-semibold text-text-primary">{title}</h2>
        <p className="max-w-[74ch] text-small text-text-small-strong">{description}</p>
      </header>
      {children}
    </div>
  );
}
