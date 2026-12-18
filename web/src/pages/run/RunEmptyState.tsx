import type { ReactNode } from "react";
import { EmptyState } from "@/components/application/empty-state/empty-state";

type RunEmptyProps = {
  title: string;
  titleAs?: "h3";
  description?: string;
  children?: ReactNode;
  footer?: ReactNode;
};

export function RunEmptyState({ title, titleAs, description, children, footer }: RunEmptyProps) {
  return (
    <EmptyState>
      <EmptyState.Header>
        <EmptyState.FeaturedIcon />
      </EmptyState.Header>
      <EmptyState.Content>
        <EmptyState.Title as={titleAs}>{title}</EmptyState.Title>
        {description === undefined ? null : (
          <EmptyState.Description>{description}</EmptyState.Description>
        )}
        {children}
      </EmptyState.Content>
      {footer === undefined ? null : <EmptyState.Footer>{footer}</EmptyState.Footer>}
    </EmptyState>
  );
}
