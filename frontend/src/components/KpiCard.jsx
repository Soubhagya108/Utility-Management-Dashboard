
function KpiCard({ title, value, unit, icon, status }) {
  return (
    <div className="kpi-card">
      <div className="kpi-icon">{icon}</div>

      <p>{title}</p>

      <h3>
        {value} <span>{unit}</span>
      </h3>

      <small>{status}</small>
    </div>
  );
}

export default KpiCard;
