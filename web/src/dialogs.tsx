import { ReactNode, useState } from "react";
import { t } from "./i18n";

/** A button that asks "sure?" inline instead of opening a native dialog (native dialogs are blocked in some browsers and
 *  embedded views, and a blocked confirm() silently answers "no"). */
export function ConfirmButton({ label, question, onYes, className }: { label: ReactNode; question: string; onYes: () => void; className?: string }) {
  const [ask, setAsk] = useState(false);
  if (!ask) return <button className={className} onClick={() => setAsk(true)}>{label}</button>;
  return (
    <span className="inline-confirm" role="group" aria-label={question}>
      <span className="muted small">{question}</span>{" "}
      <button className="danger" onClick={() => { setAsk(false); onYes(); }}>{t("Yes")}</button>{" "}
      <button onClick={() => setAsk(false)}>{t("Cancel")}</button>
    </span>
  );
}

/** A button that opens a one-line text field in place instead of window.prompt(). */
export function TextButton({ label, prompt, initial = "", onDone, className }: { label: ReactNode; prompt: string; initial?: string; onDone: (text: string) => void; className?: string }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState(initial);
  if (!open) return <button className={className} onClick={() => { setText(initial); setOpen(true); }}>{label}</button>;
  const done = () => { setOpen(false); onDone(text); };
  return (
    <span className="inline-confirm">
      <input autoFocus value={text} placeholder={prompt} aria-label={prompt} onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter") done(); if (e.key === "Escape") setOpen(false); }} />{" "}
      <button className="primary" onClick={done}>{t("OK")}</button>{" "}
      <button onClick={() => setOpen(false)}>{t("Cancel")}</button>
    </span>
  );
}
