export function RoleRequired({ role, what }: { role: string; what: string }) {
  return (
    <div className="alert alert--error narrow" role="alert">
      <p className="alert__title">You need the {role} role</p>
      <p>
        Only staff with the {role} (or admin) role can {what}.
      </p>
    </div>
  );
}
