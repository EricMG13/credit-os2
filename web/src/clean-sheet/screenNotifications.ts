import { RequestError, postJson, request } from "../pages/connected/api";

/** One notification the server stored for the signed-in account (`/connected/notifications`). */
export type ScreenNotification = {
  id: number;
  screenId: string;
  screenName: string;
  kind: "entered" | "left" | "level" | "story";
  issuer: string;
  issuerName: string;
  message: string;
  at: string;
  read: boolean;
};

type Listing = { notifications: ScreenNotification[]; unread: number };

const NOTIFICATIONS = "/connected/notifications";

/**
 * The account's screen notifications, or null where there are none to show: not signed in (401) or
 * a service with no saved screens (404). Any other failure is thrown for the drawer to say.
 */
export async function getScreenNotifications(
  signal: AbortSignal,
): Promise<readonly ScreenNotification[] | null> {
  try {
    const found = await request<Listing>(NOTIFICATIONS, { signal });
    if (!Array.isArray(found.notifications)) {
      throw new RequestError("Screen notifications could not be read.", 502);
    }
    return found.notifications;
  } catch (failure: unknown) {
    if (failure instanceof RequestError && (failure.status === 401 || failure.status === 404)) {
      return null;
    }
    throw failure;
  }
}

/** Marks read on the server, for the account only: the given ids, or all of them. */
export async function markScreenNotificationsRead(ids: readonly number[] | "all"): Promise<void> {
  await request<{ marked: number }>(
    `${NOTIFICATIONS}/read`,
    postJson(ids === "all" ? { all: true } : { ids }),
  );
}

/**
 * Marks one notification read as its link is followed (R17-41). `keepalive` lets the request
 * finish after the page navigates away; the caller does not wait for it, and says so on a failure.
 */
export async function markScreenNotificationReadOnLeave(id: number): Promise<void> {
  await request<{ marked: number }>(`${NOTIFICATIONS}/read`, {
    ...postJson({ ids: [id] }),
    keepalive: true,
  });
}
