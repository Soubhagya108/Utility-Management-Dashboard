import {
  Activity,
  Bell,
  Droplet,
  FileText,
  Flame,
  Fuel,
  LayoutDashboard,
  LogOut,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  ShieldCheck,
  Wind,
  X,
  Zap,
} from "lucide-react";

const menuGroups = [
  {
    label: "OPERATIONS",
    items: [
      { name: "Overview", icon: LayoutDashboard },
      { name: "Production & efficiency", icon: Activity },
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

function Sidebar({
  activePage,
  setActivePage,
  isCollapsed,
  onToggleCollapse,
  isMobileOpen,
  onCloseMobile,
  onReturnToLogin,
  environmentTitle = "Demo environment",
  environmentSubtitle = "No live meters connected",
}) {
  return (
    <>
      {isMobileOpen && (
        <button
          className="sidebar-backdrop"
          type="button"
          aria-label="Close navigation"
          onClick={onCloseMobile}
        />
      )}
      <aside
        className={`sidebar${isCollapsed ? " is-collapsed" : ""}${isMobileOpen ? " is-mobile-open" : ""}`}
        aria-label="Sidebar"
      >
        <div className="sidebar-brand-row">
          <button
            className="brand"
            type="button"
            title="UtilityMonitor"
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
          <button
            className="sidebar-toggle"
            type="button"
            aria-label={isCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-expanded={!isCollapsed}
            aria-controls="main-navigation"
            title={isCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={onToggleCollapse}
          >
            {isCollapsed ? (
              <PanelLeftOpen size={18} aria-hidden="true" />
            ) : (
              <PanelLeftClose size={18} aria-hidden="true" />
            )}
          </button>
          <button
            className="sidebar-mobile-close"
            type="button"
            aria-label="Close navigation"
            onClick={onCloseMobile}
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        <nav
          className="sidebar-nav"
          id="main-navigation"
          aria-label="Main navigation"
          tabIndex={0}
        >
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
                    aria-label={item.name}
                    aria-current={isActive ? "page" : undefined}
                    title={item.name}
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

        {typeof onReturnToLogin === "function" && (
          <div className="sidebar-auth-actions">
            <button
              type="button"
              className="nav-link sidebar-return-login"
              aria-label="Return to login"
              title="Return to login"
              onClick={onReturnToLogin}
            >
              <LogOut size={18} strokeWidth={1.8} aria-hidden="true" />
              <span>Return to login</span>
            </button>
          </div>
        )}

        <div className="sidebar-footer" title={`${environmentTitle} — ${environmentSubtitle}`}>
          <span className="demo-status-dot" />
          <span>
            <strong>{environmentTitle}</strong>
            <small>{environmentSubtitle}</small>
          </span>
        </div>
      </aside>
    </>
  );
}

export default Sidebar;
