function KpiCard({ title, value, unit, icon: Icon, tone }) {
  return (
    <article className="kpi-card">
      <div className={`kpi-icon ${tone}`}>
        <Icon size={20} strokeWidth={1.9} aria-hidden="true" />
      </div>
      <p className="kpi-title">{title}</p>
      <p className="kpi-reading">
        <strong>{value}</strong>
        <span>{unit}</span>
      </p>
      {/* <div className="kpi-footer"> */}
        {/* <span className="sample-dot" /> */}
        {/* <span>Illustrative sample</span> */}
      {/* </div> */}
    </article>
  );
}

export default KpiCard;
