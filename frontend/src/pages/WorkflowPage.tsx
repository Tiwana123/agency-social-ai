import { Link } from "react-router-dom";

type Status = "implemented" | "simulated" | "pending";

interface Step {
  n: number;
  title: string;
  body: string;
  status: Status;
  note?: string;
}

const STEPS: Step[] = [
  {
    n: 1,
    title: "Customer DM or comment arrives",
    body: "Two equal entry points: (1) Instagram DM / Facebook Messenger — the customer messages the brand privately, or (2) a public Instagram/Facebook comment. A DM does not require a comment first.",
    status: "simulated",
    note: "Simulation Lab defaults include IG DM tests. Live Meta webhooks need a connected Meta app.",
  },
  {
    n: 2,
    title: "Brand is identified",
    body: "A-clan matches the Page or Instagram account to exactly one brand. Nothing is shared across brands.",
    status: "implemented",
  },
  {
    n: 3,
    title: "If it is a DM → go straight to the inbox",
    body: "Private DMs skip public-comment moderation and are saved on that brand’s Unified Inbox thread for that customer.",
    status: "implemented",
  },
  {
    n: 4,
    title: "If it is a public comment → moderate (optional keyword → DM)",
    body: "Spam keywords first, then AI: allow, hide (never delete), or escalate. If a brand keyword matches (for example “price”), A-clan can open or continue a private DM and answer there.",
    status: "implemented",
    note: "Hide is local on demo/POC. Live hide via Meta is ready once accounts are connected.",
  },
  {
    n: 5,
    title: "Automation safety checks",
    body: "AI stops if a human took over, automation is paused, the brand is paused, or the global kill switch is on. Applies to DMs and comments.",
    status: "implemented",
  },
  {
    n: 6,
    title: "Approved knowledge + personality + memory",
    body: "Only human-approved Knowledge Centre content for that brand is used, plus the brand’s tone and short customer memory.",
    status: "implemented",
  },
  {
    n: 7,
    title: "AI writes a reply (Groq → Gemini)",
    body: "Groq is the primary model. If Groq is rate-limited or unavailable, Gemini is tried once. Intentional escalations are not re-tried.",
    status: "implemented",
  },
  {
    n: 8,
    title: "Reply or escalate",
    body: "Confident answers become an AI reply. Uncertain, unsafe, or failed AI turns send a holding message and open an escalation for staff.",
    status: "implemented",
  },
  {
    n: 9,
    title: "Delivery",
    body: "The reply is stored on the conversation. Demo and De Rien POC keep it local. Connected Meta brands can send through Instagram/Facebook.",
    status: "pending",
    note: "Delivery to Meta is pending connection. Simulation Lab always stays local.",
  },
  {
    n: 10,
    title: "Logging & memory",
    body: "Activity Log records what happened. After a successful AI reply, customer memory is updated for next time.",
    status: "implemented",
  },
];

const STATUS_LABEL: Record<Status, string> = {
  implemented: "Implemented",
  simulated: "Simulated today",
  pending: "Pending live Meta",
};

function StatusBadge({ status }: { status: Status }) {
  const cls =
    status === "implemented"
      ? "approved"
      : status === "simulated"
        ? "proposed"
        : "awaiting_meta";
  return <span className={`badge ${cls}`}>{STATUS_LABEL[status]}</span>;
}

export function WorkflowPage() {
  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Customer journey</h1>
          <p>
            How an Instagram/Facebook <strong>DM</strong> or public comment becomes a safe reply or a
            human handoff — based on the real product. DMs are fully included; they are not
            comment-only.
          </p>
        </div>
        <div className="row-actions">
          <Link className="btn secondary" to="/simulation-lab">
            Try in Simulation Lab
          </Link>
          <Link className="btn secondary" to="/settings">
            Meta setup
          </Link>
        </div>
      </div>

      <div className="panel workflow-legend">
        <h2>Status key</h2>
        <div className="workflow-legend-row">
          <StatusBadge status="implemented" />
          <span className="meta">Built and running in the app today</span>
        </div>
        <div className="workflow-legend-row">
          <StatusBadge status="simulated" />
          <span className="meta">Full logic runs locally — Meta is not called</span>
        </div>
        <div className="workflow-legend-row">
          <StatusBadge status="pending" />
          <span className="meta">Code path exists; live send needs Meta connected</span>
        </div>
      </div>

      <ol className="workflow-flow">
        {STEPS.map((step, i) => (
          <li key={step.n} className="workflow-step">
            <div className="workflow-step-rail" aria-hidden>
              <span className="workflow-step-num">{step.n}</span>
              {i < STEPS.length - 1 ? <span className="workflow-step-line" /> : null}
            </div>
            <div className="workflow-step-card panel">
              <div className="workflow-step-head">
                <h2>{step.title}</h2>
                <StatusBadge status={step.status} />
              </div>
              <p>{step.body}</p>
              {step.note ? <p className="meta">{step.note}</p> : null}
            </div>
          </li>
        ))}
      </ol>

      <div className="panel">
        <h2>Human control (always available)</h2>
        <ul className="workflow-bullets">
          <li>
            <strong>Human takeover</strong> — staff pause AI on one conversation from the Unified
            Inbox, reply manually, then turn takeover off to resume AI.
          </li>
          <li>
            <strong>Automation pause</strong> — conversation-level pause keeps AI from answering
            until cleared.
          </li>
          <li>
            <strong>Brand / global switches</strong> — pause a brand, turn brand automation off, or
            use the agency emergency shutdown in Settings.
          </li>
        </ul>
      </div>

      <div className="panel">
        <h2>Where to go next</h2>
        <p>
          Walk a De Rien test DM in the{" "}
          <Link to="/simulation-lab">Simulation Lab</Link>, review open threads in the{" "}
          <Link to="/inbox">Unified Inbox</Link>, or connect Meta under{" "}
          <Link to="/settings">Settings</Link> when you are ready for live delivery.
        </p>
        <p className="meta">
          Full technical write-up with diagrams: <code>docs/WORKFLOW.md</code> in the repository.
        </p>
      </div>
    </div>
  );
}
