import {
  Bell,
  Droplet,
  FileText,
  Flame,
  Fuel,
  LayoutDashboard,
  Network,
  ShieldCheck,
  Wind,
  Zap,
} from "lucide-react";

const menuGroups = [
  {
    label: "OPERATIONS",
    items: [
      { name: "Overview", icon: LayoutDashboard },
      { name: "Plant drill-down", icon: Network },
    ],
  },
  {
    label: "UTILITIES",
    items: [
      { name: "Electricity", icon: Zap },
      { name: "Water", icon: Droplet },
      { name: "Compressed air", icon: Wind },
      { name: "Gas", icon: Flame },
      { name: "Diesel / DG", icon: Fuel },
    ],
  },
  {
    label: "MANAGEMENT",
    items: [
      { name: "Alerts", icon: Bell },
      { name: "Reports", icon: FileText },
      { name: "Admin", icon: ShieldCheck },
    ],
  },
];

function Sidebar({ activePage, setActivePage }) {
  return (
    <aside className="sidebar">
      <button
        className="brand"
        type="button"
        onClick={() => setActivePage("Overview")}
      >
        <span className="brand-mark" aria-hidden="true">
          U
        </span>
        <span className="brand-copy">
          <strong>Utility<span>Monitor</span></strong>
          <small>INDUSTRIAL EMS</small>
        </span>
      </button>

      <nav className="sidebar-nav" aria-label="Main navigation" tabIndex={0}>
        {menuGroups.map((group) => (
          <div className="nav-group" key={group.label}>
            <p className="menu-heading">{group.label}</p>
            {group.items.map((item) => {
              const Icon = item.icon;
              const isActive = activePage === item.name;

              return (
                <button
                  key={item.name}
                  type="button"
                  className={`nav-link${isActive ? " active" : ""}`}
                  aria-current={isActive ? "page" : undefined}
                  onClick={() => setActivePage(item.name)}
                >
                  <Icon size={18} strokeWidth={1.8} aria-hidden="true" />
                  <span>{item.name}</span>
                </button>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="sidebar-footer">
        <span className="demo-status-dot" />
        <span>
          <strong>Demo environment</strong>
          <small>No live meters connected</small>
        </span>
      </div>
    </aside>
  );
}

export default Sidebar;
