// Deal Q&A chat panel (AGENTS_21 "Ask the Data Room").
//
// Plain-language questions over the deal's documents. Every answer carries
// citations into the evidence panel; "no citation, no claim" — an unanswerable
// question says so instead of fabricating.
import { useState } from "react";
import { askDataRoom, BffError, type QaAnswer } from "../lib/bff";

interface Props {
  dealId: string;
  onCite?: (documentId: string, page: number) => void;
}

interface Turn {
  question: string;
  answer: QaAnswer | null;
  error?: string;
}

export function DealQA({ dealId, onCite }: Props) {
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);

  async function ask(e: React.FormEvent) {
    e.preventDefault();
    const q = question.trim();
    if (!q || busy) return;
    setBusy(true);
    setQuestion("");
    try {
      const answer = await askDataRoom(dealId, q);
      setTurns((t) => [...t, { question: q, answer }]);
    } catch (err) {
      const msg =
        err instanceof BffError && err.status === 401
          ? "Sign in to ask the data room."
          : err instanceof Error
            ? err.message
            : "Question failed";
      setTurns((t) => [...t, { question: q, answer: null, error: msg }]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="deal-qa" aria-label="Ask the data room">
      <ol className="deal-qa__log">
        {turns.map((t, i) => (
          <li key={i} className="deal-qa__turn">
            <p className="deal-qa__q">{t.question}</p>
            {t.error && <p role="alert">{t.error}</p>}
            {t.answer && (
              <div className={t.answer.found ? "deal-qa__a" : "deal-qa__a deal-qa__a--empty"}>
                <p>{t.answer.answer}</p>
                {t.answer.citations.length > 0 && (
                  <ul className="deal-qa__cites">
                    {t.answer.citations.map((c, j) => (
                      <li key={j}>
                        <button
                          type="button"
                          disabled={c.page == null || !onCite}
                          onClick={() =>
                            c.page != null && onCite?.(c.document_id, c.page)
                          }
                        >
                          [{c.document_id}
                          {c.page != null ? ` p.${c.page}` : ""}]
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </li>
        ))}
      </ol>

      <form className="deal-qa__ask" onSubmit={ask}>
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="What did the auditor say about receivables recoverability?"
          aria-label="Question"
        />
        <button type="submit" disabled={busy || !question.trim()}>
          {busy ? "Asking…" : "Ask"}
        </button>
      </form>
    </section>
  );
}
