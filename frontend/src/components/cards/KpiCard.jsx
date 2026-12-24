function KpiCard({
  title,
  value,
  unit,
  icon: Icon,
  tone,
  reportingPeriod,
  subtitle,
  stats,
  latestTimestamp,
}) {
  return (
    <article className="kpi-card">
      <header className="kpi-card-heading">
        <div className={`kpi-icon ${tone}`}>
          <Icon size={19} strokeWidth={1.9} aria-hidden="true" />
        </div>
        <div className="kpi-heading-copy">
          <p className="kpi-title">{title}</p>
          {subtitle && <p className="kpi-subtitle">{subtitle}</p>}
        </div>
      </header>
      <p className="kpi-reading">
        <strong>{value}</strong>
        {unit && <span>{unit}</span>}
      </p>
      {Array.isArray(stats) && stats.length > 0 && (
        <dl className="kpi-stats-row">
          {stats.map((stat) => (
            <div className="kpi-stat-item" key={stat.label}>
              <dt>{stat.label}</dt>
              <dd>{stat.value}</dd>
            </div>
          ))}
        </dl>
      )}
      {latestTimestamp && <p className="kpi-timestamp">Latest: {latestTimestamp}</p>}
      {reportingPeriod && <p className="kpi-period">{reportingPeriod}</p>}
    </article>
  );
}

export default KpiCard;
