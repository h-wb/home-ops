// Draws ::day-review{day="YYYY-MM-DD"} in the chat. The page itself comes from the server
// half and runs in a locked frame: it can only ask for a Google Maps link or send the answers.
import { host, SandboxedFrame, TRANSCRIPT_DIRECTIVE_AREA } from "@hermes/plugin-sdk";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { jsx } from "react/jsx-runtime";

const MAPS = "https://www.google.com/maps/";
const TOKENS = {
  "--foreground": "--ui-text-primary",
  "--muted-foreground": "--ui-text-tertiary",
  "--border": "--ui-stroke-tertiary",
  "--card": "--ui-bg-editor",
};

function theme() {
  const style = getComputedStyle(document.documentElement);
  const vars = Object.entries(TOKENS).map(([name, from]) => [
    name,
    style.getPropertyValue(from).trim(),
  ]);
  const mode = document.documentElement.dataset.hermesMode;
  return {
    dark: mode ? mode === "dark" : matchMedia("(prefers-color-scheme: dark)").matches,
    font: getComputedStyle(document.body).fontFamily,
    vars: Object.fromEntries(vars.filter(([, value]) => value)),
  };
}

function scrollChatTo(frame, y) {
  let chat = frame.parentElement;
  while (
    chat &&
    !(chat.scrollHeight > chat.clientHeight && /auto|scroll/.test(getComputedStyle(chat).overflowY))
  )
    chat = chat.parentElement;
  const top = frame.getBoundingClientRect().top + y - (chat?.getBoundingClientRect().top ?? 0);
  // The chat holds its bottom until it sees a scroll up.
  chat?.dispatchEvent(new WheelEvent("wheel", { deltaY: -1, bubbles: true }));
  chat?.scrollBy({ top: top - chat.clientHeight / 4, behavior: "smooth" });
}

function Card({ ctx, day, sessionId }) {
  const frame = useRef(null);
  const [page, setPage] = useState(null);
  const [card, setCard] = useState(null);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(0); // counts loads: a retry mounts a new frame
  const [height, setHeight] = useState(480);
  const post = useCallback(
    (message) => frame.current?.contentWindow?.postMessage(message, "*"),
    [],
  );

  const load = useCallback(() => {
    const failed = (e) => setError(String(e?.message || e));
    setError("");
    ctx.rest("/page").then((r) => setPage(r.html), failed);
    ctx.rest(`/day/${day}`).then(setCard, failed);
  }, [ctx, day]);

  useEffect(load, [load]);
  useEffect(
    () => ctx.onEvent("plugin.day-review.changed", (e) => e.payload?.day === day && load()),
    [ctx, day, load],
  );

  useEffect(() => {
    if (ready && card) post({ type: "day", ...card, theme: theme() });
  }, [ready, card, post]);

  useEffect(() => {
    const watch = new MutationObserver(() => post({ type: "theme", theme: theme() }));
    watch.observe(document.documentElement, { attributes: true });
    return () => watch.disconnect();
  }, [post]);

  useEffect(() => {
    const hear = ({ source, data }) => {
      if (!frame.current || source !== frame.current.contentWindow || !data) return;
      if (data.type === "ready") setReady((n) => n + 1);
      if (data.type === "height" && data.height > 0)
        setHeight(Math.min(data.limit === 0 ? 6000 : 1200, Math.ceil(data.height)));
      if (data.type === "show" && Number.isFinite(data.y)) scrollChatTo(frame.current, data.y);
      if (data.type === "open" && String(data.url).startsWith(MAPS)) ctx.os.openExternal(data.url);
      if (data.type === "send") {
        const text = String(data.text);
        const ok =
          text.startsWith(`Location review ${day}:`) &&
          text.length <= 4000 &&
          host.composer.submit(sessionId ?? null, text);
        post({ type: "sent", ok });
      }
    };
    window.addEventListener("message", hear);
    return () => window.removeEventListener("message", hear);
  }, [ctx, day, post, sessionId]);

  const src = useMemo(
    () => page && `data:text/html;charset=utf-8,${encodeURIComponent(page)}`,
    [page],
  );
  if (error) {
    return jsx("button", {
      type: "button",
      onClick: load,
      children: `The day card for ${day} did not load (${error}). Tap to try again.`,
    });
  }
  if (!src || !card) return jsx("div", { style: { height: 480 } });
  return jsx(SandboxedFrame, {
    ref: frame,
    src,
    title: `Day review ${day}`,
    style: { width: "100%", maxWidth: 960, height },
  });
}

export default {
  id: "day-review",
  name: "Day review",
  register(ctx) {
    ctx.register({
      id: "card",
      area: TRANSCRIPT_DIRECTIVE_AREA,
      data: {
        name: "day-review",
        render: ({ attrs, sessionId }) =>
          /^\d{4}-\d{2}-\d{2}$/.test(attrs.day || "")
            ? jsx(Card, { ctx, day: attrs.day, sessionId })
            : null,
      },
    });
  },
};
