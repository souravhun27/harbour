import { useState, type FormEvent } from "react";
import type { Navigate } from "../App";

export function extractInviteToken(value: string): string | null {
  const match = /(?:\/invite\/)?([A-Za-z0-9_-]{20,128})\/?(?:[?#].*)?$/.exec(value.trim());
  return match?.[1] ?? null;
}

export function InviteLinkEntry({ navigate }: { navigate: Navigate }) {
  const [value, setValue] = useState("");
  const [error, setError] = useState("");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const token = extractInviteToken(value);
    if (!token) {
      setError("Paste the full invitation link you were given.");
      return;
    }
    navigate(`/invite/${token}`);
  }

  return (
    <form className="invite-entry" onSubmit={submit} noValidate>
      <label htmlFor="invite-link">Have an invitation link?</label>
      <div className="invite-entry-row">
        <input
          id="invite-link"
          value={value}
          autoComplete="off"
          spellCheck={false}
          placeholder="Paste invitation link"
          aria-invalid={Boolean(error)}
          aria-describedby={error ? "invite-link-error" : undefined}
          onChange={(event) => {
            setValue(event.target.value);
            setError("");
          }}
        />
        <button className="button" type="submit">Join</button>
      </div>
      {error && <span className="field-error" id="invite-link-error">{error}</span>}
    </form>
  );
}
