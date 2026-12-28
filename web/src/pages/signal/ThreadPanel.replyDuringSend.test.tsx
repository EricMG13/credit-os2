import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { currentWith, serve, showLive } from "./live/test-helpers";

const COMMENT = "POST /signal/api/threads/1/comments";

function box() {
  return screen.getByRole("textbox", { name: "Write a comment" });
}

async function sendThenReply(second: string | null) {
  const service = serve(currentWith());
  let reply!: (response: Response) => void;
  const pending = new Promise<Response>((resolve) => {
    reply = resolve;
  });
  service.replies.set(COMMENT, () => pending);
  showLive("#/signal/main/group/1/thread/1");
  await screen.findByRole("button", { name: "Reply to Ines K" });
  fireEvent.change(box(), { target: { value: "The first draft" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  fireEvent.click(screen.getByRole("button", { name: "Reply to Ines K" }));
  if (second !== null) fireEvent.change(box(), { target: { value: second } });
  await act(async () => {
    reply(Response.json({}));
    await pending;
  });
  await waitFor(() => {
    expect(screen.getByRole("status")).toHaveTextContent("Comment posted");
  });
}

it("clears the sent text when Reply was pressed during the send, keeping the new parent", async () => {
  await sendThenReply(null);
  expect(box()).toHaveValue("");
  expect(screen.getByText("Replying to Ines K")).toBeInTheDocument();
});

it("keeps different text typed during the send", async () => {
  await sendThenReply("A different draft");
  expect(box()).toHaveValue("A different draft");
  expect(screen.getByText("Replying to Ines K")).toBeInTheDocument();
});
