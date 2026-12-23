import type { ReactNode } from "react";
import AdminTabFrame from "../AdminTabFrame";

export default function OverviewHealthTab({ children }: { children: ReactNode }) {
  return (
    <AdminTabFrame
      title="Overview and health"
      description="Check service availability and run preparation access."
    >
      {children}
    </AdminTabFrame>
  );
}
