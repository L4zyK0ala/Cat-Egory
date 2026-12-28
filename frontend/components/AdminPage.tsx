/** Head of an admin page: the title, one short line, and the long explanation folded away. The explanations took the
 *  first screen on a phone, on pages opened every day. */
export default function AdminPage({ title, lead, how, howLabel, actions, children }: {
  title: string; lead: string; how?: React.ReactNode; howLabel?: string; actions?: React.ReactNode; children: React.ReactNode;
}) {
  return (
    <>
      <div className="admin-head">
        <div className="admin-head-row"><h1>{title}</h1>{actions}</div>
        <p className="muted">{lead}</p>
        {how && <details className="admin-how"><summary>{howLabel}</summary><p className="muted">{how}</p></details>}
      </div>
      {children}
    </>
  );
}
