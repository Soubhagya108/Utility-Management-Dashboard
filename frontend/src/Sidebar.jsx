
import {
  LayoutDashboard,
  Network,
  Zap,
  Droplet,
  Wind,
  Flame,
  Fuel,
  Bell,
  FileText,
  ShieldCheck,
} from "lucide-react";

function Sidebar({ activePage, setActivePage }) {
  const menuItems = [
    { name: "Overview", icon: LayoutDashboard },
    { name: "Plant Drill-down", icon: Network },
    { name: "Electricity", icon: Zap },
    { name: "Water", icon: Droplet },
    { name: "Compressed Air", icon: Wind },
    { name: "Gas", icon: Flame },
    { name: "Diesel / DG", icon: Fuel },
  ];

  const managementItems = [
    { name: "Alerts", icon: Bell },
    { name: "Reports", icon: FileText },
    { name: "Admin", icon: ShieldCheck },
  ];

  return (
    <aside className="sidebar">
      <div className="sidebar-logo">
        <div className="logo-symbol">U</div>
        <div>
          <h2>Utility Monitor</h2>
          <span>INDUSTRIAL EMS</span>
        </div>
      </div>

      <div className="sidebar-menu">
        <p className="menu-heading">OPERATIONAL UNITS</p>

        {menuItems.map((item) => {
          const Icon = item.icon;

          return (
            <button
              key={item.name}
              className={`nav-link ${
                activePage === item.name ? "active" : ""
              }`}
              onClick={() => setActivePage(item.name)}
            >
              <Icon size={20} />
              <span>{item.name}</span>
            </button>
          );
        })}

        <div className="sidebar-divider" />

        <p className="menu-heading">MANAGEMENT</p>

        {managementItems.map((item) => {
          const Icon = item.icon;

          return (
            <button
              key={item.name}
              className={`nav-link ${
                activePage === item.name ? "active" : ""
              }`}
              onClick={() => setActivePage(item.name)}
            >
              <Icon size={20} />
              <span>{item.name}</span>
            </button>
          );
        })}
      </div>

      <div className="sidebar-footer">
        <span className="status-dot" />
        <span>System Online</span>
      </div>
    </aside>
  );
}

export default Sidebar;
