function KpiCard({ title, value, unit, icon: Icon, tone, reportingPeriod }) {
  return (
    <article className="kpi-card">
      <header className="kpi-card-heading">
        <div className={`kpi-icon ${tone}`}>
          <Icon size={19} strokeWidth={1.9} aria-hidden="true" />
        </div>
        <p className="kpi-title">{title}</p>
      </header>
      <p className="kpi-reading">
        <strong>{value}</strong>
        <span>{unit}</span>
      </p>
      {reportingPeriod && <p className="kpi-period">{reportingPeriod}</p>}
    </article>
  );
}

export default KpiCard;
