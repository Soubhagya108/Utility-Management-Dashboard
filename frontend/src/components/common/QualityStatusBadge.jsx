import "./QualityStatusBadge.css";

const labels = {
  valid: "Valid",
  stale: "Stale",
  missing: "Missing",
  invalid: "Invalid",
  offline: "Offline",
};

function QualityStatusBadge({ status }) {
  const label = labels[status] ?? "Unknown";
  const className = labels[status] ? status : "unknown";

  return (
    <span className={`quality-status-badge quality-status-${className}`}>
      <span className="quality-status-dot" aria-hidden="true" />
      {label}
    </span>
  );
}

export default QualityStatusBadge;
